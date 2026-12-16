"""Versioned, portable Excel contract. Only synthetic examples are generated here."""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

from backend.app.services.lab_time import lab_today

INTRO = '填写说明'
SIGNATURE = 'QiWuLab Mice  ·  标准导入 v1'
HEADERS = {
    '成员': ('账号', '显示名', '角色', '邮箱'),
    '品系': ('品系编号', '负责人账号', '基因一', '基因二', '说明'),
    '笼位': ('笼号', '品系编号', '房间', '笼架', '行号', '列号', '笼型', '性别', '容量', '合笼日期'),
    '小鼠': ('耳标', '笼号', '性别', '出生日期', '代次', '父本', '母本', '结果一', '结果二', '鉴定日期', '领取人账号', '备注'),
    '整窝': ('笼号', '出生日期', '未编号数量', '代次', '备注'),
    '耳标盒': ('前缀', '首号', '所属笼号'),
}
WIDTHS = {
    '成员': (24, 25, 22, 40),
    '品系': (18, 24, 23, 23, 42),
    '笼位': (17, 16, 16, 15, 10, 10, 16, 12, 10, 19),
    '小鼠': (14, 14, 10, 17, 10, 13, 13, 12, 12, 17, 17, 28),
    '整窝': (19, 21, 20, 16, 36),
    '耳标盒': (21, 19, 28),
}
REQUIRED = {
    '成员': (1, 2, 3), '品系': (1, 2, 3), '笼位': tuple(range(1, 10)),
    '小鼠': (1, 2, 3, 4), '整窝': (1, 2, 3), '耳标盒': (1, 2, 3),
}
PICKLISTS = {
    ('成员', '角色'): '管理员,品系负责人',
    ('笼位', '笼型'): '繁育笼,同性笼,混合笼',
    ('笼位', '性别'): 'M,F,M/F',
    ('小鼠', '性别'): 'M,F',
}
ROOT = Path(__file__).resolve().parents[3]
BOOK_NAMES = {'demo': 'QiWuLab-Mice-Demo.xlsx', 'blank': 'QiWuLab-Mice-Template.xlsx'}
TEMPLATE_DIR = ROOT / 'templates'


def demo_rows(today):
    def ago(days):return (today-timedelta(days=days)).isoformat()
    tables={name:[] for name in ['成员','品系','笼位','小鼠','整窝','耳标盒']}
    tables['成员'].append(('admin','系统管理员','管理员',''))
    for i,(strain,name,prefix,marker,marker2,topic) in enumerate([
        ('106','jack','QA','QwLuma','QwIris','视感表型'),
        ('309','Luccy','QB','QwNiva','QwGlint','代谢表型'),
        ('410','Tank','QC','QwEcho','QwWave','听感表型'),
    ]):
        tables['成员'].append((name,name,'品系负责人',name.lower()+'@example.invalid'))
        tables['品系'].append((strain,name,marker,marker2,topic+' · 虚构标记'))
        born=ago(24-3*i)
        tables['整窝'].append((strain+'-1',born,(5,6,4)[i],'F3','新生随访'))
        tables['耳标盒'].append((prefix,1,strain+'-1'))
        for k,(gender,count) in enumerate([('M/F',2),('M',4),('F',4),('F',2)]):
            code=f'{strain}-{k+1}'
            room,rack='饲养区','A 架'
            row,col=9-i,chr(65+k)
            if k==3 and i==2:room,rack,row,col='观察区','C 架',9,'A'
            tables['笼位'].append((code,strain,room,rack,row,col,'繁育笼' if not k else '同性笼',gender,5,ago(99+i) if not k else ''))
            for j in range(count):
                n=[1,3,7,11][k]+j
                day=(164+i*6-j*3 if not k else (67+i*2 if k in (1,2) else 23+i))
                adult=k==0
                sex=('M' if j==0 else 'F') if adult else gender
                tested=k!=3
                g1=('HET' if adult else ['WT','HET','HET','HOM'][(j+i)%4]) if tested else ''
                g2=('HET' if j%2 else 'WT') if tested else ''
                owner=name if k in (1,2) and j<2 else ''
                tables['小鼠'].append((prefix+f'{n:03}',code,sex,ago(day),'F2' if adult else 'F3',
                    prefix+'001' if k in (1,2) else '',prefix+'002' if k in (1,2) else '',
                    g1,g2,ago(day-28) if tested else '',owner,
                    '亲本' if adult else '观察组' if owner else '待复核' if k==3 else ''))
    return tables


def _fill(rgb):
    return PatternFill('solid', fgColor=rgb)


def _cell(cell, color, background, size=11, bold=False, align='left'):
    cell.font = Font(name='Microsoft YaHei', size=size, color=color, bold=bold)
    cell.fill = _fill(background)
    cell.alignment = Alignment(horizontal=align, vertical='center', indent=1 if align == 'left' else 0, wrap_text=True)
    cell.border = Border(bottom=Side(style='thin', color='E1E8F2'))


