"""Review breeding changes from the real occupants before and after an operation."""
import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.app.models.breeding import BreedingCycle
from backend.app.models.models import Cage, Mouse, TransferLog
from backend.app.models.qiwulab import CageProfile, LabConfig, MouseStatusEvent
from backend.app.services import mouse_records
from backend.app.services.colony_access import require_strain_manager


def cage_phase_key(cage_id):
    return f'breeding-cage-phase:{cage_id}'


class BreedingDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    cage_id: int
    action: Literal['start', 'skip', 'keep', 'prepare_close', 'close']
    parent_ids: list[int] = Field(default_factory=list, max_length=100)


class BreedingReview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    fingerprint: str = Field('', max_length=64)
    decisions: list[BreedingDecision] = Field(default_factory=list, max_length=200)


@dataclass
class CageState:
    cage: Cage
    kind: str
    occupants: dict
    mating: set
    cycle: BreedingCycle | None
    parents: set
    phase: dict


def live_occupant(mouse):
    return mouse_records.is_alive(mouse) and mouse.status != '出笼'


def phase_for(db, cage_id):
    row = db.get(LabConfig, cage_phase_key(cage_id))
    return dict(row.value or {}) if row else {}


def capture(db, cage_ids):
    result = {}
    for cage_id in sorted(set(cage_ids) - {None}):
        cage = db.get(Cage, cage_id)
        if not cage:
            continue
        profile = db.get(CageProfile, cage_id)
        kind = profile.kind if profile else '同性笼'
        residents = [mouse for mouse in db.query(Mouse).filter_by(cage_id=cage_id, strain=cage.strain) if live_occupant(mouse)]
        mice = {mouse.id: (mouse.mouse_code, mouse.gender) for mouse in residents}
        statuses = mouse_records.current_statuses(db, list(mice))
        mating = {mouse.id for mouse in residents
                  if mouse.status=='繁育中' or (mouse_records.current_status_view(statuses.get(mouse.id), mouse.status) or {}).get('kind') == '交配'}
        cycle = next((stage for stage in db.query(BreedingCycle).filter_by(cage_id=cage_id,strain=cage.strain)
                      .order_by(BreedingCycle.mating_date.desc(), BreedingCycle.id.desc())
                      if not cycle_closed(db, stage)), None)
        phase = phase_for(db, cage_id)
        if cycle:
            by_code = {identity[0]: mid for mid, identity in mice.items()}
            parents = {parent.get('mouse_id') or by_code.get(parent.get('mouse_code'))
                       for parent in cycle.parents if not parent.get('removed_on')}
        elif 'parent_ids' in phase or mating:
            parents = set(phase.get('parent_ids', ())) | mating
            if 'parent_ids' not in phase and len(mice) == 2 and {sex for _, sex in mice.values()} == {'M', 'F'}:
                parents.update(mice)
        else:
            parents = set(mice) if kind == '繁育笼' else set()
        result[cage_id] = CageState(cage, kind, mice, mating, cycle, parents & mice.keys(), phase)
    return result


def capture_moves(db, mouse_ids, target_ids=()):
    sources = [cage_id for cage_id, in db.query(Mouse.cage_id).filter(Mouse.id.in_(mouse_ids))] if mouse_ids else []
    return capture(db, [*sources, *target_ids])


def cycle_closed(db, cycle):
    row = db.get(LabConfig, f'breeding-cycle-meta:{cycle.id}')
    return bool(row and (row.value or {}).get('closed_on'))


def close_cycle(db, cycle, on_date):
    if not cycle or cycle_closed(db, cycle):
        return
    if cycle.mating_date and cycle.mating_date > on_date:
        raise HTTPException(409, '实际日期早于已有繁殖周期，请核对登记日期')
    key = f'breeding-cycle-meta:{cycle.id}'
    row = db.get(LabConfig, key) or LabConfig(key=key, value={})
    row.value = {**row.value, 'closed_on': on_date}
    cycle.version += 1
    db.add(row)


def set_phase(db, state, mode, on_date):
    key = cage_phase_key(state.cage.id)
    row = db.get(LabConfig, key) or LabConfig(key=key, value={})
    original_kind = (row.value or {}).get('original_kind') or (state.kind if state.kind != '繁育笼' else '同性笼')
    row.value = {'mode': mode, 'on_date': on_date, 'original_kind': original_kind,
                 'parent_ids': sorted(state.parents)}
    db.add(row)


