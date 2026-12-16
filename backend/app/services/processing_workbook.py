"""Build a point-in-time work-day workbook from one SQLite snapshot."""
import datetime as dt
import re
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from backend.app.models.models import Cage, GenotypeRecord, Mouse
from backend.app.models.qiwulab import CageProfile, ColonyNote, Litter, MouseProcedure, MouseProfile, MouseStatusEvent, Rack
from backend.app.services import cage_use
from backend.app.services.colony_access import strain_teams
from backend.app.services.work_buildings import BUILDINGS

UNKNOWN_STRAIN = '未标注品系'
ABSENT = {'死亡', '淘汰', '下落不明'}
ORANGE = PatternFill('solid', fgColor='FFF0DB')


def literal_rows(sheet, values, number=None):
    clean = [ILLEGAL_CHARACTERS_RE.sub('',value)[:32767] if isinstance(value,str) else value for value in values]
    if number is None:
        number=sheet.max_row+1
    row=[]
    for index,value in enumerate(clean,1):
        cell=sheet.cell(row=number,column=index,value=value)
        if isinstance(value,str):
            cell.data_type = 's'
        row.append(cell)
    return row


class Sections:
    def __init__(self):
        self.count = 0

    def write(self, sheet, title, headers, rows, orange=None):
        unique, used = [], set()
        for header in headers:
            candidate, suffix = header, 1
            while candidate.casefold() in used:
                suffix += 1
                candidate=f'{header} ({suffix})'
            used.add(candidate.casefold())
            unique.append(candidate)
        headers=unique
        heading = literal_rows(sheet,[title],sheet.max_row+2)[0]
        heading.font = Font(bold=True,size=13,color='1D4ED8')
        first = sheet.max_row+1
        literal_rows(sheet,headers)
        for i,name in enumerate(headers,1):
            column = sheet.column_dimensions[get_column_letter(i)]
            width = 44 if any(word in name for word in ('备注','内容','说明','判读','原因','结果摘要')) else max(14,min(28,len(name)*2+4))
            column.width = max(column.width or 0,width)
        for number,values in enumerate(rows,first+1):
            row = literal_rows(sheet,values,number)
            if orange is not None and values[orange]=='未完成':
                for cell in row[:len(headers)]:
                    cell.fill = ORANGE
            for cell in row[:len(headers)]:
                if isinstance(cell.value,str) and ('\n' in cell.value or len(cell.value)>52):
                    cell.alignment = Alignment(wrap_text=True,vertical='top')
        if sheet.max_row==first:
            literal_rows(sheet,['暂无记录'])
        else:
            self.count += 1
            table = Table(displayName=f'ProcessingTable{self.count}',ref=f'A{first}:{get_column_letter(len(headers))}{sheet.max_row}')
            table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2',showRowStripes=True)
            sheet.add_table(table)
        return first


def sheet_title(name, used):
    base = re.sub(r'[\\/*?:\[\]\x00-\x1f]','_',name).strip(" '")[:31] or UNKNOWN_STRAIN
    title,number = base,1
    while title.casefold() in used:
        number += 1
        suffix = f' ({number})'
        title = base[:31-len(suffix)]+suffix
    used.add(title.casefold())
    return title


