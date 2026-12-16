"""Preview and save share the same range calculation. Nothing here writes a plan."""
import hashlib

from backend.app.models.qiwulab import EarReservation
from backend.app.services.ear_boxes import BOX_SIZE, MAX_NUMBER, read_boxes
from backend.app.services.ear_suggestions import room_anchor
from backend.app.services.ear_tags import (
    current_sequence_high, historical_tags, same_suggestion,
)


def box_start(number):
    return ((number - 1) // BOX_SIZE) * BOX_SIZE + 1


def label_segments(prefix, width, segments):
    def tag(n):
        return f'{prefix}{n:0{width}d}'
    return '、'.join(tag(s['first']) + (f"–{tag(s['last'])}" if s['last'] and s['last'] != s['first'] else '')
                   for s in segments)


def active_rows(db, prefix, exclude_item_key=None):
    return [r for r in db.query(EarReservation).filter_by(prefix=prefix, closed=False)
            .order_by(EarReservation.id) if not same_suggestion(r.item_key, exclude_item_key)]


def occupied_numbers(history, prefix):
    return {n for tag, n, _ in history if tag == prefix}


def recorded_conflict(prefix, numbers):
    if not numbers:
        return None
    labels = '、'.join(f'{prefix}{n}' for n in sorted(numbers)[:10])
    return f'{labels} 已有档案、历史记录或鉴定数据，请更换起始号'


def preview_token(prefix, cage, proposal, version):
    # Only pin what the user actually saw. Avoid accepting stale previews when
    # the current box, start, quantity or overlapping numbers change mid-dialog.
    value = (prefix, cage.id, cage.room, version, proposal['segments'], proposal['width'],
             proposal['predecessor'], proposal['overlap'])
    return hashlib.sha256(repr(value).encode()).hexdigest()


def other_room(segments, boxes, room):
    return any(box['room'] != room and box['first'] <= (s['last'] or s['first'])
               and box['last'] >= s['first'] for box in boxes for s in segments)


def preview_numbers(db, prefix, cage, count, start=None, second=None, *, exclude=None):
    """Plan one continuous run per box. Active plans advise, real identities protect."""
    result = dict(segments=[], width=1, conflict=None, warning=None, predecessor=None, overlap=None)
    def reject(reason):
        return {**result, 'conflict': reason}

    rows = active_rows(db, prefix, exclude)
    room = (cage.room or '').strip() if cage else ''
    boxes = {b['first']: b for b in read_boxes(db, prefix)['boxes']} if cage else {}
    active = next((b for b in boxes.values() if b['room'] == room and b['active']), None)
    waiting = next((r for r in reversed(rows) if r.last is None), None)
    history = historical_tags(db)
    high, width = current_sequence_high(db, prefix, exclude_item_key=exclude, history=history)
    result['width'] = width
    used = occupied_numbers(history, prefix)
    pending = [(r.first, r.last or r.first) for r in rows if r.first is not None]
    def reserved(n):
        return any(left <= n <= right for left, right in pending)

    def free(n):
        return n not in used and not reserved(n)

    def run(low, end, size):
        length = 0
        for n in range(low, end+1):
            length = length + 1 if free(n) else 0
            if length == size:
                return n - size + 1
        return None

    size = max(1, count or 1)
    if start is None:
        if waiting and (not active or waiting.first is None or active['first'] <= waiting.first <= active['last']):
            return {**result, 'predecessor': waiting.item_key}
        if active:
            low, end = active['first'], active['last']
        elif boxes:
            return reject('请为本房间选择当前耳标盒，或手填本次起始号')
        else:
            anchor = room_anchor(db, prefix, cage.id) if cage else None
            low = (anchor if anchor is not None else high) + 1
            if anchor and anchor % BOX_SIZE == 0:
                return reject('上一盒已用到末号，请选择下一盒或手填本次起始号')
            end = box_start(low) + BOX_SIZE - 1
        start = run(low, end, size)
        if start is None:
            # If the end of the box has a shorter free run, offer a two-box plan.
            start = end + 1
            while start > low and free(start - 1):
                start -= 1
            if start > end:
                return reject('本盒没有足够的连续空号，请换盒或手填本次起始号')

    if not 1 <= start <= MAX_NUMBER:
        return reject('起始号超出范围，请选择其他耳标盒')
    first_box = box_start(start)
    if first_box in boxes and boxes[first_box]['room'] != room:
        return reject(f'{prefix}{first_box} 这盒已分给其他房间，请先确认整盒转移')
    end = first_box + BOX_SIZE - 1
    length = min(size, end - start + 1)
    parts = [{'first': start, 'last': start + length - 1 if count is not None else None}]
    rest = size - length
    if rest:
        other = second if second is not None else end + 1
        if other == first_box or other != box_start(other) or not 1 <= other <= MAX_NUMBER:
            return reject('请选择不同的第二盒，首号应为 1、101、201、301 等')
        if boxes and (other not in boxes or boxes[other]['room'] != room):
            return reject('本盒余号不足，请选择本房间的第二盒，或先分配新盒')
        if rest > BOX_SIZE:
            return reject('一窝最多建议两盒，请改起始号或按现场实际耳标登记')
        tail = run(other, other + BOX_SIZE - 1, rest)
        if tail is None:
            return reject('第二盒连续空号不足，请切换耳标盒或按现场实际耳标登记')
        parts.append({'first': tail, 'last': tail + rest - 1})

    numbers = {n for s in parts for n in range(s['first'], (s['last'] or s['first']) + 1)}
    if other_room(parts, boxes.values(), room):
        return reject('所选号码有一部分归其他房间，请先核对耳标盒分配')
    conflict = recorded_conflict(prefix, numbers & used)
    overlap = sorted(n for n in numbers if reserved(n))
    if overlap:
        labels = '、'.join(f'{prefix}{n}' for n in overlap[:5])
        result['overlap'] = f'{labels} 与其他待处理清单的建议号重合。核对后仍要使用这段号码吗？'
    warnings = ['本窝将使用两盒耳标，请核对两段号码。'] if rest else []
    if result['overlap']:
        warnings.append(result['overlap'])
    return {**result, 'segments': parts, 'conflict': conflict, 'warning': ' '.join(warnings) or None}