def phase_label(phase):
    return {'waiting': '保留待配', 'prepare_close': '待亲本离笼后取消繁殖用途'}.get(phase.get('mode'), '')


def offer_for(previous, current, edited_ids):
    joined = current.occupants.keys() - previous.occupants.keys()
    # Manually setting a resident to mating can confirm a pairing already in the cage.
    triggers = joined | (edited_ids & current.mating & current.occupants.keys())
    sexed = {mid: identity for mid, identity in current.occupants.items() if identity[1] in ('M', 'F')}
    parent_sexes = {sexed[mid][1] for mid in current.parents & sexed.keys()}
    known_pair = bool(current.cycle and triggers <= current.parents and parent_sexes == {'M', 'F'})
    if triggers & sexed.keys() and len({sex for _, sex in sexed.values()}) == 2 and not known_pair:
        return {'kind': 'pair', 'triggers': sorted(triggers), 'cycle_id': current.cycle.id if current.cycle else None,
                'parents': [{'id': mid, 'code': code, 'sex': sex} for mid, (code, sex) in sorted(sexed.items())]}
    departed = previous.parents - current.occupants.keys()
    if not departed:
        return None
    remaining = previous.parents & current.occupants.keys()
    removed_sexes = {previous.occupants[mid][1] for mid in departed}
    remaining_sexes = {current.occupants[mid][1] for mid in remaining}
    if not remaining or removed_sexes - remaining_sexes:
        return {'kind': 'departed' if remaining else 'last_parent',
                'departed': [previous.occupants[mid][0] for mid in sorted(departed)],
                'remaining': [current.occupants[mid][0] for mid in sorted(remaining)],
                'prepared': previous.phase.get('mode') == 'prepare_close'}
    return None


def intact_pair_moves(before, after):
    moves = {}
    for source_id, previous in before.items():
        sexes = {previous.occupants[mid][1] for mid in previous.parents}
        if not previous.cycle or not {'M', 'F'} <= sexes or previous.parents & after[source_id].occupants.keys():
            continue
        for target_id, target in after.items():
            if (not before[target_id].occupants and not target.cycle
                    and previous.parents <= target.occupants.keys() <= previous.occupants.keys()):
                moves[source_id] = target_id
                break
    return moves


def set_mating(db, mouse, mating, user, date):
    if mating:
        mouse.status = '繁育中'
    elif mouse.status == '繁育中':
        mouse.status = '在笼'
        latest = mouse_records.current_statuses(db,[mouse.id]).get(mouse.id)
        if latest and (mouse_records.current_status_view(latest,'繁育中') or {}).get('kind')!='交配':
            # End the lifecycle without hiding a later treatment such as HFD.
            return
    db.add(MouseStatusEvent(mouse_id=mouse.id, kind='交配' if mating else '结束交配', on_date=date,
                           source='breeding', author=user.username))


def mark_departed(db, previous, current, user, date):
    for mid in previous.parents - current.occupants.keys():
        mouse = db.get(Mouse, mid)
        if previous.cycle:
            cycle = previous.cycle
            if cycle.mating_date and cycle.mating_date > date:
                raise HTTPException(409, '亲本离笼日期早于该繁殖周期，请核对登记日期')
            parents = [dict(parent, removed_on=date, removed_cage_id=previous.cage.id, removal_note='亲本实际离笼')
                       if (parent.get('mouse_id') == mid or (not parent.get('mouse_id') and parent.get('mouse_code') == previous.occupants[mid][0]))
                       and not parent.get('removed_on') else parent for parent in cycle.parents]
            if parents != cycle.parents:
                cycle.parents = parents
                cycle.version += 1
        if mouse and live_occupant(mouse) and mid in previous.mating:
            set_mating(db, mouse, False, user, date)


def record_change(db, cage, user, date, action, cycle=None):
    db.add(TransferLog(action_type='繁殖笼变更', mouse_codes='', mouse_count=0, source_room=cage.room,
                       source_cage=cage.cage_code, operator=user.username, date=date,
                       notes=json.dumps({'笼位':cage.cage_code,'变更':action,'繁殖周期':cycle}, ensure_ascii=False)))


