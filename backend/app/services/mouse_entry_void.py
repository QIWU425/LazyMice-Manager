"""Retire an incorrect mouse entry without reassigning its history to a reused ear tag."""
import datetime as dt
import hashlib
import json
import re
from uuid import uuid4

from fastapi import HTTPException

from backend.app.database import VOID_MOUSE_PREFIX
from backend.app.models.breeding import BreedingCycle
from backend.app.models.models import GenotypeRecord, Mouse, TodoReminder, TransferLog, TransferRequest, TransferRequestAssignment
from backend.app.models.qiwulab import (
    ColonyNote, EmergencyTest, GenotypingBatch, LabConfig, Litter, MouseProcedure, MouseProfile,
    MouseStatusEvent, SourceArchive, StrainTransfer, WorkPlan,
)
from backend.app.services.ear_tags import (
    RELEASES_KEY, RETAINED_KEY, batch_tags, current_log_code, historical_tags, parse_identity, release_cutoffs,
    released_mouse_tags, remember_tags, retained_mouse_tags, source_codes, tag_matches,
)
from backend.app.services.genotype_service import has_genotype_result

VOID_ACTION = '误录作废'
TAG_IN_TEXT = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{1,8}\s*[0-9]+')


def matches_text(text, identity):
    return any(parse_identity(match.group()) == identity for match in TAG_IN_TEXT.finditer(str(text or '')))


def inspection_id(inspection):
    return hashlib.sha256(json.dumps(inspection, sort_keys=True).encode()).hexdigest()


def inspect_entry(db, mouse):
    identity = parse_identity(mouse.mouse_code)
    if identity is None:
        raise HTTPException(422, '此入口适用于字母加数字的耳标档案，请核对当前鼠号')
    evidence = []
    conflicts = []
    source_rows = []
    mid = mouse.id

    aliases = db.get(LabConfig, 'mouse-code-aliases')
    codes_by_id = aliases.value if aliases else {}
    if any(other != str(mid) and any(tag_matches(code, identity) for code in codes)
           for other, codes in codes_by_id.items()):
        conflicts.append('同一耳标是另一档案的历史别名')
    if any(other != mid and tag_matches(code, identity) for other, code in db.query(Mouse.id, Mouse.mouse_code)):
        conflicts.append('另一份小鼠档案仍登记了同一耳标')
    if identity in retained_mouse_tags(db):
        conflicts.append('该耳标已在其他误录更正中保留')

    genotypes = [(record_id, owner) for record_id, owner, code in db.query(
        GenotypeRecord.id, GenotypeRecord.mouse_id, GenotypeRecord.mouse_code
    ) if owner == mid or tag_matches(code, identity)]
    profile = db.get(MouseProfile, mid)
    results = (profile.gene_results or {}).values() if profile else ()
    if genotypes or mouse.test_date or has_genotype_result(mouse.genotype_1, mouse.genotype_2, *results):
        evidence.append('有鉴定结果、检测日期或鉴定档案')
    if any(owner != mid for _, owner in genotypes):
        conflicts.append('同号的鉴定档案尚未明确关联到本条小鼠')

    releases = released_mouse_tags(db)
    has_batch = False
    unknown_sample = False
    for batch in db.query(GenotypingBatch):
        for code, owner in batch_tags(batch):
            if owner == mid:
                has_batch = True
            elif tag_matches(code, identity) and not tag_matches(code, parse_identity(releases.get(str(owner), {}).get('code'))):
                has_batch = True
                unknown_sample = True
    if has_batch:
        evidence.append('有鉴定批次或草稿样本')
    if unknown_sample:
        conflicts.append('同号的批次样本尚未明确关联到本条小鼠')

    parent_assignments = [parent for parents, in db.query(BreedingCycle.parents) for parent in (parents or [])
                          if parent.get('mouse_id') == mid or tag_matches(parent.get('mouse_code'), identity)]
    text_parent = any(matches_text(text, identity) for (text,) in db.query(Mouse.parents).filter(Mouse.id != mid))
    text_parent = text_parent or any(matches_text(text, identity) for (text,) in db.query(Litter.parents))
    if parent_assignments or text_parent or mouse.status == '繁育中':
        evidence.append('有配对、亲本或整窝关联')
    if text_parent or any(parent.get('mouse_id') != mid for parent in parent_assignments):
        conflicts.append('其他档案仍按鼠号引用该亲本，请先核对这些亲本记录')

    has_procedure = any(db.query(model.id).filter_by(mouse_id=mid).first() for model in (MouseProcedure, MouseStatusEvent))
    if has_procedure or (profile and profile.tail_sampled_at) or mouse.status in ('死亡', '下落不明', '出笼'):
        evidence.append('有剪尾、状态变更、用途或去留记录')
    if db.query(ColonyNote.id).filter_by(mouse_id=mid).first() or (mouse.notes or '').strip():
        evidence.append('档案含备注，请核对是否为实际操作')

    for (items,) in db.query(WorkPlan.items):
        if any(mid in (item.get('mouse_ids') or []) or any(tag_matches(code, identity) for code in item.get('mouse_codes', []))
               for item in items):
            evidence.append('有待处理清单项目或历史结果')
            break
    if (any(mid in ids for (ids,) in db.query(StrainTransfer.mouse_ids))
            or db.query(TransferRequestAssignment.id).filter_by(mouse_id=mid).first()
            or mouse.owner_id or mouse.claim_date
            or any(matches_text(codes, identity) for (codes,) in db.query(TransferRequest.mouse_codes))):
        evidence.append('有移交、转鼠或领用关联')
    if any(reminder.mouse_id == mid or mid in (reminder.mouse_ids or []) for reminder in db.query(TodoReminder)):
        evidence.append('有个人待办关联')
    if any(matches_text(codes, identity) for (codes,) in db.query(EmergencyTest.mouse_codes)):
        evidence.append('有应急检测记录')
    cutoffs = release_cutoffs(db)
    if any(matches_text(log.mouse_codes, identity) and current_log_code(mouse.mouse_code, log, cutoffs)
           for log in db.query(TransferLog).filter(TransferLog.action_type.notin_(('导入数据', '新增小鼠', VOID_ACTION)))):
        evidence.append('变动日志中有该鼠号的操作')

    other_source = False
    for row in db.query(SourceArchive):
        payload = row.payload or {}
        if row.category == VOID_ACTION or tag_matches(payload.get('released_ear_tag'), identity):
            continue
        if any(tag_matches(code, identity) for code in source_codes(payload)):
            if row.mouse_id == mid:
                source_rows.append(row)
                if row.category != '个体来源':
                    evidence.append('有非个体录入表的来源记录')
            else:
                other_source = True
    if other_source:
        conflicts.append('还有同号原始表行，未明确关联到本条档案')
    return {'mouse_code': mouse.mouse_code, 'strain': mouse.strain,
            'updated_at': mouse.updated_at.isoformat() if mouse.updated_at else '',
            'evidence': list(dict.fromkeys(evidence)), 'release_conflicts': conflicts}, source_rows


