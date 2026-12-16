"""Case-sensitive ear identities shared by planning, registration and renaming."""
import datetime as dt
import re
from fastapi import HTTPException
from backend.app.database import VOID_MOUSE_PREFIX
from backend.app.services.colony_access import require_strain_manager
from backend.app.models.models import Mouse, GenotypeRecord
from backend.app.models.qiwulab import EarReservation, LabConfig, SourceArchive, GenotypingBatch

PENDING_KEY = 'ear-identity-pending'
CORRECTION_CUTOFFS = 'ear-correction-cutoffs'
RELEASES_KEY = 'void-mouse-ear-releases'
RETAINED_KEY = 'void-mouse-ear-retained'
BASELINES_KEY = 'ear-tag-baselines'
ACTIVE_ROUND_DAYS = 365
OUTLIER_GAP = 200

def parse_tag(code, allow_suffix=False):
    end = r'(?:$|[^\d])' if allow_suffix else r'\s*$'
    m = re.match(r'^\s*([A-Za-z]{1,8})\s*(\d+)' + end, str(code or ''))
    if not m: return None
    digits=m.group(2)
    return m.group(1), int(digits), len(digits) if digits.startswith('0') else 1

def parse_identity(code):
    value=parse_tag(code)
    return value[:2] if value else None


def validate_public_code(code):
    if not code or code.strip().casefold().startswith(VOID_MOUSE_PREFIX.casefold()):
        raise HTTPException(422, '请填写有效鼠号，不能使用内部作废标识')


def tag_matches(code, identity):
    value = parse_tag(code, allow_suffix=True)
    return value is not None and value[:2] == identity


def source_codes(payload):
    for key, label in (payload.get('labels') or {}).items():
        if re.search(r'mice\s*id|mouse\s*(id|code)|耳标|鼠号', str(label), re.I):
            yield (payload.get('values') or {}).get(key)
    for line in str(payload.get('notes') or '').splitlines():
        matched = re.match(r'[A-Z]\s+mice ID[：:]\s*(.+)', line, re.I)
        if matched:
            yield matched.group(1)


def released_mouse_tags(db):
    row = db.get(LabConfig, RELEASES_KEY)
    return row.value if row else {}


def retained_mouse_tags(db):
    row = db.get(LabConfig, RETAINED_KEY)
    return {parse_identity(code) for code in row.value} if row else set()


def release_cutoffs(db):
    cutoffs = {}
    for owner, record in sorted(released_mouse_tags(db).items(), key=lambda item: item[1]['at']):
        identity = parse_identity(record['code'])
        at = dt.datetime.fromisoformat(record['at'])
        if record.get('archived'):
            cutoffs[('archive', int(owner), identity)] = (cutoffs.get(identity), at)
        if identity not in cutoffs or at > cutoffs[identity]:
            cutoffs[identity] = at
    corrected = db.get(LabConfig, CORRECTION_CUTOFFS)
    for code, stamp in (corrected.value if corrected else {}).items():
        key = parse_identity(code)
        at = dt.datetime.fromisoformat(stamp)
        if key and (key not in cutoffs or cutoffs[key] < at):
            cutoffs[key] = at
    return cutoffs


def current_log_code(code, log, cutoffs, *, mouse_id=None):
    identity = parse_identity(code)
    window = cutoffs.get(('archive', mouse_id, identity))
    if window:
        start, end = window
        return bool(log.created_at and (not start or start < log.created_at) and log.created_at <= end)
    cutoff = cutoffs.get(identity)
    return cutoff is None or (log.created_at is not None and log.created_at > cutoff)


def batch_tags(batch):
    applied = {row.get('key'): row.get('mouse_id') for row in (batch.data or {}).get('applied', [])}
    return [(row.get('mouse_code'), row.get('mouse_id') or applied.get(row.get('key')))
            for row in (batch.data or {}).get('samples', [])]


def suggested_end(row):
    # Closed ranges are never locks. For global fallback sequencing and notices
    # about printed lists, only retain the actual size of the old suggestion.
    if row.first is None:
        return None
    if row.closed:
        return min(row.last or row.first, row.first + max(1, row.planned_count or 1) - 1)
    return row.last or row.first