def _instructions(ws, sample, today):
    ws.title = INTRO
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.tabColor = '153558'
    ws.column_dimensions['A'].width = 21
    ws.column_dimensions['B'].width = 103
    for r, text, fill, size, height in [
        (1, SIGNATURE, '102B4C', 19, 46),
        (2, ('虚构演示数据   /   ' + today.isoformat() + '   /   4 人 · 3 个品系 · 12 笼 · 36 只编号小鼠 · 3 窝')
             if sample else '空白建档模板   /   填写下方工作表，保留本页、工作表名和首行列名', '1F59C3', 12, 35),
    ]:
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2)
        _cell(ws.cell(r, 1, text), 'FFFFFF', fill, size, True)
        ws.row_dimensions[r].height = height
    guide = [
        ('如何导入', '用管理员登录，在“数据导入导出”内选择本文件并导入。一次只选一本标准工作簿，仅用于空库首次建档。'),
        ('填写规则', '深蓝表头为必填，青色表头为选填或条件必填。日期使用 YYYY-MM-DD。编号保留前导零，不填公式或链接。'),
        ('01   成员', '使用英文字母、数字、下划线或短横线填写账号。管理员行只引用已有账号，不能创建新管理员。请勿填写密码。'),
        ('02   品系', '每行一个品系及一位初始负责人。基因一必填，基因二可空。结果列按名称一一对应。可在系统内继续添加共同负责人和基因。'),
        ('03   笼位', '每个房间可有多架。新架默认 9 行 × 8 列，行由上到下为 9 到 1，列为 A 到 H。笼号全表唯一，填写实际容量。'),
        ('繁育笼', '性别填 M/F，需填合笼日期，并在小鼠表填写一对亲本。同性笼填 M 或 F，混合笼填 M/F，二者均留空合笼日期。'),
        ('04   小鼠', '一只一行。耳标由字母和正整数组成，保留大小写。父母耳标如填写，必须对应本表中更早出生的同品系档案。'),
        ('结果与领取', '未检测时留空结果和鉴定日期。已测填写结果和日期。领取人填成员账号，留空表示未领取。繁育亲本无需填写领取人。'),
        ('05   整窝', '只登记当前尚未编号的幼鼠。每窝一行，笼号须对应繁育笼，同笼同日仅一窝。已编号个体不要在这里重复计数。'),
        ('06   耳标盒', '可选。每盒 100 枚，首号为 1、101、201 等。所属笼号确定房间与品系。同一前缀在同一房间仅填当前使用的一盒。'),
        ('账号安全', '新建的负责人账号没有默认口令，导入后请在“管理员设置”中逐个设置密码。演示启动器会单独显示临时密码。'),
        ('示例说明', '演示数据完全虚构。Qw 开头的基因名称仅为界面示例，无生物学含义。演示工作簿不含密码、附件或真实实验记录。'),
    ]
    for i, (label, text) in enumerate(guide, 3):
        ws.row_dimensions[i].height = 42
        _cell(ws.cell(i, 1, label), '194E97', 'EAF2FD', 11, True)
        _cell(ws.cell(i, 2, text), '223750', 'F7FAFE' if i % 2 else 'FFFFFF')
    ws.freeze_panes = 'B3'
    ws.sheet_view.zoomScale = 90
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1


def make_workbook(sample=True, today=None):
    today = today or lab_today()
    tables = demo_rows(today) if sample else {}
    wb = openpyxl.Workbook()
    wb.properties.creator = 'QiWuLab Mice'
    wb.properties.title = SIGNATURE
    _instructions(wb.active, sample, today)
    for name, headers in HEADERS.items():
        sheet = wb.create_sheet(name)
        sheet.sheet_view.showGridLines = False
        sheet.sheet_view.zoomScale = 90
        sheet.sheet_properties.tabColor = '1F59C3' if name in ('成员', '品系', '笼位') else '08766C'
        sheet.freeze_panes = 'B2'
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = 'landscape'
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.print_title_rows = '1:1'
        sheet.row_dimensions[1].height = 33
        data = tables.get(name, [])
        last = max(len(data) + 1, 2)
        sheet.auto_filter.ref = f'A1:{get_column_letter(len(headers))}{last}'
        for col, header in enumerate(headers, 1):
            letter = get_column_letter(col)
            dim = sheet.column_dimensions[letter]
            dim.width = WIDTHS[name][col-1]
            dim.number_format = 'yyyy-mm-dd' if header.endswith('日期') else ('0' if header in ('行号','首号','容量','未编号数量') else '@')
            _cell(sheet.cell(1, col, header), 'FFFFFF', '183E76' if col in REQUIRED[name] else '08766C', 11, True, 'center')
            opts = PICKLISTS.get((name, header))
            if opts:
                dv = DataValidation(type='list', formula1=f'"{opts}"', allow_blank=True, showErrorMessage=True)
                dv.errorTitle, dv.error = '选项错误', '请使用下拉菜单中的选项。'
                sheet.add_data_validation(dv)
                dv.add(f'{letter}2:{letter}10001')
        for r in range(2, max(last, 13) + 1):
            sheet.row_dimensions[r].height = 26
            values = data[r-2] if r-2 < len(data) else [''] * len(headers)
            for col, (key, value) in enumerate(zip(headers, values), 1):
                if value and key.endswith('日期'):
                    value = date.fromisoformat(value)
                cell = sheet.cell(r, col, value or None)
                cell.number_format = sheet.column_dimensions[get_column_letter(col)].number_format
                color = {'WT':'50627C','HET':'8E5400','HOM':'056252'}.get(str(value),'184FAD' if col == 1 else '162F4B')
                bg = {'WT':'E5EDF7','HET':'FFEFBB','HOM':'CFF3E6'}.get(str(value),'F2F7FE' if r%2 == 0 else 'FFFFFF')
                _cell(cell, color, bg, 11, col == 1, 'left' if key in ('邮箱','说明','备注') else 'center')
    buffer = BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()
