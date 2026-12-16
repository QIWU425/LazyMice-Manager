"""Emergency response for infection / contamination events.

Everyone signed in can read an incident (including read-only accounts).
Admins and strain managers record tests and assessments; transfers, culls and
preservation marks are limited to the strains each account manages.
"""
import datetime as dt
import hashlib
import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy.orm import Session, selectinload

from backend.app.auth import require_auth
from backend.app.database import get_db
from backend.app.models.models import Cage
from backend.app.models.qiwulab import (CageProfile, EmergencyCage, EmergencyIncident, EmergencyLog, EmergencyTest,
                                      Litter, Rack)
from backend.app.routers.qiwulab import StrictModel, add_room, editor, room_names, today
from backend.app.services import colony_actions as act
from backend.app.services import cage_use
from backend.app.services.colony_access import require_strain_manager

router = APIRouter(prefix='/api/qiwulab/emergency', tags=['Emergency'])

STATES = ['未检测', '待结果', '阴性', '疑似', '阳性', '保种', '已清空']
STATUSES = ['监测中', '隔离处置中', '扑杀中', '复检观察', '已解除']
RESULTS = ['待结果', '阴性', '疑似', '阳性']
CHECKLIST = [
    ('report', '发现与上报', '通知 PI、动物中心和兽医；记录发现时间、房间与首个异常笼位'),
    ('isolate', '隔离与停止交叉', '停止该房间人员/物品交叉流动，可疑笼位贴标识并单独操作'),
    ('sample', '采样送检', '按笼采集粪便/皮毛/血清或哨兵鼠样本，登记送检项目'),
    ('map', '结果汇总与分布', '按笼标记阳性/阴性/疑似，在笼架全局图上核对分布'),
    ('transfer', '转移阴性与高价值小鼠', '先转移阴性、保种个体至观察区或其他房间，避免二次污染'),
    ('preserve', '确认保种名单', '每个品系至少保留可繁殖的阴性雌雄个体，必要时联系冻精/冻胚'),
    ('cull', '扑杀并登记', '按扑杀名单执行并在系统中登记，避免遗漏或误杀保种个体'),
    ('disinfect', '笼架与房间消毒', '更换垫料笼盒，笼架、房间消毒并记录消毒方式'),
    ('retest', '复检', '间隔 2–4 周对保留小鼠和哨兵鼠复检'),
    ('close', '解除应急', '复检阴性后解除，恢复正常饲养与繁殖'),
]
LIVE = ('死亡', '下落不明', '出笼')


def now_text():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')


def get_incident(db, incident_id, version=None):
    inc = db.get(EmergencyIncident, incident_id)
    if not inc: raise HTTPException(404, '应急事件不存在')
    if version is not None and inc.version != version: raise HTTPException(409, '事件已被他人更新，请刷新后重试')
    return inc


def write_log(db, inc, user, action, **detail):
    db.add(EmergencyLog(incident_id=inc.id, action=action, detail=detail, author=user.username))
    inc.version += 1


def begin_write(db):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')


def incident_summary(db, inc):
    records = db.query(EmergencyCage).filter_by(incident_id=inc.id).all()
    counts = {s: 0 for s in STATES}
    for r in records: counts[r.state] = counts.get(r.state, 0) + 1
    return {'id': inc.id, 'title': inc.title, 'pathogen': inc.pathogen, 'status': inc.status,
            'discovered_on': inc.discovered_on, 'closed_on': inc.closed_on, 'rooms': inc.rooms or [],
            'state_counts': counts, 'version': inc.version}


@router.get('/options')
def options(db: Session = Depends(get_db), user=Depends(require_auth)):
    return {'states': STATES, 'statuses': STATUSES, 'results': RESULTS, 'rooms': room_names(db),
            'checklist': [{'key': k, 'title': t, 'hint': h} for k, t, h in CHECKLIST],
            'sample_types': ['粪便', '皮毛/体表', '血清', '口咽拭子', '哨兵鼠', '组织', '环境拭子', '其他'],
            'methods': ['PCR', 'ELISA', '镜检', '培养', '外送检测', '其他'],
            'pathogens': ['鼠肝炎病毒 MHV', '鼠诺如病毒 MNV', '仙台病毒', '细小病毒 MPV/MVM', '轮状病毒 EDIM',
                          '幽门螺杆菌 Helicobacter', '巴氏杆菌 Pasteurella', '金黄色葡萄球菌', '螨虫', '蛲虫', '其他']}


