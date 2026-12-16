"""Weekly instruction drafts. Planning never executes animal procedures."""
import copy
import datetime as dt
import hashlib
import re
import uuid
from pathlib import Path
from itertools import chain
from typing import Annotated, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import func
from sqlalchemy.orm import Session, aliased, selectinload
from backend.app.auth import require_auth
from backend.app.database import get_db, DATA_DIR
from backend.app.models.models import Cage, Mouse, GenotypeRecord, TransferLog
from backend.app.models.breeding import BreedingCycle
from backend.app.models.qiwulab import (LabConfig, Litter, MouseProfile, CageProfile, CageRelease, Rack,
    SourceArchive, WorkPlan, EarReservation, GenotypingBatch, ColonyNote)
from backend.app.routers.qiwulab import (BirthDetails, MoveSource, StrictModel, check_mouse_version,
                                        dob_ordinal, editor, today, get_config, has_result, tail_can_plan)
from backend.app.services.colony_access import owned_strains, require_strain_manager
from backend.app.services import colony_actions as act
from backend.app.services import cage_use, ear_identity, mouse_records
from backend.app.services.ear_tags import (
    parse_tag, historical_tags, remember_tags, reservation_notice, first_free_number, suggestion_keys,
    current_sequence_high, set_ear_baseline, get_ear_baselines, archive_ancient_dead_tags,
)
from backend.app.services.ear_boxes import MAX_NUMBER, assign_box, box_state, read_boxes
from backend.app.services.ear_planning import (
    preview_numbers, label_segments, recorded_conflict, occupied_numbers, box_start,
    other_room, preview_token,
)
from backend.app.services.breeding import sync_operational_litter, PARENT_RETIREMENT
from backend.app.services.breeding_transitions import BreedingReview, capture_moves, reconcile
from backend.app.services.cage_planning import add_clearance_hints
from backend.app.services.work_buildings import BUILDINGS, EMERGENCY, EMERGENCY_ROOM, SPF, cage_building, duty_note
from backend.app.services.litter_registration import register_litter
from backend.app.services.processing_backup import schedule_after_confirmation
router = APIRouter(prefix='/api/qiwulab', tags=['Weekly work'])


def backfill_unknown_litters(db):
    key='unknown-litters-from-current-notes-v1'
    if db.get(LabConfig,key): return
    # Only explicit current unnumbered-litter summaries, never historical birth dates.
    for cage in db.query(Cage):
        for birth in re.findall(r'未编号整窝：(\d{4}-\d{2}-\d{2})，数量待补',cage.notes or ''):
            if not db.query(Litter).filter_by(cage_id=cage.id,birth_date=birth).first():
                db.add(Litter(cage_id=cage.id,birth_date=birth,count=0,quantity_unknown=True,
                    strain=cage.strain,notes='原表记录新生若干只，数量待补；原始信息见笼位备注。'))
    db.add(LabConfig(key=key,value=True));db.commit()


def location(db, cage, rows=None):
    if not cage: return '位置待补 · 未入笼'
    release=rows[CageRelease].get(cage.id) if rows is not None else db.get(CageRelease,cage.id)
    if release and release.released_at and release.rack_label:
        return f'{release.rack_label} · {cage.cage_code}'
    if rows is None:
        p=db.get(CageProfile,cage.id)
        rack=db.get(Rack,p.rack_id) if p and p.rack_id else None
    else:
        p=rows[CageProfile].get(cage.id)
        rack=rows[Rack].get(p.rack_id) if p else None
    if rack and p.position is not None and rack.columns and 0<=p.position<rack.rows*rack.columns:
        coordinate=f'{rack.rows-p.position//rack.columns}{chr(65+p.position%rack.columns)}'
        return f'{rack.room} · {rack.name} · {coordinate} · {cage.cage_code}'
    return f'{cage.room} · 位置待补 · {cage.cage_code}'


def work_location(db, cage, rows=None):
    label = location(db, cage, rows)
    if cage and cage_building(cage) == EMERGENCY and not label.startswith(EMERGENCY_ROOM + ' · '):
        return f'{EMERGENCY_ROOM} · 位置待补 · {cage.cage_code}'
    return label


def tag_parts(code):
    return parse_tag(code, True)


def reserve_tags(db, plan, key, prefix, count, start_number=None, *, cage, data):
    prefix = prefix.strip()
    proposal = preview_numbers(db, prefix, cage, count, start_number, data.second_box_first, exclude=key)
    if proposal['conflict']:
        raise HTTPException(409, proposal['conflict'])
    if data.ear_preview and data.ear_preview != preview_token(prefix, cage, proposal, read_boxes(db, prefix)['version']):
        raise HTTPException(409, '建议号段或耳标盒已变化，请刷新核对后再保存')
    parts = proposal['segments']
    if len(parts) > 1 and not data.allow_cross_box:
        labels = label_segments(prefix, proposal['width'], parts)
        raise HTTPException(409, {'code': 'ear_box_crossing',
                                  'message': f'本窝需两盒耳标，预计使用 {labels}。请确认两盒都在本房间，是否继续？'})
    if proposal['overlap'] and not data.allow_overlap:
        raise HTTPException(409, {'code': 'ear_reservation_overlap', 'message': proposal['overlap']})
    for index, part in enumerate(parts or [{'first': None, 'last': None}]):
        db.add(EarReservation(plan_id=plan.id, item_key=key if not index else key + ':2', prefix=prefix,
                              first=part['first'], last=part['last'], width=proposal['width'],
                              predecessor_item_key=proposal['predecessor'],
                              planned_count=count if len(parts) < 2 else part['last'] - part['first'] + 1))
    db.flush()


def tag_label(r,n):return f'{r.prefix}{n:0{r.width}d}'


def carry_tags(r):
    if r.first is None:return False
    end=r.last or r.first
    return r.first%100>=80 or end//100!=r.first//100 or end%100>=80


def resolve_chain(db, prefix):
    """Resolve only unallocated followers. Previously promised numbers never move."""
    rows=db.query(EarReservation).filter_by(prefix=prefix).order_by(EarReservation.id).all()
    if not any(not r.closed and r.first is None for r in rows):
        return
    high, _ = current_sequence_high(db, prefix)
    waiting=None
    for r in rows:
        if r.closed:continue
        if r.first is not None:
            if r.last is None:waiting=r
            continue
        if waiting:
            r.predecessor_item_key=waiting.item_key
            waiting=r
            continue
        plan = db.get(WorkPlan, r.plan_id)
        item = next((i for i in plan.items if i['key'] == r.item_key), None) if plan else None
        cage = db.get(Cage, item['cage_id']) if item and item.get('cage_id') else None
        if cage and read_boxes(db, prefix)['boxes']:
            # A waiting item was never confirmed for a second box.
            hint = preview_numbers(db, prefix, cage, 1, exclude=r.item_key)
            if not hint['segments']:
                r.predecessor_item_key = None
                continue
            r.first = hint['segments'][0]['first']
        else:
            r.first = first_free_number(db, prefix, high + 1, r.planned_count, exclude_item_key=r.item_key)
        r.last = min(r.first + r.planned_count - 1, box_start(r.first) + 99) if r.planned_count is not None else None
        r.predecessor_item_key=None
        high=r.last or r.first
        if r.last is None:waiting=r
    db.flush()


def close_ear_reservations(db, item_keys):
    if not item_keys:
        return
    prefixes = set()
    for reservation in db.query(EarReservation).filter(EarReservation.item_key.in_(suggestion_keys(item_keys)), EarReservation.closed.is_(False)):
        reservation.closed = True
        if reservation.last is None:
            reservation.last = reservation.first
        prefixes.add(reservation.prefix)
    for prefix in prefixes:
        resolve_chain(db, prefix)


def item_recorded(item):
    return (item.get('result') or {}).get('state') in ('done', 'not_done')


def mouse_snapshot(mouse):
    return {k:getattr(mouse,k) for k in ('id','mouse_code','strain','cage_id','gender','status')}


def litter_snapshot(litter):
    return {'cage_id':litter.cage_id,'strain':litter.strain,'birth_date':litter.birth_date,
            'count':None if litter.quantity_unknown else litter.count,'tagged_count':litter.tagged_count or 0}


def active_plans(db):
    # Ordinary archive freezes the instructions, but still permits execution.
    query=db.query(WorkPlan).filter(WorkPlan.status_data['deleted_at'].as_string().is_(None),
                                   WorkPlan.status_data['execution_closed'].as_string().is_(None))
    for plan in query:
        if not execution_record(plan):
            yield plan


def unissued_draft(plan):
    status = plan.status_data or {}
    kinds = {'email', 'processing', 'execution_closed'}
    return not (any((status.get(kind) or {}).get('at') for kind in kinds)
                or any(e.get('kind') in kinds and (e.get('at') or (e.get('previous') or {}).get('at'))
                       for e in status.get('events', []))
                or any(item_recorded(item) for item in plan.items))


def withdraw_ear_suggestions(db, reservations, *, release):
    prefixes = set()
    released = 0
    for reservation in reservations:
        prefixes.add(reservation.prefix)
        if release:
            db.delete(reservation)
            released += 1
        else:
            reservation.closed = True
            if reservation.last is None:
                reservation.last = reservation.first
    db.flush()
    for prefix in prefixes:
        resolve_chain(db, prefix)
    return released


class EarBaselineInput(StrictModel):
    prefix: str = Field(min_length=1, max_length=8, pattern=r'^[A-Za-z]{1,8}$')
    next_number: int = Field(ge=1, le=MAX_NUMBER)


