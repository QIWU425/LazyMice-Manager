"""Mouse status history and organised spreadsheet notes.

The original Excel rows are kept untouched in SourceArchive. This module only
reads them to (a) seed the status history from the "处理方式 / 处理日期" columns
once, and (b) present remarks and litters per source row in the mouse archive.
"""
import datetime as dt
import re

from backend.app.models.models import Mouse
from backend.app.models.qiwulab import ColonyNote, LabConfig, MouseStatusEvent, SourceArchive

# Order matters for the picker; colours are used by the frontend tag.
STATUS_KINDS = ['剪尾', '分笼', '离乳', '交配', '待用', 'HFD', 'HCD', 'PL+HFD', '胆固醇饮食', '停用高脂', 'BMT', '转移', '保种', '带出', '安乐死', '死亡']
# Choosing one of these also ends the mouse's time in the cage.
FATE_KINDS = {'安乐死': '死亡', '带出': '出笼', '死亡': '死亡'}
NOTE_COLORS = ('', 'red', 'orange', 'green', 'blue', 'purple')
ALIASES = {'anlesi': '安乐死', 'cholesterol diet': '胆固醇饮食', '繁殖': '交配', 'hfd': 'HFD', 'hcd': 'HCD',
           'pl+hfd': 'PL+HFD', 'bmt': 'BMT', '停喂高脂': '停用高脂', '停止高脂': '停用高脂'}
BACKFILL_KEY = 'status-events-from-source-v1'
LITTER_VALUE = re.compile(r'^\s*\d{2,4}[.\-/]?\d{1,2}[.\-/]?\d{1,2}\s*[（(]')


def manual_kind(value):
    """Keep typed labels intact. Broad spreadsheet heuristics belong to imports only."""
    text = value.strip()
    if not text or any(ord(c) < 32 or ord(c) == 127 for c in text):
        return None
    return ALIASES.get(text.lower(), text)


def normalize_kind(value):
    text = re.sub(r'\s+', ' ', str(value or '')).strip()
    if not text or text in ('处理方式',) or '；' in text or re.fullmatch(r'[\d.\-/ ]+', text):
        return None
    lower = text.lower()
    if lower in ALIASES:
        return ALIASES[lower]
    if lower.startswith('hcd'):
        return 'HCD'
    return text[:32]


def parse_dates(text, latest=None):
    """All plausible calendar dates written in free text (20260601, 2026.6.1, 26.6.1 …)."""
    latest = latest or shanghai_date()
    found = []
    text = str(text or '')
    patterns = [
        (r'(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)', 4),
        (r'(?<!\d)(20\d{2})\s*[.\-/年]\s*(\d{1,2})\s*[.\-/月]\s*(\d{1,2})', 4),
        (r'(?<![\d.])(\d{2})\.(\d{1,2})\.(\d{1,2})(?![\d.])', 2),
    ]
    for pattern, width in patterns:
        for y, m, d in re.findall(pattern, text):
            year = int(y) + (2000 if width == 2 else 0)
            try:
                value = dt.date(year, int(m), int(d))
            except ValueError:
                continue
            if dt.date(2015, 1, 1) <= value <= latest:
                found.append(value)
    return found


def first_date(text):
    dates = parse_dates(text)
    return dates[0].isoformat() if dates else None


def _columns(payload):
    labels = {int(k): str(v or '').strip() for k, v in (payload.get('labels') or {}).items()}
    values = {int(k): v for k, v in (payload.get('values') or {}).items() if v not in (None, '')}
    return labels, values


def _treatment_column(labels):
    for index, label in sorted(labels.items()):
        if '带出' in label or label.startswith('剪尾；'):
            return index
    return None


def treatments_from_payload(payload):
    labels, values = _columns(payload)
    index = _treatment_column(labels)
    if index is None or index not in values:
        return []
    kind = normalize_kind(values[index])
    return [(kind, first_date(values.get(index + 1)))] if kind else []


def treatments_from_prior_notes(text):
    """Pre-upgrade notes kept rows as 'N 带出、安乐死、离乳：安乐死' / 'O 处理日期：…' lines."""
    result, kind = [], None
    for line in str(text or '').splitlines():
        match = re.match(r'^[A-Z]{1,2}\s+(.+?)[：:]\s*(.*)$', line.strip())
        if not match:
            continue
        label, value = match.groups()
        if '带出' in label or label.startswith('剪尾；'):
            kind = normalize_kind(value)
            if kind:
                result.append([kind, None])
        elif label.startswith('处理日期') and result and kind and result[-1][1] is None:
            result[-1][1] = first_date(value)
    return [tuple(x) for x in result]


