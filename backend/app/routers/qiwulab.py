"""QiWuLab workspaces: compact colony, physical racks, and gel-backed genotyping."""
import copy
import csv
import datetime as dt
import io
import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import or_, func
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.exc import IntegrityError

from backend.app.services.lab_time import lab_today
from backend.app.auth import require_auth, require_admin
from backend.app.auth_database import get_auth_db
from backend.app.database import get_db, DATA_DIR
from backend.app.models.models import Mouse, Cage, Room, User, GenotypeRecord, TransferLog
from backend.app.models.qiwulab import (LabConfig, MouseProfile, Rack, CageProfile, CageRelease, Litter,
                                      MouseProcedure, GenotypingBatch, GenotypingImage, MouseStatusEvent, MouseMark, ColonyNote,
                                      EmergencyCage, EmergencyTest)
from backend.app.services.colony_access import strain_teams, require_strain_manager, owned_strains, require_download_strain
from backend.app.services import cage_use, ear_change, ear_identity, genotyping_selection, mouse_records, mouse_table_filters
from backend.app.services.gel_annotations import GelAnnotation, annotated_svg
from backend.app.services.ear_tags import parse_identity, historical_tags, remember_tags, reservation_notice, archive_ancient_dead_tags
from backend.app.services.breeding import enrich_breeding, parent_retirements, record_parent_retirement, sync_operational_litter
from backend.app.services.breeding_transitions import BreedingReview, cage_phase_key, capture, capture_moves, end_use, phase_label, reconcile
from backend.app.services.work_buildings import cage_building
from backend.app.services.litter_registration import litter_defaults, register_litter

router = APIRouter(prefix='/api/qiwulab', tags=['QiWuLab'])
KINDS = ['繁育笼', '同性笼', '混合笼', '特殊喂食', '特殊处理']
ROOMS = ['饲养区', '观察区']
UNCERTAIN = {'', '?', '？', '/', '-', '待测', '待鉴定', '待检验', '未鉴定', '未检', '未检测', '未测', '未知'}


def room_names(db):
    """Fixed rooms plus rooms added later (e.g. by an emergency transfer)."""
    row = db.get(LabConfig, 'extra_rooms')
    return ROOMS + [r for r in (row.value if row else []) if r not in ROOMS]


def add_room(db, name):
    name = name.strip()
    if name in room_names(db): return name
    row = db.get(LabConfig, 'extra_rooms')
    if row: row.value = [*row.value, name]
    else: db.add(LabConfig(key='extra_rooms', value=[name]))
    if not db.query(Room).filter_by(name=name).first(): db.add(Room(name=name, category=None))
    return name


def today():
    return lab_today()


def editor(user: User = Depends(require_auth)):
    if user.role not in ('admin', 'researcher'):
        raise HTTPException(403, '需要管理员或品系负责人账号')
    return user


def age_days(dob):
    try:
        return max(0, (today() - dt.date.fromisoformat(dob)).days)
    except (TypeError, ValueError):
        return None


def profile(db, mouse):
    p = db.get(MouseProfile, mouse.id)
    if p is None:
        p = MouseProfile(mouse_id=mouse.id, responsible='', generation='', gene_results={})
        db.add(p)
        db.flush()
    return p


def manages_strain(db, strain, user):
    return user.role in ('admin', 'researcher') and user.username in strain_teams(db).get(strain, [])


def check_mouse_write(db, mouse, user):
    require_strain_manager(db, mouse.strain, user)
    ear_identity.require_identified(db, [mouse.id])
    p = profile(db, mouse)
    return p


def get_config(db):
    row = db.get(LabConfig, 'settings')
    return row.value if row else {'tail_age_days': 21, 'strain_genes': {}}


def has_result(value):
    value = str(value or '').strip()
    return value not in UNCERTAIN and '?' not in value and '？' not in value and '未检' not in value


def tail_can_plan(mouse, p, config, handled=False):
    """Eligibility for manual scheduling, independent of the reminder age."""
    genes = config.get('strain_genes', {}).get(mouse.strain, [])
    results = p.gene_results or {} if p else {}
    legacy = [mouse.genotype_1, mouse.genotype_2]
    completed = all(has_result(results.get(g)) for g in genes) if genes else any(has_result(v) for v in legacy)
    # Partial actual results are evidence of prior testing. NG/inferred values
    # alone are not sampling evidence; retain the existing fully specified rule.
    tested = any(has_result(v) and not re.search(r'\bNG\b', str(v), re.I) for v in [*results.values(), *legacy])
    return mouse.status not in ('死亡','下落不明','出笼') and not (completed or tested or handled) and not (p and (p.tail_excluded or p.tail_sampled_at))


def tail_pending(mouse, p, config, handled=False):
    age = age_days(mouse.dob)
    return age is not None and age >= config['tail_age_days'] and tail_can_plan(mouse,p,config,handled)


def initialize_qiwulab(db):
    """One-time, additive migration. Never invent rack positions or ear tags."""
    if db.get(LabConfig, 'initialized'):
        configure_initial_racks(db)
        return
    db.add(LabConfig(key='settings', value={'tail_age_days': 21, 'strain_genes': {}}))
    for room in ROOMS:
        if not db.query(Room).filter_by(name=room).first():
            db.add(Room(name=room, category=None))
    for name in ['A 架', 'B 架']:
        db.add(Rack(room='饲养区', name=name, rows=9, columns=8))
    for m in db.query(Mouse).all():
        notes = m.notes or ''
        generation = re.search(r'^C generations[：:]\s*(.*)$', notes, re.M)
        genes = {}  # Marker names must be configured explicitly.
        db.add(MouseProfile(mouse_id=m.id, generation=generation.group(1).strip() if generation else '',
                            gene_results=genes, responsible=''))
    for cage in db.query(Cage).all():
        db.add(CageProfile(cage_id=cage.id, kind='繁育笼' if cage.gender in ('M/F', '混合') else '同性笼'))
        match = re.search(r'未编号幼鼠：(\d+)只，出生日期 (\d{4}-\d{2}-\d{2})', cage.notes or '')
        if match:
            father = re.search(r'^H Father：([^\n]+)', cage.notes or '', re.M)
            mother = re.search(r'^I Mother：([^\n]+)', cage.notes or '', re.M)
            gen = re.search(r'^C generations：([^\n]+)', cage.notes or '', re.M)
            db.add(Litter(cage_id=cage.id, birth_date=match.group(2), count=int(match.group(1)),
                           strain=cage.strain, parents=f'父本: {father.group(1) if father else ""}; 母本: {mother.group(1) if mother else ""}',
                           generation=gen.group(1) if gen else '', notes='由已核对的 Excel 整窝记录迁入，未生成虚构耳标。'))
    db.add(LabConfig(key='initialized', value=True))
    db.commit()
    configure_initial_racks(db)


def configure_initial_racks(db):
    """Apply the confirmed physical dimensions once; never move occupied cages."""
    key = 'rack-layout-9x8-v1'
    if db.get(LabConfig, key): return
    for rack in db.query(Rack).filter(Rack.room == '饲养区', Rack.name.in_(['A 架', 'B 架'])):
        if not rack.rows and not rack.columns and not db.query(CageProfile).filter_by(rack_id=rack.id).count():
            rack.rows, rack.columns = 9, 8
    db.add(LabConfig(key=key, value=True))
    db.commit()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Settings(StrictModel):
    tail_age_days: int = Field(21, ge=1, le=180)
    strain_genes: dict[str, list[str]] = Field(default_factory=dict)


class StrainTeamInput(StrictModel):
    strain: str = Field(min_length=1, max_length=128)
    managers: list[str] = Field(max_length=100)
    expected_managers: list[str] = Field(max_length=100)


@router.put('/strain-managers')
def update_strain_team(data: StrainTeamInput, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_admin)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    if len(set(data.managers)) != len(data.managers): raise HTTPException(422, '负责人不可重复')
    teams = copy.deepcopy(strain_teams(db))
    previous = teams.get(data.strain, [])
    if sorted(previous) != sorted(data.expected_managers): raise HTTPException(409, '共同管理名单已变化，请刷新后重试')
    for name in data.managers:
        target = auth_db.query(User).filter_by(username=name).first()
        if not target or not target.is_active or target.role not in ('admin', 'researcher'):
            raise HTTPException(422, '共同管理人须为启用的品系负责人或管理员')
    if data.managers: teams[data.strain] = sorted(data.managers)
    else: teams.pop(data.strain, None)
    row = db.get(LabConfig, 'strain-managers')
    if row: row.value = teams
    else: db.add(LabConfig(key='strain-managers', value=teams))
    db.add(TransferLog(action_type='品系共同管理', mouse_codes='', mouse_count=0, operator=user.username,
        date=today().isoformat(), status='已完成', notes=json.dumps({'strain':data.strain,'before':previous,'after':data.managers},ensure_ascii=False)))
    db.commit()
    return {'strain':data.strain,'managers':teams.get(data.strain,[])}


class HandoffInput(StrictModel):
    source_username: str = Field('', max_length=64)
    target_username: str = Field(min_length=1, max_length=64)
    strains: list[str] = Field(min_length=1, max_length=100)
    include_drafts: bool = True


class HandoffApply(HandoffInput):
    preview_token: str = Field(min_length=64, max_length=64)


def handoff_plan(data, db, auth_db):
    if data.source_username == data.target_username:
        raise HTTPException(422, '交出人与接收人不能相同')
    if data.source_username and not auth_db.query(User).filter_by(username=data.source_username).first():
        raise HTTPException(422, '交出账号不存在')
    target = auth_db.query(User).filter_by(username=data.target_username).first()
    if not target or not target.is_active or target.role not in ('admin', 'researcher'):
        raise HTTPException(422, '接收人须为启用的品系负责人或管理员')
    if any(not s.strip() for s in data.strains) or len(set(data.strains)) != len(data.strains):
        raise HTTPException(422, '请选择不重复的品系')
    query = db.query(Mouse, MouseProfile).outerjoin(MouseProfile, Mouse.id == MouseProfile.mouse_id).filter(Mouse.strain.in_(data.strains))
    if data.source_username:
        query = query.filter(MouseProfile.responsible == data.source_username)
    else:
        query = query.filter(or_(MouseProfile.mouse_id.is_(None), MouseProfile.responsible.is_(None), MouseProfile.responsible == ''))
    rows = query.order_by(Mouse.id).all()
    drafts = []
    if data.include_drafts and data.source_username:
        drafts = [b for b in db.query(GenotypingBatch).filter(GenotypingBatch.owner == data.source_username,
                  GenotypingBatch.strain.in_(data.strains)).order_by(GenotypingBatch.id) if not b.data.get('committed')]
    teams = strain_teams(db)
    affected = {m.strain for m, p in rows} | {b.strain for b in drafts}
    team_changes = [{'strain':s, 'before':teams.get(s, []), 'after':sorted((set(teams.get(s, [])) - {data.source_username}) | {data.target_username})}
                    for s in sorted(data.strains)
                    if data.source_username in teams.get(s, []) or (s in affected and data.target_username not in teams.get(s, []))]
    material = {'source':data.source_username, 'target':data.target_username, 'target_role':target.role,
                'team_changes':team_changes,
                'strains':sorted(data.strains), 'include_drafts':data.include_drafts,
                'mice':[(m.id, m.mouse_code, m.strain, m.status, p.responsible if p else '') for m,p in rows],
                'drafts':[(b.id,b.owner,b.version) for b in drafts]}
    token = hashlib.sha256(json.dumps(material, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
    preview = {'mouse_count':len(rows), 'alive_count':sum(m.status != '死亡' for m,p in rows),
               'dead_count':sum(m.status == '死亡' for m,p in rows), 'draft_count':len(drafts),
               'mouse_examples':[m.mouse_code for m,p in rows[:20]],
               'drafts':[{'id':b.id,'title':b.title} for b in drafts], 'team_changes':team_changes, 'preview_token':token}
    return rows, drafts, preview


@router.post('/responsibility/preview')
def preview_handoff(data: HandoffInput, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_admin)):
    return handoff_plan(data, db, auth_db)[2]


@router.post('/responsibility/transfer')
def transfer_responsibility(data: HandoffApply, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_admin)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    rows, drafts, preview = handoff_plan(data, db, auth_db)
    if data.preview_token != preview['preview_token']:
        raise HTTPException(409, '负责记录或接收人权限已变化，请重新预览交接')
    if not rows and not drafts and not preview['team_changes']: raise HTTPException(422, '当前选择范围没有可交接记录')
    if preview['team_changes']:
        teams = copy.deepcopy(strain_teams(db))
        for change in preview['team_changes']: teams[change['strain']] = change['after']
        team_config = db.get(LabConfig,'strain-managers')
        if not team_config:
            team_config = LabConfig(key='strain-managers')
            db.add(team_config)
        team_config.value = teams
    for mouse, p in rows:
        if p is None: p = profile(db, mouse)
        p.responsible = data.target_username
        mouse.updated_at = dt.datetime.utcnow()
    retired = set()
    for batch in drafts:
        batch.owner = data.target_username
        batch.version += 1
        retired.update(write_batch_files(batch, db))
    db.add(TransferLog(action_type='负责人交接', mouse_codes=', '.join(m.mouse_code for m,p in rows),
                      mouse_count=len(rows), operator=user.username, date=today().isoformat(), status='已完成',
                      notes=json.dumps({'source':data.source_username or '未分配', 'target':data.target_username,
                                        'strains':data.strains, 'mouse_ids':[m.id for m,p in rows],
                                        'draft_ids':[b.id for b in drafts],
                                        'team_changes':preview['team_changes'],
                                        'history':'已归档鉴定、原操作人及历史处理记录保持不变'}, ensure_ascii=False)))
    db.commit()
    pending = cleanup_files(retired)
    return {**preview, 'message':'负责记录已交接', 'file_cleanup_pending':pending}


def recent_custom_statuses(db, user, strains):
    """Only this editor's previous entries on mice they can still manage."""
    if user.role != 'admin' and not strains:
        return []
    event = MouseStatusEvent
    query = db.query(event.kind).join(Mouse, Mouse.id == event.mouse_id).filter(
        event.source == 'manual', event.author == user.username,
        event.kind.notin_(mouse_records.STATUS_KINDS), event.kind != '')
    if user.role != 'admin':
        query = query.filter(Mouse.strain.in_(strains))
    return [kind for kind, in query.group_by(event.kind).order_by(func.max(event.id).desc()).limit(8)]


@router.get('/options')
def options(db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_auth)):
    my_strains = owned_strains(db, user)
    return {'settings': get_config(db), 'rooms': room_names(db), 'room_capacity': {},
            'strains': sorted({x[0] for x in db.query(Mouse.strain).filter(Mouse.strain != '').distinct()}
                              | {x[0] for x in db.query(Cage.strain).filter(Cage.strain != '', cage_use.active_cage_filter()).distinct()}
                              | set(strain_teams(db))),
            'strain_managers': strain_teams(db),
            'my_strains': my_strains, 'recent_status_kinds': recent_custom_statuses(db, user, my_strains),
            'people': [{'username': u.username, 'name': u.display_name or u.username} for u in auth_db.query(User).filter(User.is_active == True, User.role.in_(['admin', 'researcher'])).all()],
            'kinds': KINDS, 'status_kinds': mouse_records.STATUS_KINDS, 'note_colors': mouse_records.NOTE_COLORS,
            'mark_presets': mark_presets(db), 'mark_palette': mark_palette(db),
            'mark_labels': sorted({r[0] for r in db.query(MouseMark.label).filter(MouseMark.removed_at.is_(None))})}


