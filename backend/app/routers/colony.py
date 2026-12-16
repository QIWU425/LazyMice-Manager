"""Strain-scoped operations, append-only requests and consensual handovers."""
import datetime as dt
import json
from typing import Literal, Optional
from backend.app.services.ear_identity import require_identified
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import or_
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.auth_database import get_auth_db
from backend.app.auth import require_auth
from backend.app.models.models import Mouse, Cage, User, TransferLog
from backend.app.models.qiwulab import ColonyNote, StrainTransfer, SourceArchive, MouseStatusEvent
from backend.app.routers.qiwulab import StrictModel, editor, today, profile, get_config, tail_can_plan, check_mouse_version, MoveSource
from backend.app.services.colony_access import require_strain_manager, can_manage_strain, owned_strains
from backend.app.services.breeding import record_parent_retirement
from backend.app.services.breeding_transitions import BreedingReview, capture, reconcile
from backend.app.services import cage_use, mouse_records

router = APIRouter(prefix='/api/qiwulab', tags=['Colony collaboration'])


class NoteInput(StrictModel):
    mouse_id: Optional[int] = None
    cage_id: Optional[int] = None
    text: str = Field(min_length=1, max_length=10000)
    color: str = Field('', pattern=r'^(|red|orange|green|blue|purple|#[0-9a-fA-F]{6})$')


@router.post('/notes')
def append_note(data: NoteInput, db: Session = Depends(get_db), user=Depends(editor)):
    if (data.mouse_id is None) == (data.cage_id is None): raise HTTPException(422, '请选择一只小鼠或一个笼位')
    if not data.text.strip(): raise HTTPException(422, '备注不能为空')
    if data.mouse_id is not None and not db.get(Mouse, data.mouse_id): raise HTTPException(404, '小鼠不存在')
    if data.cage_id is not None and not cage_use.active_cage(db, data.cage_id): raise HTTPException(404, '笼位不存在或已归档')
    note = ColonyNote(mouse_id=data.mouse_id, cage_id=data.cage_id, text=data.text.strip(), author=user.username, color=data.color)
    db.add(note); db.commit(); db.refresh(note)
    return {'id':note.id,'text':note.text,'author':note.author,'created_at':note.created_at,'color':note.color}


@router.get('/notes')
def list_notes(mouse_id: Optional[int] = None, cage_id: Optional[int] = None, db: Session = Depends(get_db), user=Depends(require_auth)):
    if mouse_id is None and cage_id is None: raise HTTPException(422, '请选择小鼠或笼位')
    query=db.query(ColonyNote).filter(ColonyNote.deleted_at.is_(None))
    if mouse_id is not None: query=query.filter(ColonyNote.mouse_id == mouse_id)
    if cage_id is not None: query=query.filter(ColonyNote.cage_id == cage_id)
    return [{'id':n.id,'text':n.text,'author':n.author,'created_at':n.created_at,'color':n.color or '',
             'version':n.version,'can_delete':can_delete_note(db,n,user)} for n in query.order_by(ColonyNote.id.desc())]


def can_delete_note(db, note, user):
    target = db.get(Mouse,note.mouse_id) if note.mouse_id else db.get(Cage,note.cage_id)
    return user.role == 'admin' or (user.role == 'researcher' and (note.author == user.username or (target and can_manage_strain(db,target.strain,user))))


class DeleteNote(StrictModel):
    version: int
    confirmation: Literal['确认删除备注']