def backfill_status_events(db):
    """One-time: seed the status history from the original spreadsheets."""
    if db.get(LabConfig, BACKFILL_KEY):
        return 0
    seen, added = set(), 0
    for row in db.query(SourceArchive).filter(SourceArchive.mouse_id.isnot(None)).order_by(SourceArchive.id):
        payload = row.payload or {}
        found = treatments_from_payload(payload) if row.category == '个体来源' else treatments_from_prior_notes(payload.get('notes'))
        for kind, on_date in found:
            key = (row.mouse_id, kind, on_date)
            if key in seen:
                continue
            seen.add(key)
            db.add(MouseStatusEvent(mouse_id=row.mouse_id, kind=kind, on_date=on_date, source='import',
                                    note=f'{payload.get("sheet") or "原表"} 处理方式', author='表格导入'))
            added += 1
    db.add(LabConfig(key=BACKFILL_KEY, value={'added': added}))
    db.commit()
    return added


def event_order(event):
    return (event.on_date or '', event.id or 0)


def shanghai_date(value=None):
    if value is None:
        value = dt.datetime.now(dt.timezone.utc)
    if not value.tzinfo:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone(dt.timedelta(hours=8))).date()


def current_statuses(db, mouse_ids, *, kinds=None):
    result = {}
    if not mouse_ids:
        return result
    query = db.query(MouseStatusEvent).filter(MouseStatusEvent.mouse_id.in_(mouse_ids))
    if kinds is not None:
        query = query.filter(MouseStatusEvent.kind.in_(kinds))
    for event in query:
        current = result.get(event.mouse_id)
        if current is None or current_status_order(event) > current_status_order(current):
            result[event.mouse_id] = event
    return result


def current_status_order(event):
    # Order by actual event date first (then id) so backfilling an older status never overwrites a newer one.
    return (event.on_date or '', event.source != 'import', event.id or 0)


def tail_handled_ids(db, mouse_ids=None):
    """Recorded tail sampling/weaning overrides automatic age-based reminders.

    A weaning record is retained as weaning; it does not supply a sampling date.
    Search the history so a later treatment does not erase this evidence.
    """
    query = db.query(MouseStatusEvent.mouse_id).filter(MouseStatusEvent.kind.in_(['剪尾', '离乳']))
    if mouse_ids is not None:
        if not mouse_ids: return set()
        query = query.filter(MouseStatusEvent.mouse_id.in_(mouse_ids))
    from sqlalchemy import or_
    query = query.filter(or_(MouseStatusEvent.on_date.is_(None), MouseStatusEvent.on_date == '',
                            MouseStatusEvent.on_date <= shanghai_date().isoformat()))
    return {ident for ident, in query.distinct()}


def status_view(event):
    if not event:
        return None
    return {'id': event.id, 'kind': event.kind, 'on_date': event.on_date, 'note': event.note,
            'source': event.source, 'author': event.author}


def current_status_view(event, lifecycle):
    if lifecycle == '繁育中' and (event is None or (event.source == 'import' and event.kind in ('离乳', '剪尾'))):
        return {'id': None, 'kind': '交配', 'on_date': None, 'note': '', 'source': 'breeding', 'author': ''}
    return status_view(event)


def _row_title(payload):
    sheet = str(payload.get('sheet') or '原表').strip()
    return f'{sheet} · 第{payload["row"]}行' if payload.get('row') else sheet


def source_groups(rows):
    """Remarks and litters per spreadsheet row; columns after "Cage No." are remarks."""
    groups = []
    for row in rows:
        payload = row.payload or {}
        if row.category != '个体来源':
            notes = str(payload.get('notes') or '').strip()
            if notes:
                groups.append({'title': '升级前导入记录', 'file': '', 'mating': False, 'remarks': [
                    {'label': '原始记录', 'value': notes, 'date': None}], 'litters': [], 'treatment': None})
            continue
        labels, values = _columns(payload)
        cage_index = next((i for i, label in sorted(labels.items()) if label.lower().startswith('cage')), None)
        treatment_index = _treatment_column(labels)
        remarks, litters = [], []
        for index, value in sorted(values.items()):
            if cage_index is None or index <= cage_index:
                continue
            label = labels.get(index) or f'第{index + 1}列'
            entry = {'label': label, 'value': str(value).strip(), 'date': first_date(value) if not isinstance(value, (int, float)) else None}
            if not entry['value']:
                continue
            is_litter = re.match(r'litter', label, re.I) or (entry['date'] and LITTER_VALUE.match(entry['value']))
            (litters if is_litter else remarks).append(entry)
        treatment = None
        if treatment_index is not None and treatment_index in values:
            treatment = {'kind': normalize_kind(values[treatment_index]) or str(values[treatment_index]),
                         'date': str(values.get(treatment_index + 1) or '').strip()}
        groups.append({'title': _row_title(payload), 'file': payload.get('file') or '',
                       'mating': 'mating' in str(payload.get('sheet') or '').lower(),
                       'remarks': remarks, 'litters': litters, 'treatment': treatment,
                       'comments': payload.get('comments') or []})
    return groups


