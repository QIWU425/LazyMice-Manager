import json
import re
from sqlalchemy import func, or_, select
from backend.app.models.models import Cage, Mouse, TransferLog
from backend.app.models.qiwulab import ColonyNote, LabConfig
from backend.app.models.breeding import BreedingCycle, BreedingLitter, BreedingLitterLink
from backend.app.services import mouse_records


def litter_view(litter, links=None):
    return {name: getattr(litter, name) for name in ('id','cycle_id','label','birth_date','total_count','male_count','female_count','state','raw_text','notes','version')} | {
        'unknown_count': litter.total_count is None,
        'operational_litter_id': (links or {}).get(litter.id),
    }


def cycle_views(db, cycles):
    ids = [c.id for c in cycles]
    litters = db.query(BreedingLitter).filter(BreedingLitter.cycle_id.in_(ids)).order_by(BreedingLitter.birth_date, BreedingLitter.id).all() if ids else []
    litters_by_cycle = {}
    for l in litters:
        litters_by_cycle.setdefault(l.cycle_id, []).append(l)
    links = dict(db.query(BreedingLitterLink.breeding_litter_id, BreedingLitterLink.litter_id).filter(BreedingLitterLink.breeding_litter_id.in_([l.id for l in litters])).all()) if litters else {}
    cages = {c.id:c.cage_code for c in db.query(Cage).filter(Cage.id.in_({c.cage_id for c in cycles if c.cage_id})).all()} if cycles else {}
    meta={r.key:r.value for r in db.query(LabConfig).filter(LabConfig.key.in_([f'breeding-cycle-meta:{c.id}' for c in cycles]))} if cycles else {}
    parent_ids={p.get('mouse_id') for c in cycles for p in c.parents or [] if p.get('mouse_id') is not None}
    mice={m.id:m for m in db.query(Mouse).filter(Mouse.id.in_(parent_ids))} if parent_ids else {}
    parent_cages={c.id:c.cage_code for c in db.query(Cage).filter(Cage.id.in_({m.cage_id for m in mice.values() if m.cage_id}))} if mice else {}
    def parent_view(p):
        mouse=mice.get(p.get('mouse_id'))
        return {**p,'current_mouse_code':mouse.mouse_code if mouse else None,
                'current_cage_code':parent_cages.get(mouse.cage_id) if mouse else None,
                'current_cage_id':mouse.cage_id if mouse else None,'current_status':mouse.status if mouse else None}
    out = []
    for c in cycles:
        c_litters = litters_by_cycle.get(c.id, [])
        out.append({name:getattr(c,name) for name in ('id','strain','cage_id','mating_date','parents','notes','version')} | {
            'parents':[parent_view(p) for p in c.parents or []],
            'hidden':bool(meta.get(f'breeding-cycle-meta:{c.id}',{}).get('hidden')),
            'closed_on':meta.get(f'breeding-cycle-meta:{c.id}',{}).get('closed_on'),
            'next_litter_label':'L'+str(1+max([0]+[int(m[1]) for l in c_litters if (m:=re.fullmatch(r'L(\d+)',l.label or '',re.I))])),
            'cage_code': cages.get(c.cage_id), 'litters':[litter_view(l,links) for l in c_litters]
        })
    return out


def parent_identity(parent):
    """An established animal ID wins over its historical ear-tag spelling."""
    return ('id', parent['mouse_id']) if parent.get('mouse_id') is not None else ('code', parent.get('mouse_code', '').strip())


PARENT_RETIREMENT = '繁育亲本去留'