@router.delete('/notes/{note_id}')
def delete_note(note_id:int,data:DeleteNote,db:Session=Depends(get_db),user=Depends(editor)):
    db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    note=db.get(ColonyNote,note_id)
    if not note or note.deleted_at: raise HTTPException(404,'备注不存在或已删除')
    if not can_delete_note(db,note,user): raise HTTPException(403,'只能删除自己的留言或所负责品系的备注')
    if note.version != data.version: raise HTTPException(409,'备注已变化，请刷新')
    note.deleted_at=dt.datetime.utcnow();note.deleted_by=user.username;note.version+=1
    target=db.get(Mouse,note.mouse_id) if note.mouse_id else None
    db.add(TransferLog(action_type='删除备注',mouse_codes=target.mouse_code if target else '',mouse_count=1 if target else 0,
        operator=user.username,date=today().isoformat(),notes=json.dumps({'note_id':note.id,'cage_id':note.cage_id},ensure_ascii=False)))
    db.commit();return {'message':'备注已删除'}


class FateInput(StrictModel):
    status: Literal['死亡','出笼']
    expected_status: str = Field(max_length=32)
    expected_updated_at: Optional[str] = None
    notes: str = Field(min_length=1, max_length=5000)
    breeding_review: Optional[BreedingReview] = None


@router.post('/mice/{mouse_id}/fate')
def change_fate(mouse_id:int, data:FateInput, db:Session=Depends(get_db), user=Depends(editor)):
    db.rollback(); db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    mouse=db.get(Mouse,mouse_id)
    if not mouse: raise HTTPException(404,'小鼠不存在')
    require_strain_manager(db,mouse.strain,user)
    check_mouse_version(mouse, data.expected_updated_at)
    require_identified(db, [mouse.id])
    if data.status == '出笼' and mouse.status in cage_use.ABSENT:
        raise HTTPException(409,'当前状态不允许登记带出，请刷新后核对')
    if mouse.status != data.expected_status: raise HTTPException(409,'状态已变化，请刷新后重试')
    if mouse.status == '死亡': raise HTTPException(409,'死亡档案不能再次改变去留')
    if not data.notes.strip(): raise HTTPException(422,'请填写去留原因')
    breeding_before = capture(db, [mouse.cage_id])
    record_parent_retirement(db, mouse, user, data.status, today(), data.notes.strip())
    if mouse.cage: mouse.source_room=mouse.cage.room
    before={'status':mouse.status,'cage_id':mouse.cage_id}
    mouse.status=data.status;mouse.cage_id=None
    db.add(MouseStatusEvent(mouse_id=mouse.id, kind='带出' if data.status == '出笼' else '死亡',
                            on_date=today().isoformat(), note=data.notes.strip(), source='manual', author=user.username))
    db.add(TransferLog(action_type='小鼠去留',mouse_codes=mouse.mouse_code,mouse_count=1,operator=user.username,
        date=today().isoformat(),notes=json.dumps({'before':before,'status':data.status,'reason':data.notes},ensure_ascii=False)))
    reconcile(db, breeding_before, user, today(), data.breeding_review)
    cage_use.after_departures(db,[before['cage_id']],user,today())
    db.commit()
    return {'id':mouse.id,'status':mouse.status}


class TransferInput(StrictModel):
    expected_sources: Optional[dict[int, MoveSource]] = None
    source_strain: str = Field(min_length=1,max_length=128)
    target_strain: str = Field(min_length=1,max_length=128)
    mouse_ids: list[int] = Field(min_length=1,max_length=100)
    target_cage_id: int
    reason: str = Field(min_length=1,max_length=5000)


def current_snapshot(mice, *, include_version=True):
    rows = []
    for m in sorted(mice, key=lambda x: x.id):
        row = {'id': m.id, 'mouse_code': m.mouse_code, 'strain': m.strain, 'cage_id': m.cage_id, 'status': m.status}
        if include_version:
            row['updated_at'] = m.updated_at.isoformat() if m.updated_at else ''
        rows.append(row)
    return rows


def transfer_view(row, db, user):
    return {k:getattr(row,k) for k in ('id','source_strain','target_strain','mouse_ids','snapshot','target_cage_id','requester','reason','status','reviewer','decision_note','created_at','reviewed_at')} | {
        'can_review':row.status=='pending' and can_manage_strain(db,row.source_strain,user),
        'can_cancel':row.status=='pending' and (row.requester==user.username or user.role=='admin')}


