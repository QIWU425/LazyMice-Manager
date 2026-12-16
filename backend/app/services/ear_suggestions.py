"""Room-local hints learned from recorded ear tags; availability stays global."""

import datetime as dt

from backend.app.models.models import Cage, TransferLog
from backend.app.services.ear_tags import (
    ACTIVE_ROUND_DAYS, current_log_code, first_free_number, parse_identity, release_cutoffs,
)


def room_anchor(db, prefix, cage_id) -> int | None:
    """Continue the last local day's series, even when staff changed number ranges."""
    cage = db.get(Cage, cage_id) if cage_id is not None else None
    room = (cage.room or '').strip() if cage else ''
    prefix = prefix.strip()
    if not prefix or not room or room == '待确认':
        return None

    # Source room at registration survives later moves. The first matching day
    # across rooms bounds the active round, as in global sequence detection.
    logs = db.query(
        TransferLog.date, TransferLog.source_room, TransferLog.mouse_codes, TransferLog.created_at,
    ).filter(
        TransferLog.action_type == '剪尾',
        TransferLog.source_room.is_not(None),
        TransferLog.mouse_codes.contains(prefix),
    ).order_by(TransferLog.date.desc())
    cutoffs = release_cutoffs(db)
    newest = local_day = None
    high = None
    for log in logs:
        try:
            day = dt.date.fromisoformat(log.date or '')
        except ValueError:
            continue
        if day.isoformat() != log.date:
            continue
        if local_day and day < local_day:
            break
        if newest and (newest - day).days > ACTIVE_ROUND_DAYS:
            break
        source = log.source_room.strip()
        if not source or source == '待确认':
            continue
        for code in log.mouse_codes.split(','):
            identity = parse_identity(code)
            if not identity or identity[0] != prefix or not current_log_code(code, log, cutoffs):
                continue
            newest = newest or day
            if source == room:
                # Batches from the same day can be entered in reverse order.
                local_day = day
                high = max(high or 0, identity[1])

    return high


def room_suggestion(db, prefix, cage_id, count=1, *, exclude_item_key=None) -> int | None:
    high = room_anchor(db, prefix, cage_id)
    if high is None:
        return None
    return first_free_number(db, prefix, high + 1, count, exclude_item_key=exclude_item_key)