def void_entry(db, mouse, user, reason, release, inspection, source_rows):
    at = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    code = mouse.mouse_code
    identity = parse_identity(code)
    genotypes = db.query(GenotypeRecord).filter_by(mouse_id=mouse.id).all()
    archive = SourceArchive(mouse_id=mouse.id, strain=mouse.strain, category=VOID_ACTION,
                            source_key=f'mouse-entry-void:{mouse.id}',
                            payload={'original': {'鼠号': code, '品系': mouse.strain, '状态': mouse.status,
                                                  '笼位 ID': mouse.cage_id, '出生日期': mouse.dob, '亲本': mouse.parents,
                                                  '经办人': user.username, '原因': reason,
                                                  '耳标处理': '已释放' if release else '保留'},
                                     'genotype_codes': {str(row.id): row.mouse_code for row in genotypes},
                                     'at': at.isoformat(), 'inspection': inspection})
    db.add(archive)
    db.add(TransferLog(action_type=VOID_ACTION, mouse_codes='', mouse_count=0, operator=user.username,
                       date=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat(),
                       notes=f'{code} · {"已释放耳标" if release else "保留耳标"}\n{reason}'))

    if release:
        known = db.get(LabConfig, 'ear-tag-history')
        if known:
            known.value = [value for value in known.value if not tag_matches(value, identity)]
        for row in source_rows:
            row.payload = {**row.payload, 'released_ear_tag': code}
        record = db.get(LabConfig, RELEASES_KEY)
        values = {**(record.value if record else {}), str(mouse.id): {'code': code, 'at': at.isoformat()}}
        if record:
            record.value = values
        else:
            db.add(LabConfig(key=RELEASES_KEY, value=values))
    else:
        remember_tags(db, [code])
        retained = db.get(LabConfig, RETAINED_KEY)
        if retained:
            retained.value = list(dict.fromkeys([*retained.value, code]))
        else:
            db.add(LabConfig(key=RETAINED_KEY, value=[code]))

    retired_code = VOID_MOUSE_PREFIX + uuid4().hex
    for result in genotypes:
        result.mouse_code = retired_code
    mouse.mouse_code, mouse.cage_id, mouse.status = retired_code, None, '出笼'
    db.flush()
    if release and identity in {item[:2] for item in historical_tags(db)}:
        raise HTTPException(409, '仍有其他记录占用该耳标，请重新核对')