@router.put('/settings')
def save_settings(data: Settings, db: Session = Depends(get_db), user=Depends(require_admin)):
    for strain, genes in data.strain_genes.items():
        if not strain.strip() or len(strain) > 128 or not genes or len(genes) > 20 or len(set(genes)) != len(genes) or any(not g.strip() or len(g) > 64 for g in genes):
            raise HTTPException(422, '每个品系配置1～20个不重复的基因名称')
    row = db.get(LabConfig, 'settings')
    row.value = data.model_dump()
    db.commit()
    return row.value


def cage_type_info(cage, cp=None, live_mice=None):
    """Classify a cage for list filtering and rack coloring: breeding(yellow), male(blue), female(pink), mixed(white)."""
    if not cage:
        return '', 'unknown'
    kind = cp.kind if cp else '同性笼'
    if kind == '繁育笼':
        return '繁育笼', 'breeding'
    if kind == '混合笼':
        return '混合笼', 'mixed'
    live = list(live_mice or [])
    sexes = {m.gender for m in live if getattr(m, 'gender', None) in ('M', 'F')}
    if sexes == {'M'}:
        return '雄性笼', 'male'
    if sexes == {'F'}:
        return '雌性笼', 'female'
    if {'M', 'F'} <= sexes:
        # Mother(s) with unsplit young offspring (<42d) and no adult male (>=42d): classify as female cage.
        male_ages = [age_days(m.dob) for m in live if m.gender == 'M']
        adult_female = any(m.gender == 'F' and (age_days(m.dob) or 0) >= 42 for m in live)
        if adult_female and all(age is not None and age < 42 for age in male_ages):
            return '雌性笼', 'female'
        return '混合笼', 'mixed'
    norm_gender = 'M/F' if cage.gender == '混合' else cage.gender
    if norm_gender == 'M':
        return '雄性笼', 'male'
    if norm_gender == 'F':
        return '雌性笼', 'female'
    if norm_gender == 'M/F':
        return '混合笼', 'mixed'
    return '未定性笼', 'unknown'


def mouse_view(m, p, config, tail_handled=False, cage_profile=None, cage_live_mice=None):
    age = age_days(m.dob)
    can_plan_tail = tail_can_plan(m,p,config,tail_handled)
    cage_type_label, cage_color_kind = cage_type_info(m.cage, cage_profile, cage_live_mice) if m.cage else ('', 'unknown')
    return {'id': m.id, 'mouse_code': m.mouse_code, 'strain': m.strain, 'gender': m.gender,
            'dob': m.dob, 'age_days': age, 'age_weeks': round(age / 7, 1) if age is not None else None,
            'parents': m.parents, 'status': m.status, 'cage_id': m.cage_id,
            'cage_code': m.cage.cage_code if m.cage else '', 'room': m.cage.room if m.cage else m.source_room,
            'cage_type_label': cage_type_label, 'cage_color_kind': cage_color_kind,
            'generation': p.generation if p else '', 'responsible': p.responsible if p else '',
            'gene_results': p.gene_results if p else {}, 'genotype_1': m.genotype_1, 'genotype_2': m.genotype_2,
            'tail_sampled_at': p.tail_sampled_at if p else None, 'tail_excluded': p.tail_excluded if p else False,
            'tail_can_plan': can_plan_tail, 'tail_pending': can_plan_tail and age is not None and age >= config['tail_age_days'],
            'purpose': m.claim_purpose, 'notes': m.notes,
            'updated_at': m.updated_at.isoformat() if m.updated_at else None}


class MouseListQuery(BaseModel):
    lifecycle: Literal['alive','dead','all','missing','departed','removed'] = 'alive'
    scope: Optional[Literal['mine','all']] = None
    strain: str = ''
    cage_id: Optional[int] = None
    responsible: str = ''
    keyword: str = ''
    transfer_search: str = Field('', max_length=128)
    gender: str = ''
    min_days: Optional[int] = Field(None,ge=0)
    max_days: Optional[int] = Field(None,ge=0)
    newborn: bool = False
    pending: bool = False
    sort: Literal['housing','code','code_desc','dob_desc','dob','recent'] = 'housing'
    mark: str = ''
    mating_from: Optional[dt.date] = None
    mating_to: Optional[dt.date] = None
    has_litters: bool = False
    litter_keyword: str = ''
    page: int = Field(1,ge=1)
    page_size: int = Field(50,ge=1,le=500)


class MouseColumnOptions(StrictModel):
    key: str
    search: str = Field('',max_length=500)
    offset: int = Field(0,ge=0)


class MouseTableQuery(MouseListQuery):
    column_filters: dict[str,list[str | None]] = Field(default_factory=dict)
    column_options: Optional[MouseColumnOptions] = None


def mouse_query(db, user, q):
    min_days,max_days = q.min_days,q.max_days
    if min_days is not None and max_days is not None and min_days > max_days:
        raise HTTPException(422, '日龄起始不能大于结束')
    query = db.query(Mouse)
    if q.scope == 'mine' or (q.scope is None and user.role == 'researcher'):
        query = query.filter(Mouse.strain.in_(owned_strains(db, user)))
    lifecycle = q.lifecycle
    if lifecycle == 'alive': query = query.filter(func.coalesce(Mouse.status, '').notin_(cage_use.ABSENT))
    if lifecycle == 'dead': query = query.filter(Mouse.status == '死亡')
    if lifecycle == 'missing': query = query.filter(Mouse.status == '下落不明')
    if lifecycle == 'departed': query = query.filter(Mouse.status.in_(['出笼', '死亡']))
    if lifecycle == 'removed': query = query.filter(Mouse.status == '出笼')
    if q.strain: query = query.filter(Mouse.strain == q.strain)
    if q.cage_id is not None: query = query.filter(Mouse.cage_id == q.cage_id)
    if q.gender: query = query.filter(Mouse.gender == q.gender)
    if q.transfer_search.strip():
        term = q.transfer_search.strip()
        query = query.filter(or_(Mouse.mouse_code.icontains(term, autoescape=True),
                                 Mouse.id.in_(ear_identity.lookup_ids(db, term)),
                                 Mouse.cage.has(Cage.cage_code.icontains(term, autoescape=True))))
    if q.keyword:
        like = f'%{q.keyword.strip()}%'
        query = query.filter(or_(Mouse.mouse_code.ilike(like), Mouse.id.in_(ear_identity.lookup_ids(db, q.keyword)),
                                 Mouse.notes.ilike(like), Mouse.parents.ilike(like)))
    if q.mark:
        marked = db.query(MouseMark.mouse_id).filter(MouseMark.removed_at.is_(None))
        if q.mark != '__any__': marked = marked.filter(MouseMark.label == q.mark)
        query = query.filter(Mouse.id.in_(marked))
    return query


def quick_mouse_page(db, user, q, config):
    """Use lightweight keys for the complete sort; load detailed profiles for one page only."""
    if (q.pending or q.responsible or q.newborn or q.min_days is not None or q.max_days is not None
            or q.mating_from or q.mating_to or q.has_litters or q.litter_keyword.strip()):
        return None
    query = mouse_query(db, user, q)
    keys = (query.with_entities(Mouse.id, Mouse.mouse_code, Mouse.cage_id, Mouse.gender, Mouse.dob, Mouse.strain,
                                Mouse.status, Mouse.genotype_1, Mouse.genotype_2, MouseProfile.gene_results, Cage.cage_code)
            .outerjoin(MouseProfile, MouseProfile.mouse_id == Mouse.id).outerjoin(Cage, Cage.id == Mouse.cage_id)
            .order_by(Mouse.id.desc()))
    rows = []
    for key in keys:
        values = dict(key._mapping)
        values['age_days'] = age_days(key.dob)
        rows.append(values)
    names = mouse_table_filters.gene_columns(rows, config.get('strain_genes', {}), q.strain)
    rows.sort(key=sort_key(db, q.sort), reverse=(q.sort == 'code_desc'))
    ids = [r['id'] for r in rows[(q.page-1)*q.page_size:q.page*q.page_size]]
    if not ids:
        return {'total': len(rows), 'items': [], 'gene_columns': names}
    items = matching_mouse_rows(db, user, q, config, page_ids=ids)
    by_id = {r['id']: r for r in items}
    items = [by_id[i] for i in ids if i in by_id]
    attach_current_status(db, items)
    attach_latest_notes(db, items)
    marks = active_marks(db, ids)
    for r in items:
        r['marks'] = marks.get(r['id'], [])
    return {'total': len(rows), 'items': items, 'gene_columns': names}


def matching_mouse_rows(db, user, q, config, with_breeding=True, *, page_ids=None):
    min_days, max_days = q.min_days, q.max_days
    query = mouse_query(db, user, q).options(selectinload(Mouse.cage))
    if page_ids is not None:
        query = query.filter(Mouse.id.in_(page_ids))
    mice_list = query.order_by(Mouse.id.desc()).all()
    mouse_ids = [m.id for m in mice_list]
    profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_(mouse_ids)).all()} if mouse_ids else {}
    cage_ids = {m.cage_id for m in mice_list if m.cage_id is not None}
    cage_profiles = {cp.cage_id: cp for cp in db.query(CageProfile).filter(CageProfile.cage_id.in_(cage_ids)).all()} if cage_ids else {}
    live_by_cage = {}
    if cage_ids:
        for resident in db.query(Mouse.cage_id, Mouse.gender, Mouse.dob).filter(
                Mouse.cage_id.in_(cage_ids), func.coalesce(Mouse.status, '').notin_(cage_use.ABSENT)):
            live_by_cage.setdefault(resident.cage_id, []).append(resident)
    teams = strain_teams(db)
    rows = []
    handled = mouse_records.tail_handled_ids(db, mouse_ids) if mouse_ids else set()
    for m in mice_list:
        p = profiles.get(m.id)
        age = age_days(m.dob)
        if q.responsible and (not p or p.responsible != q.responsible) and q.responsible not in teams.get(m.strain, []): continue
        if min_days is not None and (age is None or age < min_days): continue
        if max_days is not None and (age is None or age > max_days): continue
        if q.newborn and (age is None or age >= 21): continue
        if q.pending and not tail_pending(m, p, config, m.id in handled): continue
        rows.append(mouse_view(m, p, config, m.id in handled, cage_profiles.get(m.cage_id), live_by_cage.get(m.cage_id)))
    ear_identity.add_labels(db, rows)
    if with_breeding:
        enrich_breeding(db, rows)
    if q.mating_from: rows = [r for r in rows if r.get('mating_date') and r['mating_date'] >= q.mating_from.isoformat()]
    if q.mating_to: rows = [r for r in rows if r.get('mating_date') and r['mating_date'] <= q.mating_to.isoformat()]
    if q.has_litters: rows = [r for r in rows if r.get('breeding_litters')]
    if q.litter_keyword.strip(): rows = [r for r in rows if q.litter_keyword.strip() in json.dumps(r.get('breeding_litters', []), ensure_ascii=False)]
    return rows


def attach_current_status(db, rows):
    statuses = mouse_records.current_statuses(db, [r['id'] for r in rows])
    for r in rows:
        r['current_status'] = mouse_records.current_status_view(statuses.get(r['id']), r['status'])


def attach_latest_notes(db, rows):
    ids = [r['id'] for r in rows]
    notes = mouse_records.latest_notes(db, ids)
    retirements = parent_retirements(db, (r['cage_id'] for r in rows if r['cage_id']), ids)
    by_cage, by_mouse = {}, {}
    for event in retirements:
        by_cage.setdefault(event['cage_id'], []).append(event)
        by_mouse.setdefault(event['mouse_id'], []).append(event)
    for r in rows:
        r['latest_note'] = notes.get(r['id'])
        r['parent_retirements'] = by_cage.get(r['cage_id'], []) if r['cage_id'] else by_mouse.get(r['id'], [])


def mouse_page(db, rows, q, attached=()):
    rows.sort(key=sort_key(db, q.sort), reverse=(q.sort == 'code_desc'))
    items = rows[(q.page-1)*q.page_size:q.page*q.page_size]
    ids = [r['id'] for r in items]
    if 'current_status' not in attached:
        attach_current_status(db, items)
    if 'notes' not in attached:
        attach_latest_notes(db, items)
    marks = active_marks(db, ids)
    for r in items:
        r['marks'] = marks.get(r['id'], [])
    return {'total': len(rows), 'items': items}


@router.get('/mice')
def mice(q: Annotated[MouseListQuery,Query()],db: Session = Depends(get_db),user=Depends(require_auth)):
    config = get_config(db)
    fast = quick_mouse_page(db, user, q, config)
    if fast is not None:
        fast.pop('gene_columns')
        return fast
    rows = matching_mouse_rows(db,user,q,config)
    return mouse_page(db,rows,q)