@router.post('/strain-transfers')
def request_transfer(data:TransferInput,db:Session=Depends(get_db),user=Depends(editor)):
    db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    require_strain_manager(db,data.target_strain,user)
    if data.source_strain==data.target_strain: raise HTTPException(422,'来源和接收品系必须不同')
    if not data.reason.strip() or len(set(data.mouse_ids))!=len(data.mouse_ids):raise HTTPException(422,'请填写原因并选择不重复的小鼠')
    mice=db.query(Mouse).filter(Mouse.id.in_(data.mouse_ids)).all()
    if len(mice)!=len(data.mouse_ids) or any(m.strain!=data.source_strain or m.status in ('死亡','下落不明','出笼') for m in mice):
        raise HTTPException(409,'小鼠已不存在、品系不一致或已死亡/带出/下落不明，请重新选择')
    cage=cage_use.active_cage(db,data.target_cage_id)
    if not cage or cage.strain!=data.target_strain:raise HTTPException(422,'接收笼位须属于接收品系')
    cage_use.check_reservation(db,cage)
    if not data.expected_sources or set(data.expected_sources) != set(data.mouse_ids):
        raise HTTPException(409, '缺少移交前档案版本，请刷新后重新选择')
    for mouse in mice:
        source = data.expected_sources[mouse.id]
        check_mouse_version(mouse, source.updated_at)
        if mouse.cage_id != source.cage_id:
            raise HTTPException(409, '来源笼已变化，请刷新后重新选择')
    require_identified(db, data.mouse_ids)
    if any(set(row.mouse_ids)&set(data.mouse_ids) for row in db.query(StrainTransfer).filter_by(status='pending')):
        raise HTTPException(409,'其中的小鼠已有待处理移交申请')
    row=StrainTransfer(**data.model_dump(exclude={'expected_sources'}),snapshot=current_snapshot(mice),requester=user.username)
    db.add(row);db.commit();db.refresh(row)
    return transfer_view(row,db,user)


@router.get('/strain-transfers')
def list_transfers(db:Session=Depends(get_db),user=Depends(require_auth)):
    query=db.query(StrainTransfer)
    if user.role!='admin':
        strains=owned_strains(db,user)
        query=query.filter(or_(StrainTransfer.source_strain.in_(strains),StrainTransfer.target_strain.in_(strains),StrainTransfer.requester==user.username))
    return [transfer_view(r,db,user) for r in query.order_by(StrainTransfer.id.desc())]


class TransferDecision(StrictModel):
    action:Literal['approve','reject','cancel']
    note:str=Field('',max_length=5000)