def reservation_notice(db, codes, *, current_item_key=None):
    """A planned range is advisory, including a range retained on an older plan."""
    identities = [(code, identity) for code in codes if (identity := parse_identity(code))]
    if not identities:
        return None
    prefixes = {identity[0] for _, identity in identities}
    ranges = db.query(EarReservation).filter(EarReservation.prefix.in_(prefixes), EarReservation.first.is_not(None))
    if current_item_key is not None:
        ranges = ranges.filter(~EarReservation.item_key.in_(suggestion_keys([current_item_key])))
    ranges = ranges.all()
    matches = [code for code, (prefix, number) in identities if any(
        r.prefix == prefix and r.first <= number <= suggested_end(r) for r in ranges
    )]
    if matches:
        labels = '、'.join(matches[:10]) + (f'等 {len(matches)} 个' if len(matches) > 10 else '')
        return f'{labels} 与其他处理清单的建议耳标重合，请核对现场实际耳标。'
    return None


def remember_tags(db, codes):
    row=db.get(LabConfig,'ear-tag-history')
    values=list(row.value or []) if row else []
    values=list(dict.fromkeys([*values,*[str(c).strip() for c in codes if parse_tag(c,True)]]))
    if row: row.value=values
    else: db.add(LabConfig(key='ear-tag-history',value=values))


def get_ear_baselines(db):
    row = db.get(LabConfig, BASELINES_KEY)
    return dict(row.value or {}) if row else {}


def set_ear_baseline(db, prefix, next_number, width=1):
    prefix = prefix.strip()
    now_iso = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).isoformat()
    row = db.get(LabConfig, BASELINES_KEY)
    values = dict(row.value or {}) if row else {}
    values[prefix] = {'next_number': int(next_number), 'width': max(1, int(width)), 'set_at': now_iso}
    if row:
        row.value = values
    else:
        db.add(LabConfig(key=BASELINES_KEY, value=values))
    return values[prefix]


def _parse_dob(value):
    try:
        return dt.date.fromisoformat(str(value or '')[:10])
    except ValueError:
        return None


def suggestion_keys(keys):
    # A split suggestion owns two exact ranges in the existing reservation table.
    return [part for key in keys for part in (key, key + ':2')]


def same_suggestion(row_key, item_key):
    return item_key is not None and row_key in (item_key, item_key + ':2')


def first_free_number(db, prefix, start, count=1, *, exclude_item_key=None):
    """Find a continuous run, including ranges that start before a reset baseline."""
    end_offset = max(1, count or 1) - 1
    blocked = [(r.first, r.last or r.first) for r in db.query(EarReservation).filter_by(prefix=prefix, closed=False)
               if r.first is not None and not same_suggestion(r.item_key, exclude_item_key)]
    blocked.extend((n, n) for tag, n, _ in historical_tags(db) if tag == prefix and n >= start)
    for left, right in sorted(blocked):
        if left > start + end_offset:
            break
        if right >= start:
            start = right + 1
    return start