def differences(rows):
    """Core fields whose value differs between this mouse's spreadsheet rows."""
    fields = {}
    for row in rows:
        if row.category != '个体来源':
            continue
        labels, values = _columns(row.payload or {})
        cage_index = next((i for i, label in sorted(labels.items()) if label.lower().startswith('cage')), 99)
        for index, value in values.items():
            label = labels.get(index, '')
            if index >= cage_index or not label or re.fullmatch(r'[\d\-]+', label) or '带出' in label:
                continue
            text = str(value).strip()
            # Same date written differently (26.6.1 / 20260601) is not a real difference.
            canonical = first_date(text) or re.sub(r'\s+', '', text).upper()
            fields.setdefault(label, {}).setdefault(canonical, {'value': text, 'sources': []})['sources'].append(_row_title(row.payload or {}))
    return [{'field': field, 'values': list(found.values())} for field, found in fields.items() if len(found) > 1]


def note_view(note):
    return {'id': note.id, 'text': note.text, 'author': note.author, 'color': note.color or '',
            'created_at': note.created_at.isoformat() if note.created_at else None,
            'date': shanghai_date(note.created_at).isoformat() if note.created_at else None}


def latest_notes(db, mouse_ids):
    """Newest note per mouse: an added note wins, else the newest dated spreadsheet remark or litter."""
    latest = {}
    if not mouse_ids:
        return latest
    for note in db.query(ColonyNote).filter(ColonyNote.mouse_id.in_(mouse_ids), ColonyNote.deleted_at.is_(None)).order_by(ColonyNote.id):
        latest[note.mouse_id] = {'text': note.text, 'date': shanghai_date(note.created_at).isoformat() if note.created_at else None,
                                 'color': note.color or '', 'source': '追加备注'}
    fallback_ids = set(mouse_ids) - latest.keys()
    if not fallback_ids:
        return latest
    rows = db.query(SourceArchive).filter(SourceArchive.mouse_id.in_(fallback_ids)).order_by(SourceArchive.id).all()
    by_mouse = {}
    for row in rows:
        by_mouse.setdefault(row.mouse_id, []).append(row)
    for mouse_id, mouse_rows in by_mouse.items():
        if mouse_id in latest:
            continue
        best, fallback = None, None
        for group in source_groups(mouse_rows):
            if group['title'] == '升级前导入记录':
                continue
            entries = [(e, False) for e in group['remarks']] + [(e, True) for e in group['litters']]
            for entry, is_litter in entries:
                candidate = {'text': f'{entry["label"]}：{entry["value"]}' if is_litter else entry['value'],
                             'date': entry['date'], 'color': '', 'source': group['title']}
                if entry['date'] and (best is None or entry['date'] >= best['date']):
                    best = candidate
                if fallback is None:
                    fallback = candidate
        if best or fallback:
            latest[mouse_id] = best or fallback
    return latest


def archive_view(db, mouse):
    rows = db.query(SourceArchive).filter(SourceArchive.mouse_id == mouse.id).order_by(SourceArchive.id).all()
    events = db.query(MouseStatusEvent).filter_by(mouse_id=mouse.id).all()
    notes = db.query(ColonyNote).filter_by(mouse_id=mouse.id).filter(ColonyNote.deleted_at.is_(None)).order_by(ColonyNote.id.desc()).all()
    return {'groups': source_groups(rows), 'differences': differences(rows),
            'statuses': [status_view(e) for e in sorted(events, key=event_order, reverse=True)],
            'notes': [note_view(n) for n in notes], 'latest_note': latest_notes(db, [mouse.id]).get(mouse.id)}


def is_alive(mouse: Mouse):
    return mouse.status not in ('死亡', '下落不明')