@router.post('/strain-transfers/{request_id}/decision')
def decide_transfer(request_id:int,data:TransferDecision,db:Session=Depends(get_db),auth_db:Session=Depends(get_auth_db),user=Depends(editor)):
    db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    row=db.get(StrainTransfer,request_id)
    if not row:raise HTTPException(404,'移交申请不存在')
    if row.status!='pending':raise HTTPException(409,'申请已处理，请刷新')
    if data.action=='cancel':
        if user.role!='admin' and row.requester!=user.username:raise HTTPException(403,'只能撤回自己提出的申请')
    else:require_strain_manager(db,row.source_strain,user)
    if data.action=='approve':
        requester=auth_db.query(User).filter_by(username=row.requester,is_active=True).first()
        if not requester or not can_manage_strain(db,row.target_strain,requester):raise HTTPException(409,'申请人已无接收品系管理权限，请重新申请')
        mice=db.query(Mouse).filter(Mouse.id.in_(row.mouse_ids)).all()
        # Requests created before versioned snapshots can still be reviewed against their original fields.
        versioned = any('updated_at' in entry for entry in row.snapshot)
        require_identified(db, row.mouse_ids)
        if current_snapshot(mice, include_version=versioned) != row.snapshot:
            raise HTTPException(409, '申请中的小鼠位置、状态或档案已变化，请撤回并重新申请')
        cage=cage_use.active_cage(db,row.target_cage_id)
        if not cage or cage.strain!=row.target_strain:raise HTTPException(409,'接收笼位已变化，请重新申请')
        if cage_use.reservations(db).get(cage.id, set()) - {None}:
            raise HTTPException(409, '接收笼位已有其他入笼预约，请核对')
        config = get_config(db)
        strain_genes = config.get('strain_genes', {})
        source_genes = strain_genes.get(row.source_strain, [])
        target_genes = strain_genes.get(row.target_strain, [])
        source_cage_ids = [m.cage_id for m in mice if m.cage_id]
        breeding_before = capture(db, source_cage_ids)
        handled = mouse_records.tail_handled_ids(db, [m.id for m in mice])
        transfer_date = today()
        for mouse in mice:
            p = profile(db, mouse)
            # Keep tail-clipping status consistent with source strain: if not needing tail-clip before transfer, exclude it.
            if not tail_can_plan(mouse, p, config, mouse.id in handled):
                p.tail_excluded = True
            results = dict(p.gene_results or {})
            from backend.app.services.genotype_service import merge_legacy_results
            results = merge_legacy_results(mouse, results, source_genes)
            p.gene_results = results
            p.responsible = row.requester
            mouse.strain = row.target_strain
            mouse.cage_id = cage.id
            mouse.source_room = cage.room
            # Re-align legacy positional columns to target strain genes so unassayed target genes never inherit old values.
            mouse.genotype_1 = results.get(target_genes[0], '') if len(target_genes) > 0 else ''
            mouse.genotype_2 = results.get(target_genes[1], '') if len(target_genes) > 1 else ''
            db.add(ColonyNote(
                mouse_id=mouse.id,
                text=f'{transfer_date.isoformat()} 品系移交：{row.source_strain} → {row.target_strain}（入笼 {cage.cage_code}）；原因：{row.reason.strip()}',
                author=user.username,
                color='blue',
            ))
        reconcile(db, breeding_before, user, transfer_date, None)
        # Genotypes and previous assay archives describe history and are retained.
        db.add(TransferLog(action_type='品系移交',mouse_codes=', '.join(m.mouse_code for m in mice),mouse_count=len(mice),
            operator=user.username,date=transfer_date.isoformat(),status='已完成',notes=json.dumps({'request_id':row.id,
                'source_strain':row.source_strain,'target_strain':row.target_strain,'target_cage_id':cage.id,
                'requester':row.requester,'reason':row.reason,'before':row.snapshot},ensure_ascii=False)))
    row.status={'approve':'approved','reject':'rejected','cancel':'cancelled'}[data.action]
    row.reviewer=user.username;row.decision_note=data.note;row.reviewed_at=dt.datetime.utcnow()
    if data.action=='approve':cage_use.after_departures(db,[m['cage_id'] for m in row.snapshot],user,today())
    cage_use.after_reservations_removed(db,[row.target_cage_id],user)
    db.commit();return transfer_view(row,db,user)


@router.get('/source-records')
def source_records(strain:str='',mouse_id:Optional[int]=None,page:int=Query(1,ge=1),page_size:int=Query(30,ge=1,le=100),db:Session=Depends(get_db),user=Depends(require_auth)):
    query=db.query(SourceArchive)
    if strain:query=query.filter_by(strain=strain)
    if mouse_id is not None:query=query.filter_by(mouse_id=mouse_id)
    return {'total':query.count(),'items':[{'id':r.id,'strain':r.strain,'mouse_id':r.mouse_id,'category':r.category,'payload':r.payload}
        for r in query.order_by(SourceArchive.id).offset((page-1)*page_size).limit(page_size)]}