def dated(value):
    if isinstance(value,dt.datetime):
        value = value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
        return value.astimezone(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')
    return value or ''


def age_at(dob, snapshot_date):
    try:
        return round((snapshot_date-dt.date.fromisoformat(dob)).days/7,1)
    except (TypeError,ValueError):
        return None


def location_parts(cage, profiles, racks):
    if not cage:
        return '', '', '', ''
    profile=profiles.get(cage.id)
    rack=racks.get(profile.rack_id) if profile else None
    coordinate=''
    if rack and rack.columns and profile.position is not None:
        coordinate=f'{rack.rows-profile.position//rack.columns}{chr(65+profile.position%rack.columns)}'
    return cage.room,cage.cage_code,rack.name if rack else '',coordinate


TASK_HEADERS = ('计划日期','清单号','负责人','楼栋','品系','处理类型','位置','计划内容','清单备注','执行状态','实际登记日','登记人','未完成原因或备注','结果摘要')


def task_rows(db, plans):
    from backend.app.routers.workplans import SECTIONS, describe_item

    labels=dict(SECTIONS)
    for plan in plans:
        for item in plan.items:
            view=describe_item(db,plan,item)
            result=item.get('result') or {}
            strain=view['strain'] or (plan.strains[0] if len(plan.strains)==1 else UNKNOWN_STRAIN)
            state='已完成' if result.get('state')=='done' else '未完成'
            yield (plan.scheduled_on,plan.id,plan.owner,BUILDINGS.get(view['building_id'],''),strain,
                labels.get(view['section'],view['kind']),view['location'],view['action'],'\n'.join(view['notes']),state,
                result.get('on_date'),result.get('by'),result.get('note'),'\n'.join(result.get('summary') or []))


def live_rows(mice, profiles, cages, cage_profiles, racks, genes, current, snapshot_date, *, configured=None):
    from backend.app.services.genotype_service import legacy_result_columns, merge_legacy_results
    names = genes if configured is None else configured
    for mouse in mice:
        profile=profiles.get(mouse.id)
        results=profile.gene_results or {} if profile else {}
        g1, g2 = legacy_result_columns(mouse, results, names)
        results = merge_legacy_results(mouse, results, names)
        event=current.get(mouse.id)
        room,cage,rack,coordinate=location_parts(cages.get(mouse.cage_id),cage_profiles,racks)
        yield (mouse.mouse_code,mouse.gender,mouse.dob,age_at(mouse.dob,snapshot_date),mouse.parents,
            profile.generation if profile else '',profile.responsible if profile else '',
            room or mouse.source_room,cage,rack,coordinate,mouse.status,event.kind if event else '',
            profile.tail_sampled_at if profile else '',mouse.test_date,mouse.owner_name,mouse.claim_date,
            mouse.claim_purpose,g1,g2,*(results.get(g) for g in genes),mouse.notes,
            dated(mouse.created_at),dated(mouse.updated_at))


def write_workbook(db, plans, day, captured, token, destination):
    from backend.app.routers.qiwulab import get_config
    from backend.app.routers.workplans import execution_record

    workbook=Workbook()
    total=workbook.active
    total.title='总清单'
    sections=Sections()
    captures=captured.isoformat(timespec='seconds')
    literal_rows(total,['全组小鼠处理后备份'],1)
    literal_rows(total,['清单计划日期',day])
    literal_rows(total,['数据快照时间（北京时间）',captures])
    literal_rows(total,['范围','所有品系的存活档案与当天处理记录'])
    literal_rows(total,['导出标识',token])
    total.row_dimensions[5].hidden=True

    configured=get_config(db).get('strain_genes') or {}
    teams=strain_teams(db)
    tasks=list(task_rows(db,plans))
    by_strain=defaultdict(list)
    for task in tasks:
        by_strain[task[4]].append(task)
    sections.write(total,'清单确认',('清单号','负责人','归属品系','确认时间','确认人'),[
        (p.id,p.owner,'、'.join(p.strains),execution_record(p)['at'],execution_record(p).get('by')) for p in plans])
    sections.write(total,'当天全部处理任务',TASK_HEADERS,sorted(tasks,key=lambda r:(r[3],r[2],r[1])),orange=9)
    total.freeze_panes='A2'

    mice=defaultdict(list)
    living={}
    for mouse in db.query(Mouse).order_by(Mouse.mouse_code,Mouse.id):
        if mouse.status not in ABSENT:
            living[mouse.id]=mouse
            mice[mouse.strain or UNKNOWN_STRAIN].append(mouse)
    profiles={p.mouse_id:p for p in db.query(MouseProfile) if p.mouse_id in living}
    cages={c.id:c for c in db.query(Cage).filter(cage_use.active_cage_filter()).order_by(Cage.room,Cage.cage_code)}
    cage_profiles={p.cage_id:p for p in db.query(CageProfile)}
    racks={r.id:r for r in db.query(Rack)}
    strain_cages=defaultdict(list)
    for cage in cages.values():
        strain_cages[cage.strain or UNKNOWN_STRAIN].append(cage)
    litters=defaultdict(list)
    for litter in db.query(Litter).order_by(Litter.birth_date,Litter.id):
        if litter.quantity_unknown or litter.count>(litter.tagged_count or 0):
            litters[litter.strain or UNKNOWN_STRAIN].append(litter)

    remarks=defaultdict(list)
    current={}
    for event in db.query(MouseStatusEvent).order_by(MouseStatusEvent.on_date,MouseStatusEvent.id):
        if mouse:=living.get(event.mouse_id):
            current[mouse.id]=event
            remarks[mouse.strain or UNKNOWN_STRAIN].append(('状态 · '+event.kind,mouse.mouse_code,event.on_date,event.author,event.note))
    for note in db.query(ColonyNote).filter(ColonyNote.deleted_at.is_(None)).order_by(ColonyNote.id):
        mouse,cage=living.get(note.mouse_id),cages.get(note.cage_id)
        if mouse or cage:
            remarks[(mouse.strain if mouse else cage.strain) or UNKNOWN_STRAIN].append(
                ('小鼠备注' if mouse else '笼位备注',mouse.mouse_code if mouse else cage.cage_code,dated(note.created_at),note.author,note.text))
    for procedure in db.query(MouseProcedure).order_by(MouseProcedure.id):
        if mouse:=living.get(procedure.mouse_id):
            content='\n'.join(filter(None,[procedure.purpose,procedure.removed_at,procedure.notes]))
            remarks[mouse.strain or UNKNOWN_STRAIN].append(('用途与处理',mouse.mouse_code,procedure.treatment_at or dated(procedure.created_at),procedure.operator,content))

    strains=sorted(set(mice)|set(strain_cages)|set(litters)|set(by_strain)|set(configured)|set(teams))
    used={'总清单'.casefold()}
    for strain in strains:
        sheet=workbook.create_sheet(sheet_title(strain,used))
        literal_rows(sheet,[strain],1)
        literal_rows(sheet,['清单计划日期',day])
        literal_rows(sheet,['数据快照时间（北京时间）',captures])
        literal_rows(sheet,['品系负责人','、'.join(teams.get(strain,[]))])
        records=mice[strain]
        genes=list(dict.fromkeys([*(configured.get(strain) or []),*(g for m in records if m.id in profiles for g in (profiles[m.id].gene_results or {}))]))
        headers=('耳标编号','性别','出生日期','周龄（快照）','亲本','代数','档案负责人','当前房间或来源房间','当前笼号','笼架','坐标','在笼／去留状态',
            '最近状态登记','剪尾日期','最近鉴定日期','领取人','领用日期','领用目的','原 Genotype 1','原 Genotype 2',
            *(f'基因 · {g}' for g in genes),'小鼠原始备注','建档时间','更新日期')
        head=sections.write(sheet,'存活小鼠档案',headers,live_rows(records,profiles,cages,cage_profiles,racks,genes,current,captured.date(),configured=configured.get(strain,[])))
        sheet.freeze_panes=f'B{head+1}'
        sections.write(sheet,'笼位',('房间','笼号','笼架','坐标','用途','性别组成','原备注','观察记录','特殊喂食或处理说明'),(
            (*location_parts(c,cage_profiles,racks),cage_profiles[c.id].kind if c.id in cage_profiles else '',c.gender,
            c.notes,c.observation,cage_profiles[c.id].treatment if c.id in cage_profiles else '') for c in strain_cages[strain]))
        sections.write(sheet,'未编号整窝',('整窝 ID','房间','笼号','笼架','坐标','出生日期','未编号只数','已编号只数','亲本','代数','整窝备注'),(
            (l.id,*location_parts(cages.get(l.cage_id),cage_profiles,racks),l.birth_date,
             '待核对' if l.quantity_unknown else l.count-(l.tagged_count or 0),l.tagged_count,l.parents,l.generation,l.notes) for l in litters[strain]))
        sections.write(sheet,'本品系处理清单',TASK_HEADERS,by_strain[strain],orange=9)
        sections.write(sheet,'备注与状态记录',('记录类型','鼠号或笼号','日期','登记人','内容'),remarks[strain])

    history=defaultdict(list)
    for record in db.query(GenotypeRecord).order_by(GenotypeRecord.test_date,GenotypeRecord.id):
        if mouse:=living.get(record.mouse_id):
            history[mouse.strain or UNKNOWN_STRAIN].append((mouse.mouse_code,record.test_date,record.op_record,
                record.genotype_1,record.genotype_2,record.genotype_3,record.notes))
    for strain,sheet in zip(strains,workbook.worksheets[1:]):
        sections.write(sheet,'基因鉴定历史',('当前鼠号','鉴定日期','登记人','结果 1','结果 2','结果 3','判读说明'),history[strain])
    workbook.save(destination)
    workbook.close()