def record_parent_retirement(db, mouse, user, kind, on_date, reason):
    """Record a parent's departure at its actual cage and update the matching pairing."""
    cage = mouse.cage
    if kind not in ('安乐死', '死亡') or not cage or mouse.status in ('死亡', '下落不明', '出笼'):
        return False

    date = on_date.isoformat()
    resident_ids = {m.id for m in cage.mice if m.id != mouse.id and m.status not in ('死亡', '下落不明', '出笼')}
    candidates = db.query(BreedingCycle).filter(
        BreedingCycle.strain == mouse.strain,
        or_(BreedingCycle.mating_date.is_(None), BreedingCycle.mating_date <= date),
    ).order_by(BreedingCycle.mating_date.desc(), BreedingCycle.id.desc())
    cycle, parent = None, None
    for candidate in candidates:
        matched = next((p for p in candidate.parents if p.get('mouse_id') == mouse.id and not p.get('removed_on')), None)
        if not matched:
            continue
        known_cage = candidate.cage_id == cage.id or any(p.get('removed_cage_id') == cage.id for p in candidate.parents)
        colocated = any(p.get('mouse_id') in resident_ids and not p.get('removed_on') for p in candidate.parents)
        if not known_cage and not colocated and not (candidate.cage_id is None and mouse.status == '繁育中'):
            continue
        meta = db.get(LabConfig, f'breeding-cycle-meta:{candidate.id}')
        closed = (meta.value or {}).get('closed_on') if meta else None
        if closed and closed <= date:
            continue
        cycle, parent = candidate, matched
        break

    if parent is None and mouse.status != '繁育中':
        event = mouse_records.current_statuses(db, [mouse.id]).get(mouse.id)
        if not event or event.kind != '交配':
            return False
    role = (parent or {}).get('role')
    if role not in ('father', 'mother'):
        role = {'M': 'father', 'F': 'mother'}.get(mouse.gender, 'unknown')
    role_label = {'father': '父本', 'mother': '母本', 'unknown': '亲本'}[role]
    label = ('去雄' if role == 'father' else role_label + '淘汰') if kind == '安乐死' else role_label + '死亡'
    summary = f'{date} {cage.cage_code} {label} · {role_label} {mouse.mouse_code}'
    note = f'{summary} · {kind}' if label == '去雄' else summary
    if reason:
        note += f' · {reason}'

    if cycle:
        removal_note = f'{label}（{kind}，实际笼位 {cage.cage_code}）'
        if reason:
            removal_note += f'：{reason}'
        cycle.parents = [dict(p, removed_on=date, removal_note=removal_note[:2000], removed_cage_id=cage.id) if p is parent else p for p in cycle.parents]
        cycle.version += 1
    db.add(ColonyNote(mouse_id=mouse.id, cage_id=cage.id, text=note, author=user.username, color='red'))
    details = {'mouse_id':mouse.id,'cage_id':cage.id,'cycle_id':cycle.id if cycle else None,
               'strain':mouse.strain,'role':role,'kind':kind,'label':label,'summary':summary,'text':note}
    db.add(TransferLog(action_type=PARENT_RETIREMENT, mouse_codes=mouse.mouse_code, mouse_count=1,
                       source_room=cage.room, source_cage=cage.cage_code, operator=user.username,
                       date=date, notes=json.dumps(details, ensure_ascii=False)))
    return True


def parent_retirements(db, cage_ids=(), mouse_ids=()):
    cage_ids, mouse_ids = set(cage_ids), set(mouse_ids)
    if not cage_ids and not mouse_ids:
        return []
    result = []
    for log in db.query(TransferLog).filter_by(action_type=PARENT_RETIREMENT).order_by(TransferLog.date.desc(), TransferLog.id.desc()):
        try:
            event = json.loads(log.notes or '{}')
        except (ValueError, TypeError):
            continue
        if isinstance(event, dict) and (event.get('cage_id') in cage_ids or event.get('mouse_id') in mouse_ids):
            result.append({**event,'id':log.id,'date':log.date,'cage_code':log.source_cage,'mouse_code':log.mouse_codes})
    return result