@router.post('/mice/table')
def mice_table(q: MouseTableQuery,db: Session = Depends(get_db),auth_db: Session = Depends(get_auth_db),user=Depends(require_auth)):
    option = q.column_options
    selected = {key:values for key,values in q.column_filters.items() if values}
    keys = set(selected) | ({option.key} if option else set())
    if any(not mouse_table_filters.valid_column(key) for key in keys):
        raise HTTPException(422,'请选择有效的小鼠列表列')
    config = get_config(db)
    if not option and not selected:
        fast = quick_mouse_page(db, user, q, config)
        if fast is not None:
            return fast
    genes = config.get('strain_genes',{})
    with_breeding = not option or bool(keys & {'mating_date','breeding_litters'} or q.mating_from or q.mating_to or q.has_litters or q.litter_keyword.strip())
    rows = matching_mouse_rows(db,user,q,config,with_breeding)
    names = mouse_table_filters.gene_columns(rows,genes,q.strain) if not option else []
    if not option:
        names = list(dict.fromkeys([*names,*(key[5:] for key in selected if key.startswith('gene:'))]))
    applied = {key:values for key,values in selected.items() if not option or key != option.key}
    deferred = {key:values for key,values in applied.items() if key in ('current_status','notes')}
    rows = mouse_table_filters.filter_rows(rows,{key:values for key,values in applied.items() if key not in deferred},genes)
    wanted = set(deferred) | ({option.key} if option else set())
    if 'current_status' in wanted:
        attach_current_status(db,rows)
    if 'notes' in wanted:
        attach_latest_notes(db,rows)
    rows = mouse_table_filters.filter_rows(rows,deferred,genes)
    if option:
        people = {u.username:u.display_name or u.username for u in auth_db.query(User).filter(
            User.is_active == True,User.role.in_(['admin','researcher']))} if option.key == 'responsible' else {}
        return mouse_table_filters.column_options(
            rows, option.key, genes, people, option.search, option.offset, selected.get(option.key, ()),
            desc=(option.key == 'mouse_code' and q.sort == 'code_desc'),
        )
    return {**mouse_page(db,rows,q,wanted),'gene_columns':names}


# ---- marks: coloured flags anyone with a lab account can put on any mouse
MARK_COLORS = ('red', 'orange', 'green', 'blue', 'purple')
MARK_PRESETS = [{'label': '备选繁殖', 'color': 'green'}, {'label': '实验备选', 'color': 'purple'},
                {'label': '特殊处理', 'color': 'orange'}, {'label': '待观察', 'color': 'blue'}, {'label': '重点关注', 'color': 'red'}]


def mark_presets(db):
    choices = {p['label']: p for p in MARK_PRESETS}
    stored = db.get(LabConfig, 'mark-presets')
    for item in (stored.value or []) if stored else []:
        if isinstance(item, dict) and item.get('label') and item.get('color'):
            choices[item['label']] = {'label':item['label'], 'color':item['color']}
    for mark in db.query(MouseMark).order_by(MouseMark.removed_at.is_(None), MouseMark.id):
        choices[mark.label] = {'label': mark.label, 'color': mark.color}
    return list(choices.values())


def mark_palette(db):
    stored = db.get(LabConfig, 'mark-colors')
    return sorted({r[0] for r in db.query(MouseMark.color).distinct()} | set((stored.value or []) if stored else []) | {p['color'] for p in mark_presets(db)})


def mark_view(m):
    return {'id': m.id, 'label': m.label, 'color': m.color, 'note': m.note or '', 'author': m.author,
            'created_at': m.created_at.isoformat(timespec='minutes') if m.created_at else None}


def active_marks(db, ids):
    result = {}
    if not ids: return result
    for m in db.query(MouseMark).filter(MouseMark.mouse_id.in_(ids), MouseMark.removed_at.is_(None)).order_by(MouseMark.id):
        result.setdefault(m.mouse_id, []).append(mark_view(m))
    return result


class MarkInput(StrictModel):
    mouse_ids: list[int] = Field(min_length=1, max_length=500)
    label: str = Field(min_length=1, max_length=32)
    color: str = Field('blue', pattern=r'^(red|orange|green|blue|purple|#[0-9a-fA-F]{6})$')
    note: str = Field('', max_length=1000)


@router.post('/mice/marks')
def add_marks(data: MarkInput, db: Session = Depends(get_db), user=Depends(editor)):
    label = data.label.strip()
    if not label: raise HTTPException(422, '请填写标记名称')
    ids = sorted(set(data.mouse_ids))
    mice = db.query(Mouse).filter(Mouse.id.in_(ids)).all()
    if len(mice) != len(ids): raise HTTPException(404, '部分小鼠不存在，请刷新')
    existing_map = {
        mk.mouse_id: mk
        for mk in db.query(MouseMark).filter(MouseMark.mouse_id.in_(ids), MouseMark.label == label, MouseMark.removed_at.is_(None))
    }
    added, updated, skipped = 0, 0, 0
    note_clean = data.note.strip()
    for m in mice:
        mk = existing_map.get(m.id)
        if mk:
            can_modify = user.role == 'admin' or mk.author == user.username or manages_strain(db, m.strain, user)
            changed = (mk.color != data.color) or (note_clean and note_clean != (mk.note or ''))
            if can_modify and changed:
                mk.color = data.color
                if note_clean:
                    mk.note = note_clean
                    db.add(ColonyNote(mouse_id=m.id, text=note_clean, author=user.username, color=data.color))
                updated += 1
            else:
                skipped += 1
            continue
        db.add(MouseMark(mouse_id=m.id, label=label, color=data.color, note=note_clean, author=user.username))
        if note_clean:
            db.add(ColonyNote(mouse_id=m.id, text=note_clean, author=user.username, color=data.color))
        added += 1
    db.commit()
    return {'added': added, 'updated': updated, 'skipped': skipped}


class BatchRemoveMarkInput(StrictModel):
    mouse_ids: list[int] = Field(min_length=1, max_length=500)
    label: Optional[str] = Field(None, max_length=32)


@router.post('/mice/marks/batch-remove')
def batch_remove_marks(data: BatchRemoveMarkInput, db: Session = Depends(get_db), user=Depends(editor)):
    ids = sorted(set(data.mouse_ids))
    mice_map = {m.id: m for m in db.query(Mouse).filter(Mouse.id.in_(ids)).all()}
    query = db.query(MouseMark).filter(MouseMark.mouse_id.in_(ids), MouseMark.removed_at.is_(None))
    label = (data.label or '').strip()
    if label:
        query = query.filter(MouseMark.label == label)
    marks = query.all()
    now_utc = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    removed_codes = []
    removed_count, skipped_perm = 0, 0
    for mk in marks:
        mouse = mice_map.get(mk.mouse_id)
        if user.role != 'admin' and mk.author != user.username and not manages_strain(db, mouse.strain if mouse else '', user):
            skipped_perm += 1
            continue
        mk.removed_at, mk.removed_by = now_utc, user.username
        removed_count += 1
        if mouse and mouse.mouse_code not in removed_codes:
            removed_codes.append(mouse.mouse_code)
    if removed_count:
        db.add(TransferLog(
            action_type='批量取消标记',
            mouse_codes=', '.join(removed_codes),
            mouse_count=len(removed_codes),
            operator=user.username,
            date=today().isoformat(),
            notes=label or '全部标记',
        ))
    db.commit()
    return {'removed': removed_count, 'skipped_permission': skipped_perm}


@router.delete('/mice/marks/{mark_id}')
def remove_mark(mark_id: int, db: Session = Depends(get_db), user=Depends(editor)):
    m = db.get(MouseMark, mark_id)
    if not m or m.removed_at: raise HTTPException(404, '标记不存在或已取消')
    mouse = db.get(Mouse, m.mouse_id)
    if user.role != 'admin' and m.author != user.username and not manages_strain(db, mouse.strain if mouse else '', user):
        raise HTTPException(403, '只能取消自己添加的标记，或本人负责品系的标记')
    m.removed_at, m.removed_by = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None), user.username
    db.add(TransferLog(action_type='取消标记', mouse_codes=mouse.mouse_code, mouse_count=1, operator=user.username,
                       date=today().isoformat(), notes=m.label))
    db.commit()
    return {'message': '已取消标记'}


def natural(text):
    return [(0, int(part), '') if part.isdigit() else (1, 0, part.lower()) for part in re.split(r'(\d+)', str(text or '')) if part]


def dob_ordinal(value):
    try:
        return dt.date.fromisoformat(str(value)[:10]).toordinal()
    except ValueError:
        return None


def sort_key(db, sort):
    # 'housing': breeding cages first (sire, then dams), then other cages, then uncaged.
    if sort == 'recent':
        return lambda r: -r['id']
    if sort in ('code', 'code_desc'):
        return lambda r: natural(r['mouse_code'])
    if sort in ('dob', 'dob_desc'):
        sign = -1 if sort == 'dob_desc' else 1
        def by_dob(r):
            day = dob_ordinal(r['dob']) if r['dob'] else None
            return (day is None, sign * (day or 0), natural(r['mouse_code']))
        return by_dob
    kinds = {p.cage_id: p.kind for p in db.query(CageProfile)}
    breeding = {cid for cid, kind in kinds.items() if kind == '繁育笼'}
    breeding |= {cid for (cid,) in db.query(Mouse.cage_id).filter(Mouse.status == '繁育中', Mouse.cage_id.isnot(None))}
    sex_rank = {'M': 0, 'F': 1}
    def key(r):
        if not r['cage_id']:
            return (2, [], 0, 0, natural(r['mouse_code']))
        in_breeding = r['cage_id'] in breeding
        parent = 0 if in_breeding and (r['status'] == '繁育中' or (r['age_days'] or 0) >= 42) else 1
        return (0 if in_breeding else 1, natural(r['cage_code']), parent,
                sex_rank.get(r['gender'], 2) if in_breeding else 0, natural(r['mouse_code']))
    return key


@router.get('/mice/{mouse_id}/archive')
def mouse_archive(mouse_id: int, db: Session = Depends(get_db), user=Depends(require_auth)):
    mouse = db.get(Mouse, mouse_id)
    if not mouse: raise HTTPException(404, '小鼠不存在')
    return mouse_records.archive_view(db, mouse)


class StatusDetails(StrictModel):
    kind: str = Field(min_length=1, max_length=32)
    on_date: Optional[dt.date] = None
    note: str = Field('', max_length=2000)
    breeding_review: Optional[BreedingReview] = None


class StatusInput(StatusDetails):
    expected_status: str = Field(max_length=32)
    expected_updated_at: Optional[str] = None


class StatusTarget(StrictModel):
    id: int = Field(gt=0, strict=True)
    mouse_code: str
    strain: str
    cage_id: Optional[int]
    status: str
    updated_at: str
    current_event_id: Optional[int]


class BatchStatusInput(StatusDetails):
    targets: list[StatusTarget] = Field(min_length=1, max_length=500)
    confirm_departure: bool = False
    breeding_review: BreedingReview = Field(default_factory=BreedingReview)


def apply_mouse_statuses(db, mice, data, user):
    """Apply a single reviewed operation. The caller commits the whole selection."""
    kind = mouse_records.manual_kind(data.kind)
    if not kind: raise HTTPException(422, '请填写有效的状态名称，不能包含换行或控制字符')
    on_date = data.on_date or today()
    if on_date > today(): raise HTTPException(422, '状态日期不能晚于今天')
    fate = mouse_records.FATE_KINDS.get(kind)
    if fate and not data.note.strip():
        raise HTTPException(422, f'登记{kind}需要填写原因')
    if fate and isinstance(data, BatchStatusInput) and not data.confirm_departure:
        raise HTTPException(422, '请确认所选小鼠的去留及解除笼位关联')
    for mouse in mice:
        if mouse.status in cage_use.ABSENT:
            raise HTTPException(409, f'{mouse.mouse_code} 已不在笼，不能登记处理状态')
        if kind == '剪尾' and mouse.dob and on_date.isoformat() < mouse.dob:
            raise HTTPException(422, f'{mouse.mouse_code} 的剪尾日期不能早于出生日期')
    ids = [m.id for m in mice]
    cages = {m.cage_id for m in mice if m.cage_id is not None}
    breeding_before = capture(db, cages) if fate or kind == '交配' else {}
    profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_(ids))} if kind == '剪尾' else {}
    for mouse in mice:
        if fate:
            record_parent_retirement(db, mouse, user, kind, on_date, data.note.strip())
            before = {'status': mouse.status, 'cage_id': mouse.cage_id}
            if mouse.cage: mouse.source_room = mouse.cage.room
            mouse.status, mouse.cage_id = fate, None
            db.add(TransferLog(action_type='小鼠去留', mouse_codes=mouse.mouse_code, mouse_count=1, operator=user.username,
                               date=on_date.isoformat(), notes=json.dumps({'before': before, 'status': fate, 'reason': data.note.strip(), 'via': kind}, ensure_ascii=False)))
        if kind == '剪尾':
            p = profiles.get(mouse.id) or profile(db, mouse)
            p.tail_sampled_at = max(p.tail_sampled_at or '', on_date.isoformat())
        mouse.updated_at = dt.datetime.utcnow()
        db.add(MouseStatusEvent(mouse_id=mouse.id, kind=kind, on_date=on_date.isoformat(), note=data.note.strip(),
                                source='manual', author=user.username))
    reconcile(db, breeding_before, user, on_date, data.breeding_review, edited_ids=ids if kind == '交配' else [])
    if fate:
        cage_use.after_departures(db, cages, user, on_date)
    if isinstance(data, BatchStatusInput):
        db.add(TransferLog(action_type='批量设置状态', mouse_codes=', '.join(m.mouse_code for m in mice),
                           mouse_count=len(mice), operator=user.username, date=on_date.isoformat(),
                           notes=json.dumps({'mouse_ids': ids, 'kind': kind, 'note': data.note.strip()}, ensure_ascii=False)))
    return kind


