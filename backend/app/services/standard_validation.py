"""Validate the complete workbook before opening a write transaction."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
import re
from zipfile import ZipFile, BadZipFile

import openpyxl
from fastapi import HTTPException

from backend.app.services.ear_tags import parse_identity
from backend.app.services.genotype_service import has_genotype_result
from backend.app.services.lab_time import lab_today
from backend.app.services.standard_book import HEADERS, INTRO, REQUIRED, SIGNATURE

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 10000
MAX_MEMBERS = 100


def invalid(detail):
    raise HTTPException(422, detail)


@dataclass
class Row:
    sheet: str
    number: int
    values: dict

    def __getitem__(self, key):
        return self.values[key]

    def fail(self, message):
        invalid(f'「{self.sheet}」第 {self.number} 行　{message}')

    def integer(self, key, lo, hi):
        raw = self[key]
        if not re.fullmatch(r'[0-9]{1,7}', raw) or not lo <= int(raw) <= hi:
            self.fail(f'{key}须为 {lo} 到 {hi} 的整数')
        return int(raw)

    def day(self, key):
        try:
            value = date.fromisoformat(self[key])
        except ValueError:
            self.fail(f'{key}须为有效日期，格式 YYYY-MM-DD')
        if value.isoformat() != self[key] or value > lab_today():
            self.fail(f'{key}格式应为 YYYY-MM-DD，且不能是未来日期')
        return value


def _check_container(blob, *, probe=False):
    if len(blob) > MAX_BYTES:
        raise HTTPException(413, 'Excel 文件不能超过 8 MB')
    try:
        with ZipFile(BytesIO(blob)) as zf:
            entries = zf.infolist()
            if len(entries) > 512 or sum(e.file_size for e in entries) > 40 * 1024 * 1024:
                invalid('Excel 解压后超出导入限制，请缩减空行和图片')
            names = zf.namelist()
            if len(names) != len(set(names)) or 'xl/workbook.xml' not in names:
                invalid('工作簿结构异常，请另存为标准 .xlsx')
            if any('vbaproject' in p.lower() or 'externallinks/' in p.lower() for p in names):
                invalid('请移除宏和外部工作簿链接再导入')
            if probe:
                body = zf.read('xl/workbook.xml')
                return INTRO.encode() in body or sum(k.encode() in body for k in HEADERS) >= 3
            for name in names:
                if name.endswith(('.xml', '.rels')):
                    content = zf.read(name)
                    if re.search(br'<!\s*(?:ENTITY|DOCTYPE)\b', content, re.I):
                        invalid('工作簿中含不支持的 XML 声明')
                    if name.endswith('.rels') and re.search(br'TargetMode\s*=\s*["\x27]External', content, re.I):
                        invalid('请移除工作簿中的外部链接')
    except (BadZipFile, RuntimeError, KeyError, ValueError, OSError):
        invalid('无法读取文件，请使用无密码的 .xlsx 工作簿')


def is_standard(blob):
    return _check_container(blob, probe=True)


def _cell(cell, key, row):
    if cell.data_type in ('f', 'e') or isinstance(cell.value, bool):
        row.fail(f'{key}不接受公式、错误值或布尔值')
    value = cell.value
    if value is None:
        return ''
    if isinstance(value, datetime):
        if value.time() != datetime.min.time():
            row.fail(f'{key}只支持日期，不包含时刻')
        value = value.date()
    if isinstance(value, date):
        if not key.endswith('日期'):
            row.fail(f'{key}请设置为文本格式')
        return value.isoformat()
    s = str(value).strip()
    if len(s) > (500 if key in ('说明', '备注') else 128 if key in ('品系编号', '邮箱') else 64):
        row.fail(f'{key}过长')
    if re.search(r'[\x00-\x1f]', s) or s.startswith(('=', '@', '+', '-')) and key not in ('结果一','结果二'):
        row.fail(f'{key}含不支持的符号或换行')
    return s


def _read_sheet(sheet):
    name = sheet.title
    expected = HEADERS[name]
    if (sheet.max_row or 0) > MAX_ROWS + 1 or (sheet.max_column or 0) > len(expected):
        invalid(f'「{name}」超过 {MAX_ROWS} 行或多出列，请移除额外格式和内容')
    sheet.reset_dimensions()
    rows = sheet.iter_rows()
    header = tuple(str(c.value or '').strip() for c in next(rows, ()))
    if header != expected:
        invalid(f'「{name}」第 1 行列名或顺序不符，请对照空白模板')
    records = []
    for n, cells in enumerate(rows, 2):
        if n > MAX_ROWS + 1 or len(cells) > len(expected):
            invalid(f'「{name}」超过行列限制')
        if all(c.value is None for c in cells):
            continue
        row = Row(name, n, dict.fromkeys(expected, ''))
        for key, cell in zip(expected, cells):
            row.values[key] = _cell(cell, key, row)
        if not any(row.values.values()):
            continue
        for col in REQUIRED[name]:
            if not row[expected[col-1]]:
                row.fail(expected[col-1] + '不能为空')
        records.append(row)
    if not records and name not in ('整窝','耳标盒'):
        invalid(f'「{name}」尚未填写，请先补充数据')
    return records


def parse_workbook(blob):
    _check_container(blob)
    try:
        wb = openpyxl.load_workbook(BytesIO(blob), read_only=True, data_only=False, keep_links=False)
        try:
            if set(wb.sheetnames) != {INTRO, *HEADERS} or wb[INTRO]['A1'].value != SIGNATURE:
                invalid('请保留标准模板的填写说明、版本标记及全部工作表')
            tables = {sheet: _read_sheet(wb[sheet]) for sheet in HEADERS}
        finally:
            wb.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, '工作簿格式异常，请重新下载模板并粘贴纯值') from exc
    validate(tables)
    return tables


def _index(rows, key, normalize=lambda v:v.casefold()):
    out, seen = {}, set()
    for r in rows:
        raw = r[key]
        value = normalize(raw)
        if value in seen:
            r.fail(key + '与前面的记录重复')
        seen.add(value)
        out[raw] = r
    return out


def validate(t):
    members = _index(t['成员'], '账号')
    _index(t['成员'], '显示名')
    if len(members) > MAX_MEMBERS:
        invalid(f'一次初始化最多支持 {MAX_MEMBERS} 位成员')
    for username, r in members.items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}', username):
            r.fail('账号须由字母开头，后接字母、数字、短横线或下划线')
        if r['角色'] not in ('管理员', '品系负责人') or r['显示名'] == '安乐死':
            r.fail('请检查成员角色和显示名，系统保留项不能作为成员')
        if r['邮箱'] and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', r['邮箱']):
            r.fail('邮箱格式不正确')
    strains = _index(t['品系'], '品系编号')
    for name, r in strains.items():
        if r['负责人账号'] not in members:
            r.fail('负责人账号须与成员表完全一致')
        if r['基因一'].casefold() == r['基因二'].casefold():
            r.fail('两个基因名称不可相同')
        if any(r[k] in ('__proto__','constructor','prototype') for k in ('基因一','基因二','品系编号')):
            r.fail('品系或基因使用了保留名称')
        if name in ('/', '无', 'None', 'nan', '不详', '不明'):
            r.fail('请输入有效品系编号')
    cages = _index(t['笼位'], '笼号')
    slots = set()
    for code, c in cages.items():
        if c['品系编号'] not in strains:
            c.fail('未在品系表中找到品系编号')
        if c['房间'] == '待确认' or c['笼型'] not in ('繁育笼','同性笼','混合笼'):
            c.fail('请检查房间或笼型')
        c.integer('行号', 1, 9)
        if c['列号'] not in tuple('ABCDEFGH'):
            c.fail('列号须为 A 至 H 的大写字母')
        address = (c['房间'], c['笼架'], int(c['行号']), c['列号'])
        if address in slots:
            c.fail('同一笼架位置被重复使用')
        slots.add(address)
        c.integer('容量', 1, 100)
        if c['性别'] not in (('M','F') if c['笼型']=='同性笼' else ('M/F',)):
            c.fail('同性笼填写 M 或 F，繁育笼与混合笼填写 M/F')
        if c['笼型'] == '繁育笼':
            c.day('合笼日期')
        elif c['合笼日期']:
            c.fail('只有繁育笼可填写合笼日期')
    for r in t['小鼠']:
        if not re.fullmatch('[A-Za-z]{1,8}[0-9]{1,8}', r['耳标']) or not 0 < parse_identity(r['耳标'])[1] <= 1000000:
            r.fail('耳标由 1 至 8 个字母和正整数构成，数值最大 1000000')
    mice = _index(t['小鼠'], '耳标', parse_identity)
    residents = defaultdict(list)
    for code, m in mice.items():
        c = cages.get(m['笼号'])
        if not c:
            m.fail('笼号不存在')
        residents[m['笼号']].append(m)
        m.day('出生日期')
        if m['性别'] not in ('M','F') or m['性别'] not in c['性别']:
            m.fail('性别与所在笼不符')
        if c['合笼日期'] and (m['出生日期'] > c['合笼日期'] or m['领取人账号']):
            m.fail('亲本出生日期不能晚于合笼日，繁育亲本请留空领取人')
        if m['领取人账号'] and m['领取人账号'] not in members:
            m.fail('领取人账号未在成员表中找到')
        for field, sex in (('父本','M'), ('母本','F')):
            if not m[field]:
                continue
            parent = mice.get(m[field])
            if not parent or parent['性别'] != sex or parent['出生日期'] >= m['出生日期']:
                m.fail(field + '耳标不存在或性别、出生顺序不符')
            parent_cage = cages.get(parent['笼号'])
            if not parent_cage or parent_cage['品系编号'] != c['品系编号']:
                m.fail(field + '须为同品系档案')
        if m['结果二'] and not strains[c['品系编号']]['基因二']:
            m.fail('品系未配置基因二')
        for result in (m['结果一'],m['结果二']):
            if result and (not has_genotype_result(result) or result.startswith(('=', '@'))):
                m.fail('未鉴定结果请留空，已鉴定结果请填纯文本')
        if m['结果一'] or m['结果二']:
            if m.day('鉴定日期') < m.day('出生日期'):
                m.fail('鉴定日期早于出生日期')
        elif m['鉴定日期']:
            m.fail('填写鉴定日期时至少要有一个已测结果')
    for code, c in cages.items():
        group = residents[code]
        if len(group) > int(c['容量']):
            c.fail('已编号小鼠数量超出笼容量')
        if c['笼型'] == '繁育笼' and sorted(m['性别'] for m in group) != ['F','M']:
            c.fail('标准建档中的繁育笼需要一对亲本')
    births = set()
    for r in t['整窝']:
        c = cages.get(r['笼号'])
        if not c or c['笼型'] != '繁育笼' or r.day('出生日期') <= c.day('合笼日期'):
            r.fail('整窝须对应繁育笼，出生日期须晚于合笼日期')
        r.integer('未编号数量', 1, 100)
        key = (r['笼号'], r['出生日期'])
        if key in births:
            r.fail('同笼同日重复登记')
        births.add(key)
    boxes, active = set(), set()
    for r in t['耳标盒']:
        c = cages.get(r['所属笼号'])
        prefix, first = r['前缀'], r.integer('首号', 1, 999901)
        if not c or not re.fullmatch(r'[A-Za-z]{1,8}', prefix) or first % 100 != 1:
            r.fail('请检查所属笼号、字母前缀和首号（1、101、201 等）')
        if (prefix, first) in boxes or (prefix, c['房间']) in active:
            r.fail('同盒不能重复分配，每个房间同一前缀只能有一盒正在使用')
        boxes.add((prefix, first))
        active.add((prefix, c['房间']))
