"""Read-only current litter projection; tagging is not evidence of cage separation."""
import json
import re
from collections import defaultdict

from backend.app.models.models import Mouse, TransferLog
from backend.app.models.qiwulab import Litter, MouseProfile, GenotypingBatch, MouseStatusEvent
from backend.app.services.ear_tags import current_log_code, release_cutoffs
from backend.app.services.ear_identity import reference_index, parent_text, code_index


def parent_codes(text):
    # Case is part of an ear-tag identity. Never match F12 inside F123.
    return set(re.findall(r'(?<![A-Za-z0-9])[A-Za-z]+[0-9]+(?![A-Za-z0-9])', text or ''))


def worklog_details(db, action):
    for log in db.query(TransferLog).filter_by(action_type=action):
        try:
            detail = json.loads(log.notes or '{}')
        except (ValueError, TypeError):
            continue
        if isinstance(detail, dict):
            yield log, detail


def logged_mouse_ids(log, detail, codes, cutoffs):
    if isinstance(detail.get('mouse_ids'), list):
        return {mid for mid in detail['mouse_ids'] if type(mid) is int}
    return {codes[code] for value in (log.mouse_codes or '').split(',') if (code := value.strip()) in codes
            and current_log_code(code, log, cutoffs)}


def litter_sources(litter_ids, codes, tail_logs, batches, cutoffs):
    sources = defaultdict(set)
    ids = set(codes.values())
    for log, detail in tail_logs:
        litter_id = detail.get('litter')
        if type(litter_id) is int and litter_id in litter_ids:
            for mouse_id in logged_mouse_ids(log, detail, codes, cutoffs) & ids:
                sources[mouse_id].add(litter_id)
    for batch in batches:
        applied = {s['key']:s.get('mouse_id') for s in batch.get('applied', [])}
        for sample in batch.get('samples', []):
            mouse_id = applied.get(sample.get('key'))
            if mouse_id in ids and sample.get('litter_id') in litter_ids:
                sources[mouse_id].add(sample['litter_id'])
    return sources


def current_litter_index(db, strain):
    """Load once per strain, including explicit old tagging provenance."""
    litters = db.query(Litter).filter_by(strain=strain).all()
    mice = db.query(Mouse).filter_by(strain=strain).all()
    ids = {m.id for m in mice}
    profiles = {p.mouse_id:p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_(ids))} if ids else {}
    sampled_ids = {ident for ident, in db.query(MouseStatusEvent.mouse_id).filter(
        MouseStatusEvent.mouse_id.in_(ids), MouseStatusEvent.kind == '剪尾')} if ids else set()
    codes = code_index(db, mice)
    litter_ids = {l.id for l in litters}
    batches = (b.data for b in db.query(GenotypingBatch).filter_by(strain=strain) if (b.data or {}).get('committed'))
    sources = litter_sources(litter_ids, codes, worklog_details(db,'剪尾'), batches, release_cutoffs(db))
    return litters, mice, profiles, sources, sampled_ids, reference_index(db)


def current_litters(index, cage, parents, cycles, genes, has_result):
    litters, mice, profiles, sources, sampled_ids, references = index
    def resolved_codes(text):
        return parent_codes(parent_text(text, references))
    parent_ids = {p['id'] for p in parents}
    resident = [m for m in mice if m.cage_id == cage.id and m.id not in parent_ids
                and m.status not in ('死亡', '下落不明', '出笼', '繁育中')]
    rows = []
    claimed = set()
    local = [l for l in litters if l.cage_id == cage.id]
    local_ids = {l.id for l in local}
    history = [(c, l) for c in cycles for l in c['litters']]

    def offspring(cycle, birth):
        codes = set().union(*(resolved_codes(p.get('current_mouse_code') or p.get('mouse_code')) for p in cycle['parents']))
        return [m for m in resident if m.dob == birth and resolved_codes(m.parents)
                and resolved_codes(m.parents) <= codes]

    def add(key, birth, remaining, children, notes, cycle=None, history_litter=None):
        children = [m for m in children if m.id not in claimed]
        claimed.update(m.id for m in children)
        pending = sum(bool(m.id in sampled_ids or (profiles.get(m.id) and profiles[m.id].tail_sampled_at))
                      and (not genes or not all(has_result(((profiles[m.id].gene_results or {}) if profiles.get(m.id) else {}).get(g)) for g in genes))
                      for m in children)
        rows.append({'key':key, 'birth_date':birth, 'unnumbered_count':remaining,
                     'numbered_count':len(children), 'mouse_codes':[m.mouse_code for m in children],
                     'sampled_pending_count':pending, 'notes':notes or '',
                     'label':history_litter.get('label', '') if history_litter else '',
                     'cycle_id':cycle['id'] if cycle else None,
                     'parents':cycle['parents'] if cycle else [],
                     'parentage_pending':cycle is None})

    used_history = set()
    for l in local:
        linked = [(c,h) for c,h in history if h.get('operational_litter_id') == l.id]
        # Match historical parentage only when it is unambiguous; never infer from cage alone.
        if not linked and resolved_codes(l.parents):
            linked = [(c,h) for c,h in history if h['birth_date'] == l.birth_date
                      and resolved_codes(l.parents) <= set().union(*(resolved_codes(p.get('current_mouse_code') or p.get('mouse_code')) for p in c['parents']))]
        pair = linked[0] if len(linked) == 1 else None
        children = [m for m in resident if l.id in sources.get(m.id, set())]
        if pair:
            children += [m for m in offspring(pair[0], l.birth_date) if not sources.get(m.id) or l.id in sources[m.id]]
        elif resolved_codes(l.parents):
            candidates = [other for other in local if other.birth_date == l.birth_date and resolved_codes(other.parents) == resolved_codes(l.parents)]
            if len(candidates) == 1:
                children += [m for m in resident if m.dob == l.birth_date and resolved_codes(m.parents) == resolved_codes(l.parents)
                             and (not sources.get(m.id) or l.id in sources[m.id])]
        children = list({m.id:m for m in children}.values())
        remaining = None if l.quantity_unknown else max(0, l.count-l.tagged_count)
        if pair:
            used_history.add(pair[1]['id'])
        if remaining == 0 and not children:
            continue
        add(f'litter:{l.id}', l.birth_date, remaining, children, l.notes, *(pair or (None, None)))
        rows[-1]['recorded_parents'] = l.parents or ''

    # Imported individually numbered offspring may have no operational litter row.
    matches = defaultdict(list)
    for c,h in history:
        if h['id'] in used_history:
            continue
        for m in offspring(c, h['birth_date']):
            if m.id not in claimed and not sources.get(m.id, set()) - local_ids:
                matches[m.id].append((c,h))
    groups = defaultdict(list)
    for m in resident:
        if m.id in claimed:
            continue
        pairs = matches.get(m.id, [])
        if len(pairs) == 1:
            groups[pairs[0][1]['id']].append(m)
    for c,h in history:
        if h['id'] in groups:
            add(f'history:{h["id"]}', h['birth_date'], 0, groups[h['id']], h.get('notes'), c,h)
    # Preserve evidence without inventing a parent pairing for unlinked resident pups.
    unlinked = defaultdict(list)
    for m in resident:
        if m.id not in claimed and not sources.get(m.id, set()) - local_ids:
            unlinked[(m.dob, m.parents or '')].append(m)
    for (birth, parents_text), children in unlinked.items():
        add(f'mice:{children[0].id}', birth, 0, children, parents_text)
    return sorted(rows, key=lambda r:(r['birth_date'] or '', r['key']))