@router.post('/mice/batch-status')
def batch_mouse_status(data: BatchStatusInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    targets = {t.id: t for t in data.targets}
    if len(targets) != len(data.targets):
        raise HTTPException(422, '同一只小鼠不能重复勾选')
    mice = db.query(Mouse).filter(Mouse.id.in_(targets.keys())).order_by(Mouse.id).all()
    if len(mice) != len(targets):
        raise HTTPException(404, '部分小鼠不存在，请刷新后重选')
    for strain in {m.strain for m in mice}:
        require_strain_manager(db, strain, user)
    ear_identity.require_identified(db, list(targets))
    statuses = mouse_records.current_statuses(db, list(targets))
    for m in mice:
        target = targets[m.id]
        check_mouse_version(m, target.updated_at)
        current = mouse_records.current_status_view(statuses.get(m.id), m.status) or {}
        if (target.mouse_code, target.strain, target.cage_id, target.status, target.current_event_id) != (
                m.mouse_code, m.strain, m.cage_id, m.status, current.get('id')):
            raise HTTPException(409, '所选鼠号、品系、笼位或状态已变化，请刷新后重选')
    kind = apply_mouse_statuses(db, mice, data, user)
    db.commit()
    return {'count': len(mice), 'kind': kind, 'mouse_ids': list(targets)}


@router.post('/mice/{mouse_id}/status')
def set_mouse_status(mouse_id: int, data: StatusInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    mouse = db.get(Mouse, mouse_id)
    if not mouse: raise HTTPException(404, '小鼠不存在')
    check_mouse_write(db, mouse, user)
    check_mouse_version(mouse, data.expected_updated_at)
    if mouse.status != data.expected_status: raise HTTPException(409, '小鼠状态已变化，请刷新后重试')
    kind = apply_mouse_statuses(db, [mouse], data, user)
    db.commit()
    latest_ev = mouse_records.current_statuses(db, [mouse.id]).get(mouse.id)
    return {'id': mouse.id, 'status': mouse.status, 'kind': kind,
            'updated_at': mouse.updated_at.isoformat() if mouse.updated_at else None,
            'current_status': mouse_records.current_status_view(latest_ev, mouse.status)}


def check_mouse_version(mouse, expected):
    if expected is not None and (mouse.updated_at.isoformat() if mouse.updated_at else '') != expected:
        raise HTTPException(409, '档案已被其他人修改，请刷新后重新编辑')


class ProfileUpdate(StrictModel):
    expected_updated_at: Optional[str] = None
    responsible: Optional[str] = Field(None, max_length=64)
    generation: Optional[str] = Field(None, max_length=64)
    tail_excluded: Optional[bool] = None
    tail_sampled_at: Optional[dt.date] = None


def apply_profile_updates(mouse, p, data, auth_db, user):
    updates = data.model_dump(exclude_unset=True, exclude={'expected_updated_at'}, mode='json')
    if user.role != 'admin' and 'responsible' in updates:
        raise HTTPException(403, '个体负责人仅可由管理员修改；品系移交请提交申请')
    if data.tail_sampled_at:
        if data.tail_sampled_at > today():
            raise HTTPException(422, '已剪尾日期不能晚于今天')
        if mouse.dob and data.tail_sampled_at.isoformat() < mouse.dob:
            raise HTTPException(422, '剪尾日期不能早于出生日期')
    if 'responsible' in updates:
        name = updates['responsible'] or ''
        if name and not auth_db.query(User).filter(User.username == name, User.is_active == True, User.role.in_(['admin', 'researcher'])).first():
            raise HTTPException(422, '负责人账号不存在')
    for field, value in updates.items():
        setattr(p, field, value)
    if updates:
        mouse.updated_at = dt.datetime.utcnow()


def saved_mouse_view(db, mouse, p):
    cp = db.get(CageProfile, mouse.cage_id) if mouse.cage_id else None
    live = [m for m in mouse.cage.mice if m.status not in cage_use.ABSENT] if mouse.cage else []
    row = mouse_view(mouse, p, get_config(db), mouse.id in mouse_records.tail_handled_ids(db, [mouse.id]), cp, live)
    return ear_identity.add_labels(db, [row])[0]


@router.put('/mice/{mouse_id}/profile')
def save_profile(mouse_id: int, data: ProfileUpdate, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    mouse = db.get(Mouse, mouse_id)
    if not mouse: raise HTTPException(404, '小鼠不存在')
    p = check_mouse_write(db, mouse, user)
    if data.expected_updated_at is None:
        raise HTTPException(409, '缺少档案版本，请刷新后重新编辑')
    check_mouse_version(mouse, data.expected_updated_at)
    apply_profile_updates(mouse, p, data, auth_db, user)
    db.commit()
    return saved_mouse_view(db, mouse, p)


class BatchTailExclusionInput(StrictModel):
    expected_versions: dict[int, str]
    mouse_ids: list[int] = Field(min_length=1, max_length=500)
    excluded: bool


@router.post('/mice/batch-tail-exclusion')
def batch_tail_exclusion(data: BatchTailExclusionInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    ids = sorted(set(data.mouse_ids))
    mice = db.query(Mouse).filter(Mouse.id.in_(ids)).all()
    if len(mice) != len(ids):
        raise HTTPException(404, '部分小鼠不存在，请刷新后重试')
    if len(data.mouse_ids) != len(ids) or set(data.expected_versions) != set(ids):
        raise HTTPException(422, '请核对全部所选档案的版本')
    for strain in {m.strain for m in mice}:
        require_strain_manager(db, strain, user)
    profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_(ids))}
    for m in mice:
        check_mouse_version(m, data.expected_versions[m.id])
        if m.status in cage_use.ABSENT:
            raise HTTPException(409, '所选小鼠中有不在笼档案，请刷新后核对')
        p = profiles.get(m.id) or profile(db, m)
        p.tail_excluded = data.excluded
        m.updated_at = dt.datetime.utcnow()
    db.add(TransferLog(
        action_type='批量排除待剪尾' if data.excluded else '批量恢复待剪尾',
        mouse_codes=', '.join(m.mouse_code for m in mice),
        mouse_count=len(mice),
        operator=user.username,
        date=today().isoformat(),
        notes=json.dumps({'mouse_ids': ids, 'excluded': data.excluded}, ensure_ascii=False),
    ))
    db.commit()
    return {'updated': len(mice), 'excluded': data.excluded}


class VoidMouseInput(StrictModel):
    confirmed_code: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=2000)
    release_ear_tag: bool
    inspection_id: str = Field(min_length=64, max_length=64)


def mouse_to_void(db, mouse_id, user):
    mouse = db.get(Mouse, mouse_id)
    if not mouse:
        raise HTTPException(404, '小鼠档案不存在或已作废')
    require_strain_manager(db, mouse.strain, user)
    return mouse


@router.get('/mice/{mouse_id}/void-entry')
def preview_mouse_void(mouse_id: int, db: Session = Depends(get_db), user=Depends(editor)):
    from backend.app.services.mouse_entry_void import inspect_entry, inspection_id
    inspection, _ = inspect_entry(db, mouse_to_void(db, mouse_id, user))
    return {**inspection, 'inspection_id': inspection_id(inspection)}


@router.post('/mice/{mouse_id}/void-entry')
def confirm_mouse_void(mouse_id: int, data: VoidMouseInput, db: Session = Depends(get_db), user=Depends(editor)):
    from backend.app.services.mouse_entry_void import inspect_entry, inspection_id, void_entry
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    mouse = mouse_to_void(db, mouse_id, user)
    ear_identity.require_identified(db, [mouse.id])
    reason = data.reason.strip()
    if not reason or data.confirmed_code.strip() != mouse.mouse_code:
        raise HTTPException(422, '请填写作废原因并输入当前完整耳标，大小写须一致')
    inspection, source_rows = inspect_entry(db, mouse)
    if data.inspection_id != inspection_id(inspection):
        raise HTTPException(409, '核对结果或档案已变化，请重新打开误录作废窗口')
    if data.release_ear_tag and inspection['release_conflicts']:
        raise HTTPException(409, '耳标仍被其他记录占用：' + '；'.join(inspection['release_conflicts']))
    void_entry(db, mouse, user, reason, data.release_ear_tag, inspection, source_rows)
    db.commit()
    return {'mouse_code': data.confirmed_code.strip(), 'released': data.release_ear_tag}


def _ear_mouse(db, mouse_id, user):
    mouse = db.get(Mouse, mouse_id)
    if not mouse:
        raise HTTPException(404, '小鼠档案不存在或已作废')
    require_strain_manager(db, mouse.strain, user)
    return mouse


@router.get('/mice/{mouse_id}/ear-changes')
def ear_history(mouse_id: int, db: Session = Depends(get_db), user=Depends(editor)):
    _ear_mouse(db, mouse_id, user)
    return {'events': ear_change.history(db, mouse_id),
            'pending': ear_identity.config(db, ear_change.PENDING_KEY).get(str(mouse_id))}


@router.post('/mice/{mouse_id}/ear-changes/preview')
def preview_ear_change(mouse_id: int, data: ear_change.Change, db: Session = Depends(get_db), user=Depends(editor)):
    return ear_change.review(db, _ear_mouse(db, mouse_id, user), data, user)[0]


@router.post('/mice/{mouse_id}/ear-changes')
def save_ear_change(mouse_id: int, data: ear_change.Confirmation, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    mouse = _ear_mouse(db, mouse_id, user)
    preview, drafts, sources = ear_change.review(db, mouse, data, user)
    if preview['inspection_id'] != data.inspection_id:
        raise HTTPException(409, '耳标、关联记录或耳标盒已变化，请重新核对')
    event = ear_change.apply(db, mouse, data, user, drafts, sources)
    commit_ear_change(db, drafts)
    return {'mouse': saved_mouse_view(db, mouse, db.get(MouseProfile, mouse.id)), 'event': event,
            'draft_count': len(drafts), 'warnings': preview['warnings']}


class RecordUpdate(StrictModel):
    expected_updated_at: str
    profile: Optional[ProfileUpdate] = None
    mouse_code: str = Field(min_length=1, max_length=64)
    gender: Literal['M', 'F', '未知']
    dob: Optional[dt.date] = None
    parents: str = Field('', max_length=256)
    cage_id: Optional[int] = None
    generation: str = Field('', max_length=64)
    notes: str = Field('', max_length=50000)
    cage_change_reason: str = Field('', max_length=2000)
    breeding_review: Optional[BreedingReview] = None


def _append_cage_change_note(db, mouse, old_cage, new_cage, reason, on_date, user):
    old_label = old_cage.cage_code if old_cage else '未入笼'
    new_label = new_cage.cage_code if new_cage else '未入笼'
    clean_reason = (reason or '').strip()
    note_text = f'{on_date.isoformat()} 更换笼位：{old_label} → {new_label}' + (f'；原因：{clean_reason}' if clean_reason else '')
    db.add(ColonyNote(mouse_id=mouse.id, text=note_text, author=user.username, color='blue'))
    if clean_reason:
        entry = f'[{on_date.isoformat()} 换笼 {old_label}→{new_label}] {clean_reason}'
        existing = (mouse.notes or '').strip()
        if clean_reason not in existing:
            mouse.notes = f'{existing}\n{entry}' if existing else entry


def _sync_non_breeding_cage_genders(db, cage_ids):
    for cid in sorted(set(cage_ids) - {None}):
        cage = db.get(Cage, cid)
        if not cage:
            continue
        cp = db.get(CageProfile, cid)
        if cp and cp.kind == '繁育笼':
            continue
        live = [m for m in db.query(Mouse).filter_by(cage_id=cid).all() if m.status not in ('死亡', '出笼', '下落不明')]
        sexes = {m.gender for m in live if m.gender in ('M', 'F')}
        if sexes == {'M'}:
            cage.gender = 'M'
        elif sexes == {'F'}:
            cage.gender = 'F'
        elif sexes == {'M', 'F'}:
            cage.gender = 'M/F'


@router.put('/mice/{mouse_id}/record')
def save_record(mouse_id: int, data: RecordUpdate, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    m = db.get(Mouse, mouse_id)
    if not m: raise HTTPException(404, '小鼠不存在')
    p = check_mouse_write(db, m, user)
    check_mouse_version(m, data.expected_updated_at)
    if data.profile:
        check_mouse_version(m, data.profile.expected_updated_at)
    changed_generation = 'generation' in data.model_fields_set and data.generation != (p.generation or '')
    if data.profile and 'generation' in data.profile.model_fields_set:
        raise HTTPException(422, '请在主档案中填写代数')
    code = data.mouse_code.strip()
    if not code: raise HTTPException(422, '耳标不能为空')
    if data.dob and data.dob > today(): raise HTTPException(422, '出生日期不能晚于今天')
    cage_changed = 'cage_id' in data.model_fields_set and data.cage_id != m.cage_id
    old_cage = db.get(Cage, m.cage_id) if m.cage_id else None
    new_cage = None
    if cage_changed:
        if m.status in cage_use.ABSENT:
            raise HTTPException(422, '已带出、死亡或下落不明档案不能重新入笼')
        if data.cage_id is None:
            raise HTTPException(422, '不能直接清空在笼档案的笼位，请选择新笼位或登记实际带出')
        new_cage = cage_use.active_cage(db, data.cage_id)
        if data.cage_id is not None and (not new_cage or new_cage.strain != m.strain):
            raise HTTPException(422, '请选择同品系笼位；跨品系请使用移交申请')
        if new_cage:
            require_strain_manager(db, new_cage.strain, user)
            cage_use.check_reservation(db, new_cage)
    before = {k: getattr(m, k) for k in ('mouse_code','gender','dob','parents','cage_id','notes')}
    breeding_before = capture(db, [m.cage_id, data.cage_id]) if cage_changed else {}
    ear_change.legacy_edit(db, m, code, user)
    for key, value in data.model_dump(exclude_unset=True, exclude={'expected_updated_at','generation','breeding_review','cage_change_reason','profile'}, mode='json').items():
        setattr(m, key, code if key == 'mouse_code' else value)
    if cage_changed:
        _append_cage_change_note(db, m, old_cage, new_cage, data.cage_change_reason, today(), user)
    if changed_generation:
        p.generation = data.generation
    if data.profile:
        apply_profile_updates(m, p, data.profile, auth_db, user)
    if m.dob and p.tail_sampled_at and p.tail_sampled_at < m.dob and ('dob' in data.model_fields_set and before['dob'] != m.dob):
        raise HTTPException(422, '出生日期不能晚于剪尾日期')
    m.updated_at = dt.datetime.utcnow()
    db.add(TransferLog(action_type='编辑小鼠档案', mouse_codes=code, mouse_count=1, operator=user.username,
        date=today().isoformat(), notes=json.dumps({'before':before,'after':data.model_dump(exclude={'breeding_review'}, mode='json')}, ensure_ascii=False)))
    reconcile(db, breeding_before, user, today(), data.breeding_review)
    if cage_changed or before['gender'] != m.gender:
        _sync_non_breeding_cage_genders(db, [before['cage_id'], m.cage_id])
    cage_use.after_mouse_updates(db, [(m, before['cage_id'])], user, today())
    db.commit()
    return {**saved_mouse_view(db, m, p), 'ear_tag_notice': None}


class MoveSource(StrictModel):
    cage_id: Optional[int]
    updated_at: str


class BatchMoveInput(StrictModel):
    expected_sources: dict[int, MoveSource]
    mouse_ids: list[int] = Field(min_length=1, max_length=200)
    target_cage_id: int
    reason: str = Field(min_length=1, max_length=2000)
    on_date: Optional[dt.date] = None
    breeding_review: Optional[BreedingReview] = None


@router.post('/mice/batch-move')
def batch_move_mice(data: BatchMoveInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    reason = data.reason.strip()
    if not reason:
        raise HTTPException(422, '请填写更换笼位的原因')
    on_date = data.on_date or today()
    if on_date > today():
        raise HTTPException(422, '换笼日期不能晚于今天')
    target = cage_use.active_cage(db, data.target_cage_id)
    if not target:
        raise HTTPException(404, '目标笼位不存在或已归档')
    require_strain_manager(db, target.strain, user)
    cage_use.check_reservation(db, target)
    ids = sorted(set(data.mouse_ids))
    if set(ids) != set(data.expected_sources) or len(ids) != len(data.mouse_ids):
        raise HTTPException(422, '请核对每只小鼠当前的笼位和档案版本')
    mice = db.query(Mouse).filter(Mouse.id.in_(ids)).all()
    if len(mice) != len(ids):
        raise HTTPException(404, '部分小鼠不存在，请刷新后重试')
    for m in mice:
        require_strain_manager(db, m.strain, user)
        expected = data.expected_sources[m.id]
        check_mouse_version(m, expected.updated_at)
        if m.cage_id != expected.cage_id or m.cage_id == target.id:
            raise HTTPException(409, f'{m.mouse_code} 来源笼已变化或已在目标笼中，请刷新核对')
        if m.strain != target.strain:
            raise HTTPException(422, f'{m.mouse_code} 不属于 {target.strain}；跨品系请使用移交申请')
        if m.status in ('死亡', '出笼', '下落不明'):
            raise HTTPException(422, f'{m.mouse_code} 已不在笼，无法换笼')
    ear_identity.require_identified(db, ids)
    moving = mice
    breeding_before = capture_moves(db, [m.id for m in moving], [target.id])
    previous_cages = []
    moved_codes = []
    for m in moving:
        old_cage = db.get(Cage, m.cage_id) if m.cage_id else None
        previous_cages.append((m, m.cage_id))
        m.cage_id = target.id
        m.updated_at = dt.datetime.utcnow()
        _append_cage_change_note(db, m, old_cage, target, reason, on_date, user)
        moved_codes.append(m.mouse_code)
    db.add(TransferLog(
        action_type='自行换笼',
        mouse_codes=', '.join(moved_codes),
        mouse_count=len(moved_codes),
        target_room=target.room,
        operator=user.username,
        date=on_date.isoformat(),
        notes=json.dumps({'target_cage_id': target.id, 'target_cage_code': target.cage_code, 'reason': reason,
                          'mouse_ids': [m.id for m in moving]}, ensure_ascii=False),
    ))
    breeding_notes = reconcile(db, breeding_before, user, on_date, data.breeding_review)
    _sync_non_breeding_cage_genders(db, [old_cid for _, old_cid in previous_cages] + [target.id])
    cage_use.after_mouse_updates(db, previous_cages, user, on_date)
    db.commit()
    return {'moved': len(moved_codes), 'mouse_codes': moved_codes, 'target_cage_code': target.cage_code, 'breeding_notes': breeding_notes}


class ProcedureInput(StrictModel):
    expected_updated_at: Optional[str] = None
    purpose: str = Field(min_length=1, max_length=256)
    treatment_at: Optional[dt.datetime] = None
    removed_at: Optional[dt.datetime] = None
    notes: str = Field('', max_length=10000)
    breeding_review: Optional[BreedingReview] = None


@router.get('/mice/{mouse_id}/procedures')
def procedures(mouse_id: int, db: Session = Depends(get_db), user=Depends(require_auth)):
    return [dict(id=r.id, purpose=r.purpose, treatment_at=r.treatment_at, removed_at=r.removed_at, notes=r.notes, operator=r.operator)
            for r in db.query(MouseProcedure).filter_by(mouse_id=mouse_id).order_by(MouseProcedure.id.desc()).all()]


@router.post('/mice/{mouse_id}/procedures')
def add_procedure(mouse_id: int, data: ProcedureInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    m = db.get(Mouse, mouse_id)
    if not m: raise HTTPException(404, '小鼠不存在')
    check_mouse_write(db, m, user)
    if not data.purpose.strip(): raise HTTPException(422, '请填写用途')
    check_mouse_version(m, data.expected_updated_at)
    values = data.model_dump(exclude={'breeding_review', 'expected_updated_at'}, mode='json')
    row = MouseProcedure(mouse_id=m.id, operator=user.username, **values)
    db.add(row)
    m.claim_purpose = data.purpose.strip()
    # These are records of actual removal, not future transfer applications.
    on_date = today()
    if data.removed_at:
        if m.status in cage_use.ABSENT:
            raise HTTPException(409, '死亡、已带出或下落不明的档案不能重复登记实际带出')
        old_cage_id = m.cage_id
        breeding_before = capture(db, [old_cage_id])
        zone = dt.timezone(dt.timedelta(hours=8))
        removed = data.removed_at.astimezone(zone) if data.removed_at.tzinfo else data.removed_at.replace(tzinfo=zone)
        if removed > dt.datetime.now(zone):
            raise HTTPException(422, '带出时间是实际发生时间，不能晚于当前时间')
        on_date = removed.date()
        if m.cage: m.source_room = m.cage.room
        m.cage_id = None
        m.status = '出笼'
        m.claim_date = on_date.isoformat()
        db.add(MouseStatusEvent(mouse_id=m.id, kind='带出', on_date=m.claim_date, note=data.notes.strip() or data.purpose.strip(),
                                source='manual', author=user.username))
    db.add(TransferLog(action_type='用途与处理', mouse_codes=m.mouse_code, mouse_count=1, operator=user.username,
                       date=on_date.isoformat(), notes=json.dumps(values, ensure_ascii=False)))
    if data.removed_at:
        reconcile(db, breeding_before, user, on_date, data.breeding_review)
        cage_use.after_departures(db, [old_cage_id], user, on_date)
    db.commit()
    return {'id': row.id, 'message': '用途与处理记录已保存，无需审批'}


_HFD_RE = re.compile(r'高脂|(?<![A-Za-z])HFD(?![A-Za-z])', re.I)
_HFD_NEG_RE = re.compile(r'预备|准备|计划|可用于|拟|不喂|未喂|停喂|停止|停用|普通饲料|取消|暂停|[?？]')
_DIET_KINDS = ('HFD', 'PL+HFD', '停用高脂', '停喂高脂', '停止高脂', 'HCD', '胆固醇饮食')


def feeding_evidence(cage, p, alive_mice, diets):
    """Only managed treatment fields and diet events can change feeding instructions."""
    if not alive_mice:
        return []
    evidence, unrecorded = [], []
    for mouse in alive_mice:
        event = diets.get(mouse.id)
        if not event:
            unrecorded.append(mouse)
        elif event.kind in ('HFD', 'PL+HFD'):
            evidence.append(f'{mouse.mouse_code}：当前饮食 {event.kind}（{event.on_date or "日期未记"}）')
    if not unrecorded:
        return evidence
    treatment = (p.treatment if p else '') or ''
    if _HFD_NEG_RE.search(treatment) and (_HFD_RE.search(treatment) or '普通饲料' in treatment):
        return evidence
    # Cage-wide legacy notes cannot override an explicit stop for a resident.
    # Free-form ColonyNote requests from other strains never change diet.
    cage_notes = (cage.notes or '') if len(unrecorded) == len(alive_mice) else ''
    for text in [treatment, cage_notes, *(m.notes or '' for m in unrecorded)]:
        for line in text.splitlines():
            if _HFD_RE.search(line) and not _HFD_NEG_RE.search(line) and line.strip() not in evidence:
                evidence.append(line.strip())
    return evidence


def _cage_treatment_flags(cage, p, alive_mice, statuses=None, diets=None):
    statuses = statuses or {}
    diets = diets or {}
    kind = p.kind if p else '同性笼'
    treatment = (p.treatment if p else '') or ''
    has_hfd = bool(feeding_evidence(cage, p, alive_mice, diets))
    has_special_status = any(
        (statuses.get(m.id) and statuses[m.id].kind == 'BMT')
        or (diets.get(m.id) and diets[m.id].kind in ('HCD', '胆固醇饮食'))
        for m in alive_mice
    )
    has_special = kind == '特殊处理' or has_special_status or (
        bool(treatment.strip()) and not _HFD_RE.search(treatment)
    ) or (kind == '特殊喂食' and not has_hfd)
    return has_hfd, has_special


def cage_view(cage, p, racks, litters, reserved=(), release=None, breeding_phase='', statuses=None, diets=None):
    rack = racks.get(p.rack_id) if p else None
    mice = [m for m in cage.mice if m.status not in cage_use.ABSENT]
    cage_type_label, cage_color_kind = cage_type_info(cage, p, mice)
    has_hfd, has_special_treatment = _cage_treatment_flags(cage, p, mice, statuses, diets)
    has_litter = any(l.quantity_unknown or l.count > (l.tagged_count or 0) for l in litters)
    state = 'historical' if release else 'in_use' if mice or has_litter else 'waiting'
    return {'id': cage.id, 'cage_code': cage.cage_code, 'room': cage.room,
            'cage_type_label': cage_type_label, 'cage_color_kind': cage_color_kind,
            'has_hfd': has_hfd, 'has_special_treatment': has_special_treatment,
            'work_building_id': cage_building(cage),
            'use_state': state, 'reserved': bool(reserved), 'reservation_plan_ids': [i for i in reserved if i is not None],
            'reserved_for_transfer': None in reserved,
            'released_on': release.cleared_on if release else '', 'released_location': release.rack_label if release else '',
            'has_breeding_mice': any(m.status=='繁育中' for m in cage.mice),
            'breeding_phase': breeding_phase if p and p.kind == '繁育笼' and not release else '',
            'strain': cage.strain, 'gender': cage.gender, 'mouse_count': len(mice),
            'rack_id': p.rack_id if p else None, 'rack_name': rack.name if rack else '',
            'position': p.position if p else None, 'kind': p.kind if p else '同性笼',
            'treatment': p.treatment if p else '', 'notes': cage.notes or '',
            'capacity': cage.capacity, 'mating_date': cage.mating_date, 'observation': cage.observation or '',
            'litter_birth_dates': cage.litter_birth_dates or ([cage.litter_birth_date] if cage.litter_birth_date else []),
            'litters': [{'id': l.id, 'birth_date': l.birth_date, 'count': None if l.quantity_unknown else l.count, 'tagged_count': l.tagged_count,
                        'parents': l.parents, 'generation': l.generation, 'notes': l.notes} for l in litters],
            'untagged': sum(max(0,l.count-(l.tagged_count or 0)) for l in litters if not l.quantity_unknown),
            'unknown_litters': sum(bool(l.quantity_unknown) for l in litters),
            'mice': [{'id': m.id, 'mouse_code': m.mouse_code, 'gender': m.gender} for m in mice]}


@router.get('/housing')
def housing(db: Session = Depends(get_db), user=Depends(require_auth)):
    racks = {r.id: r for r in db.query(Rack).all()}
    profiles = {p.cage_id: p for p in db.query(CageProfile).all()}
    releases = {r.cage_id: r for r in db.query(CageRelease).filter(CageRelease.released_at.is_not(None))}
    cages = db.query(Cage).filter(cage_use.active_cage_filter()).options(selectinload(Cage.mice)).all()
    allowed = None if user.role == 'admin' else set(owned_strains(db, user))
    held_strains = dict(db.query(Cage.id, Cage.strain).join(CageRelease, CageRelease.cage_id == Cage.id)
        .join(CageProfile, CageProfile.cage_id == Cage.id)
        .filter(CageRelease.released_at.is_not(None), CageProfile.rack_id.is_not(None)).all())
    active_ids = {c.id for c in cages}
    litters = {}
    for litter in db.query(Litter).filter(Litter.cage_id.in_(active_ids)):
        litters.setdefault(litter.cage_id, []).append(litter)
    live_mouse_ids = [m.id for c in cages for m in c.mice if m.status not in cage_use.ABSENT]
    statuses = mouse_records.current_statuses(db, live_mouse_ids) if live_mouse_ids else {}
    diets = mouse_records.current_statuses(db, live_mouse_ids, kinds=_DIET_KINDS)
    planned = cage_use.reservations(db)
    phase_prefix = cage_phase_key('')
    phases = {row.key: phase_label(row.value) for row in db.query(LabConfig).filter(LabConfig.key.startswith(phase_prefix))}
    return {'rooms': room_names(db), 'room_capacity': {},
            'racks': [{'id': r.id, 'room': r.room, 'name': r.name, 'rows': r.rows, 'columns': r.columns} for r in racks.values()],
            'cages': [cage_view(c, profiles.get(c.id), racks, litters.get(c.id, []), planned.get(c.id, ()),
                                breeding_phase=phases.get(cage_phase_key(c.id), ''),
                                statuses=statuses, diets=diets) for c in cages],
            'available_cages': [{'id': c.id, 'cage_code': c.cage_code, 'room': c.room, 'strain': c.strain}
                for c in cage_use.available_numbers(db, cages) if allowed is None or c.strain in allowed],
            'held_slots': [{'cage_id': p.cage_id, 'rack_id': p.rack_id, 'position': p.position,
                            'can_clear': allowed is None or held_strains.get(p.cage_id) in allowed}
                for p in profiles.values() if p.cage_id in releases and p.rack_id is not None and p.position is not None]}


@router.get('/housing/history')
def cage_history(room: str = '', db: Session = Depends(get_db), user=Depends(require_auth)):
    query = db.query(Cage, CageRelease).join(CageRelease).filter(CageRelease.released_at.is_not(None))
    if room: query = query.filter(Cage.room == room)
    return [{'id': c.id, 'cage_code': c.cage_code, 'strain': c.strain, 'room': c.room,
             'released_on': r.cleared_on, 'released_location': r.rack_label}
            for c, r in query.order_by(CageRelease.released_at.desc(), Cage.id.desc())]


@router.get('/housing/history/{cage_id}')
def historical_cage(cage_id: int, db: Session = Depends(get_db), user=Depends(require_auth)):
    cage = db.get(Cage, cage_id)
    release = db.get(CageRelease, cage_id)
    if not cage or not release or release.released_at is None:
        raise HTTPException(404, '历史笼位不存在')
    litters = db.query(Litter).filter_by(cage_id=cage_id).all()
    return cage_view(cage, db.get(CageProfile, cage_id), {}, litters, release=release)


class RackInput(StrictModel):
    room: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    rows: int = Field(0, ge=0, le=20)
    columns: int = Field(0, ge=0, le=20)


@router.put('/racks/{rack_id}')
def save_rack(rack_id: int, data: RackInput, db: Session = Depends(get_db), user=Depends(require_admin)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    if not data.name.strip() or bool(data.rows) != bool(data.columns): raise HTTPException(422, '请同时设置行数与列数')
    if data.room not in room_names(db): raise HTTPException(422, '请选择已登记的房间')
    rack = db.get(Rack, rack_id) if rack_id else Rack()
    if not rack: raise HTTPException(404, '笼架不存在')
    if db.query(Rack).filter(Rack.room == data.room, Rack.name == data.name.strip(), Rack.id != rack_id).first():
        raise HTTPException(409, '同一房间已存在这个笼架')
    if rack_id and db.query(CageProfile).filter_by(rack_id=rack_id).filter(CageProfile.position.isnot(None)).count() and (rack.rows != data.rows or rack.columns != data.columns or rack.room != data.room):
        raise HTTPException(409, '请先把该架笼位移到待分配区，再更改排列或房间')
    for k, v in data.model_dump().items(): setattr(rack, k, v.strip() if isinstance(v, str) else v)
    db.add(rack)
    db.commit()
    return {'id': rack.id}


class CageInput(StrictModel):
    cage_code: str = Field(min_length=1, max_length=64)
    room: str = Field(max_length=64)
    strain: str = Field('', max_length=128)
    gender: Optional[str] = Field('未知',max_length=64)
    kind: str = Field('同性笼',max_length=64)
    treatment: str = Field('', max_length=5000)
    rack_id: Optional[int] = None
    position: Optional[int] = Field(None, ge=0)
    expected_rack_id: Optional[int] = None
    expected_position: Optional[int] = None
    replace_cage_id: Optional[int] = None
    reuse_cage_id: Optional[int] = None


def normalize_cage_code(value):
    clean = re.sub(r'^VI[-_.\s]+', '', value.strip(), flags=re.I)
    return re.sub(r'^VI(?=\d)', '', clean, flags=re.I)


def validate_placement(db, cage_id, rack_id, position, replace_cage_id=None, user=None):
    if rack_id is None:
        if position is not None: raise HTTPException(422, '未选择笼架时不能填写位置')
        return None
    rack = db.get(Rack, rack_id)
    if not rack or position is None or position >= rack.rows*rack.columns:
        raise HTTPException(422, '位置不在已配置的笼架网格内')
    occupant = db.query(CageProfile).filter(CageProfile.rack_id == rack_id, CageProfile.position == position, CageProfile.cage_id != cage_id).first()
    if occupant:
        release = db.get(CageRelease, occupant.cage_id)
        if release and release.released_at is not None:
            raise HTTPException(409, '该格空笼待撤，请在笼位管理确认撤笼后再放置')
        if occupant.cage_id != replace_cage_id: raise HTTPException(409, '该位置已有笼位，请确认移至待分配后重试')
        displaced = db.get(Cage, occupant.cage_id)
        occupant.rack_id, occupant.position = None, None
        db.flush()
        db.add(TransferLog(action_type='笼位移至待分配', mouse_codes='', mouse_count=0,
            operator=user.username, date=today().isoformat(), notes=json.dumps({'cage_id':displaced.id,'cage_code':displaced.cage_code,'rack_id':rack_id,'position':position},ensure_ascii=False)))
    elif replace_cage_id is not None: raise HTTPException(409, '目标位置占用已变化，请刷新后重新确认')
    return rack


def check_placement_version(data, p):
    if {'expected_rack_id', 'expected_position'} & data.model_fields_set:
        if not {'expected_rack_id', 'expected_position'} <= data.model_fields_set:
            raise HTTPException(422, '请同时提供原笼架和原位置')
        if (data.expected_rack_id, data.expected_position) != (p.rack_id if p else None, p.position if p else None):
            raise HTTPException(409, '笼位位置已被更新，请刷新后重新编辑')


@router.put('/cages/{cage_id}')
def save_cage(cage_id: int, data: CageInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    cage = cage_use.active_cage(db, cage_id) if cage_id else Cage()
    if not cage: raise HTTPException(404, '笼位不存在')
    require_strain_manager(db, data.strain, user)
    if cage_id:
        require_strain_manager(db, cage.strain, user)
        if user.role != 'admin' and data.strain != cage.strain:
            raise HTTPException(403, '所属品系仅可由管理员修改')
    if data.room not in room_names(db) and (not cage_id or data.room != cage.room): raise HTTPException(422, '请选择已登记的房间')
    code = cage.cage_code if cage_id and data.cage_code == cage.cage_code else (
        data.cage_code.strip() if data.reuse_cage_id else normalize_cage_code(data.cage_code))
    if not code: raise HTTPException(422, '笼号不能为空')
    if cage_id and data.strain.strip() != cage.strain:
        if cage_use.occupied(db, cage_id) or cage_id in cage_use.reservations(db) or cage_use.awaiting_breeding_pair(db, cage_id):
            raise HTTPException(409, '笼内还有小鼠、未编号整窝、入笼预约或待配记录，不能更改品系')
    if not cage_id or (data.room, code) != (cage.room, cage.cage_code):
        cage_use.check_number(db, data.room, code, data.strain, cage_id=cage_id, reuse_id=data.reuse_cage_id)
    p = db.get(CageProfile, cage_id) if cage_id else None
    if data.gender not in ('M','F','M/F','未知') and (not cage_id or data.gender != cage.gender):
        raise HTTPException(422,'请选择有效的性别组成')
    if data.kind not in KINDS and (not p or data.kind != p.kind):
        raise HTTPException(422,'请选择有效的笼位用途')
    if p and p.kind == '繁育笼' and data.kind != '繁育笼':
        end_use(db, capture(db, [cage.id])[cage.id], user, today().isoformat())
    check_placement_version(data, p)
    placing = bool({'rack_id', 'position'} & data.model_fields_set)
    before = {'room': cage.room, 'rack_id': p.rack_id if p else None, 'position': p.position if p else None}
    if placing:
        if not {'rack_id', 'position'} <= data.model_fields_set: raise HTTPException(422, '请同时提供笼架和位置')
        for mouse in cage.mice: require_strain_manager(db, mouse.strain, user)
        rack = validate_placement(db, cage_id, data.rack_id, data.position, data.replace_cage_id, user)
        if rack and rack.room != data.room: raise HTTPException(422, '所选笼架不在该房间')
    elif p and p.rack_id and cage.room != data.room:
        raise HTTPException(409, '请同时选择目标笼架位置或移回待分配区')
    old_cage_code = cage.cage_code if cage_id else None
    cage.cage_code, cage.room, cage.strain, cage.gender = code, data.room.strip(), data.strain.strip(), data.gender
    db.add(cage)
    db.flush()
    if cage_id and old_cage_code and old_cage_code != code:
        # Synchronize cached cage_code references and mark resident mice updated so all views/archives reflect the new cage number.
        db.query(EmergencyCage).filter(EmergencyCage.cage_id == cage.id).update({'cage_code': code}, synchronize_session=False)
        db.query(EmergencyTest).filter(EmergencyTest.cage_id == cage.id).update({'cage_code': code}, synchronize_session=False)
        resident_mice = [m for m in cage.mice if m.status not in cage_use.ABSENT]
        now_utc = dt.datetime.utcnow()
        for resident in resident_mice:
            resident.updated_at = now_utc
        db.add(ColonyNote(cage_id=cage.id, text=f'{today().isoformat()} 修改笼号：{old_cage_code} → {code}',
                          author=user.username, color='blue'))
        db.add(TransferLog(action_type='修改笼号', mouse_codes=', '.join(m.mouse_code for m in resident_mice),
                           mouse_count=len(resident_mice), source_room=before['room'], target_room=cage.room,
                           operator=user.username, date=today().isoformat(),
                           notes=json.dumps({'cage_id': cage.id, 'before': old_cage_code, 'after': code}, ensure_ascii=False)))
    if not p: p = CageProfile(cage_id=cage.id)
    p.kind, p.treatment = data.kind, data.treatment
    if placing:
        p.rack_id, p.position = data.rack_id, data.position
        after = {'room': cage.room, 'rack_id': p.rack_id, 'position': p.position}
        if before != after:
            db.add(TransferLog(action_type='调整笼位位置', mouse_codes=', '.join(m.mouse_code for m in cage.mice), mouse_count=len(cage.mice),
                source_room=before['room'], target_room=cage.room, operator=user.username, date=today().isoformat(),
                notes=json.dumps({'cage': cage.cage_code, 'before': before, 'after': after}, ensure_ascii=False)))
    db.add(p)
    if data.reuse_cage_id and not cage_id:
        db.add(TransferLog(action_type='复用笼号', mouse_codes='', mouse_count=0, operator=user.username,
            date=today().isoformat(), target_room=cage.room,
            notes=json.dumps({'from_cage_id': data.reuse_cage_id, 'new_cage_id': cage.id, 'cage_code': code}, ensure_ascii=False)))
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '位置已被占用，请刷新后重试')
    return {'id': cage.id}


@router.post('/cages/{cage_id}/cancel-activation')
def cancel_cage_activation(cage_id: int, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    cage = cage_use.active_cage(db, cage_id)
    if not cage: raise HTTPException(409, '笼位已转为待使用，请刷新')
    require_strain_manager(db, cage.strain, user)
    cage_use.cancel_activation(db, cage, user, today())
    db.commit()
    return {'message': '笼号已转为待使用'}


@router.post('/cages/{cage_id}/clear-slot')
def clear_retired_cage_slot(cage_id: int, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    cage, release, p = db.get(Cage, cage_id), db.get(CageRelease, cage_id), db.get(CageProfile, cage_id)
    if not cage or not release or not release.released_at or not p or p.rack_id is None:
        raise HTTPException(409, '空笼位置已变化，请刷新后重试')
    require_strain_manager(db, cage.strain, user)
    p.rack_id, p.position = None, None
    db.add(TransferLog(action_type='确认空笼已撤', mouse_codes='', mouse_count=0, operator=user.username,
        date=today().isoformat(), source_room=cage.room,
        notes=json.dumps({'cage_id': cage_id, 'location': release.rack_label}, ensure_ascii=False)))
    db.commit()
    return {'message': '笼架位置已释放'}


class Placement(StrictModel):
    rack_id: Optional[int] = None
    position: Optional[int] = Field(None, ge=0)
    expected_rack_id: Optional[int] = None
    expected_position: Optional[int] = None


@router.put('/cages/{cage_id}/placement')
def place_cage(cage_id: int, data: Placement, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    cage = cage_use.active_cage(db, cage_id)
    if not cage: raise HTTPException(404, '笼位不存在')
    require_strain_manager(db, cage.strain, user)
    for mouse in cage.mice: require_strain_manager(db, mouse.strain, user)
    p = db.get(CageProfile, cage_id) or CageProfile(cage_id=cage_id)
    check_placement_version(data, p)
    old = {'room': cage.room, 'rack_id': p.rack_id, 'position': p.position}
    rack = validate_placement(db, cage_id, data.rack_id, data.position)
    if rack:
        if rack.room != cage.room:
            cage_use.check_number(db, rack.room, cage.cage_code, cage.strain, cage_id=cage.id)
        cage.room = rack.room
    p.rack_id, p.position = data.rack_id, data.position
    db.add(p)
    db.add(TransferLog(action_type='调整笼位位置', mouse_codes=', '.join(m.mouse_code for m in cage.mice), mouse_count=len(cage.mice),
                       source_room=old['room'], target_room=cage.room, operator=user.username, date=today().isoformat(),
                       notes=json.dumps({'cage': cage.cage_code, 'before': old, 'after': data.model_dump()}, ensure_ascii=False)))
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, '该位置刚被其他人占用，请刷新')
    return {'message': '笼位位置已保存'}


class BirthDetails(StrictModel):
    expected_pair: Optional[str] = Field(None,max_length=64)
    parents: Optional[str] = Field(None, max_length=256)
    generation: Optional[str] = Field(None, max_length=64)
    notes: str = Field('', max_length=5000)


class LitterInput(BirthDetails):
    cage_id: int
    birth_date: dt.date
    count: Optional[int] = Field(None, ge=1, le=100)
    strain: str = Field(max_length=128)


@router.get('/cages/{cage_id}/litter-defaults')
def preview_litter(cage_id: int, birth_date: dt.date, db: Session = Depends(get_db), user=Depends(editor)):
    cage = cage_use.active_cage(db, cage_id)
    if not cage or birth_date > today(): raise HTTPException(422, '请核对笼位和出生日期')
    require_strain_manager(db, cage.strain, user)
    return litter_defaults(db, cage, birth_date)


@router.post('/litters')
def add_litter(data: LitterInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    cage = cage_use.active_cage(db, data.cage_id)
    if not cage or data.birth_date > today(): raise HTTPException(422, '请核对笼位和出生日期')
    require_strain_manager(db, data.strain, user)
    require_strain_manager(db, cage.strain, user)
    if cage.strain != data.strain: raise HTTPException(422, '整窝品系须与笼位一致')
    if not cage_use.occupied(db, cage.id):
        cage_use.check_reservation(db, cage)
    litter = register_litter(db, cage, data, author=user.username)
    db.commit()
    return {'id': litter.id}


@router.get('/tail-queue')
def tail_queue(include_upcoming: bool = False, strain: str = '', responsible: str = '', scope: Optional[Literal['mine','all']] = None, db: Session = Depends(get_db), user=Depends(require_auth)):
    config = get_config(db)
    teams = strain_teams(db)
    query = MouseListQuery(scope=scope, strain=strain, responsible=responsible, pending=True)
    rows = []
    for mouse in matching_mouse_rows(db, user, query, config, with_breeding=False):
        due = dt.date.fromisoformat(mouse['dob']) + dt.timedelta(days=config['tail_age_days'])
        rows.append({'kind': 'mouse', 'count': 1, 'due': True, 'due_date': due.isoformat(), **mouse})
    query = db.query(Litter, Cage).join(Cage, Litter.cage_id == Cage.id).filter(
        Litter.strain == Cage.strain, cage_use.active_cage_filter(),
        or_(Litter.count > Litter.tagged_count, Litter.quantity_unknown == True), Litter.tail_excluded == False)
    if scope == 'mine' or (scope is None and user.role == 'researcher'):
        query = query.filter(Litter.strain.in_(owned_strains(db, user)))
    if strain:
        query = query.filter(Litter.strain == strain)
    for l, cage in query:
        if responsible and responsible not in teams.get(l.strain, []): continue
        due_date = dt.date.fromisoformat(l.birth_date)+dt.timedelta(days=config['tail_age_days'])
        if due_date > today() and not include_upcoming: continue
        rows.append({'kind': 'litter', 'id': l.id, 'count': None if l.quantity_unknown else l.count-l.tagged_count, 'due': due_date <= today(), 'due_date': due_date.isoformat(),
                     'strain': l.strain, 'parents': l.parents, 'generation': l.generation, 'dob': l.birth_date,
                     'cage_id': l.cage_id, 'cage_code': cage.cage_code if cage else '', 'mouse_code': '未编号幼鼠',
                     'room': cage.room if cage else '', 'gender': '未知'})
    return rows


class LitterExclusion(StrictModel):
    excluded: bool


@router.put('/litters/{litter_id}/tail-exclusion')
def exclude_litter(litter_id: int, data: LitterExclusion, db: Session = Depends(get_db), user=Depends(editor)):
    from backend.app.routers.workplans import begin_write, require_active_litter, sync_litter_reservations
    begin_write(db)
    l = db.get(Litter, litter_id)
    if not l: raise HTTPException(404, '整窝记录不存在')
    require_active_litter(db,l,user)
    l.tail_excluded = data.excluded
    sync_litter_reservations(db,l,None if l.quantity_unknown else l.count-l.tagged_count,preserve_total=True)
    db.commit()
    return {'id': l.id}


class GelPage(StrictModel):
    id: str = Field(min_length=1, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')
    gene: str = Field(min_length=1, max_length=64)
    image_ids: list[int] = Field(default_factory=list, max_length=20)
    notes: str = Field('', max_length=10000)
    annotations: list[GelAnnotation] = Field(default_factory=list, max_length=20)


class Sample(StrictModel):
    key: str = Field(min_length=1, max_length=64)
    mouse_id: Optional[int] = None
    litter_id: Optional[int] = None
    mouse_code: str = Field('', max_length=64)
    gender: Literal['M', 'F', '未知'] = '未知'
    dob: Optional[dt.date] = None
    cage_id: Optional[int] = None
    parents: str = Field('', max_length=128)
    generation: str = Field('', max_length=64)
    results: dict[str, Optional[str]] = Field(default_factory=dict)


class BatchInput(StrictModel):
    title: str = Field(min_length=1, max_length=160)
    strain: str = Field(min_length=1, max_length=128)
    pages: list[GelPage] = Field(default_factory=list, max_length=20)
    samples: list[Sample] = Field(default_factory=list, max_length=500)
    version: Optional[int] = None
    sampled_at: Optional[dt.date] = None
    recorded_on: Optional[dt.date] = None


def get_batch(db, batch_id, user, write=False):
    b = db.get(GenotypingBatch, batch_id)
    if not b: raise HTTPException(404, '鉴定批次不存在')
    if write or not (b.data or {}).get('committed'):
        require_strain_manager(db, b.strain, user)
    return b


def reserve_id(db, model, key, floor=0):
    counter = db.get(LabConfig, key)
    value = max(int(counter.value) if counter else 0, db.query(func.max(model.id)).scalar() or 0, floor)
    if counter: counter.value = value + 1
    else: db.add(LabConfig(key=key, value=value + 1))
    return value + 1


def batch_view(b, db, detail=True):
    result = {'id': b.id, 'title': b.title, 'strain': b.strain, 'owner': b.owner, 'version': b.version,
              'created_at': b.created_at, 'updated_at': b.updated_at,
              'committed': bool(b.data.get('committed')), 'recorded_on': batch_date(b)}
    if detail:
        result.update({k: v for k, v in b.data.items() if not k.startswith('_')})
        result['recorded_on'] = batch_date(b)
        if result['committed']:
            ids = {item.get('mouse_id') for item in [*b.data.get('samples', []), *b.data.get('applied', [])]}
            result['current_codes'] = {str(mid): code for mid, code in db.query(Mouse.id, Mouse.mouse_code)
                                       .filter(Mouse.id.in_(ids))} if ids else {}
        result['images'] = [{'id': i.id, 'page_id': i.page_id, 'path': i.path, 'original_name': i.original_name,
                             'annotated_path': b.data.get('annotation_files', {}).get(str(i.id))}
                            for i in db.query(GenotypingImage).filter_by(batch_id=b.id)]
    return result


@router.get('/batches')
def list_batches(db: Session = Depends(get_db), user=Depends(require_auth)):
    query = db.query(GenotypingBatch)
    if user.role == 'researcher':
        query = query.filter(GenotypingBatch.strain.in_(owned_strains(db,user)))
    elif user.role != 'admin':
        query = query.filter(func.json_extract(GenotypingBatch.data, '$.committed') == 1)
    return [batch_view(b, db, False) for b in query.order_by(GenotypingBatch.id.desc())]


@router.get('/batches/{batch_id}')
def read_batch(batch_id: int, db: Session = Depends(get_db), user=Depends(require_auth)):
    return batch_view(get_batch(db, batch_id, user), db)


@router.get('/batches/{batch_id}/sample-groups')
def batch_sample_groups(batch_id: int, mouse_id: int = Query(..., ge=1), db: Session = Depends(get_db), user=Depends(editor)):
    batch=get_batch(db,batch_id,user,True)
    return genotyping_selection.sample_groups(db,batch,mouse_id)


@router.get('/batches/{batch_id}/result-options')
def batch_result_options(batch_id: int, gene: str = Query(..., min_length=1, max_length=64), db: Session = Depends(get_db), user=Depends(editor)):
    batch=get_batch(db,batch_id,user,True)
    return genotyping_selection.result_options(db,batch.strain,gene.strip())


@router.put('/batches/{batch_id}')
def save_batch(batch_id: int, data: BatchInput, db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    if not data.title.strip() or not data.strain.strip(): raise HTTPException(422, '请填写批次名称和品系')
    require_strain_manager(db, data.strain.strip(), user)
    if len({p.id for p in data.pages}) != len(data.pages) or len({p.gene.strip() for p in data.pages}) != len(data.pages):
        raise HTTPException(422, '页面ID和基因名称不可重复')
    if any(not p.gene.strip() for p in data.pages): raise HTTPException(422, '基因名称不能为空')
    if len({s.key for s in data.samples}) != len(data.samples): raise HTTPException(422, '样本行不可重复')
    if data.sampled_at and data.sampled_at > today(): raise HTTPException(422, '剪尾日期不能晚于今天')
    if data.recorded_on and data.recorded_on > today(): raise HTTPException(422, '填写日期不能晚于今天')
    b = get_batch(db, batch_id, user, True) if batch_id else GenotypingBatch(owner=user.username, data={})
    if not batch_id: b.id = reserve_id(db, GenotypingBatch, 'sequence:genotyping-batch')
    if batch_id and b.data.get('committed'): raise HTTPException(409, '该批次已归档；复检请新建批次')
    if batch_id and data.version != b.version: raise HTTPException(409, '批次已被更新，请重新打开后编辑')
    if batch_id and user.role != 'admin' and b.strain != data.strain.strip():
        raise HTTPException(403, '负责人不能更换批次所属品系')
    images = {i.id: i for i in db.query(GenotypingImage).filter_by(batch_id=batch_id)} if batch_id else {}
    if images and b.strain != data.strain.strip():
        raise HTTPException(409, '已有胶图的批次不能更换品系，请新建批次')
    # A previously unopened draft can still arrive from an old page after a rename.
    linked_ids = [s.mouse_id for s in data.samples if s.mouse_id]
    if linked_ids:
        linked = dict(db.query(Mouse.id, Mouse.mouse_code).filter(Mouse.id.in_(linked_ids),
                                                                  Mouse.strain == data.strain.strip()).all())
        if any(s.mouse_id in linked and linked[s.mouse_id] != s.mouse_code.strip() for s in data.samples):
            raise HTTPException(409, '样本耳标已变化，请核对最新档案后再保存草稿')
    previous_pages = {p['id']: p for p in b.data.get('pages', [])}
    if set(images) != {image_id for page in data.pages for image_id in page.image_ids}:
        raise HTTPException(409, '已有胶图不能从页面移除，请刷新后核对')
    for page in data.pages:
        if any(i not in images or images[i].page_id != page.id for i in page.image_ids): raise HTTPException(422, '胶图不属于此批次或此基因页面')
        if len({a.image_id for a in page.annotations}) != len(page.annotations):
            raise HTTPException(422, '同一胶图的标注不能重复')
        if any(a.image_id not in page.image_ids for a in page.annotations):
            raise HTTPException(422, '标注必须属于当前页面的胶图')
        if page.id in previous_pages and any(i.page_id == page.id for i in images.values()) and page.gene != previous_pages[page.id]['gene']:
            raise HTTPException(409, '已有胶图的基因页不能改名，请增加新的基因页')
    b.title, b.strain = data.title.strip(), data.strain.strip()
    previous_files = b.data.get('_files', [])
    recorded_on = data.recorded_on.isoformat() if data.recorded_on else batch_date(b)
    b.data = {**data.model_dump(mode='json', exclude={'title', 'strain', 'version'}),
              'recorded_on': recorded_on, '_files': previous_files}
    if batch_id: b.version += 1
    db.add(b)
    db.flush()
    db.add(TransferLog(action_type='保存鉴定草稿', mouse_codes='', mouse_count=len(data.samples), operator=user.username,
                       date=today().isoformat(), notes=f'批次 #{b.id}：{b.title}；版本 {b.version}'))
    retired = write_batch_files(b, db)
    db.commit()
    cleanup_files(retired)
    return batch_view(b, db)


def safe_component(value):
    clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', value).strip(' .')[:70] or '未命名'
    if clean.upper().split('.')[0] in {'CON','PRN','AUX','NUL', *[f'COM{i}' for i in range(1,10)], *[f'LPT{i}' for i in range(1,10)]}:
        clean = '_' + clean
    return clean


def batch_date(batch):
    if batch.data.get('recorded_on'):
        return dt.date.fromisoformat(batch.data['recorded_on']).isoformat()
    if batch.created_at:
        created = batch.created_at.replace(tzinfo=dt.timezone.utc) if batch.created_at.tzinfo is None else batch.created_at
        return created.astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat()
    return today().isoformat()


def archive_path(relative):
    base = Path(DATA_DIR).resolve()
    candidate = (base / relative).resolve()
    if not candidate.is_relative_to(base) or Path(relative).parts[0] not in ('鼠尾鉴定', 'genotyping'):
        raise HTTPException(422, '鉴定文件保存路径无效')
    return candidate


def batch_folder(batch):
    relative = Path('鼠尾鉴定') / safe_component(batch.strain) / batch_date(batch)
    folder = archive_path(relative)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def atomic_write(path, content):
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('xb') as stream: stream.write(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_batch_files(batch, db):
    """Snapshot every gene and sample beside its images; DB remains authoritative."""
    base, folder = Path(DATA_DIR).resolve(), batch_folder(batch)
    previous = set(batch.data.get('_files', []))
    images = db.query(GenotypingImage).filter_by(batch_id=batch.id).all()
    pages = {p['id']: p for p in batch.data.get('pages', [])}
    for item in images:
        previous.add(item.path)
        original = archive_path(item.path)
        if original.parent != folder:
            if not original.is_file(): raise HTTPException(409, '胶图文件缺失，请先恢复附件备份')
            gene = pages.get(item.page_id, {}).get('gene', '基因')
            target = folder / f'{batch_date(batch)}_{safe_component(gene)}_batch{batch.id}_image{item.id}{original.suffix}'
            atomic_write(target, original.read_bytes())
            item.path = target.relative_to(base).as_posix()
    stem = f'鉴定批次_{batch.id}'
    paths = [folder / (stem+'.json'), folder / (stem+'.csv')]
    annotation_files = {}
    for item in images:
        page = pages.get(item.page_id, {})
        annotation = next((a for a in page.get('annotations', []) if a['image_id'] == item.id), None)
        if annotation and annotation.get('shapes'):
            original = archive_path(item.path)
            if not original.is_file(): raise HTTPException(409, '胶图文件缺失，请先恢复附件备份')
            target = folder / (original.stem + '-annotated.svg')
            atomic_write(target, annotated_svg(original.read_bytes(), item.content_type, annotation))
            annotation_files[str(item.id)] = target.relative_to(base).as_posix()
    current = {i.path for i in images} | {p.relative_to(base).as_posix() for p in paths} | set(annotation_files.values())
    updated = copy.deepcopy(batch.data)
    updated.update(recorded_on=batch_date(batch), _files=sorted(previous | current),
                   annotation_files=annotation_files,
                   archive_directory=folder.relative_to(base).as_posix(),
                   data_files=[p.relative_to(base).as_posix() for p in paths])
    batch.data = updated
    for path, content in zip(paths, batch_snapshot_bytes(batch, images)):
        atomic_write(path, content)
    db.flush()
    return previous - current


def batch_snapshot_bytes(batch, images):
    updated = batch.data
    pages = {p['id']: p for p in updated.get('pages', [])}
    snapshot = {'id':batch.id, 'title':batch.title, 'strain':batch.strain, 'owner':batch.owner,
                'version':batch.version, **{k:v for k,v in updated.items() if not k.startswith('_')},
                'images':[{'id':i.id,'page_id':i.page_id,'path':i.path,'original_name':i.original_name} for i in images]}
    json_bytes = json.dumps(snapshot, ensure_ascii=False, indent=2).encode('utf-8')
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    genes = list(pages.values())
    def csv_text(value):
        return "'" + value if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')) else value
    writer.writerow(['鼠号','性别','出生日期','代数','笼位ID','亲本','实际剪尾日期','填写日期']+[csv_text(p['gene']) for p in genes])
    for sample in updated.get('samples', []):
        values=[sample.get(k) for k in ['mouse_code','gender','dob','generation','cage_id','parents']]
        values += [updated.get('sampled_at'), updated['recorded_on']]
        values += [(sample.get('results') or {}).get(p['id']) or '' for p in genes]
        # Keep Excel from evaluating user-entered identifiers as formulas.
        writer.writerow([csv_text(v) for v in values])
    return json_bytes, output.getvalue().encode('utf-8-sig')


def commit_ear_change(db, drafts):
    # Only refresh existing draft JSON/CSV. A failed publish or commit must
    # leave neither a partial batch nor an updated file with the old DB version.
    backups = {}
    try:
        for draft in drafts:
            paths = draft.data.get('data_files') or []
            if not paths:
                continue
            expected = [f'鉴定批次_{draft.id}.{ext}' for ext in ('json', 'csv')]
            if [Path(p).name for p in paths] != expected:
                raise HTTPException(409, '鉴定草稿快照路径异常，请先核对原批次')
            images = db.query(GenotypingImage).filter_by(batch_id=draft.id).all()
            for relative, content in zip(paths, batch_snapshot_bytes(draft, images)):
                target = archive_path(relative)
                if not target.is_file():
                    raise HTTPException(409, '鉴定草稿快照缺失，请先重新保存该草稿')
                original = target.read_bytes()
                atomic_write(target, content)
                backups[target] = original
        db.commit()
    except Exception as exc:
        db.rollback()
        for target, content in backups.items():
            atomic_write(target, content)
        if isinstance(exc, OSError):
            raise HTTPException(409, '鉴定草稿文件被占用或无法写入，请关闭文件后重试') from exc
        raise


def cleanup_files(paths):
    failures = []
    for relative in paths:
        try: archive_path(relative).unlink(missing_ok=True)
        except OSError: failures.append(relative)
    return failures


@router.delete('/batches/{batch_id}')
def delete_batch(batch_id: int, version: int = Query(..., ge=1), db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    batch = get_batch(db, batch_id, user, True)
    if batch.data.get('committed'): raise HTTPException(409, '已归档鉴定不能按草稿删除')
    if batch.version != version: raise HTTPException(409, '草稿已被更新，请重新打开后删除')
    images = db.query(GenotypingImage).filter_by(batch_id=batch_id).all()
    files = set(batch.data.get('_files', [])) | {i.path for i in images}
    for relative in files:
        archive_path(relative)
        if db.query(GenotypingImage).filter(GenotypingImage.path == relative, GenotypingImage.batch_id != batch_id).first():
            raise HTTPException(409, '附件被其他批次引用，不能删除')
    for image in images: db.delete(image)
    reserve_id(db, GenotypingBatch, 'sequence:genotyping-batch', batch_id)
    reserve_id(db, GenotypingImage, 'sequence:genotyping-image', max((i.id for i in images), default=0))
    db.flush()
    db.add(TransferLog(action_type='删除鉴定草稿', mouse_codes='', mouse_count=0, operator=user.username,
                       date=today().isoformat(), notes=f'删除草稿 #{batch.id}：{batch.title}；小鼠档案不变。'))
    db.delete(batch)
    db.commit()
    pending = cleanup_files(files)
    return {'message':'草稿已删除', 'file_cleanup_pending':pending}


@router.post('/batches/{batch_id}/pages/{page_id}/images')
async def upload_image(batch_id: int, page_id: str, file: UploadFile = File(...),
                       version: int = Query(..., ge=1), db: Session = Depends(get_db), user=Depends(editor)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    b = get_batch(db, batch_id, user, True)
    if b.data.get('committed'): raise HTTPException(409, '已归档批次不可再上传')
    if b.version != version:
        raise HTTPException(409, '批次样本或页面已更新，请重新打开并核对泳道后上传')
    page = next((p for p in b.data.get('pages', []) if p['id'] == page_id), None)
    if not page: raise HTTPException(404, '请先保存该基因页面')
    content = await file.read(20*1024*1024+1)
    if len(content) > 20*1024*1024: raise HTTPException(413, '单张胶图不能超过20MB')
    if content.startswith(b'\x89PNG\r\n\x1a\n'): ext, mime = 'png', 'image/png'
    elif content.startswith(b'\xff\xd8\xff'): ext, mime = 'jpg', 'image/jpeg'
    elif content[:4] == b'RIFF' and content[8:12] == b'WEBP': ext, mime = 'webp', 'image/webp'
    else: raise HTTPException(422, '请上传 PNG、JPEG 或 WebP 图片')
    base = Path(DATA_DIR).resolve()
    if len(page.get('image_ids', [])) >= 20: raise HTTPException(422, '每个基因页最多20张胶图')
    folder = batch_folder(b)
    name = f'{batch_date(b)}_{safe_component(page["gene"])}_batch{b.id}_{uuid.uuid4().hex[:12]}.{ext}'
    path = folder/name
    with path.open('xb') as output: output.write(content)
    image = GenotypingImage(id=reserve_id(db, GenotypingImage, 'sequence:genotyping-image'),
                            batch_id=b.id, page_id=page_id, path=path.relative_to(base).as_posix(),
                            original_name=(file.filename or '')[:256], content_type=mime)
    db.add(image)
    db.flush()
    updated = copy.deepcopy(b.data)
    next(p for p in updated['pages'] if p['id'] == page_id).setdefault('image_ids', []).append(image.id)
    b.data = updated
    b.version += 1
    db.add(TransferLog(action_type='上传鉴定胶图', mouse_codes='', mouse_count=0, operator=user.username,
                       date=today().isoformat(), notes=f'批次 #{b.id}；基因 {page["gene"]}；图片 #{image.id}'))
    retired = write_batch_files(b, db)
    db.commit()
    cleanup_files(retired)
    return batch_view(b, db)


@router.get('/images/{image_id}')
def read_image(image_id: int, annotated: bool = False, db: Session = Depends(get_db), user=Depends(require_auth)):
    i = db.get(GenotypingImage, image_id)
    if not i: raise HTTPException(404, '胶图不存在')
    batch = db.get(GenotypingBatch, i.batch_id)
    require_download_strain(db, batch.strain if batch else None, user)
    base = Path(DATA_DIR).resolve()
    relative = batch.data.get('annotation_files', {}).get(str(i.id)) if annotated and batch else i.path
    if not relative: raise HTTPException(404, '此胶图尚无已保存标注')
    path = (base/relative).resolve()
    if not path.is_relative_to(base) or not path.is_file(): raise HTTPException(404, '胶图文件不存在')
    return FileResponse(path, media_type='image/svg+xml' if annotated else i.content_type,
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store',
                                 'Content-Security-Policy': "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"})


class CommitInput(StrictModel):
    version: int


@router.post('/batches/{batch_id}/commit')
def commit_batch(batch_id: int, request: CommitInput, db: Session = Depends(get_db), user=Depends(editor)):
    # An immediate transaction serializes count consumption, ear-tag creation,
    # and version checks, preventing two windows from allocating the same pups.
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    b = get_batch(db, batch_id, user, True)
    if b.version != request.version: raise HTTPException(409, '批次已更新，请重新打开')
    if b.data.get('committed'): raise HTTPException(409, '本批次已归档，不能重复写入')
    notice = apply_batch_results(b, db, user)
    retired = write_batch_files(b, db)
    db.commit()
    cleanup_files(retired)
    return {**batch_view(b, db), 'ear_tag_notice': notice}


def apply_batch_results(b, db, user):
    """Caller holds the write lock and has checked batch version and ownership.

    Do not commit here. All batches from one gel board must succeed together.
    """
    data = BatchInput(title=b.title, strain=b.strain, version=b.version, **{k: v for k,v in b.data.items() if k in ('pages','samples','sampled_at','recorded_on')})
    if not data.samples or not data.pages: raise HTTPException(422, '请添加基因页面和样本')
    if not data.sampled_at and any(not s.mouse_id for s in data.samples):
        raise HTTPException(422, '新建小鼠档案请填写实际剪尾日期；补充已有小鼠的鉴定可留空')
    codes = [s.mouse_code.strip() for s in data.samples]
    if not all(codes) or len(codes) != len(set(codes)): raise HTTPException(422, '每只样本需要独立且不重复的鼠号')
    identities = [parse_identity(code) or ('literal', code) for code in codes]
    if len(identities) != len(set(identities)): raise HTTPException(422, '同一前缀的补零写法属于同一耳标，请检查重复样本')
    new_sample_codes = [s.mouse_code.strip() for s in data.samples if not s.mouse_id]
    if new_sample_codes:
        archive_ancient_dead_tags(db, new_sample_codes, user=user, exclude_batch_id=b.id)
        used_identities = {(prefix, number) for prefix, number, width in historical_tags(db, exclude_batch_id=b.id)}
        occupied = {code for code, in db.query(Mouse.mouse_code).filter(Mouse.mouse_code.in_(new_sample_codes))}
    if any(any(c in code for c in ',;\n\r') for code in codes): raise HTTPException(422, '一个样本行只能填写一个鼠号')
    notice = reservation_notice(db, [code for code, sample in zip(codes, data.samples) if not sample.mouse_id])
    from backend.app.routers.workplans import require_tail_date, require_litter_not_deleted, sync_litter_reservations
    from backend.app.services.genotype_service import merge_legacy_results, has_genotype_result
    allowed_pages = {p.id for p in data.pages}
    configured = get_config(db).get('strain_genes', {}).get(b.strain, [])
    # Board pages follow the user's selection order. Without a configured
    # mapping only the original column names refer to positional results.
    from_board = bool(b.data.get('gel_board'))
    legacy_genes = configured or (['基因1', '基因2'] if from_board else [page.gene for page in data.pages])
    existing_ids = [s.mouse_id for s in data.samples if s.mouse_id]
    ear_identity.require_identified(db, existing_ids)
    existing = {m.id: m for m in db.query(Mouse).filter(Mouse.id.in_(existing_ids))} if existing_ids else {}
    profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_(existing_ids))} if existing_ids else {}
    sampled_ids = {mid for mid, in db.query(MouseStatusEvent.mouse_id).filter(
        MouseStatusEvent.mouse_id.in_(existing_ids), MouseStatusEvent.kind == '剪尾',
        MouseStatusEvent.on_date == data.sampled_at.isoformat())} if data.sampled_at and existing_ids else set()
    target_cages = {}
    open_litters = set()
    new_cage_ids = {s.cage_id for s in data.samples if s.cage_id and not s.mouse_id}
    if new_cage_ids:
        for cage in db.query(Cage).filter(Cage.id.in_(new_cage_ids), cage_use.active_cage_filter()):
            if cage.strain != b.strain:
                raise HTTPException(422, '新小鼠笼位须属于本品系')
            cage_use.check_reservation(db, cage)
            target_cages[cage.id] = cage
        open_litters = set(db.query(Litter.cage_id, Litter.birth_date).filter(
            Litter.cage_id.in_(new_cage_ids),
            or_(Litter.quantity_unknown.is_(True), Litter.count > Litter.tagged_count)))
    if data.sampled_at and data.sampled_at > today():
        raise HTTPException(422, '剪尾日期不能晚于今天')
    consumed = {}
    consumed_sexes = {}
    applied = []
    for s in data.samples:
        if set(s.results) - allowed_pages or any(len(v or '') > 64 for v in s.results.values()): raise HTTPException(422, '基因结果字段无效')
        m = existing.get(s.mouse_id)
        newly_created = m is None
        if s.mouse_id and not m: raise HTTPException(404, '样本对应的小鼠已不存在')
        if m and m.mouse_code != s.mouse_code.strip(): raise HTTPException(409, '已有小鼠编号不可在鉴定页面改写')
        if m and m.status in ('死亡', '下落不明', '淘汰'):
            raise HTTPException(422, '不能将死亡或下落不明档案作为本次剪尾小鼠')
        if data.sampled_at:
            require_tail_date(m.dob if m else (s.dob.isoformat() if s.dob else ''), data.sampled_at)
        if m and m.strain != b.strain: raise HTTPException(422, '样本品系与批次不同')
        if not m:
            if s.mouse_code.strip() in occupied: raise HTTPException(409, f'鼠号 {s.mouse_code} 已存在，请从待剪尾列表选择该鼠')
            if parse_identity(s.mouse_code) in used_identities:
                raise HTTPException(409, f'鼠号 {s.mouse_code} 已用于历史档案或其他鉴定草稿，请核对（大小写分别编号）')
            if not s.dob or s.dob > today(): raise HTTPException(422, '新小鼠需填写有效出生日期')
            if s.cage_id is not None and s.cage_id not in target_cages:
                raise HTTPException(422, '新小鼠笼位须属于本品系')
            if not s.litter_id and (s.cage_id, s.dob.isoformat()) in open_litters:
                raise HTTPException(409, '此笼同日已有未编号整窝，请从对应窝次添加样本')
            if s.litter_id:
                require_litter_not_deleted(db, s.litter_id)
                l = db.get(Litter, s.litter_id)
                if not l or l.strain != b.strain or l.cage_id != s.cage_id or l.birth_date != s.dob.isoformat(): raise HTTPException(422, '整窝来源和样本信息不一致')
                consumed[l.id] = consumed.get(l.id, 0)+1
                consumed_sexes.setdefault(l.id, []).append(s.gender)
                if l.quantity_unknown: raise HTTPException(409, '这窝数量未知，请先在小鼠列表补充实际数量，再建立个体档案')
                if l.tagged_count + consumed[l.id] > l.count: raise HTTPException(409, '这窝未编号幼鼠余量不足')
            m = Mouse(mouse_code=s.mouse_code.strip(), strain=b.strain, gender=s.gender, dob=s.dob.isoformat(),
                      parents=s.parents, cage_id=s.cage_id, status='在笼' if s.cage_id else '出笼')
            if s.cage_id: m.source_room = target_cages[s.cage_id].room
            db.add(m)
            db.flush()
        # Batch write permission and each existing mouse strain were checked under this lock.
        p = profiles.get(m.id)
        if p is None:
            p = MouseProfile(mouse_id=m.id, generation='', gene_results={})
            db.add(p)
        if not p.responsible: p.responsible = user.username
        if not p.generation and (newly_created or user.role == 'admin'): p.generation = s.generation
        if data.sampled_at:
            p.tail_sampled_at = max(p.tail_sampled_at or '', data.sampled_at.isoformat())
            if m.id not in sampled_ids:
                db.add(MouseStatusEvent(
                    mouse_id=m.id, kind='剪尾', on_date=data.sampled_at.isoformat(),
                    note=f'鉴定批次 #{b.id}：{b.title}', source='genotyping', author=user.username,
                ))
        results = merge_legacy_results(m, p.gene_results, configured)
        named_results = {page.gene: (s.results.get(page.id) or '').strip() for page in data.pages
                         if has_genotype_result(s.results.get(page.id))}
        if not from_board:
            for page in data.pages:
                results.setdefault(page.gene, (s.results.get(page.id) or '').strip())
        results.update(named_results)
        p.gene_results = results
        gts = [named_results.get(g) for g in legacy_genes[:3]] + [None]*3
        record = GenotypeRecord(mouse_id=m.id, mouse_code=m.mouse_code, strain=m.strain, gender=m.gender, dob=m.dob, parents=m.parents,
                                test_date=today().isoformat(), genotype_1=gts[0], genotype_2=gts[1], genotype_3=gts[2],
                                op_record=user.username, notes=json.dumps({'batch_id': b.id, 'genes': named_results, 'sampled_at': data.sampled_at.isoformat() if data.sampled_at else None}, ensure_ascii=False))
        if named_results:
            db.add(record)
        if gts[0] is not None: m.genotype_1 = gts[0]
        if gts[1] is not None: m.genotype_2 = gts[1]
        if named_results: m.test_date = today().isoformat()
        applied.append({'key': s.key, 'mouse_id': m.id, 'mouse_code': m.mouse_code})
    for litter_id, count in consumed.items():
        l = db.get(Litter, litter_id)
        l.tagged_count += count
        sync_litter_reservations(db, l, l.count - l.tagged_count, newly_tagged_sexes=consumed_sexes[litter_id])
    updated = copy.deepcopy(b.data)
    updated.update(committed=True, applied=applied, committed_at=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat())
    b.data = updated
    remember_tags(db, codes)
    b.version += 1
    db.add(TransferLog(action_type='基因鉴定', mouse_codes=', '.join(codes), mouse_count=len(codes), operator=user.username,
                       date=today().isoformat(), notes=f'鉴定工作台批次 #{b.id}：{b.title}；每基因结果与胶图已归档。'))
    return notice