def start_cycle(db, state, offer, decision, user, date):
    parents = set(decision.parent_ids)
    candidates = {p['id']: p['sex'] for p in offer['parents']}
    if not parents <= candidates.keys() or {candidates[mid] for mid in parents} != {'M', 'F'} or not parents.intersection(offer['triggers']):
        raise HTTPException(422, '请选择当前同笼的至少一只雄鼠和一只雌鼠，并包含本次拟配对的小鼠')
    cage = state.cage
    selected = []
    mice_by_id = {}
    for mid in sorted(parents):
        mouse = db.get(Mouse, mid)
        require_strain_manager(db, mouse.strain, user)
        if mouse.dob and mouse.dob[:10] > date:
            raise HTTPException(422, '配对日期不能早于小鼠出生日期')
        mice_by_id[mid] = mouse
        selected.append({'mouse_id': mid, 'mouse_code': mouse.mouse_code,
                         'role': 'father' if mouse.gender == 'M' else 'mother'})

    # If the exact same parent pair returns to the cage's latest cycle, continue that cycle instead of duplicating.
    latest_cycle = db.query(BreedingCycle).filter_by(cage_id=cage.id,strain=cage.strain).order_by(
        BreedingCycle.mating_date.desc(), BreedingCycle.id.desc()
    ).first()
    latest_parent_ids = (
        {p.get('mouse_id') for p in (latest_cycle.parents or []) if p.get('mouse_id') is not None}
        if latest_cycle else set()
    )
    reopen_same = bool(latest_cycle and latest_parent_ids == parents and (
        any(p.get('removed_on') for p in (latest_cycle.parents or [])) or cycle_closed(db, latest_cycle)
    ))

    profile = db.get(CageProfile, cage.id) or CageProfile(cage_id=cage.id)
    profile.kind = '繁育笼'
    db.add(profile)
    for mid in (state.parents & state.mating) - parents:
        set_mating(db, db.get(Mouse, mid), False, user, date)
    for mid in sorted(parents):
        set_mating(db, mice_by_id[mid], True, user, date)

    if reopen_same:
        if any(p.get('removed_on') and p['removed_on']>date for p in latest_cycle.parents):
            raise HTTPException(409,'回笼日期早于原亲本离笼日期，请核对')
        latest_cycle.parents = selected
        latest_cycle.version += 1
        meta_row = db.get(LabConfig, f'breeding-cycle-meta:{latest_cycle.id}')
        if meta_row and (meta_row.value or {}).get('closed_on'):
            updated_meta = dict(meta_row.value or {})
            updated_meta.pop('closed_on', None)
            meta_row.value = updated_meta
            db.add(meta_row)
        cage.mating_date = latest_cycle.mating_date or date
        cage.gender = 'M/F'
        state.parents = parents
        set_phase(db, state, 'active', date)
        db.flush()
        record_change(db, cage, user, date, '原亲本回笼，延续原繁殖周期', latest_cycle.id)
        return f'{cage.cage_code} 原亲本回笼，延续原繁殖周期（{"、".join(parent["mouse_code"] for parent in selected)}）'

    previous_stage = state.cycle
    close_cycle(db, previous_stage, date)
    cycle = BreedingCycle(cage_id=cage.id, strain=cage.strain, mating_date=date, parents=selected)
    db.add(cycle)
    cage.mating_date = date
    cage.gender = 'M/F'
    state.parents = parents
    set_phase(db, state, 'active', date)
    db.flush()
    record_change(db, cage, user, date, '新建繁殖周期', cycle.id)
    return f'{cage.cage_code} 新建繁殖周期（{"、".join(parent["mouse_code"] for parent in selected)}）'


def end_use(db, state, user, date):
    close_cycle(db, state.cycle, date)
    for mid in state.mating:
        set_mating(db, db.get(Mouse, mid), False, user, date)
    profile = db.get(CageProfile, state.cage.id)
    if profile and profile.kind == '繁育笼':
        profile.kind = state.phase.get('original_kind') or '同性笼'
    state.cage.mating_date = None
    set_phase(db, state, 'closed', date)
    record_change(db, state.cage, user, date, '已取消繁殖用途')
    return f'{state.cage.cage_code} 已取消繁殖用途'


def rehome_pair(db, previous, current, target, user, date):
    cycle = previous.cycle
    require_strain_manager(db, target.cage.strain, user)
    if cycle.mating_date and cycle.mating_date > date:
        raise HTTPException(409, '移笼日期早于已有繁殖周期，请核对登记日期')
    cycle.cage_id = target.cage.id
    cycle.version += 1
    profile = db.get(CageProfile, target.cage.id) or CageProfile(cage_id=target.cage.id)
    profile.kind = '繁育笼'
    db.add(profile)
    target.cage.mating_date = cycle.mating_date
    target.cage.gender = 'M/F'
    target.parents = previous.parents
    set_phase(db, target, 'active', date)
    old_profile = db.get(CageProfile, previous.cage.id)
    if old_profile and old_profile.kind == '繁育笼':
        old_profile.kind = previous.phase.get('original_kind') or '同性笼'
    current.cage.mating_date = None
    current.parents = set()
    set_phase(db, current, 'closed', date)
    record_change(db, target.cage, user, date, '原繁殖周期随亲本移笼', cycle.id)
    return f'{target.cage.cage_code} 延续原繁殖周期'