@router.put('/ear-tags/baseline')
def update_ear_baseline(data: EarBaselineInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    if user.role != 'admin' and not owned_strains(db, user):
        raise HTTPException(403, '请先分配负责品系')
    used = occupied_numbers(historical_tags(db), data.prefix)
    conflict = recorded_conflict(data.prefix, {data.next_number} & used)
    warning = reservation_notice(db, [f'{data.prefix}{data.next_number}'])
    if conflict:
        raise HTTPException(409, conflict)
    _, width = current_sequence_high(db, data.prefix)
    saved = set_ear_baseline(db, data.prefix, data.next_number, width)
    db.commit()
    return {'prefix': data.prefix, 'next_number': saved['next_number'], 'warning': warning,
            'next': f'{data.prefix}{saved["next_number"]:0{saved["width"]}d}'}


class EarBoxInput(StrictModel):
    prefix: str = Field(min_length=1, max_length=8, pattern=r'^[A-Za-z]{1,8}$')
    cage_id: int = Field(gt=0)
    first: int = Field(ge=1, le=999901, strict=True)
    version: int = Field(ge=0, strict=True)
    transfer: bool = Field(default=False, strict=True)


@router.put('/ear-tags/box')
def change_box(data: EarBoxInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    cage = cage_use.active_cage(db, data.cage_id)
    state = assign_box(db, data.prefix, cage, user, data.first, data.version, data.transfer)
    db.commit()
    return state


def segments_for(row, second):
    return [{'first': r.first, 'last': r.last} for r in (row, second) if r and r.first is not None]


@router.get('/ear-tags/next')
def next_tag(prefix: str = Query(..., pattern=r'^[A-Za-z]{1,8}$'),
             cage_id: Optional[int] = None, litter_id: Optional[int] = None,
             start_number: Optional[int] = Query(None, ge=1, le=MAX_NUMBER),
             second_box_first: Optional[int] = Query(None, ge=1, le=999901),
             item_key: Optional[str] = Query(None, min_length=1, max_length=60),
             db: Session = Depends(get_db), user=Depends(require_auth)):
    if not cage_id and any(v is not None for v in (litter_id, start_number, second_box_first, item_key)):
        raise HTTPException(422, '请先选择笼位')
    cage = cage_use.active_cage(db, cage_id) if cage_id else None
    state = box_state(db, prefix, cage, user) if cage_id else None
    count = litter_for(db, litter_id, cage, True)[1] if litter_id is not None else 1
    original = None
    if item_key:
        original = db.query(EarReservation).filter_by(item_key=item_key, closed=False).first()
        if original:
            plan = get_plan(db, original.plan_id, user)
            if not any(i['key'] == item_key and i.get('cage_id') == cage_id and i.get('litter_id') == litter_id
                       for i in plan.items):
                raise HTTPException(409, '项目已变更，请重新打开清单')
    if original and original.prefix == prefix and start_number is None and second_box_first is not None:
        start_number = original.first
    if original and original.prefix == prefix and start_number is None and second_box_first is None:
        extra = db.query(EarReservation).filter_by(item_key=item_key + ':2', closed=False).first()
        proposal = {'segments': segments_for(original, extra), 'width': original.width,
                    'predecessor': original.predecessor_item_key, 'conflict': None, 'warning': None, 'overlap': None}
        stored = proposal['segments']
        used = occupied_numbers(historical_tags(db), prefix)
        proposal['conflict'] = recorded_conflict(prefix, {n for n in used if any(
            s['first'] <= n <= (s['last'] or s['first']) for s in stored)})
        if other_room(stored, state['boxes'], state['room']):
            proposal['warning'] = '原建议的耳标盒已转至其他房间，请核对后重新选号'
    else:
        proposal = preview_numbers(db, prefix, cage, count, start_number, second_box_first, exclude=item_key)
    parts, width = proposal['segments'], proposal['width']
    first = parts[0]['first'] if parts else None
    last = parts[-1]['last'] if parts else None
    result = {'prefix': prefix, 'next_number': first, 'has_baseline': prefix in get_ear_baselines(db),
              'next': f'{prefix}{first:0{width}d}' if first else None,
              'last': f'{prefix}{last:0{width}d}' if last else None,
              'range_label': label_segments(prefix, width, parts) if parts and last else None,
              'ear_preview': preview_token(prefix, cage, proposal, state['version']) if cage else None,
              'box_state': state, 'conflict': proposal['conflict'], 'warning': proposal['warning']}
    if proposal['predecessor']:
        result['after_cage'] = '前一笼'
        prior = db.query(EarReservation).filter_by(item_key=proposal['predecessor']).first()
        plan = db.get(WorkPlan, prior.plan_id) if prior else None
        item = next((i for i in plan.items if i['key'] == prior.item_key), {}) if plan else {}
        if item and (user.role == 'admin' or item.get('strain') in owned_strains(db, user)):
            prev = db.get(Cage, item['cage_id'])
            result.update(after_date=plan.scheduled_on, after_cage=prev.cage_code if prev else '前一笼')
    return result


def feeding_candidates(db, strains):
    from backend.app.routers.qiwulab import feeding_evidence, _DIET_KINDS
    cages = db.query(Cage).filter(Cage.strain.in_(strains), cage_use.active_cage_filter()).options(selectinload(Cage.mice)).all()
    live_by_cage = {c.id: [m for m in c.mice if m.status not in cage_use.ABSENT] for c in cages}
    diets = mouse_records.current_statuses(db, [m.id for rows in live_by_cage.values() for m in rows], kinds=_DIET_KINDS)
    profiles = {p.cage_id: p for p in db.query(CageProfile).filter(CageProfile.cage_id.in_(live_by_cage.keys()))}
    result = []
    for cage in cages:
        evidence = feeding_evidence(cage, profiles.get(cage.id), live_by_cage[cage.id], diets)
        if evidence:
            result.append({'cage_id': cage.id, 'cage_code': cage.cage_code, 'strain': cage.strain,
                           'building_id': cage_building(cage), 'location': work_location(db, cage), 'evidence': evidence[:8]})
    return result


def allowed_strains(db,user):
    return sorted({r[0] for r in db.query(Cage.strain) if r[0]}) if user.role=='admin' else owned_strains(db,user)


@router.get('/work-candidates')
def candidates(scheduled_on:Optional[dt.date]=None,strain:str='',scope:Literal['mine','all']='mine',
               include_excluded:bool=False,include_mice:bool=False,db:Session=Depends(get_db),user=Depends(require_auth)):
    date=scheduled_on or today();config=get_config(db);strains=allowed_strains(db,user)
    visible=strains if scope=='mine' else sorted({r[0] for r in db.query(Cage.strain) if r[0]})
    if strain:visible=[s for s in visible if s==strain]
    litters=[]
    query=db.query(Litter).join(Cage,Litter.cage_id==Cage.id).filter(
        Litter.strain.in_(visible), Litter.strain==Cage.strain, cage_use.active_cage_filter(),
        (Litter.quantity_unknown.is_(True)) | (Litter.count>Litter.tagged_count))
    if not include_excluded:query=query.filter(Litter.tail_excluded==False)
    current=query.all()
    rows=load_locations(db,{l.cage_id for l in current})
    for l in current:
        remaining=None if l.quantity_unknown else l.count-l.tagged_count
        cage=rows[Cage].get(l.cage_id);due=dt.date.fromisoformat(l.birth_date)+dt.timedelta(days=config['tail_age_days'])
        litters.append({'kind':'litter','id':l.id,'cage_id':l.cage_id,'cage_code':cage.cage_code if cage else '',
            'strain':l.strain,'dob':l.birth_date,'age_days':max(0,(today()-dt.date.fromisoformat(l.birth_date)).days),
            'count':remaining,'total_count':None if l.quantity_unknown else l.count,'tagged_count':l.tagged_count,
            'parents':l.parents,'generation':l.generation,'location':location(db,cage,rows),'due_date':due.isoformat(),
            'due':due<=date,'due_today':due<=today(),'can_edit':l.strain in strains,'tail_excluded':bool(l.tail_excluded)})
    prefixes={s:set() for s in visible}
    for m_strain, m_code in db.query(Mouse.strain, Mouse.mouse_code).filter(Mouse.strain.in_(visible)):
        if part:=tag_parts(m_code):prefixes[m_strain].add(part[0])
    # A narrow, unpaginated projection avoids loading full mouse histories for feedback.
    feedback_mice = []
    if include_mice:
        rows = db.query(Mouse,Cage.cage_code).join(Cage,Mouse.cage_id==Cage.id).filter(
            Mouse.strain.in_(visible), Mouse.strain==Cage.strain, cage_use.active_cage_filter(),
            Mouse.status.notin_(('出笼','死亡','下落不明'))).order_by(Mouse.id)
        feedback_mice = [{**mouse_snapshot(m),'cage_code':code} for m,code in rows]
    return {'mice':feedback_mice,'litters':sorted(litters,key=lambda x:(x['due_date'],x['cage_code'])),
            'feeding':feeding_candidates(db,visible),'prefixes':{s:sorted(v) for s,v in prefixes.items()},
            'strains':strains,'tail_age_days':config['tail_age_days']}


class QuantityInput(StrictModel):
    count:int=Field(ge=1,le=100)
    expected_count:Optional[int]
    expected_tagged_count:int=Field(0,ge=0)


def resize_suggestion(db, row, remaining, *, partial):
    """Keep explicit box boundaries on quantity changes or partial registration."""
    extra = db.query(EarReservation).filter_by(item_key=row.item_key + ':2', closed=False).first()
    row.planned_count = remaining
    if remaining == 0:
        for r in (row, extra):
            if r:
                r.closed = True
                if r.last is None:
                    r.last = r.first
        return
    if row.first is None:
        return
    if remaining is None:
        row.last = None
        if extra:
            extra.closed = True
            extra.item_key = uuid.uuid4().hex
        return
    starts = [row.first] + ([extra.first] if extra else [])
    if partial:
        # Direct entry can consume the beginning, middle or all of a suggestion.
        # Keep only actual free runs from the original boxes. Never fill the gap.
        taken = occupied_numbers(historical_tags(db), row.prefix)
        other = [(r.first, r.last or r.first) for r in db.query(EarReservation).filter_by(
            prefix=row.prefix, closed=False) if r.first and r.item_key not in suggestion_keys([row.item_key])]
        starts = []
        for r in (row, extra):
            if not r:
                continue
            for n in range(r.first, (r.last or r.first) + 1):
                if n not in taken and not any(left <= n <= right for left, right in other):
                    starts.append(n)
                    break
    parts = []
    need = remaining
    for first in starts:
        if not need:
            break
        limit = box_start(first) + 99
        last = min(first + need - 1, limit)
        if partial:
            for n in range(first, last + 1):
                if n in taken or any(a <= n <= b for a, b in other):
                    last = n - 1
                    break
        if last >= first:
            parts.append((first, last))
            need -= last - first + 1
    for idx, r in enumerate((row, extra)):
        if not r:
            continue
        if idx >= len(parts):
            r.closed = True
            r.item_key = uuid.uuid4().hex
        else:
            r.first, r.last = parts[idx]
            r.planned_count = r.last - r.first + 1
    db.flush()


def sync_litter_reservations(db,l,remaining,active_plan=None,active_items=None,*,newly_tagged_sexes=None,sync_history=True,preserve_total=False):
    """Share quantity/feedback updates without committing or overwriting active results."""
    prefixes=set()
    for plan in active_plans(db):
        active=active_plan is not None and active_items is not None and plan.id==active_plan.id
        items=active_items if active else copy.deepcopy(plan.items)
        changed=False
        for item in items:
            if item.get('litter_id')!=l.id or item_recorded(item):continue
            item.update(count=remaining,dob=l.birth_date,litter_snapshot=litter_snapshot(l))
            changed=True
            if item['kind']!='tail':continue
            r=db.query(EarReservation).filter_by(item_key=item['key'],closed=False).first()
            if r:
                prefixes.add(r.prefix)
                resize_suggestion(db, r, remaining, partial=newly_tagged_sexes is not None)
        if changed and not active:
            plan.items = items
            plan.version += 1
    if sync_history:sync_operational_litter(db,l,newly_tagged_sexes,preserve_total=preserve_total)
    for prefix in prefixes:resolve_chain(db,prefix)


@router.put('/litters/{litter_id}/quantity')
def set_quantity(litter_id:int,data:QuantityInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db)
    l=db.get(Litter,litter_id)
    if not l:raise HTTPException(404,'整窝不存在')
    require_active_litter(db,l,user)
    if data.expected_count!=(None if l.quantity_unknown else l.count) or data.expected_tagged_count!=(l.tagged_count or 0):
        raise HTTPException(409,'数量已变化，请刷新')
    if data.count<=l.tagged_count:raise HTTPException(422,'总数量必须大于已编号数量')
    l.count=data.count;l.quantity_unknown=False
    sync_litter_reservations(db,l,data.count-l.tagged_count)
    db.commit();return {'id':l.id,'count':l.count}


def require_active_litter(db,litter,user):
    require_litter_not_deleted(db,litter.id)
    require_strain_manager(db,litter.strain,user)
    cage=cage_use.active_cage(db,litter.cage_id)
    if not cage or cage.strain!=litter.strain or act.untagged(litter)==0:
        raise HTTPException(409,'本窝已处理完毕或来源笼已变更，请刷新')
    return cage


def require_litter_not_deleted(db, litter_id):
    if db.query(SourceArchive).filter_by(source_key=f'litter-deletion:{litter_id}').first():
        raise HTTPException(409,'本窝信息已删除，请刷新；删除原因可在变动日志中查看')


class IntakeMouse(StrictModel):
    code: str = Field(min_length=1, max_length=64)
    gender: Literal['M', 'F', '未知'] = '未知'


class MouseIntakeInput(StrictModel):
    mice: list[IntakeMouse] = Field(min_length=1)
    remaining_count: Optional[int] = Field(None, ge=0, le=9223372036854775807)
    litter_id: Optional[int] = None
    expected_tagged_count: Optional[int] = Field(None, ge=0)
    expected_count: Optional[int] = Field(None, ge=0)
    cage_id: Optional[int] = None
    strain: str = Field('', max_length=128)
    dob: Optional[dt.date] = None
    parents: str = Field('', max_length=128)
    generation: str = Field('', max_length=64)
    sampled_on: Optional[dt.date] = None


def check_intake_codes(db, codes, litter, user):
    if any(not code or re.search(r'[\s,，、;；]', code) for code in codes):
        raise HTTPException(422, '每条小鼠记录请填写一个完整耳标')
    identities = [act.parse_code(code) for code in codes]
    numbered = [identity for identity in identities if identity is not None]
    if litter and len(numbered) != len(codes):
        raise HTTPException(422, '整窝编号的耳标格式应为字母加数字')
    if len(set(codes)) != len(codes) or len(set(numbered)) != len(numbered):
        raise HTTPException(422, '耳标有重复，同大小写前缀忽略前导零')
    archive_ancient_dead_tags(db, codes, user=user)
    used = {(prefix, number) for prefix, number, _ in historical_tags(db)}
    occupied = {code for code, in db.query(Mouse.mouse_code).filter(Mouse.mouse_code.in_(codes))}
    taken = [code for code, identity in zip(codes, identities) if identity in used or code in occupied]
    if taken:
        raise HTTPException(409, '以下耳标已被使用：' + '、'.join(taken[:10]))


def register_litter_tags(litter, actual, remaining):
    """Recount from real ear identities without losing previously numbered mice."""
    before = act.untagged(litter)
    # Earlier clients did not send a remainder for a partial registration.
    if remaining is None:
        remaining = max(0, (before or 0) - actual)
    if remaining + litter.tagged_count + actual > 9223372036854775807:
        raise HTTPException(422, '请核对剩余未编号只数')
    litter.tagged_count += actual
    act.set_untagged(litter, remaining)
    return {'previous_untagged': before, 'registered': actual, 'remaining': remaining,
            'total': litter.count, 'tagged': litter.tagged_count}


@router.post('/mouse-intake')
def intake_mice(data: MouseIntakeInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    litter = db.get(Litter, data.litter_id) if data.litter_id is not None else None
    if data.litter_id is not None and not litter:
        raise HTTPException(404, '整窝不存在，请刷新小鼠列表')
    if litter:
        require_active_litter(db, litter, user)
        if (None if litter.quantity_unknown else litter.count, litter.tagged_count) != (
                data.expected_count, data.expected_tagged_count):
            raise HTTPException(409, '整窝数量已变化，请刷新后重新核对')
        if data.sampled_on is None:
            raise HTTPException(422, '请填写当时的实际剪尾日期')
        strain, dob, cage_id = litter.strain, dt.date.fromisoformat(litter.birth_date), litter.cage_id
        parents, generation = litter.parents, litter.generation
    else:
        if len(data.mice) > 100 or data.remaining_count is not None:
            raise HTTPException(422, '单独录入小鼠每次最多 100 只，剩余只数仅用于窝次登记')
        strain, dob, cage_id = data.strain.strip(), data.dob, data.cage_id
        parents, generation = data.parents.strip(), data.generation.strip()
    if not strain or not dob or dob > today():
        raise HTTPException(422, '请选择品系并填写有效出生日期')
    require_strain_manager(db, strain, user)
    cage = act.same_strain_cage(db, cage_id, strain, user) if cage_id else None
    if cage and not litter:
        cage_use.check_reservation(db, cage)
    if litter and not cage:
        raise HTTPException(409, '本窝没有有效笼位，请先核对笼位')
    if not litter and cage and db.query(Litter.id).filter(
        Litter.cage_id == cage.id, Litter.birth_date == dob.isoformat(),
        (Litter.quantity_unknown == True) | (Litter.count > Litter.tagged_count),
    ).first():
        raise HTTPException(409, '此笼同一出生日期已有未编号整窝，请从对应窝次登记，避免重复统计')
    if data.sampled_on:
        if data.sampled_on > today():
            raise HTTPException(422, '剪尾日期不能晚于今天')
        require_tail_date(dob.isoformat(), data.sampled_on)

    codes = [row.code.strip() for row in data.mice]
    check_intake_codes(db, codes, litter, user)
    notice = reservation_notice(db, codes)
    mice = []
    for code, row in zip(codes, data.mice):
        mouse = Mouse(mouse_code=code, strain=strain, gender=row.gender, dob=dob.isoformat(),
                      parents=parents, cage_id=cage.id if cage else None, status='在笼' if cage else '出笼',
                      source_room=cage.room if cage else None)
        db.add(mouse)
        mice.append(mouse)
    db.flush()
    for mouse in mice:
        act.new_profile(db, mouse, user, generation, data.sampled_on)
        if data.sampled_on:
            note = f'{data.sampled_on.isoformat()} 剪尾（小鼠列表补录）'
            act.status_event(db, user, mouse, '剪尾', data.sampled_on, note)
            act.note(db, user, note, mouse=mouse)
    detail = {'mouse_ids': [mouse.id for mouse in mice], 'source': '小鼠列表补录'}
    if litter:
        recount = register_litter_tags(litter, len(mice), data.remaining_count)
        sync_litter_reservations(db, litter, recount['remaining'], newly_tagged_sexes=[row.gender for row in data.mice])
        detail.update(litter=litter.id, **recount)
    act.log(db, user, '剪尾' if data.sampled_on else '新增小鼠', codes, data.sampled_on or today(),
            detail, cage.room if cage else None)
    remember_tags(db, codes)
    db.commit()
    return {'count': len(mice), 'mouse_codes': codes, 'ear_tag_notice': notice,
            'litter_counts': recount if litter else None}


class DeleteLitterInput(StrictModel):
    reason: str = Field(min_length=1,max_length=2000)
    confirmed: bool = False
    expected_count: Optional[int] = Field(...,ge=0)
    expected_tagged_count: int = Field(ge=0)


@router.post('/litters/{litter_id}/delete')
def delete_litter(litter_id:int,data:DeleteLitterInput,db:Session=Depends(get_db),user=Depends(editor)):
    """Withdraw an operational litter without deleting animals or birth history."""
    begin_write(db)
    l=db.get(Litter,litter_id)
    if not l:raise HTTPException(404,'整窝不存在')
    require_strain_manager(db,l.strain,user)
    require_litter_not_deleted(db,l.id)
    if not data.confirmed or not data.reason.strip():raise HTTPException(422,'请填写删除原因并再次确认')
    if data.expected_count!=(None if l.quantity_unknown else l.count) or data.expected_tagged_count!=l.tagged_count:
        raise HTTPException(409,'本窝数量已变化，请刷新后重新核对')
    if not l.quantity_unknown and l.count<=l.tagged_count:raise HTTPException(409,'本窝已处理完毕，请刷新列表')
    cage=db.get(Cage,l.cage_id) if l.cage_id else None
    if cage:require_strain_manager(db,cage.strain,user)
    now=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')
    reason=data.reason.strip()
    snapshot={c.name:getattr(l,c.name) for c in Litter.__table__.columns}
    withdrawn=[];prefixes=set()
    for p in active_plans(db):
        removed=[i for i in p.items if i.get('litter_id')==l.id and not item_recorded(i)]
        if not removed:continue
        keys={i['key'] for i in removed}
        withdrawn.append({'plan_id':p.id,'scheduled_on':p.scheduled_on,'items':copy.deepcopy(removed)})
        p.items=[i for i in p.items if i['key'] not in keys];p.version+=1
        for r in db.query(EarReservation).filter(EarReservation.item_key.in_(suggestion_keys(keys))):
            r.closed=True
            if r.last is None and r.first is not None:r.last=r.first
            prefixes.add(r.prefix)
    text=f'删除未编号整窝信息：{cage.cage_code if cage else "未入笼"}，{l.birth_date}出生，未编号{act.untagged(l) if act.untagged(l) is not None else "若干"}只；原因：{reason}。历史保留，未改变已编号小鼠的去留。'
    detail={'litter_id':l.id,'cage_code':cage.cage_code if cage else '', 'reason':reason,'notes':text,
            'deleted_at':now,'deleted_by':user.username,'original_litter':snapshot,'withdrawn_plan_items':withdrawn}
    db.add(SourceArchive(strain=l.strain,source_key=f'litter-deletion:{l.id}',category='整窝删除记录',payload=detail))
    from backend.app.models.breeding import BreedingLitter, BreedingLitterLink
    link=db.query(BreedingLitterLink).filter_by(litter_id=l.id).first()
    if link:
        history=db.get(BreedingLitter,link.breeding_litter_id)
        history.state='historical';history.notes='\n'.join(filter(None,[history.notes,text]));history.version+=1
        db.delete(link)
    l.count=l.tagged_count;l.quantity_unknown=False;l.tail_excluded=True
    l.notes='\n'.join(filter(None,[l.notes,text]))
    if cage:
        others=db.query(Litter).filter(Litter.cage_id==cage.id,Litter.birth_date==l.birth_date,Litter.id!=l.id).all()
        if not any(o.quantity_unknown or o.count>o.tagged_count for o in others):
            cage.litter_birth_dates=[d for d in (cage.litter_birth_dates or []) if d!=l.birth_date]
            cage.litter_birth_date=max(cage.litter_birth_dates) if cage.litter_birth_dates else None
        act.note(db,user,text,cage=cage,color='orange')
    act.log(db,user,'删除整窝信息',[],today(),{
        'litter_id':l.id,'cage_code':detail['cage_code'],'birth_date':l.birth_date,
        'reason':reason,'notes':text,'archive_key':f'litter-deletion:{l.id}',
        'withdrawn_items':sum(len(p['items']) for p in withdrawn)},cage.room if cage else None)
    db.flush()
    for prefix in prefixes:resolve_chain(db,prefix)
    cage_use.after_reservations_removed(db,
        [i.get('target_cage_id') for group in withdrawn for i in group['items'] if i['kind']=='split'],user)
    db.commit()
    return {'id':l.id,'deleted':True,'withdrawn_items':sum(len(p['items']) for p in withdrawn),'reason':reason}


class PlanInput(StrictModel):
    scheduled_on:dt.date
    strains:list[str]=Field(min_length=1,max_length=100)


def begin_write(db):
    """Serialize writers: SQLite takes the write lock before any reads."""
    db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')


def get_plan(db,id,user,version=None,write=False,status_change=False,whole=True):
    p=db.get(WorkPlan,id)
    if not p or (p.status_data or {}).get('deleted_at'):raise HTTPException(404,'清单不存在或已删除')
    if user.role!='admin' and not set(p.strains)&set(owned_strains(db,user)):raise HTTPException(403,'只能访问自己负责品系的处理清单')
    if write:
        if p.archived and not status_change:raise HTTPException(409,'归档清单不可修改')
        if (p.status_data or {}).get('processing',{}).get('at') and not status_change:
            raise HTTPException(409,'已登记处理完成；如需修改清单，请先更正完成状态并填写原因')
        if whole:
            for s in p.strains:require_strain_manager(db,s,user)
        if p.version!=version:raise HTTPException(409,'清单已被更新，请刷新后重试')
    return p


def execution_record(plan):
    status = plan.status_data or {}
    if status.get('execution_closed'):
        return status['execution_closed']
    previous = status.get('processing') or {}
    if not status.get('execution_review') and previous.get('at'):
        return {'at': previous['at'], 'by': previous.get('by') or plan.owner, 'legacy': True}
    return None


@router.post('/work-plans')
def create_plan(data:PlanInput,db:Session=Depends(get_db),user=Depends(editor)):
    for s in data.strains:require_strain_manager(db,s,user)
    p=WorkPlan(owner=user.username,scheduled_on=data.scheduled_on.isoformat(),strains=sorted(set(data.strains)),
               items=[],excluded_feeding=[],status_data={'execution_review':True})
    db.add(p);db.commit();return plan_view(p,db,user)


@router.get('/work-plans')
def plans(start:Optional[dt.date]=None,end:Optional[dt.date]=None,db:Session=Depends(get_db),user=Depends(require_auth)):
    q=db.query(WorkPlan.id,WorkPlan.owner,WorkPlan.scheduled_on,WorkPlan.strains,WorkPlan.archived).filter(
        WorkPlan.status_data['deleted_at'].as_string().is_(None))
    if start:q=q.filter(WorkPlan.scheduled_on>=start.isoformat())
    if end:q=q.filter(WorkPlan.scheduled_on<=end.isoformat())
    allowed=set(owned_strains(db,user)) if user.role!='admin' else None
    return [{'id':p.id,'owner':p.owner,'scheduled_on':p.scheduled_on,'strains':[s for s in p.strains if allowed is None or s in allowed],'archived':p.archived}
            for p in q.order_by(WorkPlan.id.desc()) if allowed is None or set(p.strains)&allowed]


@router.get('/work-calendar')
def calendar(start:dt.date,end:dt.date,scope:Literal['mine','all']='mine',db:Session=Depends(get_db),user=Depends(require_auth)):
    if end<start or (end-start).days>370:raise HTTPException(422,'请选择一年以内的日期范围')
    allowed=None if scope=='all' or user.role=='admin' else set(owned_strains(db,user))
    dates={}
    for p in db.query(WorkPlan.scheduled_on,WorkPlan.strains).filter(
            WorkPlan.scheduled_on.between(start.isoformat(),end.isoformat()),
            WorkPlan.status_data['deleted_at'].as_string().is_(None)):
        if allowed is not None and not set(p.strains)&allowed:continue
        dates[p.scheduled_on]=dates.get(p.scheduled_on,0)+1
    return dates


@router.get('/work-plans/{plan_id}')
def read_plan(plan_id:int,db:Session=Depends(get_db),user=Depends(require_auth)):
    return plan_view(get_plan(db,plan_id,user),db,user)


class ItemInput(StrictModel):
    version:int
    kind:Literal['tail','split','feedback','cull','custom']
    cage_id:Optional[int]=None
    litter_id:Optional[int]=None
    mouse_ids:list[int]=Field(default_factory=list,max_length=100)
    prefix:str=Field('',max_length=8,pattern=r'^[A-Za-z]*$')
    start_number:Optional[int]=Field(None,ge=1,le=MAX_NUMBER)
    ear_preview: Optional[str] = Field(None, max_length=64)
    allow_overlap: bool = Field(default=False, strict=True)
    allow_cross_box: bool = Field(default=False, strict=True)
    second_box_first: Optional[int] = Field(None, ge=1, le=999901)
    target_cage_id:Optional[int]=None
    gender:Literal['M','F','未知']='未知'
    cull_mode:Literal['淘汰','带出']='淘汰'
    target_new:bool=False
    text:str=Field('',max_length=2000)
    custom_strain:Optional[str]=Field(None,max_length=128)
    custom_building:Optional[Literal['housing','observation']]=None


@router.post('/work-plans/{plan_id}/items')
def add_item(plan_id:int,data:ItemInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db)
    p=get_plan(db,plan_id,user,data.version,True,whole=False)
    append_item(db,p,data,user)
    p.version+=1;db.commit();return plan_view(p,db,user)


class BatchInput(StrictModel):
    version:int
    expected_sources:dict[int,MoveSource]=Field(min_length=1,max_length=300)
    kind:Literal['tail','split','feedback','cull','custom']
    mouse_ids:list[int]=Field(min_length=1,max_length=300)
    target_cage_id:Optional[int]=None
    target_new:bool=False
    gender:Literal['M','F','未知']='未知'
    cull_mode:Literal['淘汰','带出']='淘汰'
    text:str=Field('',max_length=2000)


@router.post('/work-plans/{plan_id}/items/batch')
def add_items(plan_id:int,data:BatchInput,db:Session=Depends(get_db),user=Depends(editor)):
    """Mice ticked in the mouse list: one item per source cage, all saved together or not at all."""
    begin_write(db)
    p=get_plan(db,plan_id,user,data.version,True,whole=False)
    ids=set(data.mouse_ids)
    if len(ids)!=len(data.mouse_ids) or ids!=set(data.expected_sources):
        raise HTTPException(422,'请核对每只小鼠的来源笼及档案版本')
    mice=db.query(Mouse).filter(Mouse.id.in_(ids)).options(selectinload(Mouse.cage)).all()
    if len(mice)!=len(ids):raise HTTPException(409,'部分小鼠已不存在，请刷新')
    groups={}
    for m in mice:
        require_strain_manager(db,m.strain,user)
        if m.strain not in p.strains:raise HTTPException(403,'只能添加本清单所属品系的小鼠')
        expected=data.expected_sources[m.id]
        check_mouse_version(m,expected.updated_at)
        if m.cage_id is None or m.cage_id!=expected.cage_id:
            raise HTTPException(409,f'{m.mouse_code} 未入笼或来源笼已变化，请刷新重选')
        group=groups.setdefault(m.cage_id,[])
        if len(group)>=100:raise HTTPException(422,'同一笼每次最多添加 100 只，请分批选择')
        group.append(m)
    for cage_id,group in sorted(groups.items(),key=lambda g:act.natural_code(g[1][0].cage.cage_code if g[1][0].cage else '')):
        genders={m.gender for m in group}
        gender=data.gender if data.gender!='未知' or len(genders)!=1 else next(iter(genders)) if next(iter(genders)) in ('M','F') else '未知'
        append_item(db,p,ItemInput(version=p.version,kind=data.kind,cage_id=cage_id,mouse_ids=[m.id for m in group],
            target_cage_id=data.target_cage_id,target_new=data.target_new,gender=gender,cull_mode=data.cull_mode,text=data.text),user)
    p.version+=1;db.commit();return plan_view(p,db,user)


def require_tail_date(birthday, on_date):
    birth = dob_ordinal(birthday)
    if birth is not None and birth > on_date.toordinal():
        raise HTTPException(422,'剪尾日期不能早于出生日期')


def append_item(db,p,data,user):
    cage=cage_use.active_cage(db,data.cage_id)
    if data.kind!='custom' and data.cage_id is None:raise HTTPException(422,'请选择来源笼位')
    if data.cage_id is not None and (not cage or cage.strain not in p.strains):raise HTTPException(403,'只能添加清单所属品系的笼位')
    if cage:require_strain_manager(db,cage.strain,user)
    ids=sorted(set(data.mouse_ids));mice=db.query(Mouse).filter(Mouse.id.in_(ids)).all() if ids else []
    if len(mice)!=len(ids) or any(m.strain not in p.strains or (cage and (m.cage_id!=cage.id or m.strain!=cage.strain))
         or (data.kind!='custom' and m.status in cage_use.ABSENT) for m in mice):
        raise HTTPException(409,'小鼠已移动、死亡或不属于此笼位，请刷新')
    for m in mice:require_strain_manager(db,m.strain,user)
    ear_identity.require_identified(db, ids)
    item=data.model_dump(exclude={'version','custom_strain','custom_building','start_number','allow_overlap','second_box_first','allow_cross_box','ear_preview'});item['key']=uuid.uuid4().hex;item['mouse_ids']=ids
    if cage:
        item['strain']=cage.strain
        item['building_id']=cage_building(cage)
    else:
        if data.litter_id is not None:raise HTTPException(422,'选择整窝前请先选择来源笼位')
        visible = [s for s in p.strains if user.role=='admin' or s in owned_strains(db,user)]
        strain = data.custom_strain or (mice[0].strain if mice else next(iter(visible),None))
        if strain not in visible or any(m.strain!=strain for m in mice):
            raise HTTPException(422,'请选择清单内自己负责的品系，关联小鼠须属于该品系')
        item['strain']=strain
        item['building_id']=data.custom_building or SPF
    if data.litter_id and ids:raise HTTPException(422,'未编号整窝和已编号小鼠请分开添加')
    litter,count=litter_for(db,data.litter_id,cage,data.kind=='tail') if data.litter_id else (None,None)
    if litter:item.update(count=count,dob=litter.birth_date,litter_snapshot=litter_snapshot(litter))
    if data.kind=='tail':
        scheduled=dt.date.fromisoformat(p.scheduled_on)
        if not data.litter_id and not ids:raise HTTPException(422,'剪尾需选择一窝未编号幼鼠或已编号小鼠')
        if litter:
            require_tail_date(litter.birth_date,scheduled)
        else:
            config=get_config(db)
            handled = act.mouse_records.tail_handled_ids(db, [m.id for m in mice])
            for m in mice:
                require_tail_date(m.dob,scheduled)
                profile=db.get(MouseProfile,m.id)
                if not tail_can_plan(m, profile, config, m.id in handled):
                    raise HTTPException(409,'所选小鼠已处理或已排除剪尾')
        previous_keys = []
        mouse_ids = set(ids)
        for other in active_plans(db):
            for previous in other.items:
                if previous['kind'] != 'tail':
                    continue
                same_litter = data.litter_id is not None and previous.get('litter_id') == data.litter_id
                if not same_litter and not mouse_ids.intersection(previous.get('mouse_ids', ())):
                    continue
                if not item_recorded(previous):
                    raise HTTPException(409,'该剪尾对象已加入待处理清单，不能重复安排')
                previous_keys.append(previous['key'])
        if data.litter_id:
            # Older versions could leave an open reservation after recording an unfinished result.
            close_ear_reservations(db, previous_keys)
            if data.prefix:
                reserve_tags(db, p, item['key'], data.prefix, count, data.start_number,
                             cage=cage, data=data)
    elif data.kind in ('split','cull'):
        if not ids and not litter:raise HTTPException(422,'请选择具体小鼠或未编号整窝')
        if data.kind=='split':
            target=cage_use.active_cage(db,data.target_cage_id)
            if not target or target.id==cage.id or target.strain!=cage.strain:raise HTTPException(422,f'{cage.cage_code}：请选择同品系的不同目标笼位；跨品系请使用移交申请')
            require_strain_manager(db,target.strain,user)
            cage_use.check_reservation(db,target,p.id)
            if data.target_new and cage_use.occupied(db,target.id):
                raise HTTPException(409,f'{target.cage_code} 已有小鼠，不是新增笼位')
    elif data.kind=='feedback' and not data.text.strip():raise HTTPException(422,'请选择或填写反馈内容')
    duplicate_fields=('kind','cage_id','litter_id','mouse_ids','target_cage_id','text')
    if not cage:duplicate_fields+=('strain','building_id')
    if any(all(i.get(k)==item.get(k) for k in duplicate_fields)
           for i in p.items if not (data.kind=='tail' and item_recorded(i))):
        raise HTTPException(409,'该项目已在清单中')
    if data.kind!='split':item.pop('target_new',None)
    mice.sort(key=lambda m:m.id)
    item['mouse_codes']=[m.mouse_code for m in mice]
    item['mouse_snapshot']=[mouse_snapshot(m) for m in mice]
    p.items=[*p.items,item]


def litter_for(db,litter_id,cage,for_tail):
    """A litter still in this cage. Tail-excluded litters may still be split, culled or reported."""
    l=db.get(Litter,litter_id)
    if not l or l.cage_id!=cage.id or l.strain!=cage.strain or (for_tail and l.tail_excluded):raise HTTPException(409,'整窝已变更或被排除')
    count=None if l.quantity_unknown else l.count-l.tagged_count
    if count is not None and count<=0:raise HTTPException(409,'整窝已全部编号，请选择已编号小鼠')
    return l,count


class VersionInput(StrictModel):version:int


class CarryoverInput(VersionInput):
    item_keys: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1, max_length=300)


def carryover_candidates(db, target, user):
    """Match the user's own unfinished items to strains visible on the destination."""
    strains = set(target.strains)
    if user.role != 'admin':
        strains.intersection_update(owned_strains(db, user))
    copied = {item.get('carried_from') for item in target.items}
    plans = db.query(WorkPlan).filter(
        WorkPlan.owner == user.username,
        WorkPlan.scheduled_on < target.scheduled_on,
        WorkPlan.scheduled_on <= today().isoformat(),
        WorkPlan.status_data['deleted_at'].as_string().is_(None),
    ).order_by(WorkPlan.scheduled_on.desc(), WorkPlan.id.desc())
    for plan in plans:
        for item in plan.items:
            if (item.get('result') or {}).get('state') != 'not_done' or item['key'] in copied:
                continue
            strain = item.get('strain')
            if not strain and item.get('cage_id'):
                cage = db.get(Cage, item['cage_id'])
                strain = cage.strain if cage else None
            if strain in strains:
                yield plan, item, strain


@router.get('/work-plans/{plan_id}/carryover')
def list_carryover(plan_id: int, db: Session = Depends(get_db), user=Depends(editor)):
    target = get_plan(db, plan_id, user)
    groups = {}
    candidates=list(carryover_candidates(db,target,user))
    rows=load_item_rows(db,[item for _,item,_ in candidates])
    for plan, item, strain in candidates:
        group = groups.setdefault(plan.id, {'id': plan.id, 'scheduled_on': plan.scheduled_on, 'items': []})
        preview = describe_item(db, plan, item, rows)
        group['items'].append({'key': item['key'], 'strain': strain, 'location': preview['location'],
                               'action': preview['action'], 'reason': item['result'].get('note', '')})
    return list(groups.values())


@router.post('/work-plans/{plan_id}/carryover')
def copy_carryover(plan_id: int, data: CarryoverInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    target = get_plan(db, plan_id, user, data.version, True, whole=False)
    requested = set(data.item_keys)
    if len(requested) != len(data.item_keys):
        raise HTTPException(422, '本次选择包含重复项目')
    sources = {item['key']: (plan, item, strain) for plan, item, strain in carryover_candidates(db, target, user)
               if item['key'] in requested}
    if requested - sources.keys():
        raise HTTPException(409, '有项目已复制、已变化或不属于你可复制的旧清单，请重新选择')
    for key in data.item_keys:
        plan, item, strain = sources[key]
        fields = {name: item[name] for name in ItemInput.model_fields if name in item}
        fields.update(version=target.version, custom_strain=strain, custom_building=item.get('building_id'))
        try:
            append_item(db, target, ItemInput(**fields), user)
        except HTTPException as error:
            action = describe_item(db, plan, item)['action'][:80]
            raise HTTPException(error.status_code, f'{plan.scheduled_on}「{action}」：{error.detail}') from error
        target.items[-1]['carried_from'] = key
    target.version += 1
    db.commit()
    return plan_view(target, db, user)


@router.delete('/work-plans/{plan_id}')
def delete_plan(plan_id:int,version:int=Query(...,ge=1),db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db)
    p=get_plan(db,plan_id,user,version,True,status_change=True)
    released=withdraw_ear_suggestions(db, db.query(EarReservation).filter_by(plan_id=p.id), release=unissued_draft(p))
    status=copy.deepcopy(p.status_data or {})
    status.update(deleted_at=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(),deleted_by=user.username)
    p.status_data=status;p.archived=True;p.version+=1
    cage_use.after_reservations_removed(db,[i.get('target_cage_id') for i in p.items if i['kind']=='split'],user)
    db.commit()
    return {'id':p.id,'released_ear_ranges':released,'message':'清单已删除'}


class ItemUpdateInput(StrictModel):
    version: int
    mouse_ids: Optional[list[int]] = Field(None, max_length=100)
    target_cage_id: Optional[int] = None
    target_new: Optional[bool] = None
    gender: Optional[Literal['M', 'F', '未知']] = None
    cull_mode: Optional[Literal['淘汰', '带出']] = None
    prefix: Optional[str] = Field(None, max_length=8, pattern=r'^[A-Za-z]*$')
    start_number: Optional[int] = Field(None, ge=1, le=MAX_NUMBER)
    ear_preview: Optional[str] = Field(None, max_length=64)
    allow_overlap: bool = Field(default=False, strict=True)
    allow_cross_box: bool = Field(default=False, strict=True)
    second_box_first: Optional[int] = Field(None, ge=1, le=999901)
    text: Optional[str] = Field(None, max_length=2000)


@router.put('/work-plans/{plan_id}/items/{key}')
def update_item(plan_id: int, key: str, data: ItemUpdateInput, db: Session = Depends(get_db), user=Depends(editor)):
    begin_write(db)
    p = get_plan(db, plan_id, user, data.version, True, whole=False)
    items = copy.deepcopy(p.items)
    target = next((i for i in items if i['key'] == key), None)
    if not target:
        raise HTTPException(404, '项目不存在')
    cage = db.get(Cage, target['cage_id']) if target.get('cage_id') else None
    require_strain_manager(db, target.get('strain') or (cage.strain if cage else ''), user)
    if item_recorded(target):
        raise HTTPException(409, '该项目已登记结果，不能修改')

    fields = data.model_fields_set
    old_target_cage_id = target.get('target_cage_id')

    if 'text' in fields:
        new_text = data.text or ''
        if target['kind'] == 'feedback' and not new_text.strip():
            raise HTTPException(422, '请填写反馈内容')
        target['text'] = new_text

    if 'gender' in fields and data.gender is not None:
        target['gender'] = data.gender

    if 'cull_mode' in fields and target['kind'] == 'cull' and data.cull_mode is not None:
        target['cull_mode'] = data.cull_mode

    if 'mouse_ids' in fields and not target.get('litter_id'):
        ids = sorted(set(data.mouse_ids or []))
        if target['kind'] in ('tail', 'split', 'cull') and not ids:
            raise HTTPException(422, '请至少保留一只小鼠')
        mice = db.query(Mouse).filter(Mouse.id.in_(ids)).all() if ids else []
        if len(mice) != len(ids) or any(
            m.strain not in p.strains
            or (cage and (m.cage_id != cage.id or m.strain != cage.strain))
            or (target.get('strain') and m.strain != target['strain'])
            or (target['kind'] != 'custom' and m.status in cage_use.ABSENT)
            for m in mice
        ):
            raise HTTPException(409, '小鼠已移动、死亡或不属于此笼位，请刷新')
        for m in mice:
            require_strain_manager(db, m.strain, user)
        ear_identity.require_identified(db, ids)
        if target['kind'] == 'tail':
            scheduled = dt.date.fromisoformat(p.scheduled_on)
            config = get_config(db)
            handled = act.mouse_records.tail_handled_ids(db, ids)
            for m in mice:
                require_tail_date(m.dob, scheduled)
                mp = db.get(MouseProfile, m.id)
                if not tail_can_plan(m, mp, config, m.id in handled):
                    raise HTTPException(409, '所选小鼠已处理或已排除剪尾')
            mouse_id_set = set(ids)
            for other in active_plans(db):
                for previous in other.items:
                    if previous['key'] == key or previous['kind'] != 'tail' or item_recorded(previous):
                        continue
                    if mouse_id_set.intersection(previous.get('mouse_ids', ())):
                        raise HTTPException(409, '所选小鼠已加入其他待处理剪尾项目')
        target['mouse_ids'] = ids
        mice.sort(key=lambda m:m.id)
        target['mouse_codes'] = [m.mouse_code for m in mice]
        target['mouse_snapshot'] = [mouse_snapshot(m) for m in mice]

    if target['kind'] == 'split' and ({'target_cage_id', 'target_new'} & fields):
        new_target_id = data.target_cage_id if 'target_cage_id' in fields else target.get('target_cage_id')
        new_target_flag = data.target_new if 'target_new' in fields else target.get('target_new', False)
        new_target = cage_use.active_cage(db, new_target_id)
        if not new_target or not cage or new_target.id == cage.id or new_target.strain != cage.strain:
            raise HTTPException(422, '请选择同品系的不同目标笼位；跨品系请使用移交申请')
        require_strain_manager(db, new_target.strain, user)
        if new_target.id != old_target_cage_id:
            cage_use.check_reservation(db, new_target, p.id)
        if new_target_flag and cage_use.occupied(db, new_target.id):
            raise HTTPException(409, f'{new_target.cage_code} 已有小鼠，不是新增笼位')
        target['target_cage_id'] = new_target.id
        target['target_new'] = bool(new_target_flag)

    if target['kind'] == 'tail' and target.get('litter_id') and ({'prefix', 'start_number', 'second_box_first'} & fields):
        new_prefix = (data.prefix if 'prefix' in fields else target.get('prefix') or '').strip()
        new_start = data.start_number if 'start_number' in fields else None
        if new_prefix != (target.get('prefix') or '').strip() or new_start is not None or data.second_box_first is not None:
            previous = db.query(EarReservation).filter(EarReservation.item_key.in_(suggestion_keys([key]))).all()
            if new_start is None and data.second_box_first is not None:
                new_start = next((r.first for r in previous if r.item_key == key and r.prefix == new_prefix), None)
            release = unissued_draft(p)
            if not release:
                # Keep the issued range while freeing the current item's unique key.
                for reservation in previous:
                    reservation.item_key = uuid.uuid4().hex
            withdraw_ear_suggestions(db, previous, release=release)
            if new_prefix:
                _, count = litter_for(db, target['litter_id'], cage, True)
                reserve_tags(db, p, key, new_prefix, count, new_start,
                             cage=cage, data=data)
            target['prefix'] = new_prefix

    duplicate_fields = ('kind', 'cage_id', 'litter_id', 'mouse_ids', 'target_cage_id', 'text', 'cull_mode')
    if not cage:
        duplicate_fields += ('strain', 'building_id')
    if any(
        other['key'] != key and all(other.get(k) == target.get(k) for k in duplicate_fields)
        for other in items if not (target['kind'] == 'tail' and item_recorded(other))
    ):
        raise HTTPException(409, '修改后与清单中已有项目重复')

    p.items = items
    p.version += 1
    if target['kind'] == 'split' and old_target_cage_id and old_target_cage_id != target.get('target_cage_id'):
        cage_use.after_reservations_removed(db, [old_target_cage_id], user)
    db.commit()
    return plan_view(p, db, user)


@router.delete('/work-plans/{plan_id}/items/{key}')
def remove_item(plan_id:int,key:str,version:int,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db);p=get_plan(db,plan_id,user,version,True,whole=False)
    if not any(i['key']==key for i in p.items):raise HTTPException(404,'项目不存在')
    target=next(i for i in p.items if i['key']==key)
    cage=db.get(Cage,target['cage_id']) if target.get('cage_id') else None
    require_strain_manager(db,target.get('strain') or (cage.strain if cage else ''),user)
    if item_recorded(target):raise HTTPException(409,'该项目已登记结果，不能移除')
    withdraw_ear_suggestions(db, db.query(EarReservation).filter(EarReservation.item_key.in_(suggestion_keys([key]))), release=unissued_draft(p))
    p.items=[i for i in p.items if i['key']!=key];p.version+=1
    if target['kind']=='split':
        cage_use.after_reservations_removed(db,[target.get('target_cage_id')],user)
    db.commit();return plan_view(p,db,user)


class FeedingInput(VersionInput):excluded:list[int]=Field(default_factory=list,max_length=1000)


@router.put('/work-plans/{plan_id}/feeding')
def feeding(plan_id:int,data:FeedingInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db);p=get_plan(db,plan_id,user,data.version,True)
    p.excluded_feeding=sorted(set(data.excluded));p.version+=1;db.commit();return plan_view(p,db,user)


def clean(value):return re.sub(r'[\r\n]+','；',str(value or '')).replace('`','').strip()


WEEKDAYS='一二三四五六日'
SECTIONS=[('takeout','带出'),('tail','剪尾'),('cull','淘汰'),('split','分笼'),('custom','自定义处理'),('feedback','反馈')]
LEGACY_SECTIONS=[('cull','淘汰 / 带出'),('tail','剪尾'),('split','分笼'),('custom','自定义处理'),('feedback','反馈')]
GENDERS={'M':'雄','F':'雌','未知':'待现场确认'}


def numbered_action(item, sex_of, target_location=None):
    codes = item.get('mouse_codes', [])
    names = '、'.join(codes)
    kind = item['kind']
    if kind == 'tail':
        return f'{names} 剪尾，沿用已有耳标'
    if kind == 'feedback':
        return f'反馈{names+" 的" if names else ""}{clean(item["text"])}'
    if kind == 'custom':
        label=clean(item['text']) or '自定义处理'
        target=names or ('整笼' if item.get('cage_id') else '')
        return f'{target}：{label}' if target else label
    gender = item['gender']
    per_mouse = '、'.join(f'{c}（{sex_of.get(c,"性别未知")}）' for c in codes)
    confirm = f'，确认性别为{GENDERS[gender]}' if gender != '未知' else ''
    named = names if confirm else per_mouse
    if kind == 'split':
        into = '新增笼位-' if item.get('target_new') else ''
        sex_detail = GENDERS[gender] if confirm else per_mouse or '现场确认'
        return f'将 {named} 分入{into}【{target_location}】{confirm}（性别：{sex_detail}）'
    return f'{item.get("cull_mode","淘汰")} {named}{confirm}'


def load_locations(db,cage_ids):
    if not cage_ids:
        return {Cage:{},CageProfile:{},CageRelease:{},Rack:{}}
    rows=db.query(Cage,CageProfile,CageRelease,Rack).outerjoin(
        CageProfile,CageProfile.cage_id==Cage.id).outerjoin(
        CageRelease,CageRelease.cage_id==Cage.id).outerjoin(
        Rack,Rack.id==CageProfile.rack_id).filter(Cage.id.in_(cage_ids))
    result={Cage:{},CageProfile:{},CageRelease:{},Rack:{}}
    for cage,profile,release,rack in rows:
        result[Cage][cage.id]=cage
        if profile:result[CageProfile][cage.id]=profile
        if release:result[CageRelease][cage.id]=release
        if rack:result[Rack][rack.id]=rack
    return result


def load_item_rows(db,items):
    """Load current references once per plan, including negative lookups."""
    items=[i for i in items if not i.get('execution_snapshot')]
    cage_ids={i[k] for i in items for k in ('cage_id','target_cage_id') if i.get(k)}
    mouse_ids={mid for i in items for mid in i.get('mouse_ids',[])}
    litter_ids={i['litter_id'] for i in items if i.get('litter_id')}
    rows=load_locations(db,cage_ids)
    rows['pending_ears'] = ear_identity.config(db, ear_identity.PENDING_KEY)
    rows[Mouse]={m.id:m for m in db.query(Mouse).filter(Mouse.id.in_(mouse_ids))} if mouse_ids else {}
    rows[Litter]={l.id:l for l in db.query(Litter).filter(Litter.id.in_(litter_ids))} if litter_ids else {}
    keys=[i['key'] for i in items if i.get('litter_id') and i['kind']=='tail']
    rows[EarReservation]={}
    rows['overlaps']=set()
    rows['unavailable'] = {}
    rows['boxes'] = {}
    if keys:
        r=EarReservation
        rows[r]={x.item_key:x for x in db.query(r).filter(r.item_key.in_(suggestion_keys(keys)))}
        other=aliased(r)
        conflict=db.query(other.id).filter(other.prefix==r.prefix,other.id!=r.id,other.closed.is_(False),
            other.first<=func.coalesce(r.last,r.first),func.coalesce(other.last,other.first)>=r.first).correlate(r).exists()
        rows['overlaps']={key for key, in db.query(r.item_key).filter(r.item_key.in_(suggestion_keys(keys)),r.closed.is_(False),conflict)}
        # Only load live identities when there are numbered pending instructions.
        prefixes = {v.prefix for v in rows[r].values() if not v.closed and v.first}
        if prefixes:
            rows['boxes'] = {prefix: read_boxes(db, prefix)['boxes'] for prefix in prefixes}
            candidates = [entry.get('new_code') for entry in rows['pending_ears'].values()]
            for code in chain((v for v, in db.query(Mouse.mouse_code)), candidates):
                parsed = parse_tag(code, True)
                if parsed and parsed[0] in prefixes:
                    rows['unavailable'].setdefault(parsed[0], set()).add(parsed[1])
    return rows


def describe_item(db,p,item,rows=None):
    """Split one item into location / action / notes so the UI and Markdown share wording."""
    if item.get('execution_snapshot'):
        return {**item, **item['execution_snapshot'], 'warnings':[], 'can_set_quantity':False}
    if rows is None:rows=load_item_rows(db,[item])
    cage_id=item.get('cage_id')
    c=rows[Cage].get(cage_id)
    kind=item['kind'];warn=[];notes=[];target_loc=None
    unassigned=kind=='custom' and cage_id is None
    loc='未指定笼位' if unassigned else work_location(db,c,rows)
    done=(item.get('result') or {}).get('state')=='done'
    building_id=(item.get('building_id') if done else None) or (cage_building(c) if c else item.get('building_id',SPF))
    blocked=not unassigned and (not c or c.strain not in p.strains or (item.get('strain') and c.strain!=item['strain'])
                                or bool(getattr(rows[CageRelease].get(cage_id),'released_at',None)))
    if blocked:warn.append(f'【{loc}】笼位或所属品系已变化，请核对后重新添加')
    if '位置待补' in loc:warn.append(f'{c.cage_code if c else "来源笼"} 实际位置待补')
    mouse_ids=item.get('mouse_ids',[])
    mice=[rows[Mouse][mid] for mid in mouse_ids if mid in rows[Mouse]]
    if any(str(mid) in rows['pending_ears'] for mid in mouse_ids):
        blocked=True
        warn.append(f'【{loc}】有小鼠身份待确认，请先核实耳标')
    if not mouse_references_match(item,mice,p.strains):
        blocked=True
        warn.append(f'【{loc}】小鼠状态、耳标或位置已变化，请重新核对项目')
        old = dict(zip(mouse_ids, item.get('mouse_codes', [])))
        renamed = [f'{old[m.id]} → {m.mouse_code}' for m in mice if old.get(m.id) and old[m.id] != m.mouse_code]
        if renamed:
            warn.append('耳标变更：' + '、'.join(renamed) + '。请核实后在“修改”中重新选择小鼠并保存。')
    names='、'.join(item.get('mouse_codes',[]));gender=GENDERS[item['gender']]
    sex_of={m.mouse_code:{'M':'雄','F':'雌'}.get(m.gender,'性别未知') for m in mice}
    sex={'M':'雄','F':'雌'}.get(item['gender'],'')
    l=rows[Litter].get(item.get('litter_id'))
    if item.get('litter_id') and (not litter_reference_matches(item,l) or (kind=='tail' and l.tail_excluded)):
        blocked=True
        warn.append(f'【{loc}】此整窝已处理、暂停剪尾或资料变化，请核对')
    if item.get('litter_id') and kind!='tail':
        # A finished item keeps the count it was planned with; open items show the current count.
        live=item.get('count') if done else None if not l or l.quantity_unknown else l.count-l.tagged_count
        birth=dt.date.fromisoformat(item['dob'])
        names=f'{birth.month}月{birth.day}日出生的未编号幼鼠（{"若干" if live is None else live}只）'
    if kind=='tail' and item.get('litter_id'):
        r=rows[EarReservation].get(item['key'])
        count=item.get('count');birth=dt.date.fromisoformat(item['dob'])
        action=f'{birth.month}月{birth.day}日新生小鼠{"若干" if count is None else count}只'
        if done and item.get('litter_counts'):
            recount = item['litter_counts']
            action = (f'{birth.month}月{birth.day}日出生，本次已编号 {recount["registered"]} 只，'
                      f'剩余未编号 {recount["remaining"]} 只')
        elif r and r.first is not None:
            second = rows[EarReservation].get(item['key'] + ':2')
            parts = segments_for(r, second)
            item = {**item, 'ear_segments': parts, 'ear_width': r.width}
            action+=f'，从 {tag_label(r,r.first)} 开始打耳标'
            if len(parts) > 1:
                action += '（分两盒：' + label_segments(r.prefix, r.width, parts) + '）'
            if not item_recorded(item):
                used = rows['unavailable'].get(r.prefix, set())
                used_here = {n for n in used if any(
                    s['first'] <= n <= (s['last'] or s['first']) for s in parts)}
                if used_here:
                    warn.append(recorded_conflict(r.prefix, used_here))
                if c and other_room(parts, rows['boxes'].get(r.prefix, []), (c.room or '').strip()):
                    warn.append('该盒已转至其他房间，请重新核对建议号或按现场实际耳标登记')
                if count and sum((s['last'] or s['first']) - s['first'] + 1 for s in parts) < count:
                    warn.append('本盒余号不足，请编辑起始号确认跨盒，或按现场实际耳标登记')
                if warn:
                    item = {**item, 'ear_review_required': True}
            if carry_tags(r):notes.append('请携带新的耳标进入动物房')
            if not item_recorded(item) and any(k in rows['overlaps'] for k in suggestion_keys([item['key']])):
                warn.append(f'{tag_label(r,r.first)} 起的建议耳标与其他清单重合，请按现场实际耳标登记')
        elif r and r.predecessor_item_key:
            pred=db.query(EarReservation).filter_by(item_key=r.predecessor_item_key).first()
            previous=db.get(WorkPlan,pred.plan_id) if pred else None
            previous_item=next((i for i in previous.items if i['key']==pred.item_key),{}) if previous else {}
            previous_cage=db.get(Cage,previous_item.get('cage_id')) if previous_item.get('cage_id') else None
            anchor=f'{previous.scheduled_on} {previous_cage.cage_code if previous_cage else "前一笼"}' if previous else '前一笼'
            action+=f'，使用 {r.prefix} 前缀，接 {anchor} 往后打耳标'
        elif not item_recorded(item):
            if r or item.get('prefix'):
                warn.append('请重新选择耳标盒或按现场实际耳标登记')
            action+='，按现场实际耳标登记'
    elif kind=='split':
        target=rows[Cage].get(item['target_cage_id']);target_loc=work_location(db,target,rows)
        if not target or not c or target.strain!=c.strain or getattr(rows[CageRelease].get(target.id),'released_at',None):
            blocked=True
            warn.append(f'【{loc}】目标笼位或所属品系已变化，请重新选择')
        if '位置待补' in target_loc:warn.append('目标笼位实际位置待补')
        if target and cage_building(target)!=building_id:warn.append(f'{target.cage_code} 位于另一栋楼，请与目标楼负责人核对')
        into='新增笼位-' if item.get('target_new') else ''
        if item.get('litter_id'):
            action=f'将 {names}{"中的"+sex+"性幼鼠" if sex else ""}分入{into}【{target_loc}】'+('' if sex else '，性别待现场确认')
            action+='（性别：'+(gender if sex else '现场确认')+'）'
        else:action=numbered_action(item,sex_of,target_loc)
    elif item.get('litter_id'):
        if kind=='feedback':action=f'反馈{names} 的{clean(item["text"])}'
        elif kind=='custom':action=f'{names}：{clean(item["text"]) or "自定义处理"}'
        else:action=f'{item.get("cull_mode","淘汰")} {names}'+(f'中的{sex}性幼鼠' if sex else '')
    else:action=numbered_action(item,sex_of)
    recorded=item_recorded(item)
    if recorded or execution_record(p):warn=[];blocked=False
    if item['text'] and kind not in ('feedback','custom'):notes.append('备注：'+clean(item['text']))
    instruction=f'【{loc}】'+action+''.join('；'+n for n in notes)
    can_quantity=bool(l and l.quantity_unknown and not blocked and not recorded and not execution_record(p))
    section = 'takeout' if kind=='cull' and item.get('cull_mode')=='带出' else kind
    return {**item,'section':section,'strain':item.get('strain') or (c.strain if c else ''),'building_id':building_id,'location':loc,'target_location':target_loc,'action':action,'notes':notes,'can_set_quantity':can_quantity,
            'instruction':instruction,'warnings':warn,'mouse_sexes':sex_of,'execution_blocked':bool(blocked)}


def pending_instruction(item):
    return not item_recorded(item) and not item.get('execution_blocked')


def work_display_groups(items):
    """Group numbered-mouse instructions while keeping each saved item addressable."""
    groups = {}
    for item in items:
        key = (item['key'],)
        if item.get('mouse_codes') and not item.get('litter_id'):
            kind = item['kind']
            operation = {'cull':item.get('cull_mode','淘汰'), 'split':item.get('target_cage_id'),
                         'feedback':clean(item.get('text')), 'custom':clean(item.get('text'))}.get(kind)
            key = (item['building_id'],item['cage_id'],item['strain'],kind,operation,(item.get('result') or {}).get('state'),bool(item.get('execution_blocked')))
        groups.setdefault(key, []).append(item)

    result = []
    for members in groups.values():
        first = members[0]
        group = {k:first[k] for k in ('key','kind','section','strain','location','action','notes','warnings')}
        group.update(member_keys=[i['key'] for i in members], result=first.get('result'),
                     execution_blocked=bool(first.get('execution_blocked')),
                     owner_names=list(dict.fromkeys(i['owner_name'] for i in members if i.get('owner_name'))))
        if len(members) > 1:
            codes = sorted({code for i in members for code in i['mouse_codes']}, key=act.natural_code)
            sexes = {code:sex for i in members for code,sex in i['mouse_sexes'].items()}
            genders = {i['gender'] for i in members}
            note_targets = {}
            for i in members:
                for note in i['notes']:
                    note_targets.setdefault(note, set()).update(i['mouse_codes'])
            combined = {**first,'mouse_codes':codes,'gender':first['gender'] if len(genders)==1 else '未知',
                        'target_new':any(i.get('target_new') for i in members)}
            group.update(warnings=list(dict.fromkeys(w for i in members for w in i['warnings'])),
                         notes=[note if len(targets)==len(codes) else f'{"、".join(c for c in codes if c in targets)} · {note}'
                                for note,targets in note_targets.items()])
            hints = list(dict.fromkeys(i['clearance_hint'] for i in members if i.get('clearance_hint')))
            group['action'] = '；'.join([numbered_action(combined,sexes,first.get('target_location')), *hints])
        result.append(group)
    return result


def short_location(db,cage):
    parts=work_location(db,cage).split(' · ')
    if len(parts)==4:return f'{parts[3]}（{parts[1]} {parts[2]}）'
    return f'{parts[-1]}（位置待补）'


def _recent_father_removal_cages(db, strains, cutoff_iso):
    """Find cage_ids or mother mouse_ids whose breeding father was removed within 30 days."""
    cage_ids, mother_ids = set(), set()
    for cycle in db.query(BreedingCycle).filter(BreedingCycle.strain.in_(strains)):
        father_removed = any(
            p.get('role') == 'father' and p.get('removed_on') and cutoff_iso <= str(p['removed_on'])[:10] <= today().isoformat()
            for p in (cycle.parents or [])
        )
        if not father_removed:
            continue
        if cycle.cage_id:
            cage_ids.add(cycle.cage_id)
        for p in (cycle.parents or []):
            if p.get('removed_cage_id'):
                cage_ids.add(p['removed_cage_id'])
            if p.get('role') == 'mother' and not p.get('removed_on') and p.get('mouse_id'):
                mother_ids.add(p['mouse_id'])
    import json as _json
    for log in db.query(TransferLog).filter(TransferLog.action_type == PARENT_RETIREMENT, TransferLog.date.between(cutoff_iso, today().isoformat())):
        try:
            detail = _json.loads(log.notes or '{}')
        except (ValueError, TypeError):
            continue
        if isinstance(detail, dict) and detail.get('strain') in strains and detail.get('label') == '去雄' and detail.get('cage_id'):
            cage_ids.add(detail['cage_id'])
    return cage_ids, mother_ids


def breeding_lines(db, strains):
    """Build newborn feedback from current occupants, mating status, and <30d post-male-removal females."""
    cages = db.query(Cage, CageProfile.kind).outerjoin(CageProfile, CageProfile.cage_id == Cage.id).filter(
        Cage.strain.in_(strains), cage_use.active_cage_filter(),
    ).options(selectinload(Cage.mice))
    occupants = [(cage, kind, [mouse for mouse in cage.mice
                               if mouse_records.is_alive(mouse) and mouse.status != '出笼']) for cage, kind in cages]
    statuses = mouse_records.current_statuses(db, [mouse.id for _, kind, mice in occupants
                                                   if kind != '繁育笼' for mouse in mice])
    cutoff_iso = (today() - dt.timedelta(days=29)).isoformat()
    recent_cages, recent_mothers = _recent_father_removal_cages(db, strains, cutoff_iso)
    by_strain = {}
    for cage, kind, mice in occupants:
        if not mice:
            continue
        is_breeding = kind == '繁育笼' or any(
            (mouse_records.current_status_view(statuses.get(mouse.id), mouse.status) or {}).get('kind') == '交配'
            for mouse in mice
        )
        post_removal = (not is_breeding) and any(m.gender == 'F' for m in mice) and (
            cage.id in recent_cages or any(m.id in recent_mothers for m in mice)
        )
        if not is_breeding and not post_removal:
            continue
        label = short_location(db, cage) + ('（去雄未满30天）' if post_removal else '')
        by_strain.setdefault(cage.strain, []).append({
            'cage_id': cage.id, 'building_id': cage_building(cage), 'label': label,
        })
    return [{'strain': strain, 'cages': sorted(by_strain[strain], key=lambda cage: act.natural_code(cage['label']))}
            for strain in strains if strain in by_strain]


def breeding_markdown(breeding):
    grouped={}
    for row in breeding:
        group=grouped.setdefault(row['strain'],{})
        for cage in row['cages']:group[cage['cage_id']]=cage['label']
    return ['请反馈以下笼位的新生情况：','',*[f'{strain}：'+ '、'.join(cages.values()) for strain,cages in grouped.items()]] if grouped else []


def marked_action(item):
    action = item['action']
    section = item['section']
    if section == 'takeout' and action.startswith('带出 '):
        return '**带出**'+action[len('带出'):]
    if section == 'split':
        return re.sub(r'分入新增笼位-(【[^】]*】)',r'分入**新增笼位** **\1**',action,count=1)
    return action


def check_and_feed_markdown(feeds, checklist, legacy=False):
    if legacy:
        out = [f'## {len(LEGACY_SECTIONS)+1}. 常规检查与高脂饲料','','- [ ] '+checklist]
    else:
        out = [f'## {len(SECTIONS)+1}. 常规检查','','- [ ] '+checklist,'',f'## {len(SECTIONS)+2}. 高脂补充','']
    included = [f for f in feeds if f['included']]
    out += [f'- [ ] 检查【{f["location"]}】高脂喂养的小鼠，并添加高脂饲料' for f in included]
    if not included:
        out += ([''] if legacy else [])+['本次未列入高脂喂养笼位。']
    return out


def render_markdown(p,label,views,feeds,warnings,breeding=(),building_id=None,legacy=False):
    date=dt.date.fromisoformat(p.scheduled_on)
    if not legacy:
        if getattr(p,'execution_closed',False):
            return f'# {BUILDINGS.get(building_id,"小鼠处理清单")} · {p.scheduled_on}\n\n本清单已关闭，无待执行指令。\n'
        views=[v for v in views if pending_instruction(v)]
    sections = LEGACY_SECTIONS if legacy else SECTIONS
    key = 'kind' if legacy else 'section'
    counts={k:sum(v[key]==k for v in views) for k,_ in sections}
    summary=' · '.join(f'{title} {counts[k]}' for k,title in sections)
    out=[f'# {BUILDINGS.get(building_id,"小鼠处理清单")} · {p.scheduled_on}（周{WEEKDAYS[date.weekday()]}）','',
         f'> **{label}** ｜ 品系：{"、".join(p.strains)}  ',
         f'> 共 {len(views)} 项：{summary}','']
    if not legacy:out.insert(3,'> 仅列待执行项目，已登记或需重新核对的项目已省略。  ')
    if building_id==EMERGENCY:out.insert(3,f'> {duty_note(building_id)}  ')
    if warnings:
        out+=[f'> **⚠ 发送前请核对（{len(warnings)}）**',*[f'> - {clean(w)}' for w in warnings],'']
    out+=['---','']
    for index,(kind,title) in enumerate(sections,1):
        items=[v for v in views if v[key]==kind]
        out+=[f'## {index}. {title}'+(f'（{len(items)} 项）' if items else ''),'']
        if not items and not (kind=='feedback' and breeding):out.append('本次未安排剪尾；如有需要可手动添加。' if kind=='tail' else '本次无。')
        for i,v in enumerate(items,1):
            action = v['action'] if legacy else marked_action(v)
            out+=[f'{i}. **{v["location"]}**  ',f'   {action}',*[f'   - {n}' for n in v['notes']]]
        if kind=='feedback' and breeding:out+=['',*breeding_markdown(breeding)]
        out.append('')
    out+=check_and_feed_markdown(feeds,'检查本次负责品系的小鼠数量、状态、饮水和饲料',legacy)
    return '\n'.join(out).rstrip()+'\n'


def work_warnings(items, feeds):
    warnings = [w for item in items for w in item['warnings']]
    warnings += [f'{f["cage_code"]} 高脂笼实际位置待补' for f in feeds if f['included'] and '位置待补' in f['location']]
    return list(dict.fromkeys(warnings))


def work_progress(items):
    return {'done':sum((i.get('result') or {}).get('state')=='done' for i in items),
            'recorded':sum(item_recorded(i) for i in items),'total':len(items)}


def building_sections(plan, label, items, feeds, breeding):
    sections = []
    for building_id, building_label in BUILDINGS.items():
        building_items = [item for item in items if item['building_id'] == building_id]
        building_feeds = [feed for feed in feeds if feed['building_id'] == building_id]
        building_breeding = [{**row, 'cages': [c for c in row['cages'] if c['building_id'] == building_id]} for row in breeding]
        building_breeding = [row for row in building_breeding if row['cages']]
        warnings = work_warnings(building_items, building_feeds)
        groups=work_display_groups(building_items)
        sections.append({'id':building_id,'label':building_label,'items':building_items,'display_groups':groups,'feeding':building_feeds,
            'assignment':duty_note(building_id).replace('**','') if building_id==EMERGENCY else '',
            'breeding':building_breeding,'warnings':warnings,'progress':work_progress(building_items),
            'markdown':render_markdown(plan,label,groups,building_feeds,warnings,building_breeding,building_id)})
    return sections


def plan_view(p,db,user=None,*,for_email_hash=False):
    day=dt.date.fromisoformat(p.scheduled_on).weekday()
    label={1:'周二大处理',4:'周五常规检查'}.get(day,'临时处理')
    rows=load_item_rows(db,p.items)
    views=[describe_item(db,p,item,rows) for item in p.items]
    strains=list(p.strains)
    allowed=None if user is None or user.role=='admin' else set(owned_strains(db,user))
    manage=allowed is None or set(strains)<=allowed
    if allowed is not None:
        strains=[s for s in strains if s in allowed]
        views=[v for v in views if v['strain'] in allowed]
    if not execution_record(p) and any(pending_instruction(i) and i['kind'] in ('split','cull') for i in views):
        add_clearance_hints(db,p,views)
    feeds=feeding_candidates(db,strains)
    for f in feeds:
        f['included']=f['cage_id'] not in p.excluded_feeding
    warnings=work_warnings(views,feeds)
    breeding=breeding_lines(db,strains)
    from types import SimpleNamespace
    plan=SimpleNamespace(scheduled_on=p.scheduled_on,strains=strains,execution_closed=execution_record(p))
    # Layout changes should not flag existing email records as changed.
    def email_hash():
        return content_hash(render_markdown(plan,label,views,feeds,warnings,breeding,legacy=True))
    if for_email_hash:
        return email_hash()
    markdown=render_markdown(plan,label,work_display_groups(views),feeds,warnings,breeding)
    status=copy.deepcopy(p.status_data or {})
    if not manage:status={}
    status['changed_since_email']=bool(status.get('email',{}).get('at') and status['email'].get('content_hash')!=email_hash())
    return {'id':p.id,'owner':p.owner,'scheduled_on':p.scheduled_on,'strains':strains,'version':p.version,'can_manage_plan':manage,
        'archived':p.archived,'is_tuesday':day==1,'schedule_label':label,'items':views,'feeding':feeds,
        'warnings':warnings,'markdown':markdown,'status_data':status,'breeding':breeding,
        'execution_closed':execution_record(p), 'progress':work_progress(views),
        'buildings':building_sections(plan,label,views,feeds,breeding)}


def content_hash(markdown):return hashlib.sha256(markdown.encode()).hexdigest()


class StatusInput(VersionInput):
    kind:Literal['email','processing']
    recorded_at:Optional[dt.datetime]=None
    note:str=Field(min_length=1,max_length=3000)


def has_unknown_tail_quantity(db, plan):
    litter_ids = {item['litter_id'] for item in plan.items
                  if item['kind'] == 'tail' and item.get('litter_id') and not item_recorded(item)}
    return bool(litter_ids and db.query(Litter.id).filter(
        Litter.id.in_(litter_ids), Litter.quantity_unknown.is_(True),
    ).first())


@router.post('/work-plans/{plan_id}/status')
def record_status(plan_id:int,data:StatusInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db)
    p=get_plan(db,plan_id,user,data.version,True,status_change=True)
    if not data.note.strip():raise HTTPException(422,'请填写实际反馈或更正原因')
    timezone=dt.timezone(dt.timedelta(hours=8));now=dt.datetime.now(timezone)
    actual=data.recorded_at
    if actual:
        if actual.tzinfo is None:actual=actual.replace(tzinfo=timezone)
        actual=actual.astimezone(timezone)
        if actual>now:raise HTTPException(422,'实际发生时间不能晚于当前时间')
        if data.kind=='processing' and has_unknown_tail_quantity(db,p):
            raise HTTPException(409,'请先补充未知整窝的实际数量，再登记处理完成')
    status=copy.deepcopy(p.status_data or {});previous=status.get(data.kind)
    if data.kind=='processing':
        if status.get('execution_closed'):raise HTTPException(409,'清单已在首页确认完成并归档')
        # Correcting a legacy completion time must not re-enable its instructions.
        if not actual or not execution_record(p):
            status['execution_review']=True
    event={'kind':data.kind,'at':actual.isoformat() if actual else None,'note':data.note.strip(),
           'by':user.username,'recorded_at':now.isoformat(),'previous':previous,
           'content_hash':plan_view(p,db,for_email_hash=True)}
    status[data.kind]={k:v for k,v in event.items() if k!='previous'}
    status['events']=[*status.get('events',[]),event]
    p.status_data=status;p.version+=1;db.commit();return plan_view(p,db,user)


class ExportInput(VersionInput):
    building_id:Optional[Literal['housing','observation']]=None


@router.post('/work-plans/{plan_id}/export')
def export_plan(plan_id:int,data:ExportInput,db:Session=Depends(get_db),user=Depends(editor)):
    p=get_plan(db,plan_id,user)
    if p.version!=data.version:raise HTTPException(409,'清单已变化，请刷新后导出')
    view=plan_view(p,db,user);root=Path(DATA_DIR).resolve()
    directory=root/'每周处理'/f'account-{user.id or user.username}'/p.scheduled_on
    if not directory.resolve().is_relative_to(root):raise HTTPException(400,'保存路径无效')
    directory.mkdir(parents=True,exist_ok=True)
    if data.building_id:
        view=next(group for group in view['buildings'] if group['id']==data.building_id)
    suffix=f'-{data.building_id}' if data.building_id else ''
    filename=f'work-plan-{p.id}-v{p.version}{suffix}-{uuid.uuid4().hex[:8]}.md'
    path=directory/filename
    if not path.resolve().is_relative_to(root):raise HTTPException(400,'保存路径无效')
    path.write_text(view['markdown'],encoding='utf-8')
    return {'filename':filename,'relative_path':path.relative_to(root).as_posix(),'markdown':view['markdown']}


@router.post('/work-plans/{plan_id}/archive')
def archive_plan(plan_id:int,data:VersionInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db);p=get_plan(db,plan_id,user,data.version,True,status_change=True)
    if has_unknown_tail_quantity(db,p):raise HTTPException(409,'请先补未知整窝数量，或移除该项目后归档')
    p.archived=True;p.version+=1;db.commit();return plan_view(p,db,user)


class FinishExecutionInput(VersionInput):
    notes:dict[str,Annotated[str,Field(max_length=2000)]]=Field(default_factory=dict,max_length=1000)


@router.post('/work-plans/{plan_id}/finish-execution')
def finish_execution(plan_id:int,data:FinishExecutionInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db)
    p=get_plan(db,plan_id,user,data.version,True,status_change=True)
    if execution_record(p):raise HTTPException(409,'此清单已归档，请刷新历史记录')
    items=copy.deepcopy(p.items)
    unfinished={i['key'] for i in items if (i.get('result') or {}).get('state')!='done'}
    if set(data.notes)-unfinished:raise HTTPException(422,'备注只能填写在本清单的未完成项目中')
    now=dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    rows=load_item_rows(db,items)
    for item in items:
        preview=describe_item(db,p,item,rows)
        item['execution_snapshot']={k:preview[k] for k in ('location','target_location','action','notes','mouse_sexes','section','strain','instruction','building_id')}
        if item['key'] in unfinished:
            previous=item.get('result') or {}
            item['result']={'state':'not_done','on_date':previous.get('on_date',now.date().isoformat()),
                'note':data.notes.get(item['key'],previous.get('note','')).strip(),
                'by':previous.get('by',user.username),'at':previous.get('at',now.isoformat()),'summary':[]}
    status=copy.deepcopy(p.status_data or {})
    event={'kind':'execution_closed','at':now.isoformat(),'by':user.username}
    status['execution_closed']=event
    if not (status.get('processing') or {}).get('at'):
        status['processing']={**event,'kind':'processing','note':'负责人确认清单已完成；未完成项目保留在归档中','recorded_at':now.isoformat()}
    status['events']=[*status.get('events',[]),event]
    p.items=items;p.status_data=status;p.archived=True;p.version+=1
    db.flush()
    close_ear_reservations(db, unfinished)
    cage_use.after_reservations_removed(db,[i.get('target_cage_id') for i in items if i['key'] in unfinished and i['kind']=='split'],user)
    schedule_after_confirmation(db,p.scheduled_on)
    db.commit()
    return plan_view(p,db,user)


# ---------------------------------------------------------------------------
# Completing items: what really happened in the animal room updates the colony.

class LitterPart(StrictModel):
    gender:Literal['M','F','未知']='未知'
    count:int=Field(0,ge=0)
    codes:list[str]=Field(default_factory=list)
    target_cage_id:Optional[int]=None


class MoveInput(StrictModel):
    mouse_id:int
    target_cage_id:int
    expected: Optional[dict] = None


class BirthInput(BirthDetails):
    cage_id:int
    birth_date:dt.date
    count:Optional[int]=Field(None,ge=1,le=30)


class DeathInput(StrictModel):
    mouse_id:int
    expected: Optional[dict] = None
    on_date:dt.date
    reason:str=Field(min_length=1,max_length=500)


class LitterCountInput(StrictModel):
    litter_id:int
    expected: Optional[dict] = None
    remaining:int=Field(ge=0,le=100)


class CompleteInput(StrictModel):
    version:int
    state:Literal['done','not_done']
    on_date:dt.date
    note:str=Field('',max_length=2000)
    mouse_ids:Optional[list[int]]=Field(None,max_length=100)
    parts:list[LitterPart]=Field(default_factory=list,max_length=20)
    remaining_count:Optional[int]=Field(None,ge=0,le=9223372036854775807)
    moves:list[MoveInput]=Field(default_factory=list,max_length=100)
    births:list[BirthInput]=Field(default_factory=list,max_length=30)
    deaths:list[DeathInput]=Field(default_factory=list,max_length=100)
    litter_counts:list[LitterCountInput]=Field(default_factory=list,max_length=30)
    breeding_review: Optional[BreedingReview] = None


def mouse_references_match(item,mice,strains):
    codes=dict(zip(item.get('mouse_ids',[]),item.get('mouse_codes',[])))
    snapshots={m['id']:m for m in item.get('mouse_snapshot',[])}
    return len(mice)==len(item.get('mouse_ids',[])) and all(
        (not item.get('cage_id') or m.cage_id==item['cage_id']) and m.strain in strains
        and (not item.get('strain') or item['strain']==m.strain)
        and (item['kind']=='custom' or m.status not in cage_use.ABSENT)
        and m.mouse_code==codes.get(m.id) and (m.id not in snapshots or snapshots[m.id]==mouse_snapshot(m))
        for m in mice)


def litter_reference_matches(item,litter):
    return bool(litter and item['cage_id']==litter.cage_id and act.untagged(litter)!=0
                and (not item.get('strain') or litter.strain==item['strain'])
                and item.get('dob')==litter.birth_date and item.get('count')==act.untagged(litter)
                and ('litter_snapshot' not in item or item['litter_snapshot']==litter_snapshot(litter)))


def validate_completion(db,p,item,data,user):
    ear_identity.require_identified(db, item.get('mouse_ids', []))
    kind=item['kind']
    if kind!='tail' and ((data.remaining_count or 0)>100 or any(x.count>100 or len(x.codes)>100 for x in data.parts)):
        raise HTTPException(422,'请核对实际处理及剩余只数，每项最多 100 只')
    if kind=='custom':
        if item.get('mouse_ids') and not mouse_references_match(item, db.query(Mouse).filter(Mouse.id.in_(item['mouse_ids'])).all(), p.strains):
            raise HTTPException(409, '自定义项目中的耳标或档案已变化，请重新核对')
        return
    move_ids=[m.mouse_id for m in data.moves]
    death_ids=[d.mouse_id for d in data.deaths]
    for ids in (move_ids+death_ids, data.mouse_ids or [], [c.litter_id for c in data.litter_counts]):
        if len(ids)!=len(set(ids)):
            raise HTTPException(422,'同一只小鼠或同一窝不能重复登记，请核对分笼、死亡和数量')
    source=cage_use.active_cage(db,item.get('cage_id'))
    if not source or (item.get('strain') and item['strain']!=source.strain):
        raise HTTPException(409,'来源笼已归档或品系已变化，请刷新清单')
    if kind=='feedback':
        if item.get('litter_id') and not litter_reference_matches(item,item_litter(db,item)):
            raise HTTPException(409,'反馈清单关联的整窝已变化，请刷新后核对')
        if item.get('mouse_ids'):
            mice=db.query(Mouse).filter(Mouse.id.in_(item['mouse_ids'])).all()
            if not mouse_references_match(item,mice,[source.strain]):
                raise HTTPException(409,'反馈清单关联的小鼠已变化，请刷新后核对')
        for entry in [*data.deaths,*data.moves]:
            mouse=act.live_mouse(db,entry.mouse_id,user)
            if mouse.strain not in p.strains:
                raise HTTPException(422,'反馈对象必须属于本清单品系')
            if isinstance(entry, MoveInput):
                act.same_strain_cage(db,entry.target_cage_id,mouse.strain,user)
            if not entry.expected or entry.expected!=mouse_snapshot(mouse):
                raise HTTPException(409,'反馈小鼠的耳标、去留或笼位已变化，请刷新后重选')
        return
    if item.get('litter_id'):
        litter=item_litter(db,item)
        require_active_litter(db,litter,user)
        if not litter_reference_matches(item,litter) or litter.strain!=source.strain:
            raise HTTPException(409,'整窝来源、生日或数量变化，请刷新后重新核对')
        if kind=='tail' and litter.tail_excluded:
            raise HTTPException(409,'本窝已暂停剪尾，请先核对并恢复提醒')
        if kind in ('split','cull') and item.get('gender') in ('M','F'):
            if any(x.count and x.gender!=item['gender'] for x in data.parts):
                raise HTTPException(422,'实际处理性别与清单限定不符，请先更正清单')
        before=act.untagged(litter)
        handled=sum(x.count for x in data.parts)
        if kind!='tail' and before is not None and handled+(data.remaining_count or 0)>before:
            raise HTTPException(409,'处理和剩余只数超过未编号数量，请先核对本窝实际总数')
        return
    selected=move_ids if kind=='split' and data.moves else (
        data.mouse_ids if kind!='split' and data.mouse_ids is not None else item.get('mouse_ids',[]))
    if not set(selected)<=set(item.get('mouse_ids',[])):
        raise HTTPException(422,'只能登记清单中列出的小鼠')
    mice=db.query(Mouse).filter(Mouse.id.in_(item.get('mouse_ids',[]))).all()
    if not mouse_references_match(item,mice,[source.strain]):
        raise HTTPException(409,'小鼠已换笼、改号或状态变化，请刷新并重新核对项目')
    if kind=='tail':
        handled=mouse_records.tail_handled_ids(db, selected)
        config=get_config(db)
        if any(not tail_can_plan(m,db.get(MouseProfile,m.id),config,m.id in handled) for m in mice if m.id in selected):
            raise HTTPException(409,'已有剪尾记录或已排除，请刷新后核对')


def chosen_mice(db,item,data,user):
    """Numbered mice in the item that were actually handled (default: all of them)."""
    planned=item.get('mouse_ids',[])
    ids=planned if data.mouse_ids is None else data.mouse_ids
    if not set(ids)<=set(planned):raise HTTPException(422,'只能登记清单中列出的小鼠')
    if not ids:raise HTTPException(422,'请至少选择一只实际处理的小鼠')
    return [act.live_mouse(db,i,user) for i in ids]


def item_litter(db,item):
    l=db.get(Litter,item['litter_id'])
    if not l:raise HTTPException(409,'整窝记录已不存在，请刷新')
    require_litter_not_deleted(db,l.id)
    return l


def complete_cull(db,p,item,data,user,origin,departures):
    kind='安乐死' if item.get('cull_mode','淘汰')=='淘汰' else '带出'
    reason=data.note.strip() or f'按处理清单{item.get("cull_mode","淘汰")}'
    if item.get('litter_id'):
        l=item_litter(db,item);cage=db.get(Cage,l.cage_id) if l.cage_id else None
        handled=sum(x.count for x in data.parts)
        if handled<1:raise HTTPException(422,'请填写实际处理的幼鼠只数')
        before=act.untagged(l)
        remaining=data.remaining_count if data.remaining_count is not None else (None if before is None else before-handled)
        if remaining is None:raise HTTPException(422,'这窝数量未知，请填写处理后剩余的未编号幼鼠只数')
        if remaining<0:raise HTTPException(422,'处理只数超过这窝记录的未编号数量，请填写实际剩余数量')
        act.set_untagged(l,remaining)
        departures.add(l.cage_id)
        sexes='、'.join(f'{GENDERS.get(x.gender,"")}{x.count}只' for x in data.parts if x.count)
        text=f'{data.on_date.isoformat()} {item.get("cull_mode","淘汰")} {l.birth_date} 出生的未编号幼鼠 {handled} 只（{sexes}），剩余 {remaining} 只（{origin}）'
        if cage:act.note(db,user,text,cage=cage,color='red')
        act.log(db,user,'处理清单·'+item.get('cull_mode','淘汰'),[],data.on_date,{'plan':p.id,'litter':l.id,'count':handled,'remaining':remaining,'reason':reason},cage.room if cage else None)
        return [text]
    mice=chosen_mice(db,item,data,user);lines=[]
    for m in mice:
        before=act.retire(db,user,m,kind,data.on_date,reason,origin)
        departures.add(before['cage_id'])
        lines.append(f'{m.mouse_code} → {m.status}')
        act.log(db,user,'小鼠去留',[m.mouse_code],data.on_date,{'before':before,'status':m.status,'reason':reason,'via':kind,'plan':p.id},m.source_room)
    return lines


def complete_tail(db,p,item,data,user,origin):
    if not item.get('litter_id'):
        lines=[]
        mice=chosen_mice(db,item,data,user)
        for m in mice:
            require_tail_date(m.dob,data.on_date)
            prof=db.get(MouseProfile,m.id) or MouseProfile(mouse_id=m.id,responsible='',generation='',gene_results={})
            prof.tail_sampled_at=max(prof.tail_sampled_at or '',data.on_date.isoformat());db.add(prof)
            m.updated_at=dt.datetime.utcnow()
            act.status_event(db,user,m,'剪尾',data.on_date,f'按处理清单剪尾（{origin}）')
            act.note(db,user,f'{data.on_date.isoformat()} 剪尾（{origin}）',mouse=m)
            lines.append(f'{m.mouse_code} 已剪尾')
        act.log(db,user,'剪尾',[m.mouse_code for m in mice],data.on_date,
            {'plan':p.id,'item_key':item['key'],'mouse_ids':[m.id for m in mice]})
        return lines, None
    l=item_litter(db,item);cage=db.get(Cage,l.cage_id) if l.cage_id else None
    if not cage:raise HTTPException(409,'这窝幼鼠已不在笼位中，请先核对笼位')
    act.require_strain_manager(db,l.strain,user)
    require_tail_date(l.birth_date,data.on_date)
    new=[]
    for part in data.parts:
        codes=[c.strip() for c in part.codes]
        if (part.count and not codes) or any(not c or len(c)>64 or re.search(r'\s', c) for c in codes):
            raise HTTPException(422,'请为每只实际剪尾的小鼠填写有效耳标')
        # A suggested count may be stale. Each actual ear identity creates exactly one record.
        new.extend((code,part.gender) for code in codes)
    if not new:raise HTTPException(422,'请填写实际剪尾的小鼠只数和耳标号')
    codes=[c for c,_ in new]
    if len(set(codes))!=len(codes):raise HTTPException(422,'耳标号有重复')
    bad=[c for c in codes if not act.parse_code(c)]
    if bad:raise HTTPException(422,'耳标格式应为字母+数字：'+'、'.join(bad[:5]))
    identities=[act.parse_code(c) for c in codes]
    if len(set(identities))!=len(identities):raise HTTPException(422,'耳标号有重复（同大小写前缀忽略前导零）')
    archive_ancient_dead_tags(db, codes, user=user)
    used={(prefix,number) for prefix,number,_ in historical_tags(db)}
    taken=[c for c,identity in zip(codes,identities) if identity in used]
    if taken:raise HTTPException(409,'以下耳标已被使用：'+'、'.join(taken[:10]))
    notice=reservation_notice(db,codes,current_item_key=item['key'])
    tagged_ids=[]
    for code,gender in new:
        m=Mouse(mouse_code=code,strain=l.strain,gender=gender,dob=l.birth_date,parents=l.parents,cage_id=cage.id,
                status='在笼',source_room=cage.room)
        db.add(m);db.flush()
        tagged_ids.append(m.id)
        act.new_profile(db,m,user,l.generation,data.on_date)
        act.status_event(db,user,m,'剪尾',data.on_date,f'剪尾并打耳标（{origin}）')
        act.note(db,user,f'{data.on_date.isoformat()} 剪尾并打耳标 {code}（{origin}）',mouse=m)
    recount=register_litter_tags(l,len(new),data.remaining_count)
    remaining=recount['remaining']
    sync_operational_litter(db,l,[gender for _,gender in new])
    remember_tags(db,codes)
    reservations = db.query(EarReservation).filter(EarReservation.item_key.in_(suggestion_keys([item['key']]))).all()
    for r in reservations:
        # Record only the actual identities in history. Never bridge skipped labels.
        # The closed suggestion remains readable as originally issued.
        if r.first is None:
            # No range was ever issued; a single actual tag is safe to display.
            actual = [n for code in codes if (parsed := act.parse_code(code)) and parsed[0] == r.prefix
                      for n in [parsed[1]]]
            if len(actual) == 1:
                r.first = actual[0]
        if r.last is None:
            r.last = r.first
        r.closed=True
    if reservations:
        db.flush()
        resolve_chain(db, reservations[0].prefix)
    item['count']=len(new);item['completed_count']=len(new)
    item['litter_counts']=recount
    by_sex = []
    for gender, label in [('M', '雄'), ('F', '雌'), ('未知', '性别未知')]:
        tags = [code for code, sex in new if sex == gender]
        if tags or gender != '未知':
            by_sex.append(f'{label} {len(tags)} 只' + (f'（{"、".join(tags)}）' if tags else ''))
    summary = (f'{data.on_date.isoformat()} {l.birth_date} 出生幼鼠剪尾：' + '，'.join(by_sex)
               + f'；剩余未编号 {remaining} 只（{origin}）')
    act.note(db,user,summary,cage=cage)
    act.log(db,user,'剪尾',codes,data.on_date,
        {'plan':p.id,'item_key':item['key'],'mouse_ids':tagged_ids,'litter':l.id,**recount},cage.room)
    return [summary], notice


def complete_split(db,p,item,data,user,origin,departures):
    source=db.get(Cage,item['cage_id'])
    if item.get('litter_id'):
        l=item_litter(db,item);lines=[]
        if not data.parts:raise HTTPException(422,'请填写分入的目标笼位和只数')
        moved=0
        daughter_litters=[]
        for part in data.parts:
            if part.count<1:continue
            target=act.same_strain_cage(db,part.target_cage_id,l.strain,user)
            cage_use.check_reservation(db,target,p.id,completing=True)
            if source and target.id==source.id:raise HTTPException(422,'目标笼位不能与来源笼相同')
            sex=GENDERS.get(part.gender,'') if part.gender!='未知' else ''
            daughter=Litter(cage_id=target.id,birth_date=l.birth_date,count=part.count,strain=l.strain,parents=l.parents,
                          generation=l.generation,tail_excluded=l.tail_excluded,
                          notes=f'{data.on_date.isoformat()} 由 {source.cage_code if source else "来源笼"} 分入{sex+"性" if sex else ""}未编号幼鼠（{origin}）')
            db.add(daughter)
            daughter_litters.append(daughter)
            target.litter_birth_dates=sorted(set((target.litter_birth_dates or [])+[l.birth_date]))
            text=f'{data.on_date.isoformat()} 分笼：{l.birth_date} 出生的未编号{sex+"性" if sex else ""}幼鼠 {part.count} 只 {source.cage_code if source else ""} → {target.cage_code}（{origin}）'
            act.note(db,user,text,cage=target,color='blue');lines.append(text);moved+=part.count
        if not moved:raise HTTPException(422,'请填写分入的只数')
        before=act.untagged(l)
        remaining=data.remaining_count if data.remaining_count is not None else (None if before is None else before-moved)
        if remaining is None or remaining<0:raise HTTPException(422,'请填写来源笼剩余的未编号幼鼠只数')
        act.set_untagged(l,remaining)
        departures.add(l.cage_id)
        if source:act.note(db,user,'；'.join(lines)+f'；来源笼剩余 {remaining} 只',cage=source,color='blue')
        db.flush()
        act.log(db,user,'分笼',[],data.on_date,
            {'plan':p.id,'litter':l.id,'target_litter_ids':[daughter.id for daughter in daughter_litters],
             'moved':moved,'remaining':remaining})
        return lines
    if 'moves' in data.model_fields_set and not data.moves:
        raise HTTPException(422,'请至少选择一只实际移笼的小鼠')
    moves=data.moves or [MoveInput(mouse_id=i,target_cage_id=item['target_cage_id']) for i in item.get('mouse_ids',[])]
    if not set(x.mouse_id for x in moves)<=set(item.get('mouse_ids',[])):raise HTTPException(422,'只能登记清单中列出的小鼠')
    return apply_moves(db,user,moves,data.on_date,origin,p,departures)


def apply_moves(db,user,moves,on_date,origin,p,departures):
    lines=[]
    for x in moves:
        m=act.live_mouse(db,x.mouse_id,user);target=cage_use.active_cage(db,x.target_cage_id)
        if not target:raise HTTPException(422,'目标笼位不存在')
        cage_use.check_reservation(db,target,p.id,completing=True)
        src=m.cage
        if src and src.id==target.id:raise HTTPException(422,'目标笼位不能与当前笼位相同')
        act.move(db,user,m,target,on_date,origin)
        if src:departures.add(src.id)
        lines.append(f'{m.mouse_code}：{src.cage_code if src else "未入笼"} → {target.cage_code}')
        act.log(db,user,'分笼',[m.mouse_code],on_date,{'plan':p.id,'to':target.cage_code},src.room if src else None,target.room)
    return lines


def complete_feedback(db,p,item,data,user,origin,departures,active_items=None):
    lines=[]
    for b in data.births:
        cage=cage_use.active_cage(db,b.cage_id)
        if not cage or cage.strain not in p.strains:raise HTTPException(422,'新生记录的笼位须属于本清单品系')
        act.require_strain_manager(db,cage.strain,user)
        if b.birth_date>today():raise HTTPException(422,'出生日期不能晚于今天')
        if not cage_use.occupied(db,cage.id):
            cage_use.check_reservation(db,cage)
        note=f'{data.on_date.isoformat()} 反馈发现新生（{origin}）'
        if b.notes.strip():note+='\n'+b.notes.strip()
        register_litter(db,cage,b,note)
        text=f'{data.on_date.isoformat()} 发现新生：{b.birth_date.isoformat()} 出生 {b.count or "若干"} 只（{origin}）'
        act.note(db,user,text,cage=cage,color='purple');lines.append(f'{cage.cage_code} {text}')
    for d in data.deaths:
        m=act.live_mouse(db,d.mouse_id,user)
        if d.on_date>today():raise HTTPException(422,'死亡日期不能晚于今天')
        before=act.retire(db,user,m,'死亡',d.on_date,d.reason.strip(),origin)
        departures.add(before['cage_id'])
        act.log(db,user,'小鼠去留',[m.mouse_code],d.on_date,{'before':before,'status':'死亡','reason':d.reason.strip(),'via':'反馈','plan':p.id},m.source_room)
        lines.append(f'{m.mouse_code} 意外死亡（{d.on_date.isoformat()}）：{d.reason.strip()}')
    for c in data.litter_counts:
        l=db.get(Litter,c.litter_id)
        if not l or l.strain not in p.strains:raise HTTPException(422,'整窝记录不属于本清单品系')
        cage=require_active_litter(db,l,user)
        if c.expected!=litter_snapshot(l):
            raise HTTPException(409,'整窝来源、生日或数量已变化，请刷新再核对')
        before=act.untagged(l);act.set_untagged(l,c.remaining)
        if before is None or before>c.remaining:departures.add(l.cage_id)
        sync_litter_reservations(db,l,c.remaining,p,active_items)
        text=f'{data.on_date.isoformat()} 核对 {l.birth_date} 出生的未编号幼鼠：{"若干" if before is None else before} → {c.remaining} 只（{origin}）'
        if cage:act.note(db,user,text,cage=cage,color='orange')
        lines.append((cage.cage_code+' ' if cage else '')+text)
    if data.moves:lines+=apply_moves(db,user,data.moves,data.on_date,origin+' · 临时分笼',p,departures)
    cage=db.get(Cage,item['cage_id'])
    if data.note.strip() and cage:act.note(db,user,f'{data.on_date.isoformat()} 反馈：{data.note.strip()}（{origin}）',cage=cage,color='blue')
    if not lines and not data.note.strip():raise HTTPException(422,'请填写反馈内容或登记具体变化')
    return lines


def complete_custom(db,p,item,data,user,origin):
    text=data.note.strip()
    ids=item.get('mouse_ids',[]) if data.mouse_ids is None else data.mouse_ids
    if not set(ids)<=set(item.get('mouse_ids',[])):raise HTTPException(422,'只能登记清单中的小鼠')
    codes=[]
    if ids:
        mice=db.query(Mouse).filter(Mouse.id.in_(ids)).all()
        if len(mice)!=len(set(ids)):raise HTTPException(409,'小鼠档案已变化，请刷新后重试')
        for mouse in mice:
            require_strain_manager(db,mouse.strain,user)
            codes.append(mouse.mouse_code)
    act.log(db,user,'自定义处理',codes,data.on_date,{'plan':p.id,'instruction':item['text'],'result':text})
    return [text] if text else []


def breeding_before_completion(db, item, data):
    kind = item['kind']
    if kind == 'feedback':
        return capture_moves(db, [*{move.mouse_id for move in data.moves}, *{death.mouse_id for death in data.deaths}],
                             [move.target_cage_id for move in data.moves])
    if item.get('litter_id'):
        return {}
    if kind == 'split':
        if data.moves:
            return capture_moves(db, [move.mouse_id for move in data.moves], [move.target_cage_id for move in data.moves])
        return capture_moves(db, item.get('mouse_ids', []), [item.get('target_cage_id')])
    if kind == 'cull':
        return capture_moves(db, item.get('mouse_ids', []) if data.mouse_ids is None else data.mouse_ids)
    return {}


@router.post('/work-plans/{plan_id}/items/{key}/complete')
def complete_item(plan_id:int,key:str,data:CompleteInput,db:Session=Depends(get_db),user=Depends(editor)):
    begin_write(db)
    p=db.get(WorkPlan,plan_id)
    if not p or (p.status_data or {}).get('deleted_at'):raise HTTPException(404,'清单不存在或已删除')
    if execution_record(p):raise HTTPException(409,'此清单已确认完成并归档')
    if p.version!=data.version:raise HTTPException(409,'清单已被更新，请刷新后重试')
    items=copy.deepcopy(p.items);item=next((i for i in items if i['key']==key),None)
    if not item:raise HTTPException(404,'项目不存在')
    cage=db.get(Cage,item['cage_id']) if item.get('cage_id') else None
    require_strain_manager(db,item.get('strain') or (cage.strain if cage else ''),user)
    if cage:require_strain_manager(db,cage.strain,user)
    if item_recorded(item):raise HTTPException(409,'该项目已登记结果，请刷新清单')
    if data.on_date>today():raise HTTPException(422,'处理日期不能晚于今天')
    now=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')
    departures=set()
    if data.state=='not_done':
        item['result']={'state':'not_done','on_date':data.on_date.isoformat(),'note':data.note.strip(),'by':user.username,'at':now,'summary':[]}
        if item['kind']=='tail':
            close_ear_reservations(db, [key])
    else:
        origin=f'处理清单 {p.scheduled_on} #{p.id}'
        notice=None
        validate_completion(db,p,item,data,user)
        breeding_before = breeding_before_completion(db, item, data)
        if item['kind']=='feedback':
            summary=complete_feedback(db,p,item,data,user,origin,departures,active_items=items)
        elif item['kind'] in ('cull','split'):
            handler=complete_cull if item['kind']=='cull' else complete_split
            summary=handler(db,p,item,data,user,origin,departures)
        elif item['kind']=='tail':
            summary,notice=complete_tail(db,p,item,data,user,origin)
        else:
            summary=complete_custom(db,p,item,data,user,origin)
        summary.extend(reconcile(db, breeding_before, user, data.on_date, data.breeding_review))
        if cage:item['building_id']=cage_building(cage)
        item['result']={'state':'done','on_date':data.on_date.isoformat(),'note':data.note.strip(),'by':user.username,'at':now,'summary':summary}
        if notice:item['result']['ear_tag_notice']=notice
        if item.get('litter_id') and item['kind'] in ('split','cull','tail'):
            litter=item_litter(db,item)
            sync_litter_reservations(db,litter,act.untagged(litter),p,items,
                                     sync_history=item['kind']!='tail',preserve_total=True)
    p.items=items;p.version+=1
    cage_use.after_departures(db,departures,user,data.on_date)
    if item['kind']=='split':
        cage_use.after_reservations_removed(db,[item.get('target_cage_id')],user)
    status=copy.deepcopy(p.status_data or {})
    status['execution_review']=True
    if items and all((i.get('result') or {}).get('state')=='done' for i in items) and not status.get('processing',{}).get('at'):
        event={'kind':'processing','at':now,'note':'全部项目已逐项登记完成','by':user.username,'recorded_at':now}
        status['processing']=event;status['events']=[*status.get('events',[]),event]
    p.status_data=status
    db.commit();return plan_view(p,db,user)
