"""Room assignment of physical ear-tag boxes, independent of planning and tag history."""
import re

from fastapi import HTTPException

from backend.app.models.qiwulab import LabConfig
from backend.app.services.colony_access import require_strain_manager

BOXES_KEY = 'ear-tag-boxes'
BOX_SIZE = 100
MAX_NUMBER = 1_000_000


def read_boxes(db, prefix):
    """Private state for one case-sensitive prefix. Only explicit assignments write it."""
    if not re.fullmatch(r'[A-Za-z]{1,8}', prefix or ''):
        raise HTTPException(422, '耳标前缀应为 1 至 8 个英文字母')
    row = db.get(LabConfig, BOXES_KEY)
    entry = (row.value if row else {}).get(prefix, {})
    return {'version': entry.get('version', 0), 'boxes': [dict(b) for b in entry.get('boxes', [])]}


def _managed_room(db, cage, user):
    if cage is None:
        raise HTTPException(404, '笼位不存在')
    if getattr(user, 'is_active', True) is False:
        raise HTTPException(403, '当前账号已停用')
    require_strain_manager(db, cage.strain, user)
    return (cage.room or '').strip()


def _public_state(state, room):
    boxes = [{k: b[k] for k in ('first', 'last', 'room', 'active')} for b in state['boxes']]
    active = next((b['first'] for b in boxes if b['room'] == room and b['active']), None)
    return {'version': state['version'], 'room': room, 'boxes': boxes, 'active_first': active}


def box_state(db, prefix, cage, user):
    room = _managed_room(db, cage, user)
    return _public_state(read_boxes(db, prefix), room)


def assign_box(db, prefix, cage, user, first, version, transfer=False):
    """Caller takes the write lock before loading the cage and commits the change."""
    room = _managed_room(db, cage, user)
    if not room or room == '待确认':
        raise HTTPException(422, '请先确认笼位所在房间')
    if type(first) is not int or not 1 <= first <= MAX_NUMBER or (first - 1) % BOX_SIZE:
        raise HTTPException(422, '请输入整盒首号，如 1、101、201 或 301')
    state = read_boxes(db, prefix)
    if type(version) is not int or state['version'] != version:
        raise HTTPException(409, '耳标盒分配已变化，请刷新后重试')

    last = first + BOX_SIZE - 1
    boxes = state['boxes']
    chosen = None
    for box in boxes:
        if box['first'] > last or box['last'] < first:
            continue
        if chosen or box['first'] != first or box['last'] != last:
            raise HTTPException(409, '该号段与已有耳标盒重叠，请核对')
        chosen = box

    if chosen is None:
        chosen = {'first': first, 'last': last, 'room': room, 'strain': cage.strain}
        boxes.append(chosen)
    elif chosen['room'] != room:
        require_strain_manager(db, chosen['strain'], user)
        if transfer is not True:
            raise HTTPException(409, '该耳标盒在其他房间，确认转移后才能使用。已开出的清单不会自动改号')
        chosen.update(room=room, strain=cage.strain)
    elif chosen['active']:
        return _public_state(state, room)

    # Switching boxes in the same room never changes the owning strain. A move
    # leaves the previous room's other boxes available for explicit selection.
    for box in boxes:
        if box['room'] == room:
            box['active'] = box is chosen
    boxes.sort(key=lambda box: box['first'])
    state['version'] += 1
    row = db.get(LabConfig, BOXES_KEY)
    if row:
        row.value = {**row.value, prefix: state}
    else:
        db.add(LabConfig(key=BOXES_KEY, value={prefix: state}))
    db.flush()
    return _public_state(state, room)