def current_sequence_high(db, prefix, *, exclude_item_key=None, history=None):
    """Compute (high_number, width) for the current active numbering round of `prefix`.

    Ancient dead mice from a previous ear-tag reuse round (e.g., >365 days older than
    the latest cohort, such as QA850 from 2020 when current cohort is QA410 from 2026)
    do not force the next tag number to jump. An explicit baseline in LabConfig
    overrides historical scanning and counts forward from that point.
    """
    prefix = prefix.strip()
    baseline = get_ear_baselines(db).get(prefix)
    reservations = [
        r for r in db.query(EarReservation).filter_by(prefix=prefix).order_by(EarReservation.id).all()
        if not same_suggestion(r.item_key, exclude_item_key)
    ]

    if baseline:
        base_next = int(baseline['next_number'])
        base_width = max(1, int(baseline.get('width', 1)))
        set_at_raw = baseline.get('set_at')
        set_at = dt.datetime.fromisoformat(set_at_raw) if set_at_raw else None
        high = max(0, base_next - 1)
        width = base_width
        for m in db.query(Mouse.mouse_code, Mouse.created_at, Mouse.status).filter(Mouse.mouse_code.startswith(prefix)):
            parsed = parse_tag(m.mouse_code, True)
            if not parsed or parsed[0] != prefix:
                continue
            _, num, w = parsed
            if set_at and m.created_at and m.created_at > set_at and num >= base_next:
                high = max(high, num)
                width = max(width, w)
            elif m.status not in ('死亡', '出笼', '下落不明') and base_next <= num <= base_next + OUTLIER_GAP:
                high = max(high, num)
                width = max(width, w)
        for r in reservations:
            r_end = suggested_end(r)
            if r.first is not None and r_end >= base_next and r.first <= high + OUTLIER_GAP:
                high = max(high, r_end)
                width = max(width, r.width or 1)
        return high, width

    # Automatic active-round detection from actual mice.
    mouse_entries = []
    for m in db.query(Mouse.mouse_code, Mouse.status, Mouse.dob).filter(Mouse.mouse_code.startswith(prefix)):
        parsed = parse_tag(m.mouse_code, True)
        if not parsed or parsed[0] != prefix:
            continue
        is_alive = m.status not in ('死亡', '出笼', '下落不明')
        mouse_entries.append((parsed[1], parsed[2], _parse_dob(m.dob), is_alive))

    active_nums = []
    active_widths = [1]
    if mouse_entries:
        dated = [dob for _, _, dob, _ in mouse_entries if dob is not None]
        cutoff = max(dated) - dt.timedelta(days=ACTIVE_ROUND_DAYS) if dated else None
        for num, w, dob, is_alive in mouse_entries:
            if is_alive or dob is None or cutoff is None or dob >= cutoff:
                active_nums.append(num)
                active_widths.append(w)
        if not active_nums:
            active_nums = [num for num, _, _, _ in mouse_entries]
            active_widths.extend(w for _, w, _, _ in mouse_entries)

    mouse_high = max(active_nums) if active_nums else 0
    width = max(active_widths)

    # Include non-mouse historical tags only if there are no active mouse records for this prefix,
    # or if they fall within the current round (avoiding ancient dead SourceArchive/GenotypeRecord outliers).
    hist_tags = [p for p in (historical_tags(db) if history is None else history) if p[0] == prefix]
    for _, num, w in hist_tags:
        if mouse_high == 0 or num <= mouse_high + OUTLIER_GAP:
            if num > mouse_high:
                mouse_high = num
            if w > width:
                width = w

    high = mouse_high
    for r in reservations:
        r_end = suggested_end(r)
        if r.first is None:
            continue
        if high == 0 or r.first <= high + OUTLIER_GAP:
            if r_end > high:
                high = r_end
            if (r.width or 1) > width:
                width = r.width or 1
    return high, width

