"""Preview and record operational litters using confirmed breeding records."""
import hashlib
import json
import re

from fastapi import HTTPException

from backend.app.models.breeding import BreedingCycle, BreedingLitter, BreedingLitterLink
from backend.app.models.models import Mouse
from backend.app.services.ear_identity import parent_text, reference_index, tag_key, TAG_IN_TEXT
from backend.app.models.qiwulab import ColonyNote, LabConfig, Litter, MouseProfile


def breeding_residents(cage):
    return {m.id: m for m in cage.mice if m.status not in ('死亡', '下落不明', '出笼')}


def recorded_pair(db, cage, birth_date, residents):
    breeders = {m.id for m in residents.values() if m.status == '繁育中'}
    by_code = {m.mouse_code: m for m in residents.values()}
    references = reference_index(db)
    cycles = db.query(BreedingCycle).filter_by(strain=cage.strain).order_by(BreedingCycle.mating_date.desc(), BreedingCycle.id.desc()).all()
    eligible = []
    has_recorded_stage = False
    for cycle in cycles:
        parents = {'father': [], 'mother': []}
        present = set()
        unverified_departure = False
        present_mother = False
        for parent in cycle.parents:
            mid = parent.get('mouse_id')
            resident = residents.get(mid) if mid else by_code.get(parent_text(parent.get('mouse_code'), references))
            role = parent.get('role')
            mouse = resident or (db.get(Mouse, mid) if mid and role not in parents else None)
            if role not in parents:
                role = {'M':'father','F':'mother'}.get(mouse.gender if mouse else None)
            if not parent.get('removed_on') and resident:
                present.add(resident.id)
                present_mother |= role == 'mother'
            elif (not parent.get('removed_on') or
                  (parent.get('removed_cage_id') or cycle.cage_id) != cage.id):
                unverified_departure = True
            if role in parents:
                code = resident.mouse_code if resident else parent.get('mouse_code')
                if code:
                    parents[role].append((resident.id if resident else mid, code))
        if not present_mother:
            continue
        has_recorded_stage = True
        if unverified_departure or (cycle.mating_date and cycle.mating_date > birth_date):
            continue
        meta = db.get(LabConfig, f'breeding-cycle-meta:{cycle.id}')
        closed = (meta.value or {}).get('closed_on') if meta else None
        if closed:
            if birth_date>=closed:
                continue
            # A replacement sire who joined later is irrelevant to a backdated birth.
            if not breeders.issubset(present) and cycle.cage_id!=cage.id:
                continue
        elif not breeders.issubset(present):
            continue
        eligible.append((cycle, parents))
    if not eligible:
        return None, None, has_recorded_stage
    latest_date = eligible[0][0].mating_date
    latest = [(cycle, parents) for cycle, parents in eligible if cycle.mating_date == latest_date]
    first_cycle, first_parents = latest[0]
    if any(parents != first_parents for _, parents in latest[1:]):
        return None, None, True
    return first_cycle if len(latest) == 1 else None, first_parents, True


def next_generation(db, parent_ids):
    def generation(mid):
        profile = db.get(MouseProfile, mid) if mid else None
        return re.fullmatch(r'(F?)\s*([0-9]{1,6})', (profile.generation or '').strip(), re.I) if profile else None

    father, mother = (generation(mid) for mid in parent_ids)
    if not father or not mother:
        return ''
    prefix, number = father[1].upper(), int(father[2])
    return f'{prefix}{number+1}' if (prefix, number) == (mother[1].upper(), int(mother[2])) else ''


