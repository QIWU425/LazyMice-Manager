"""Actual colony changes shared by work-plan completion and the emergency system.

Every change writes three traces: the mouse/cage record itself, a TransferLog
entry for the change log, and a dated ColonyNote so the 最新备注 column and the
archive show when the procedure happened.
"""
import json
import re

from fastapi import HTTPException

from backend.app.models.models import Cage, Mouse, TransferLog
from backend.app.models.qiwulab import ColonyNote, MouseProfile, MouseStatusEvent
from backend.app.services import mouse_records, ear_identity
from backend.app.services.cage_use import active_cage
from backend.app.services.colony_access import require_strain_manager
from backend.app.services.breeding import record_parent_retirement

DONE_COLOR = 'green'


def note(db, user, text, mouse=None, cage=None, color=DONE_COLOR):
    db.add(ColonyNote(mouse_id=mouse.id if mouse else None, cage_id=cage.id if cage else None,
                      text=text, author=user.username, color=color))


def log(db, user, action, mice_codes, on_date, detail, source_room=None, target_room=None):
    codes = [c for c in mice_codes if c]
    db.add(TransferLog(action_type=action, mouse_codes=', '.join(codes), mouse_count=len(codes), operator=user.username,
                       date=on_date.isoformat(), source_room=source_room, target_room=target_room,
                       notes=json.dumps(detail, ensure_ascii=False)))


def status_event(db, user, mouse, kind, on_date, text, source='manual'):
    db.add(MouseStatusEvent(mouse_id=mouse.id, kind=kind, on_date=on_date.isoformat(), note=text,
                            source=source, author=user.username))


def live_mouse(db, mouse_id, user):
    m = db.get(Mouse, mouse_id)
    if not m or not mouse_records.is_alive(m) or m.status == '出笼':
        raise HTTPException(409, '小鼠已不在笼或不存在，请刷新')
    require_strain_manager(db, m.strain, user)
    ear_identity.require_identified(db, [m.id])
    return m


def retire(db, user, mouse, kind, on_date, reason, origin):
    ear_identity.require_identified(db, [mouse.id])
    """安乐死 / 带出 / 死亡: end the mouse's time in the cage and keep the cage it came from."""
    fate = mouse_records.FATE_KINDS[kind]
    cage = mouse.cage
    before = {'status': mouse.status, 'cage_id': mouse.cage_id}
    parent_recorded = record_parent_retirement(db, mouse, user, kind, on_date, reason)
    if cage: mouse.source_room = cage.room
    mouse.status, mouse.cage_id = fate, None
    text = f'{on_date.isoformat()} {kind}' + (f'：{reason}' if reason else '') + f'（{origin}）'
    status_event(db, user, mouse, kind, on_date, text)
    if not parent_recorded:
        note(db, user, text + (f'；原笼位 {cage.cage_code}' if cage else ''), mouse=mouse, color='red')
    return before


def move(db, user, mouse, target, on_date, origin):
    ear_identity.require_identified(db, [mouse.id])
    if target.strain != mouse.strain:
        raise HTTPException(422, f'{mouse.mouse_code} 不能移入其他品系的笼位；跨品系请使用移交申请')
    require_strain_manager(db, target.strain, user)
    source = mouse.cage
    if source and source.id == target.id: return None
    mouse.cage_id = target.id
    if mouse.status == '出笼': mouse.status = '在笼'
    text = f'{on_date.isoformat()} 分笼：{source.cage_code if source else "未入笼"} → {target.cage_code}（{origin}）'
    note(db, user, text, mouse=mouse, color='blue')
    return source


def same_strain_cage(db, cage_id, strain, user):
    cage = active_cage(db, cage_id)
    if not cage or cage.strain != strain:
        raise HTTPException(422, '目标笼位须属于同一品系；跨品系请使用移交申请')
    require_strain_manager(db, cage.strain, user)
    return cage


def untagged(litter):
    return None if litter.quantity_unknown else max(0, litter.count - litter.tagged_count)


def set_untagged(litter, remaining):
    """Record how many unnumbered pups are still in this litter (pups can be lost or eaten)."""
    litter.count = litter.tagged_count + remaining
    litter.quantity_unknown = False


def parse_code(code):
    from backend.app.services.ear_tags import parse_identity
    return parse_identity(code)


def new_profile(db, mouse, user, generation, tail_date):
    db.add(MouseProfile(mouse_id=mouse.id, responsible=user.username, generation=generation or '', gene_results={},
                        tail_sampled_at=tail_date.isoformat() if tail_date else None))


def natural_code(code):
    """Sort cage codes so 007-2 comes before 007-10."""
    return [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', str(code or ''))]
