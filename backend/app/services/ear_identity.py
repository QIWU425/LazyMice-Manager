"""Identity lookups shared by retagging, pedigree projections and old logs."""
import re

from fastapi import HTTPException

from backend.app.models.models import Mouse
from backend.app.models.qiwulab import LabConfig
from backend.app.services.ear_tags import (
    PENDING_KEY, parse_identity, released_mouse_tags, tag_matches,
)

ALIASES = 'mouse-code-aliases'
CORRECTIONS = 'ear-correction-links'
TAG_IN_TEXT = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{1,8}\s*\d+(?=[MmFf]?(?:[^A-Za-z0-9]|$))')


def config(db, key, default=None):
    row = db.get(LabConfig, key)
    return row.value if row else ({} if default is None else default)


def put_config(db, key, value):
    row = db.get(LabConfig, key)
    if row:
        row.value = value
    else:
        db.add(LabConfig(key=key, value=value))


def tag_key(code):
    return parse_identity(code) or ('literal', str(code or '').strip())


def alias_map(db, *, references=False):
    """A released round cannot lend its identity to the next owner of that number."""
    released = released_mouse_tags(db)
    mapping = {}
    for key in ([ALIASES, CORRECTIONS] if references else [ALIASES]):
        for mid, names in config(db, key).items():
            if not str(mid).isdigit() or not isinstance(names, list):
                continue
            release = released.get(mid, {})
            values = [v for v in names if isinstance(v, str) and v and not (
                release.get('archived') and tag_matches(v, parse_identity(release.get('code'))))]
            if values:
                mapping.setdefault(int(mid), []).extend(values)
    return mapping


def lookup_ids(db, code, *, exact=False):
    term = code.strip()
    if not term:
        return []
    key = tag_key(term)
    matched = {mid for mid, names in alias_map(db).items()
               if any(tag_key(value) == key or (not exact and term in value) for value in names)}
    if parse_identity(term):
        # An earlier zero-padded spelling is not a distinct former name.
        matched.update(mid for mid, current in db.query(Mouse.id, Mouse.mouse_code)
                       .filter(Mouse.mouse_code.startswith(key[0])) if parse_identity(current) == key)
    return sorted(matched)


def find_by_code(db, code):
    current = db.query(Mouse).filter(Mouse.mouse_code == code).first()
    if current:
        return current
    ids = lookup_ids(db, code, exact=True)
    return db.get(Mouse, ids[0]) if len(ids) == 1 else None


def require_identified(db, ids):
    pending = config(db, PENDING_KEY)
    if any(str(mid) in pending for mid in ids):
        raise HTTPException(409, '小鼠身份待确认，请先在档案的“更换耳标”中核实身份')


def reference_index(db, aliases=None):
    """Resolve both old and current spellings to one ID without rewriting source text."""
    aliases = alias_map(db, references=True) if aliases is None else aliases
    index = {}
    if aliases:
        for mid, code in db.query(Mouse.id, Mouse.mouse_code).filter(Mouse.id.in_(aliases.keys())):
            for name in [*aliases[mid], code]:
                key = tag_key(name)
                if key in index and index[key] != (mid, code):
                    index[key] = None
                else:
                    index[key] = (mid, code)
    return index


def parent_text(text, index, *, display=False):
    def replace(match):
        code = match.group()
        link = index.get(tag_key(code))
        if not link:
            return code
        if display:
            return f'{code}（现 {link[1]}）' if code != link[1] else code
        return link[1]
    return TAG_IN_TEXT.sub(replace, text or '') if index else (text or '')


def code_index(db, mice):
    codes = {m.mouse_code: m.id for m in mice}
    ids = set(codes.values())
    for mid, names in alias_map(db, references=True).items():
        if mid in ids:
            for code in names:
                codes.setdefault(code, mid)
    return codes


def add_labels(db, rows):
    if not rows:
        return rows
    aliases = alias_map(db)
    pending = config(db, PENDING_KEY)
    references = reference_index(db) if any(r.get('parents') for r in rows) else {}
    for row in rows:
        current = row['mouse_code']
        seen = {tag_key(current)}
        names = []
        for name in aliases.get(row['id'], ()):
            if tag_key(name) not in seen:
                names.append(name)
                seen.add(tag_key(name))
        row.update(former_codes=names, identity_pending=str(row['id']) in pending)
        if row.get('parents'):
            row['parents_display'] = parent_text(row['parents'], references, display=True)
    return rows