def litter_defaults(db, cage, birthday):
    birth_date = birthday.isoformat()
    residents = breeding_residents(cage)
    cycle, candidates, has_stage = recorded_pair(db, cage, birth_date, residents)
    if candidates is None:
        if not has_stage and (not cage.mating_date or cage.mating_date <= birth_date):
            candidates = {role:[(m.id,m.mouse_code) for m in residents.values()
                                if m.gender==sex and m.status=='繁育中' and (not m.dob or m.dob<birth_date)]
                          for role,sex in (('father','M'),('mother','F'))}
        else:
            candidates = {}
    father, mother = (candidates[role][0] if len(candidates.get(role, ())) == 1 else (None,'') for role in ('father','mother'))
    parents = '；'.join(f'{role}：{parent[1]}' for role,parent in (('父本',father),('母本',mother)) if parent[1])
    generation = next_generation(db, (father[0],mother[0]))
    hint = '亲本资料不足或有多个候选，请按实际填写。' if not (father[1] and mother[1]) else ''
    if not generation:
        hint += '双亲代数未能推算，请按实际填写。'
    token=hashlib.sha256(json.dumps([cage.id,cage.strain,birth_date,parents,generation,
                                    cycle.id if cycle else None,cycle.version if cycle else None]).encode()).hexdigest()
    return {'strain':cage.strain,'parents':parents,'generation':generation,'hint':hint,'expected_pair':token,
            'cycle_id':cycle.id if cycle and father[1] and mother[1] else None}


def register_litter(db, cage, data, notes=None, *, author=None):
    defaults = litter_defaults(db, cage, data.birth_date)
    if getattr(data,'expected_pair',None) is not None and data.expected_pair!=defaults['expected_pair']:
        raise HTTPException(409,'预览后配对或亲本资料已变化，请重新核对')
    parents = defaults['parents'] if data.parents is None else data.parents.strip()
    # Compare permanent IDs for known former labels without mutating either
    # historical text or attributing an unrelated litter to the same cage.
    references = reference_index(db)
    def normalized(value):
        def identity(match):
            code = match.group()
            resolved = references.get(tag_key(code))
            return f'#{resolved[0]}#' if resolved else code
        text = TAG_IN_TEXT.sub(identity, value or '')
        return re.sub(r'[\s；;，,：:]', '', text)
    same_parents = normalized(parents) == normalized(defaults['parents'])
    generation = data.generation.strip() if data.generation is not None else defaults['generation'] if same_parents else ''
    birth_date = data.birth_date.isoformat()
    # History is optional. The operational row itself must be unique across entry points.
    for existing in db.query(Litter).filter_by(cage_id=cage.id,birth_date=birth_date):
        if normalized(existing.parents)!=normalized(parents):
            continue
        from backend.app.models.qiwulab import SourceArchive
        if db.query(SourceArchive.id).filter_by(source_key=f'litter-deletion:{existing.id}').first():
            continue
        raise HTTPException(409,'同笼同日相同亲本已有整窝，请核对原记录；不同窝请注明各自亲本')
    litter = Litter(cage_id=cage.id,birth_date=birth_date,count=data.count or 0,quantity_unknown=data.count is None,
                    strain=cage.strain,parents=parents,generation=generation,notes=data.notes.strip() if notes is None else notes)
    db.add(litter)
    db.flush()  # Subsequent births in the same feedback must see this row (autoflush is off).
    cage.litter_birth_dates = sorted({d for d in [*(cage.litter_birth_dates or []), cage.litter_birth_date, birth_date] if d})
    cage.litter_birth_date = cage.litter_birth_dates[-1]
    cycle_id = defaults['cycle_id'] if same_parents else None
    history = None
    if cycle_id and not db.query(BreedingLitter).filter_by(cycle_id=cycle_id,birth_date=birth_date).first():
        labels = db.query(BreedingLitter.label).filter_by(cycle_id=cycle_id)
        number = 1 + max((int(label[1:]) for label, in labels if re.fullmatch(r'L\d+', label)), default=0)
        history = BreedingLitter(cycle_id=cycle_id,label=f'L{number}',birth_date=birth_date,state='current',total_count=data.count,notes=litter.notes)
        db.add(history)
        db.flush()
        db.add(BreedingLitterLink(breeding_litter_id=history.id,litter_id=litter.id))
    if author:
        litter_tag = f'（{history.label}）' if history else ''
        count_label = f'{data.count}只' if data.count is not None else '数量待补'
        note_text = f'{birth_date} 登记新生{litter_tag}：{count_label}'
        if litter.notes:
            note_text += f'；{litter.notes}'
        db.add(ColonyNote(cage_id=cage.id, text=note_text, author=author, color='purple'))
    return litter