def reconcile(db, before, user, on_date, review, *, edited_ids=()):
    """Confirm a projected change in the same transaction as the operation."""
    if not before:
        return []
    db.flush()
    after = capture(db, before)
    date = on_date.isoformat()
    relocated = intact_pair_moves(before, after)
    whole_pair_cages = relocated.keys() | set(relocated.values())
    offers = []
    for cid, state in after.items():
        if cid in whole_pair_cages:
            continue
        if offer := offer_for(before[cid], state, set(edited_ids)):
            require_strain_manager(db, state.cage.strain, user)
            offers.append({'cage_id': cid, 'cage_code': state.cage.cage_code,
                           'cycle_version': state.cycle.version if state.cycle else None, **offer})
    choices = {}
    if review:
        fingerprint = hashlib.sha256(json.dumps([date, offers], sort_keys=True).encode()).hexdigest()
        if review.fingerprint != fingerprint and (offers or review.fingerprint):
            raise HTTPException(409, {'kind': 'breeding_review', 'fingerprint': fingerprint, 'offers': offers})
        choices = {choice.cage_id: choice for choice in review.decisions}
        if len(choices) != len(review.decisions) or choices.keys() != {offer['cage_id'] for offer in offers}:
            raise HTTPException(422, '请确认每个笼位的繁殖处理选项')

    results = [rehome_pair(db, before[source], after[source], after[target], user, date)
               for source, target in relocated.items()]
    for cid, previous in before.items():
        if cid not in relocated:
            mark_departed(db, previous, after[cid], user, date)
    for offer in offers:
        state = after[offer['cage_id']]
        previous = before[offer['cage_id']]
        choice = choices.get(state.cage.id)
        allowed = {'pair': ('start', 'skip'), 'departed': ('keep', 'prepare_close'), 'last_parent': ('close', 'keep')}
        if choice and choice.action not in allowed[offer['kind']]:
            raise HTTPException(422, '该选择与当前笼位情况不符，请重新核对')
        if offer['kind'] == 'pair':
            if choice and choice.action == 'start':
                results.append(start_cycle(db, state, offer, choice, user, date))
            elif previous.parents and not previous.parents.intersection(state.occupants):
                if previous.phase.get('mode') == 'prepare_close':
                    results.append(end_use(db, state, user, date))
                else:
                    close_cycle(db, state.cycle, date)
            continue
        state.parents = previous.parents & state.occupants.keys()
        sexes = {sex for _, sex in state.occupants.values()}
        state.cage.gender = 'M/F' if {'M', 'F'} <= sexes else next(iter(sexes)) if sexes in ({'M'}, {'F'}) else '未知'
        action = choice.action if choice else ('close' if offer['kind'] == 'last_parent' and offer['prepared'] else None)
        if offer['kind'] == 'last_parent' and action != 'close':
            close_cycle(db, state.cycle, date)
        if action == 'close':
            results.append(end_use(db, state, user, date))
        elif action in ('keep', 'prepare_close'):
            mode = 'prepare_close' if action == 'prepare_close' else 'waiting'
            profile = db.get(CageProfile, state.cage.id) or CageProfile(cage_id=state.cage.id)
            profile.kind = '繁育笼'
            db.add(profile)
            set_phase(db, state, mode, date)
            label = phase_label({'mode':mode})
            record_change(db, state.cage, user, date, label)
            results.append(f'{state.cage.cage_code} {label}')
    # If a breeding cage had only male(s) left and another male joins, convert it cleanly to a male same-sex cage.
    for cid, state in after.items():
        if cid in whole_pair_cages:
            continue
        previous = before[cid]
        joined = state.occupants.keys() - previous.occupants.keys()
        if not joined or state.kind != '繁育笼':
            continue
        sexes = {sex for _, sex in state.occupants.values() if sex in ('M', 'F')}
        if sexes == {'M'} and any(state.occupants[mid][1] == 'M' for mid in joined):
            end_use(db, state, user, date)
            state.cage.gender = 'M'
            results.append(f'{state.cage.cage_code} 已合入雄鼠，转为同性笼')
    return results
