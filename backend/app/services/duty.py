"""Duty roster: parse the Word roster and match names to accounts."""
import datetime as dt
import io
import re
import zipfile
from xml.etree import ElementTree as ET

from backend.app.models.qiwulab import DutyDay

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
DATE = re.compile(r'(20\d{2})\s*[.\-/年]\s*(\d{1,2})\s*[.\-/月]\s*(\d{1,2})')


def parse_docx(data: bytes):
    """[(date, [name, ...])] from every table row whose first cell is a date like 2026.10.9周五."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ET.fromstring(z.read('word/document.xml'))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ValueError('无法读取该 Word 文件，请上传 .docx 格式的值班表')
    rows = []
    for tr in root.iter(W + 'tr'):
        cells = [''.join(t.text or '' for t in tc.iter(W + 't')).strip() for tc in tr.findall(W + 'tc')]
        if len(cells) < 2: continue
        m = DATE.search(cells[0])
        if not m: continue
        try:
            day = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        names = [n.strip() for n in re.split(r'[，,、;；/\s]+', ' '.join(cells[1:])) if n.strip()]
        rows.append((day, names))
    if not rows: raise ValueError('没有在文件中找到“日期 | 进入人员”表格')
    return rows


def match_people(names, users):
    """Match by display name or username (case-insensitive). Unmatched names are kept without an account."""
    index = {}
    for u in users:
        for key in (u.display_name, u.username):
            if key: index.setdefault(key.strip().lower(), u)
    people = []
    for name in names:
        u = index.get(name.strip().lower())
        people.append({'username': u.username if u else None, 'name': (u.display_name or u.username) if u else name})
    return people


def import_rows(db, rows, users, author):
    """Upsert each parsed day; days not in the file are left alone."""
    created = updated = 0
    unmatched = set()
    for day, names in rows:
        people = match_people(names, users)
        unmatched.update(p['name'] for p in people if not p['username'])
        row = db.get(DutyDay, day.isoformat())
        if row: updated += 1
        else:
            row = DutyDay(on_date=day.isoformat()); db.add(row); created += 1
        row.people, row.updated_by, row.updated_at = people, author, dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    return {'created': created, 'updated': updated, 'unmatched': sorted(unmatched),
            'first': min(d for d, _ in rows).isoformat(), 'last': max(d for d, _ in rows).isoformat()}


def on_duty(db, username, on_date):
    row = db.get(DutyDay, on_date)
    return bool(row and any(p.get('username') == username for p in row.people or []))