def archive_ancient_dead_tags(db, codes, *, user, exclude_batch_id=None, active_days=ACTIVE_ROUND_DAYS):
    """Archive ancient (>active_days old) dead Mouse records colliding with new-round ear tags.

    Live, uncaged, missing, recent (<active_days), undated, post-baseline, or draft-batch tags
    are NEVER archived and remain strictly blocked with 409.
    """
    cutoff = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date() - dt.timedelta(days=active_days)
    baselines = get_ear_baselines(db)
    for code in codes:
        validate_public_code(code)
    draft_identities = set()
    for batch in db.query(GenotypingBatch):
        if batch.id == exclude_batch_id or (batch.data or {}).get('committed'):
            continue
        for code, _ in batch_tags(batch):
            if identity := parse_identity(code):
                draft_identities.add(identity)

    targets = set(filter(None, map(parse_identity, codes)))
    if not targets:
        return []
    all_mice = db.query(Mouse.id, Mouse.mouse_code)
    by_identity = {}
    for mid, old_code in all_mice:
        if (identity := parse_identity(old_code)) in targets:
            by_identity.setdefault(identity, []).append(db.get(Mouse, mid))

    archived = []
    releases = {}
    old_aliases = {}
    released_identities = set()
    for code in codes:
        identity = parse_identity(code)
        if not identity or identity in draft_identities:
            continue
        matches = by_identity.get(identity, [])
        if not matches:
            continue
        prefix = identity[0]
        baseline = baselines.get(prefix)
        base_set_at = dt.datetime.fromisoformat(baseline['set_at']) if baseline and baseline.get('set_at') else None
        can_archive = True
        for m in matches:
            dob = _parse_dob(m.dob)
            if m.status != '死亡' or dob is None or dob >= cutoff:
                can_archive = False
                break
            if base_set_at and m.created_at and m.created_at > base_set_at:
                can_archive = False
                break
        if not can_archive:
            continue

        for m in matches:
            require_strain_manager(db, m.strain, user)
            old_code = m.mouse_code
            year = _parse_dob(m.dob).year
            candidate = f'旧{year}-{old_code}'
            suffix = 2
            while db.query(Mouse.id).filter_by(mouse_code=candidate).first():
                candidate = f'旧{year}-{old_code}-{suffix}'
                suffix += 1
            m.mouse_code = candidate
            # An unlinked record is not evidence of ownership. Leave it occupied
            # so the caller aborts, instead of reassigning it based on age alone.
            for g in db.query(GenotypeRecord).filter_by(mouse_id=m.id):
                if g.strain and g.strain != m.strain:
                    require_strain_manager(db, g.strain, user)
                g.mouse_code = candidate
            releases[str(m.id)] = {'code': old_code, 'archived': True,
                                   'at': dt.datetime.utcnow().isoformat()}
            old_aliases[str(m.id)] = old_code
            archived.append((old_code, candidate))
        released_identities.add(identity)

    if released_identities:
        hist_row = db.get(LabConfig, 'ear-tag-history')
        if hist_row and hist_row.value:
            hist_row.value = [c for c in hist_row.value if parse_identity(c) not in released_identities]
        for key, updates in [(RELEASES_KEY, releases), ('mouse-code-aliases', old_aliases)]:
            row = db.get(LabConfig, key)
            values = dict(row.value or {}) if row else {}
            for owner, value in updates.items():
                if key == 'mouse-code-aliases':
                    value = list(dict.fromkeys([*values.get(owner, []), value]))
                values[owner] = value
            if row:
                row.value = values
            else:
                db.add(LabConfig(key=key, value=values))
        for row in db.query(SourceArchive).filter(SourceArchive.mouse_id.in_(list(map(int, releases)))):
            payload = row.payload or {}
            code = releases[str(row.mouse_id)]['code']
            if any(tag_matches(c, parse_identity(code)) for c in source_codes(payload)):
                if row.strain:
                    require_strain_manager(db, row.strain, user)
                row.payload = {**payload, 'released_ear_tag': code}
        db.flush()
    return archived


def historical_tags(db, exclude_batch_id=None, *, include_records=True, exclude_pending_mid=None):
    pending = db.get(LabConfig, PENDING_KEY)
    codes = [info.get('new_code') for mid, info in (pending.value if pending else {}).items()
             if mid != str(exclude_pending_mid)]
    if include_records:
        codes.extend(x[0] for x in db.query(Mouse.mouse_code))
        codes.extend(x[0] for x in db.query(GenotypeRecord.mouse_code))
    row=db.get(LabConfig,'ear-tag-history')
    codes.extend(row.value or [] if row else [])
    for payload, in db.query(SourceArchive.payload):
        payload = payload or {}
        voided = parse_identity(payload.get('released_ear_tag'))
        codes.extend(code for code in source_codes(payload) if not tag_matches(code, voided))
    releases = released_mouse_tags(db)
    for batch in db.query(GenotypingBatch):
        if batch.id==exclude_batch_id:continue
        for code, mouse_id in batch_tags(batch):
            release = releases.get(str(mouse_id), {})
            voided = parse_identity(release.get('code')) if not release.get('archived') or (batch.data or {}).get('committed') else None
            if not tag_matches(code, voided):
                codes.append(code)
    # A void record whose owner chose to keep the tag is also protected on write.
    codes.extend(f'{identity[0]}{identity[1]}' for identity in retained_mouse_tags(db) if identity)
    return [p for c in codes if (p:=parse_tag(c,True))]