@router.get('/incidents')
def incidents(db: Session = Depends(get_db), user=Depends(require_auth)):
    return [incident_summary(db, i) for i in db.query(EmergencyIncident).order_by(EmergencyIncident.id.desc()).limit(100)]


class IncidentInput(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    pathogen: str = Field('', max_length=128)
    discovered_on: dt.date
    rooms: list[str] = Field(default_factory=list, max_length=20)
    description: str = Field('', max_length=10000)


@router.post('/incidents')
def create_incident(data: IncidentInput, db: Session = Depends(get_db), user=Depends(editor)):
    if data.discovered_on > today(): raise HTTPException(422, '发现日期不能晚于今天')
    inc = EmergencyIncident(title=data.title.strip(), pathogen=data.pathogen.strip(), discovered_on=data.discovered_on.isoformat(),
                            rooms=[r.strip() for r in data.rooms if r.strip()], description=data.description.strip(),
                            checklist={}, created_by=user.username)
    db.add(inc); db.flush()
    write_log(db, inc, user, '创建事件', title=inc.title, pathogen=inc.pathogen)
    db.commit()
    return detail(inc.id, db, user)


class IncidentUpdate(IncidentInput):
    version: int
    status: Literal['监测中', '隔离处置中', '扑杀中', '复检观察', '已解除']
    closed_on: Optional[dt.date] = None


@router.put('/incidents/{incident_id}')
def update_incident(incident_id: int, data: IncidentUpdate, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    inc = get_incident(db, incident_id, data.version)
    if data.status == '已解除' and not data.closed_on: raise HTTPException(422, '解除应急需要填写解除日期')
    before = inc.status
    inc.title, inc.pathogen, inc.description = data.title.strip(), data.pathogen.strip(), data.description.strip()
    inc.discovered_on, inc.rooms, inc.status = data.discovered_on.isoformat(), [r.strip() for r in data.rooms if r.strip()], data.status
    inc.closed_on = data.closed_on.isoformat() if data.closed_on else None
    write_log(db, inc, user, '更新事件', status_before=before, status=data.status)
    db.commit()
    return detail(inc.id, db, user)


class ChecklistInput(StrictModel):
    version: int
    key: str = Field(max_length=32)
    done: bool
    note: str = Field('', max_length=1000)


@router.put('/incidents/{incident_id}/checklist')
def checklist(incident_id: int, data: ChecklistInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    inc = get_incident(db, incident_id, data.version)
    if data.key not in {k for k, _, _ in CHECKLIST}: raise HTTPException(422, '未知步骤')
    steps = dict(inc.checklist or {})
    steps[data.key] = {'done': data.done, 'by': user.username, 'at': now_text(), 'note': data.note.strip()}
    inc.checklist = steps
    write_log(db, inc, user, '处置流程', step=dict((k, t) for k, t, _ in CHECKLIST)[data.key], done=data.done, note=data.note.strip())
    db.commit()
    return detail(inc.id, db, user)


def custody_snapshot(cage, litters):
    mice = sorted((m.id,m.mouse_code,m.strain,m.gender,m.status) for m in cage.mice if m.status not in LIVE)
    pups = sorted((l.id,l.strain,l.birth_date,l.count,l.quantity_unknown,l.tagged_count)
                  for l in litters if l.quantity_unknown or act.untagged(l))
    return hashlib.sha256(json.dumps([cage.id,cage.room,cage.cage_code,cage.strain,mice,pups]).encode()).hexdigest()


def verify_selection(db, cages, data, user):
    by_cage = {c.id:[] for c in cages}
    for litter in db.query(Litter).filter(Litter.cage_id.in_(list(by_cage))):
        if litter.quantity_unknown or act.untagged(litter):
            by_cage[litter.cage_id].append(litter)
    ids = set()
    for cage in cages:
        require_strain_manager(db,cage.strain,user)
        occupants = [m for m in cage.mice if m.status not in LIVE]
        litters = by_cage[cage.id]
        for animal in [*occupants,*litters]:
            require_strain_manager(db,animal.strain,user)
            if animal.strain!=cage.strain:
                raise HTTPException(409,'笼内品系不一致，请先核对档案')
        ids.update(m.id for m in occupants)
        if data.expected.get(str(cage.id))!=custody_snapshot(cage,litters):
            raise HTTPException(409,'所选笼位、个体或整窝已变化，请刷新后重新核对名单')
    if len(data.expected)!=len(cages) or len(data.cage_ids)!=len(cages):
        raise HTTPException(409,'所选笼位已变化，请重新核对')
    return ids,by_cage


def cage_payload(cage, profile, racks, record, litters):
    rack = racks.get(profile.rack_id) if profile and profile.rack_id else None
    live = [m for m in cage.mice if m.status not in LIVE]
    return {'cage_id': cage.id, 'cage_code': cage.cage_code, 'strain': cage.strain, 'room': cage.room,
            'rack_id': rack.id if rack else None, 'position': profile.position if rack else None,
            'live': len(live), 'male': sum(m.gender == 'M' for m in live), 'female': sum(m.gender == 'F' for m in live),
            'breeding': (profile.kind == '繁育笼' if profile else False) or any(m.status == '繁育中' for m in live),
            'custody': custody_snapshot(cage,litters.get(cage.id,[])),
            'unknown_litters': sum(bool(l.quantity_unknown) for l in litters.get(cage.id,[])),
            'pups': sum(max(0, l.count - (l.tagged_count or 0)) for l in litters.get(cage.id, []) if not l.quantity_unknown),
            'state': record.state if record else '未检测', 'note': record.note if record else '',
            'mice': [{'id': m.id, 'mouse_code': m.mouse_code, 'gender': m.gender, 'status': m.status} for m in live]}


def preservation(cages):
    """Per strain: how many live mice sit in cages that are confirmed or kept clean."""
    rows = {}
    for c in cages:
        if not c['strain']: continue
        r = rows.setdefault(c['strain'], {'strain': c['strain'], 'live': 0, 'safe_male': 0, 'safe_female': 0,
                                          'risk': 0, 'untested': 0, 'positive': 0, 'preserved': 0})
        r['live'] += c['live']
        if c['state'] in ('阴性', '保种'): r['safe_male'] += c['male']; r['safe_female'] += c['female']
        if c['state'] == '保种': r['preserved'] += c['live']
        if c['state'] in ('阳性', '疑似'): r['risk'] += c['live']
        if c['state'] == '阳性': r['positive'] += c['live']
        if c['state'] in ('未检测', '待结果'): r['untested'] += c['live']
    for r in rows.values():
        r['warning'] = ('没有确认阴性的雄鼠' if not r['safe_male'] else '') + ('；' if not r['safe_male'] and not r['safe_female'] else '') + ('没有确认阴性的雌鼠' if not r['safe_female'] else '')
    return sorted(rows.values(), key=lambda r: (not r['warning'], r['strain']))


@router.get('/incidents/{incident_id}')
def detail(incident_id: int, db: Session = Depends(get_db), user=Depends(require_auth)):
    inc = get_incident(db, incident_id)
    records = {r.cage_id: r for r in db.query(EmergencyCage).filter_by(incident_id=inc.id)}
    racks = {r.id: r for r in db.query(Rack)}
    profiles = {p.cage_id: p for p in db.query(CageProfile)}
    litters = {}
    for l in db.query(Litter): litters.setdefault(l.cage_id, []).append(l)
    cages = [cage_payload(c, profiles.get(c.id), racks, records.get(c.id), litters)
             for c in db.query(Cage).filter(cage_use.active_cage_filter()).options(selectinload(Cage.mice))]
    cages = [c for c in cages if c['live'] or c['pups'] or c['unknown_litters'] or c['cage_id'] in records]
    # Cages that were emptied keep their assessment even when nothing remains in them.
    active_ids={c['cage_id'] for c in cages}
    gone = [{'cage_id': r.cage_id, 'cage_code': r.cage_code, 'strain': r.strain, 'state': r.state, 'note': r.note}
            for r in records.values() if r.cage_id not in active_ids]
    tests = db.query(EmergencyTest).filter_by(incident_id=inc.id).order_by(EmergencyTest.sampled_on.desc(), EmergencyTest.id.desc()).all()
    logs = db.query(EmergencyLog).filter_by(incident_id=inc.id).order_by(EmergencyLog.id.desc()).limit(300).all()
    counts = {state: 0 for state in STATES}
    for c in cages + gone: counts[c['state']] = counts.get(c['state'], 0) + 1
    return {**incident_summary(db, inc), 'state_counts': counts, 'description': inc.description, 'checklist': inc.checklist or {},
            'created_by': inc.created_by,
            'racks': [{'id': r.id, 'room': r.room, 'name': r.name, 'rows': r.rows, 'columns': r.columns}
                      for r in racks.values() if r.rows and r.columns],
            'cages': cages, 'removed_cages': gone, 'preservation': preservation(cages),
            'tests': [{'id': t.id, 'cage_id': t.cage_id, 'cage_code': t.cage_code, 'mouse_codes': t.mouse_codes,
                       'sampled_on': t.sampled_on, 'sample_type': t.sample_type, 'method': t.method, 'target': t.target,
                       'result': t.result, 'notes': t.notes, 'author': t.author} for t in tests],
            'logs': [{'id': g.id, 'action': g.action, 'detail': g.detail, 'author': g.author,
                      'at': g.created_at.isoformat(timespec='minutes') if g.created_at else ''} for g in logs]}


def cages_for(db, ids):
    ids = sorted(set(ids))
    cages = db.query(Cage).filter(Cage.id.in_(ids),cage_use.active_cage_filter()).options(selectinload(Cage.mice)).all() if ids else []
    if not cages or len(cages) != len(ids): raise HTTPException(422, '请选择有效笼位')
    return cages


def set_state(db, inc, cage, state, note, user):
    r = db.query(EmergencyCage).filter_by(incident_id=inc.id, cage_id=cage.id).first()
    if not r:
        r = EmergencyCage(incident_id=inc.id, cage_id=cage.id, cage_code=cage.cage_code, strain=cage.strain)
        db.add(r)
    before = r.state
    r.state, r.updated_by, r.updated_at = state, user.username, dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    if note: r.note = note
    return before


class SelectionInput(StrictModel):
    expected: dict[str,str] = Field(default_factory=dict, max_length=500)


class StateInput(SelectionInput):
    version: int
    cage_ids: list[int] = Field(min_length=1, max_length=500)
    state: Literal['未检测', '待结果', '阴性', '疑似', '阳性', '保种', '已清空']
    note: str = Field('', max_length=2000)


@router.post('/incidents/{incident_id}/states')
def mark_states(incident_id: int, data: StateInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    inc = get_incident(db, incident_id, data.version)
    cages = cages_for(db, data.cage_ids)
    if data.state == '保种':
        verify_selection(db,cages,data,user)
    changes = [(c.cage_code, set_state(db, inc, c, data.state, data.note.strip(), user)) for c in cages]
    if data.state == '保种':
        for c in cages:
            for m in c.mice:
                if m.status in LIVE: continue
                act.status_event(db, user, m, '保种', today(), f'应急事件 #{inc.id} 保种')
    write_log(db, inc, user, '标记笼位', state=data.state, cages=[f'{code}（原{before}）' for code, before in changes], note=data.note.strip())
    db.commit()
    return detail(inc.id, db, user)


class TestInput(StrictModel):
    version: int
    cage_ids: list[int] = Field(min_length=1, max_length=500)
    mouse_codes: str = Field('', max_length=2000)
    sampled_on: dt.date
    sample_type: str = Field('', max_length=32)
    method: str = Field('', max_length=64)
    target: str = Field('', max_length=128)
    result: Literal['待结果', '阴性', '疑似', '阳性']
    notes: str = Field('', max_length=2000)
    apply_state: bool = True


@router.post('/incidents/{incident_id}/tests')
def add_tests(incident_id: int, data: TestInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    inc = get_incident(db, incident_id, data.version)
    if data.sampled_on > today(): raise HTTPException(422, '采样日期不能晚于今天')
    cages = cages_for(db, data.cage_ids)
    for c in cages:
        db.add(EmergencyTest(incident_id=inc.id, cage_id=c.id, cage_code=c.cage_code, mouse_codes=data.mouse_codes.strip(),
                             sampled_on=data.sampled_on.isoformat(), sample_type=data.sample_type, method=data.method,
                             target=data.target.strip() or inc.pathogen, result=data.result, notes=data.notes.strip(), author=user.username))
        if data.apply_state:
            current = db.query(EmergencyCage).filter_by(incident_id=inc.id, cage_id=c.id).first()
            # A test never overrides a cage that was already emptied or set aside for preservation.
            if not current or current.state not in ('已清空', '保种') or data.result == '阳性':
                set_state(db, inc, c, data.result, '', user)
    write_log(db, inc, user, '登记检测', result=data.result, cages=[c.cage_code for c in cages],
              sample=data.sample_type, method=data.method, sampled_on=data.sampled_on.isoformat())
    db.commit()
    return detail(inc.id, db, user)


@router.put('/tests/{test_id}')
def update_test(test_id: int, result: Literal['待结果', '阴性', '疑似', '阳性'], version: int,
                db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    t = db.get(EmergencyTest, test_id)
    if not t: raise HTTPException(404, '检测记录不存在')
    inc = get_incident(db, t.incident_id, version)
    before, t.result = t.result, result
    cage = db.get(Cage, t.cage_id) if t.cage_id else None
    if cage:
        current = db.query(EmergencyCage).filter_by(incident_id=inc.id, cage_id=cage.id).first()
        if not current or current.state not in ('已清空', '保种') or result == '阳性': set_state(db, inc, cage, result, '', user)
    write_log(db, inc, user, '更新检测结果', cage=t.cage_code, before=before, result=result)
    db.commit()
    return detail(inc.id, db, user)


class TransferInput(SelectionInput):
    version: int
    cage_ids: list[int] = Field(min_length=1, max_length=500)
    room: str = Field(min_length=1, max_length=64)
    on_date: dt.date
    note: str = Field('', max_length=2000)


@router.post('/incidents/{incident_id}/transfer')
def transfer(incident_id: int, data: TransferInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    inc = get_incident(db, incident_id, data.version)
    if data.on_date > today(): raise HTTPException(422, '转移日期不能晚于今天')
    cages = cages_for(db, data.cage_ids)
    verify_selection(db,cages,data,user)
    if not data.room.strip(): raise HTTPException(422,'请填写目标房间')
    if len({c.cage_code for c in cages})!=len(cages):
        raise HTTPException(409,'所选笼位中有同号笼，不能转入同一房间')
    room = add_room(db, data.room)
    moved = []
    for c in cages:
        if c.room == room: continue
        cage_use.check_number(db,room,c.cage_code,c.strain,cage_id=c.id)
        before = c.room
        p = db.get(CageProfile, c.id)
        if p: p.rack_id, p.position = None, None
        c.room = room
        text = f'{data.on_date.isoformat()} 应急转移：{before} → {room}（应急事件 #{inc.id}{"：" + data.note.strip() if data.note.strip() else ""}）'
        act.note(db, user, text, cage=c, color='orange')
        codes = [m.mouse_code for m in c.mice if m.status not in LIVE]
        act.log(db, user, '应急转移', codes, data.on_date, {'incident': inc.id, 'cage': c.cage_code, 'note': data.note.strip()}, before, room)
        moved.append(f'{c.cage_code}（{before}→{room}）')
    write_log(db, inc, user, '转移鼠房', room=room, cages=moved, on_date=data.on_date.isoformat(), note=data.note.strip())
    if room not in (inc.rooms or []): inc.rooms = [*(inc.rooms or []), room]
    db.commit()
    return detail(inc.id, db, user)


class CullInput(SelectionInput):
    version: int
    cage_ids: list[int] = Field(min_length=1, max_length=500)
    keep_mouse_ids: list[int] = Field(default_factory=list, max_length=2000)
    on_date: dt.date
    reason: str = Field(min_length=1, max_length=2000)
    confirm: str = Field(max_length=16)


@router.post('/incidents/{incident_id}/cull')
def cull(incident_id: int, data: CullInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    inc = get_incident(db, incident_id, data.version)
    if data.confirm != '确认扑杀': raise HTTPException(422, '请输入“确认扑杀”以执行')
    if data.on_date > today(): raise HTTPException(422, '扑杀日期不能晚于今天')
    cages = cages_for(db, data.cage_ids)
    live_ids,litters=verify_selection(db,cages,data,user)
    if not set(data.keep_mouse_ids)<=live_ids or len(data.keep_mouse_ids)!=len(set(data.keep_mouse_ids)):
        raise HTTPException(409,'保种名单已变化，请核对所选个体')
    if not data.reason.strip(): raise HTTPException(422,'请填写实际原因')
    from backend.app.routers.workplans import sync_litter_reservations
    from backend.app.services.breeding_transitions import capture, reconcile
    before_cages=capture(db,[c.id for c in cages])
    unknown=0
    origin = f'应急事件 #{inc.id} {inc.pathogen or inc.title}'
    killed, kept, pups = [], [], 0
    departures = set()
    for c in cages:
        for m in list(c.mice):
            if m.status in LIVE: continue
            if m.id in data.keep_mouse_ids: kept.append(m.mouse_code); continue
            require_strain_manager(db, m.strain, user)
            before = act.retire(db, user, m, '安乐死', data.on_date, '应急扑杀：' + data.reason.strip(), origin)
            act.log(db, user, '小鼠去留', [m.mouse_code], data.on_date, {'before': before, 'status': '死亡', 'reason': data.reason.strip(), 'via': '应急扑杀', 'incident': inc.id}, m.source_room)
            killed.append(m.mouse_code)
            departures.add(c.id)
        for l in litters[c.id]:
            left = act.untagged(l)
            if left or l.quantity_unknown:
                pups += left or 0
                unknown += int(left is None)
                act.set_untagged(l, 0)
                sync_litter_reservations(db,l,0,preserve_total=True)
                departures.add(c.id)
                act.note(db, user, f'{data.on_date.isoformat()} 应急扑杀：{l.birth_date} 出生的未编号幼鼠 {"若干" if left is None else left} 只（{origin}）', cage=c, color='red')
        remaining = [m for m in c.mice if m.status not in LIVE and m.id in data.keep_mouse_ids]
        set_state(db, inc, c, '保种' if remaining else '已清空', '', user)
    reconcile(db,before_cages,user,data.on_date,None)
    write_log(db, inc, user, '扑杀', cages=[c.cage_code for c in cages], killed=killed, kept=kept, pups=pups, unknown_litters=unknown,
              on_date=data.on_date.isoformat(), reason=data.reason.strip())
    cage_use.after_departures(db, departures, user, data.on_date)
    db.commit()
    result = detail(inc.id, db, user)
    result['message'] = f'已登记扑杀 {len(killed)} 只编号小鼠' + (f'、未编号幼鼠 {pups} 只' if pups else '') + (f'；保留 {len(kept)} 只' if kept else '')
    if unknown: result['message'] += f'，另有数量待补幼鼠 {unknown} 窝'
    return result
