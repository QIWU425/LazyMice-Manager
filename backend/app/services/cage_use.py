"""Keep each use of a cage number distinct from its historical uses."""
import datetime as dt

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text

from backend.app.models.models import Cage, Mouse
from backend.app.models.qiwulab import CageProfile, CageRelease, Litter, Rack, StrainTransfer
from backend.app.services.breeding_transitions import phase_for


ABSENT = ('死亡', '出笼', '下落不明')


def check_number(db, room, code, strain, *, cage_id=None, reuse_id=None):
    """The current occupant and previous use must be checked under the same write lock."""
    matches = db.query(Cage).filter(Cage.room == room, Cage.cage_code == code)
    if matches.filter(Cage.id != cage_id, active_cage_filter()).first():
        raise HTTPException(409, '房间内笼号已存在')
    archived = (matches.join(CageRelease).filter(CageRelease.released_at.is_not(None))
                .order_by(CageRelease.released_at.desc(), Cage.id.desc()).first())
    if archived and (cage_id or reuse_id != archived.id or archived.strain != strain):
        raise HTTPException(409, '此笼号在待使用清单中，请新建笼位并选择同房间、同品系的可复用笼号')
    if not archived and reuse_id is not None:
        raise HTTPException(409, '待使用笼号已变化，请刷新后重试')


def active_cage_filter():
    return Cage.id.not_in(select(CageRelease.cage_id).where(CageRelease.released_at.is_not(None)))


def active_cage(db, cage_id):
    return db.query(Cage).filter(Cage.id == cage_id, active_cage_filter()).first() if cage_id else None


def awaiting_breeding_pair(db, cage_id):
    profile = db.get(CageProfile, cage_id)
    return bool(profile and profile.kind == '繁育笼' and phase_for(db, cage_id).get('mode') == 'waiting')


def occupied(db, cage_id):
    mice = db.query(Mouse.id).filter(Mouse.cage_id == cage_id,
        or_(Mouse.status.is_(None), Mouse.status.notin_(ABSENT)))
    litters = db.query(Litter.id).filter(Litter.cage_id == cage_id,
        or_(Litter.quantity_unknown.is_(True), Litter.count > func.coalesce(Litter.tagged_count, 0)))
    return mice.first() is not None or litters.first() is not None


def reservations(db):
    """Find target cages held by split items that are still awaiting a result."""
    pairs = db.execute(text('''
        SELECT CAST(json_extract(item.value, '$.target_cage_id') AS INTEGER), plan.id
        FROM qiwulab_work_plans AS plan, json_each(plan.items) AS item
        WHERE json_extract(plan.status_data, '$.deleted_at') IS NULL
          AND json_extract(plan.status_data, '$.execution_closed') IS NULL
          AND (COALESCE(json_extract(plan.status_data, '$.execution_review'), 0)
               OR COALESCE(json_extract(plan.status_data, '$.processing.at'), '') = '')
          AND json_extract(item.value, '$.kind') = 'split'
          AND COALESCE(json_extract(item.value, '$.result.state'), '') NOT IN ('done', 'not_done')
    ''')).all()
    result = {}
    for cage_id, plan_id in pairs:
        if cage_id is not None:
            result.setdefault(cage_id, set()).add(plan_id)
    for cage_id, in db.query(StrainTransfer.target_cage_id).filter_by(status='pending'):
        if cage_id is not None:
            result.setdefault(cage_id, set()).add(None)
    return result


def check_reservation(db, cage, plan_id=None, *, completing=False):
    plans = reservations(db).get(cage.id, set())
    others = plans if plan_id is None else plans - {plan_id}
    if others:
        raise HTTPException(409, f'{cage.cage_code} 已由其他任务预留，请选择其他笼位')


def rack_label(db, profile):
    rack = db.get(Rack, profile.rack_id) if profile and profile.rack_id else None
    if not rack or profile.position is None or not rack.columns:
        return ''
    coordinate = f'{rack.rows - profile.position // rack.columns}{chr(65 + profile.position % rack.columns)}'
    return f'{rack.room} · {rack.name} · {coordinate}'


def release(db, row, user, reason):
    row.released_at = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    row.rack_label = rack_label(db, db.get(CageProfile, row.cage_id))
    row.released_by = user.username
    row.reason = reason


def after_departures(db, cage_ids, user, on_date):
    cage_ids = set(cage_ids) - {None}
    if not cage_ids:
        return
    db.flush()
    pending = reservations(db)
    for cage_id in cage_ids:
        cage = active_cage(db, cage_id)
        if not cage or occupied(db, cage_id) or awaiting_breeding_pair(db, cage_id):
            continue
        row = db.get(CageRelease, cage_id)
        if row is None:
            row = CageRelease(cage_id=cage_id, cleared_on=on_date.isoformat())
            db.add(row)
        else:
            row.cleared_on = on_date.isoformat()
        if cage_id not in pending:
            release(db, row, user, '本轮实际清空')


def after_mouse_updates(db, previous_cages, user, on_date):
    after_departures(db, (cage_id for mouse, cage_id in previous_cages if mouse.cage_id != cage_id), user, on_date)


def after_reservations_removed(db, cage_ids, user):
    cage_ids = set(cage_ids) - {None}
    if not cage_ids:
        return
    db.flush()
    pending = reservations(db)
    for cage_id in cage_ids - pending.keys():
        row = db.get(CageRelease, cage_id)
        if row is None or row.released_at is not None:
            continue
        if occupied(db, cage_id) or awaiting_breeding_pair(db, cage_id):
            db.delete(row)
        else:
            release(db, row, user, '本轮已清空，后续入笼预约已结束')


def cancel_activation(db, cage, user, on_date):
    if occupied(db, cage.id) or cage.id in reservations(db):
        raise HTTPException(409, '笼内还有小鼠、未确认整窝或入笼预约，请刷新后核对')
    row = db.get(CageRelease, cage.id)
    if row is None:
        row = CageRelease(cage_id=cage.id, cleared_on=on_date.isoformat())
        db.add(row)
    release(db, row, user, '人工确认取消启用')


def available_numbers(db, active):
    active_keys = {(c.room, c.cage_code) for c in active}
    available = []
    archived = db.query(Cage).join(CageRelease).filter(CageRelease.released_at.is_not(None))
    for cage in archived.order_by(CageRelease.released_at.desc(), Cage.id.desc()):
        key = (cage.room, cage.cage_code)
        if key not in active_keys:
            active_keys.add(key)
            available.append(cage)
    return available
