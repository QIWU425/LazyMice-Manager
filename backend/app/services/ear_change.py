"""Review and apply one ear-tag change inside the caller's write transaction."""
import copy
import datetime as dt
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from backend.app.models.breeding import BreedingCycle
from backend.app.models.models import Mouse, GenotypeRecord, TransferLog
from backend.app.models.qiwulab import GenotypingBatch, LabConfig, SourceArchive, StrainTransfer, WorkPlan
from backend.app.services.colony_access import require_strain_manager
from backend.app.services.ear_boxes import read_boxes
from backend.app.services.ear_identity import (
    ALIASES, CORRECTIONS, alias_map, config, put_config, tag_key,
)
from backend.app.services.ear_tags import (
    PENDING_KEY, CORRECTION_CUTOFFS, batch_tags, historical_tags, parse_identity,
    remember_tags, reservation_notice, retained_mouse_tags, source_codes, tag_matches,
)
from backend.app.services.lab_time import lab_today
from backend.app.services.mouse_entry_void import inspect_entry, inspection_id

CORRECTION = '原始录入错误'
PENDING = '身份待确认'
RESOLVED = '确认原耳标'
PHYSICAL = ('耳标脱落', '耳标损坏', '其他换标')


class Change(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    expected_updated_at: str
    old_code: str = Field(min_length=1, max_length=64)
    new_code: str = Field(default='', max_length=64)
    reason: Literal['耳标脱落', '耳标损坏', '其他换标', '原始录入错误', '身份待确认', '确认原耳标']
    on_date: dt.date
    note: str = Field(default='', max_length=500)
    release_old: StrictBool = False


class Confirmation(Change):
    inspection_id: str = Field(min_length=64, max_length=64)


def history(db, mid):
    return config(db, f'ear-changes:{mid}', [])


def _other_owner(db, mouse, identity):
    mid = mouse.id
    if identity in retained_mouse_tags(db):
        return True
    if any(key != mid and any(tag_matches(v, identity) for v in values)
           for key, values in alias_map(db, references=True).items()):
        return True
    if any(key != str(mid) and parse_identity(info.get('new_code')) == identity
           for key, info in config(db, PENDING_KEY).items()):
        return True
    if any(owner != mid and tag_matches(code, identity)
           for owner, code in db.query(GenotypeRecord.mouse_id, GenotypeRecord.mouse_code)):
        return True
    if any(owner != mid and tag_matches(code, identity)
           for b in db.query(GenotypingBatch) for code, owner in batch_tags(b)):
        return True
    return any(owner != mid and parse_identity((payload or {}).get('released_ear_tag')) != identity
               and any(tag_matches(code, identity) for code in source_codes(payload or {}))
               for owner, payload in db.query(SourceArchive.mouse_id, SourceArchive.payload))


def _validate_target(db, mouse, code, correction):
    identity = parse_identity(code)
    if not identity:
        raise HTTPException(422, '请填写字母前缀和数字组成的新耳标，前缀区分大小写')
    if any(mid != mouse.id and tag_matches(other, identity)
           for mid, other in db.query(Mouse.id, Mouse.mouse_code)):
        raise HTTPException(409, '该耳标已被其他小鼠使用，补零写法属于同一个号码')
    if identity == parse_identity(mouse.mouse_code):
        if not correction:
            raise HTTPException(422, '补零或空格变化没有更换实际号码，请使用原始录入错误')
        return
    occupied = {tag[:2] for tag in historical_tags(db, exclude_pending_mid=mouse.id)}
    if identity in occupied:
        own = alias_map(db, references=True).get(mouse.id, [])
        if not (correction and any(tag_matches(v, identity) for v in own)
                and not _other_owner(db, mouse, identity)):
            raise HTTPException(409, '该耳标已用于历史档案、鉴定草稿或待确认记录，请核对号码')


def _check_release(db, mouse):
    code = mouse.mouse_code
    identity = parse_identity(code)
    if not identity:
        raise HTTPException(422, '非标准旧号不能自动释放，请保留纠错记录')
    inspection, sources = inspect_entry(db, mouse)
    conflicts = inspection['release_conflicts']
    if any(tag_matches(v, identity) for v in config(db, ALIASES).get(str(mouse.id), [])):
        conflicts.append('该号是本档案曾经实际使用的耳标')
    if any((batch.data or {}).get('committed') and any(tag_matches(c, identity)
           for c, _ in batch_tags(batch)) for batch in db.query(GenotypingBatch)):
        conflicts.append('已归档鉴定批次仍使用该号码')
    if any(tag_matches(p.get('mouse_code'), identity) for (parents,) in db.query(BreedingCycle.parents)
           for p in parents or []):
        conflicts.append('繁育记录仍使用该号码')
    if any(s.strain and s.strain != mouse.strain for s in sources):
        conflicts.append('存在其他品系的原始资料')
    if any(tag_matches(info.get('new_code'), identity) for info in config(db, PENDING_KEY).values()):
        conflicts.append('有待确认身份仍涉及此号码')
    if conflicts:
        raise HTTPException(409, '错号不能释放，请取消勾选并保留号码。' + '；'.join(dict.fromkeys(conflicts)))
    return sources


def _affected(db, mouse, new_code, user):
    drafts = []
    for batch in db.query(GenotypingBatch).order_by(GenotypingBatch.id):
        if (batch.data or {}).get('committed'):
            continue
        samples = (batch.data or {}).get('samples', [])
        linked = [s for s in samples if s.get('mouse_id') == mouse.id]
        if not linked:
            continue
        require_strain_manager(db, batch.strain, user)
        if len(linked) != 1 or any(s.get('mouse_id') != mouse.id and
                                   tag_key(s.get('mouse_code')) == tag_key(new_code) for s in samples):
            raise HTTPException(409, '鉴定草稿有重复样本，请先核对草稿')
        drafts.append(batch)
    return drafts


def _dependent_items(db, mid):
    plans = []
    for p in db.query(WorkPlan).order_by(WorkPlan.id):
        status = p.status_data or {}
        if status.get('deleted_at') or status.get('execution_closed'):
            continue
        if any(mid in (item.get('mouse_ids') or []) and not item.get('execution_snapshot')
               and (item.get('result') or {}).get('state') not in ('done', 'not_done')
               for item in p.items or []):
            plans.append((p.id, p.version))
    transfers = [r.id for r in db.query(StrainTransfer).filter_by(status='pending').order_by(StrainTransfer.id)
                 if mid in r.mouse_ids]
    return plans, transfers


def review(db, mouse, change, user):
    """A read-only preview. Repeat under BEGIN IMMEDIATE before applying its token."""
    require_strain_manager(db, mouse.strain, user)
    old = mouse.mouse_code
    code = change.new_code
    reason = change.reason
    pending = config(db, PENDING_KEY).get(str(mouse.id))
    if (old != change.old_code or
            (mouse.updated_at.isoformat() if mouse.updated_at else '') != change.expected_updated_at):
        raise HTTPException(409, '档案或耳标已变化，请重新打开小鼠档案')
    if change.on_date > lab_today() or (mouse.dob and change.on_date.isoformat() < mouse.dob):
        raise HTTPException(422, '实际日期不能早于出生日期或晚于今天')
    if change.release_old and (reason != CORRECTION or tag_key(old) == tag_key(code)):
        raise HTTPException(422, '只有更正为不同号码时才能明确释放错号')
    if reason == '其他换标' and not change.note:
        raise HTTPException(422, '请在备注中说明换标原因')
    if reason == RESOLVED and (not pending or code):
        raise HTTPException(422, '仅待确认的档案可以确认原耳标，请勿填写新号')
    if reason == PENDING and pending:
        raise HTTPException(409, '已标记身份待确认，请核实后登记新号或确认原耳标')
    if reason in PHYSICAL or reason == PENDING:
        if mouse.status in ('死亡', '淘汰', '下落不明'):
            raise HTTPException(409, '该档案当前状态不能登记实际换标')
    changing = reason not in (PENDING, RESOLVED)
    if changing or code:
        if code == old:
            raise HTTPException(422, '新旧耳标相同，请核对号码')
        _validate_target(db, mouse, code, reason == CORRECTION)
    sources = _check_release(db, mouse) if change.release_old else []
    drafts = _affected(db, mouse, code, user) if changing else []
    plans, transfers = _dependent_items(db, mouse.id)
    room = (mouse.cage.room if mouse.cage else mouse.source_room) or ''
    warnings = []
    box = None
    if code:
        prefix, number = parse_identity(code)
        boxes = read_boxes(db, prefix)
        box = next((b for b in boxes['boxes'] if b['first'] <= number <= b['last']), None)
        if box and box['room'] != room:
            warnings.append(f'该号段属于{box["room"]}，本鼠位于{room or "未知房间"}。请核对实际耳标，本次不会转移整盒。')
        notice = reservation_notice(db, [code])
        if notice:
            warnings.append(notice)
    if plans:
        warnings.append(f'涉及 {len(plans)} 份待执行清单，请核对旧清单和纸质副本。换号后需在清单中重新确认。')
    if transfers:
        warnings.append('存在待审批移交，原申请将失效，请撤回后重新申请。')
    if pending and pending.get('new_code') and pending['new_code'] != code:
        warnings.append(f'将解除候选号 {pending["new_code"]} 的待确认占用，请核对实际去向。')
    orphan = sorted(gid for gid, label in db.query(GenotypeRecord.id, GenotypeRecord.mouse_code)
                    .filter(GenotypeRecord.mouse_id.is_(None)) if tag_key(label) == tag_key(old))
    if orphan:
        warnings.append('有仅凭旧号记录的鉴定数据，无法确定归属，将保留原样，请单独核对。')
    info = {'draft_count': len(drafts), 'plan_count': len(plans), 'warnings': warnings,
            'room': room, 'box_room': box['room'] if box else '', 'strain': mouse.strain}
    token = inspection_id([mouse.id, user.username, change.model_dump(mode='json', exclude={'inspection_id'}),
                           info, pending, box, plans, transfers, orphan,
                           [(d.id, d.version) for d in drafts], sorted(s.id for s in sources)])
    return {**info, 'inspection_id': token}, drafts, sources


def _write_names(db, mouse, code, correction, release, at, sources):
    mid = str(mouse.id)
    old = mouse.mouse_code
    old_key = tag_key(old)
    new_key = tag_key(code)
    if old_key != new_key:
        # Wrong entries may still be needed to interpret old parent references,
        # but must never become searchable former names.
        key = CORRECTIONS if correction else ALIASES
        values = dict(config(db, key))
        existing = [v for v in values.get(mid, []) if tag_key(v) != old_key]
        if not release:
            existing.append(old)
        if existing or mid in values:
            values[mid] = existing
            put_config(db, key, values)
    if release:
        # Keep old log entries isolated if the spelling is reused by another animal.
        cutoffs = dict(config(db, CORRECTION_CUTOFFS))
        cutoffs[old] = at.isoformat()
        put_config(db, CORRECTION_CUTOFFS, cutoffs)
        for source in sources:
            source.payload = {**source.payload, 'released_ear_tag': old}
        known = db.get(LabConfig, 'ear-tag-history')
        if known:
            known.value = [v for v in known.value if not tag_matches(v, old_key)]
        remember_tags(db, [code])
    else:
        remember_tags(db, [old, code])


def apply(db, mouse, change, user, drafts, sources, *, legacy=False):
    from backend.app.services.genotype_service import record_has_result, named_genotype_results
    at = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    mid = str(mouse.id)
    old = mouse.mouse_code
    code = change.new_code
    reason = change.reason
    correction = reason == CORRECTION
    pending = dict(config(db, PENDING_KEY))
    event = dict(old_code=old, new_code=code, reason=reason, on_date=change.on_date.isoformat(),
                 note=change.note, operator=user.username, released=change.release_old, recorded_at=at.isoformat())
    if reason == PENDING:
        pending[mid] = event
        put_config(db, PENDING_KEY, pending)
    elif mid in pending:
        pending.pop(mid)
        put_config(db, PENDING_KEY, pending)
    if reason not in (PENDING, RESOLVED):
        _write_names(db, mouse, code, correction, change.release_old, at, sources)
        for record in db.query(GenotypeRecord).filter_by(mouse_id=mouse.id):
            # The old admin API also uses this field as a live lookup label.
            # Do not touch its batch snapshot or any record matched by text alone.
            if tag_key(record.mouse_code) != tag_key(old) or (not legacy and named_genotype_results(record)):
                continue
            if legacy or correction or not record_has_result(record):
                record.mouse_code = code
        for batch in drafts:
            updated = copy.deepcopy(batch.data)
            for sample in updated['samples']:
                if sample.get('mouse_id') == mouse.id:
                    sample['mouse_code'] = code
            batch.data = updated
            batch.version += 1
        mouse.mouse_code = code
    mouse.updated_at = at
    put_config(db, f'ear-changes:{mid}', [*history(db, mouse.id), event])
    detail = f'{old} → {code}' if code else old
    if reason == PENDING:
        detail = f'{old}，候选号 {code or "未填"}，尚未关联'
    if change.release_old:
        detail += '（错号已释放）'
    db.add(TransferLog(action_type='耳标纠错' if correction else '耳标登记',
                       mouse_codes=mouse.mouse_code, mouse_count=1, operator=user.username,
                       date=event['on_date'], notes=f'{reason} · {detail}\n{change.note}'.strip()))
    db.flush()
    if change.release_old and parse_identity(old) in {v[:2] for v in historical_tags(db)}:
        raise HTTPException(409, '仍有历史记录占用错号，请取消释放并重新核对')
    return event


def legacy_edit(db, mouse, code, user):
    """Keep old clients compatible, but require explicit review of material side effects."""
    if code == mouse.mouse_code:
        return
    if str(mouse.id) in config(db, PENDING_KEY):
        raise HTTPException(409, '请在更换耳标窗口先核实小鼠身份')
    spelling = tag_key(code) == tag_key(mouse.mouse_code)
    change = Change(expected_updated_at=mouse.updated_at.isoformat() if mouse.updated_at else '',
                    old_code=mouse.mouse_code, new_code=code, on_date=lab_today(),
                    reason=CORRECTION if spelling else '其他换标', note='旧版档案编辑')
    info, drafts, sources = review(db, mouse, change, user)
    if drafts or info['warnings']:
        raise HTTPException(409, '有关联记录需要核对，请在小鼠档案使用“更换耳标”')
    apply(db, mouse, change, user, drafts, sources, legacy=True)
