"""Compatibility boundaries for the original administrative forms."""
from fastapi import HTTPException
from backend.app.models.models import Cage, Mouse
from backend.app.models.qiwulab import Litter, CageProfile, WorkPlan
from backend.app.models.breeding import BreedingCycle
from backend.app.services import cage_use
from backend.app.services.breeding_transitions import capture, reconcile, cycle_closed
from backend.app.services.colony_actions import status_event


def require_complete_selection(data, mice):
    ids, codes = data.mouse_ids, getattr(data, 'mouse_codes', None)
    if not (ids or codes) or (ids and codes):
        raise HTTPException(422, '请使用一种方式选择小鼠')
    requested = ids or codes
    found = {m.id if ids else m.mouse_code for m in mice}
    if not mice or found != set(requested) or len(mice) != len(found):
        raise HTTPException(409, '部分小鼠已变更或不存在，本次未保存，请刷新重选')
    expected = getattr(data, 'expected_versions', None)
    if expected is not None and expected != {m.id: m.updated_at for m in mice}:
        raise HTTPException(409, '所选小鼠的档案已变化，请刷新重选')


def require_live(mice):
    if any(m.status in ('死亡','出笼','下落不明') for m in mice):
        raise HTTPException(409, '包含已离笼或下落不明的小鼠，请刷新重选')


def destination(db, room, code, mice):
    require_live(mice)
    strains = {m.strain or '' for m in mice}
    if len(strains) != 1:
        raise HTTPException(409, '不同品系不可混笼，请使用品系间移交')
    strain = strains.pop()
    cage = db.query(Cage).filter(Cage.room == room, Cage.cage_code == code, cage_use.active_cage_filter()).first()
    if not cage:
        cage_use.check_number(db, room, code, strain)
        cage = Cage(room=room, cage_code=code, strain=strain, gender=mice[0].gender or '未知')
        db.add(cage)
        db.flush()
    if (cage.strain or '') != strain:
        raise HTTPException(409, '跨品系请使用移交申请')
    cage_use.check_reservation(db, cage)
    return cage


def check_unlinked(db, cage):
    if db.query(Litter.id).filter_by(cage_id=cage.id).first() or cage.id in cage_use.reservations(db):
        raise HTTPException(409, '笼位已关联整窝或移入安排，请先核对')
    profile = db.get(CageProfile, cage.id)
    if (profile and profile.kind == '繁育笼') or any(not cycle_closed(db, c) for c in
          db.query(BreedingCycle).filter_by(cage_id=cage.id)):
        raise HTTPException(409, '笼位仍有关联繁殖记录，请在笼位管理中处理')
    for plan in db.query(WorkPlan):
        status = plan.status_data or {}
        if not status.get('deleted_at') and not status.get('execution_closed') and any(
                not i.get('result') and i.get('cage_id') == cage.id for i in plan.items or []):
            raise HTTPException(409, '笼位尚有待执行的清单项目')


def align_strain(db, mice, strain):
    ids = {m.id for m in mice}
    for cid in {m.cage_id for m in mice if m.cage_id and (m.strain or '') != strain}:
        cage = db.get(Cage, cid)
        if not cage or not cage.strain or cage.strain == strain:
            continue
        if not strain or any(m.id not in ids for m in cage.mice):
            raise HTTPException(409, '不能将部分在笼小鼠改为其他品系，请使用品系间移交')
        check_unlinked(db, cage)
        cage.strain = strain


def snapshot(db, mice, target=None):
    from backend.app.services.ear_identity import require_identified
    require_identified(db, [m.id for m in mice])
    locations = {m.cage_id for m in mice if m.cage_id}
    if target:
        locations.add(target.id)
    states = capture(db, locations)
    return states, [(m, m.cage_id, m.status) for m in mice]


def finish(db, before, user, when, reason):
    states, rows = before
    for m, _, old_status in rows:
        if old_status != m.status and m.status in ('死亡', '出笼', '下落不明'):
            status_event(db, user, m, '带出' if m.status == '出笼' else m.status, when, reason)
    if any(m.cage_id != cid for m, cid, _ in rows):
        reconcile(db, states, user, when, None)
    cage_use.after_mouse_updates(db, [(m,cid) for m,cid,_ in rows], user, when)