def cycles_for_parents(cycles, parents):
    """Select by animal identity, never by a reusable cage number."""
    identities={('id',p['id']) for p in parents}
    codes={('code',p['mouse_code']) for p in parents}
    result=[]
    for cycle in cycles:
        keys={parent_identity(p) for p in cycle['parents']}
        matched=[p['mouse_code'] for p in parents if ('id',p['id']) in keys or ('code',p['mouse_code']) in keys]
        if not matched:continue
        # Keep separate records even when two pairings have the same birthday/L1 label.
        litters=[l for l in cycle['litters'] if l['state']!='lost']
        exact=bool(keys) and all(k in identities|codes for k in keys) and len(matched)==len(parents) and not any(p.get('removed_on') for p in cycle['parents'])
        result.append({**cycle,'litters':litters,'linked_parent_codes':matched,'matches_current_parents':exact})
    result.sort(key=lambda c:(c['mating_date'] or '',c['id']),reverse=True)
    newest=next((c['id'] for c in result if c['matches_current_parents'] and not c.get('hidden')),None)
    return [{**c,'expanded':not c.get('hidden') and (c['id']==newest or newest is None)} for c in result]


def has_parent_id(ids):
    """Match by the permanent mouse identity while restricting work to requested rows."""
    parents = func.json_each(BreedingCycle.parents).table_valued('value')
    return select(1).select_from(parents).where(
        func.json_extract(parents.c.value, '$.mouse_id').in_(ids)
    ).correlate(BreedingCycle).exists()


def enrich_breeding(db, mouse_rows):
    """Batch enrich list rows quickly without loading unrelated historical parents/cages."""
    if not mouse_rows: return mouse_rows
    row_ids = {r['id'] for r in mouse_rows}
    # Only the previous strain knows the historical pairing after a handover.
    cycles = db.query(BreedingCycle).filter(has_parent_id(row_ids)).order_by(
        BreedingCycle.mating_date, BreedingCycle.id).all()
    relevant = []
    by_parent = {}
    for c in cycles:
        matched_ids = [p['mouse_id'] for p in (c.parents or []) if p.get('mouse_id') in row_ids]
        if matched_ids:
            relevant.append(c)
            for mid in matched_ids:
                by_parent.setdefault(mid, []).append(c)
    litters_by_cycle = {}
    if relevant:
        rel_ids = [c.id for c in relevant]
        for l in db.query(BreedingLitter).filter(BreedingLitter.cycle_id.in_(rel_ids)).order_by(BreedingLitter.birth_date, BreedingLitter.id).all():
            litters_by_cycle.setdefault(l.cycle_id, []).append({
                'id': l.id, 'cycle_id': l.cycle_id, 'label': l.label, 'birth_date': l.birth_date,
                'total_count': l.total_count, 'male_count': l.male_count, 'female_count': l.female_count,
                'state': l.state, 'unknown_count': l.total_count is None, 'raw_text': l.raw_text,
                'notes': l.notes, 'version': l.version,
            })
    for row in mouse_rows:
        matching = by_parent.get(row['id'], [])
        row['mating_date'] = next((c.mating_date for c in reversed(matching) if c.mating_date), None)
        row['breeding_litters'] = [l for c in matching for l in litters_by_cycle.get(c.id, ())]
    return mouse_rows


def sync_operational_litter(db, operational, newly_tagged_sexes=None, *, preserve_total=False):
    """Keep linked history coherent; caller commits with the original mutation."""
    link=db.query(BreedingLitterLink).filter_by(litter_id=operational.id).first()
    if not link:return
    history=db.get(BreedingLitter,link.breeding_litter_id)
    if not history:return
    history.birth_date=operational.birth_date
    # A transfer or removal changes occupancy only. It is not a recount at birth.
    if not preserve_total:
        history.total_count=None if operational.quantity_unknown else operational.count
    if newly_tagged_sexes is not None:
        sexes=list(newly_tagged_sexes)
        first_registration=operational.tagged_count==len(sexes)
        history.male_count=(0 if first_registration else history.male_count or 0)+sexes.count('M')
        history.female_count=(0 if first_registration else history.female_count or 0)+sexes.count('F')
    if not operational.quantity_unknown and operational.tagged_count>=operational.count:
        history.state='resolved'
    elif operational.tail_excluded:
        if history.state=='current':history.state='historical'
    else:history.state='current'
    if history.total_count is not None and (history.male_count or 0)+(history.female_count or 0)>history.total_count:
        # A smaller current population does not establish which sex was lost.
        history.male_count=history.female_count=None
    history.version+=1
