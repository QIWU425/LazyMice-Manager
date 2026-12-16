"""Owner-scoped original gels, resumable layouts and all-or-nothing batch archive."""
import hashlib
import json
import uuid
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.models import Mouse
from backend.app.models.qiwulab import GelBoard, GenotypingBatch, GenotypingImage, MouseProfile, LabConfig
from backend.app.routers import qiwulab as lab
from backend.app.services import ear_identity
from backend.app.services.colony_access import can_manage_strain, require_strain_manager
from backend.app.services.gel_board import BandTemplate, Layout, Piece, Start, validate_layout, with_targets
from backend.app.services.gel_images import check_png, original_type
from backend.app.services.genotype_service import merge_legacy_results

router = APIRouter(prefix='/api/qiwulab/gel-boards', tags=['胶图画板'])
MB = 1024 * 1024


def current_samples(db, requested, user):
    ids = [s['id'] for s in requested]
    if not ids or len(ids) != len(set(ids)):
        raise HTTPException(422, '请勾选不重复的小鼠')
    ear_identity.require_identified(db, ids)
    rows = {m.id: (m, p) for m, p in db.query(Mouse, MouseProfile).outerjoin(
        MouseProfile, MouseProfile.mouse_id == Mouse.id).filter(Mouse.id.in_(ids))}
    genes = lab.get_config(db).get('strain_genes', {})
    result = []
    for s in requested:
        require_strain_manager(db, s['strain'], user)
        m, p = rows.get(s['id'], (None, None))
        if (not m or m.mouse_code != s['mouse_code'] or m.strain != s['strain']
                or m.status in ('死亡', '下落不明', '淘汰')):
            raise HTTPException(409, f'{s["mouse_code"]} 的身份、品系或状态已变，请返回列表核对')
        configured = genes.get(m.strain, [])
        result.append(dict(id=m.id, mouse_code=m.mouse_code, strain=m.strain,
                           cage=m.cage.cage_code if m.cage else '', genes=configured,
                           results=merge_legacy_results(m, p.gene_results if p else {}, configured)))
    return result


def check_access(db, board, user):
    return ((board.owner == user.username or user.role == 'admin') and
            all(can_manage_strain(db, strain, user) for strain in {s['strain'] for s in board.samples}))


def get_board(db, key, user, version=None):
    if version is not None:
        db.rollback()
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    board = db.get(GelBoard, key)
    if not board or not check_access(db, board, user):
        raise HTTPException(404, '画板不存在或当前账号没有完整品系权限')
    if version is not None:
        if board.archive:
            raise HTTPException(409, '已归档的画板不能重复写入')
        if board.version != version:
            raise HTTPException(409, '另一个窗口已更新画板，请先核对最新版本')
    return board


def view(board, detail=True):
    data = dict(id=board.id, owner=board.owner, version=board.version,
                date=board.recorded_on, title=board.document['title'],
                sample_count=len(board.samples), source_count=len(board.sources),
                strains=list(dict.fromkeys(s['strain'] for s in board.samples)),
                archived=bool(board.archive), updated_at=board.updated_at)
    if detail:
        data.update(document=with_targets(board.document), samples=board.samples,
                    sources=[{k: v for k, v in s.items() if k != 'path'} for s in board.sources],
                    archive=board.archive)
    return data


@router.get('')
def list_boards(db: Session = Depends(get_db), user=Depends(lab.editor)):
    query = db.query(GelBoard)
    if user.role != 'admin':
        query = query.filter_by(owner=user.username)
    return [view(b, False) for b in query.order_by(GelBoard.updated_at.desc())
            if check_access(db, b, user)]


@router.post('')
def start_board(data: Start, db: Session = Depends(get_db), user=Depends(lab.editor)):
    samples = current_samples(db, [s.model_dump() for s in data.samples], user)
    date = lab.today().isoformat()
    board = GelBoard(id=uuid.uuid4().hex, owner=user.username, samples=samples, recorded_on=date,
                     document=dict(title=f'{date} 鼠尾鉴定', order=[s['id'] for s in samples], pieces=[], targets=[]))
    db.add(board)
    db.commit()
    return view(board)


@router.get('/{key}')
def read_board(key: str, db: Session = Depends(get_db), user=Depends(lab.editor)):
    return view(get_board(db, key, user))


def template_key(board, user, strain, gene):
    if board.archive:
        raise HTTPException(409, '归档画板请查看切片保存时的条带参照')
    if not gene or len(gene) > 64 or not any(s['strain'] == strain for s in board.samples):
        raise HTTPException(422, '请先核对当前画板的品系和基因')
    scope = json.dumps([user.username, strain, gene], ensure_ascii=False).encode('utf8')
    return 'gel-bp:' + hashlib.sha256(scope).hexdigest()[:56]


@router.get('/{key}/band-template')
def read_template(key: str, strain: str, gene: str, db: Session = Depends(get_db), user=Depends(lab.editor)):
    board = get_board(db, key, user)
    entry = db.get(LabConfig, template_key(board, user, strain.strip(), gene.strip()))
    return entry.value if entry else {'bands': [], 'revision': 0}


@router.put('/{key}/band-template')
def save_template(key: str, data: BandTemplate, db: Session = Depends(get_db), user=Depends(lab.editor)):
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    board = get_board(db, key, user)
    identity = template_key(board, user, data.strain, data.gene)
    entry = db.get(LabConfig, identity)
    if data.revision != (entry.value['revision'] if entry else 0):
        raise HTTPException(409, '另一窗口已修改条带参照，请重新载入并核对')
    value = {'bands': [band.model_dump() for band in data.bands], 'revision': data.revision + 1}
    if entry:
        entry.value = value
    else:
        db.add(LabConfig(key=identity, value=value))
    db.commit()
    return value


@router.post('/{key}/samples')
def append_samples(key: str, version: int, data: Start, db: Session = Depends(get_db), user=Depends(lab.editor)):
    board = get_board(db, key, user, version)
    added = current_samples(db, [s.model_dump() for s in data.samples], user)
    if len(board.samples) + len(added) > 500:
        raise HTTPException(422, '每个画板最多500只小鼠')
    if {s['id'] for s in added}.intersection(board.document['order']):
        raise HTTPException(422, '不能重复添加同一只小鼠')
    board.samples = [*board.samples, *added]
    board.document = dict(board.document, order=board.document['order'] + [s['id'] for s in added])
    board.version += 1
    db.commit()
    return view(board)


def source_folder(board):
    return Path('鼠尾鉴定') / '来源图库' / board.recorded_on / board.id


@contextmanager
def new_files(db):
    """Create only new, exclusive files. A rejected transaction can't touch earlier files."""
    created = []

    def write(relative, content):
        target = lab.archive_path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as f:
            created.append(target)
            f.write(content)
        return Path(relative).as_posix()

    try:
        yield write
        db.commit()
    except Exception:
        db.rollback()
        lab.cleanup_files([p.relative_to(Path(lab.DATA_DIR).resolve()).as_posix() for p in created])
        raise


def verify_image(image, label):
    """Check the exact bytes first stored, before creating any lasting records."""
    if not image:
        raise HTTPException(409, f'{label}缺失，请恢复后再归档')
    try:
        with lab.archive_path(image['path']).open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    except OSError as exc:
        raise HTTPException(409, f'{label}缺失或无法读取，请恢复后再归档') from exc
    if digest != image['sha256']:
        raise HTTPException(409, f'{label}与保存时不一致，请核对文件后再归档')


def read_upload(file, limit=64):
    content = file.file.read(limit * MB + 1)
    if len(content) > limit * MB:
        raise HTTPException(413, f'单个图片文件不能超过 {limit} MB')
    return content


@router.post('/{key}/sources')
def add_source(key: str, version: int, file: UploadFile = File(...),
               db: Session = Depends(get_db), user=Depends(lab.editor)):
    content = read_upload(file, 20)
    ext, mime = original_type(content)
    board = get_board(db, key, user, version)
    if len(board.sources) >= 20 or len(board.document['pieces']) >= 120:
        raise HTTPException(422, '每个画板最多20张原图、120块胶片')
    sid = uuid.uuid4().hex
    digest = hashlib.sha256(content).hexdigest()
    if any(s['sha256'] == digest for s in board.sources):
        raise HTTPException(409, '这张原图已在画板中，请勿重复添加')
    piece = Piece(id=uuid.uuid4().hex, source=sid, x=28, y=28 + 380*len(board.sources),
                  box=(0, 0, 1, 1))
    with new_files(db) as write:
        path = write(source_folder(board) / f'原胶_{sid}.{ext}', content)
        board.sources = [*board.sources, dict(id=sid, name=(file.filename or '原图')[:240],
                                              mime=mime, sha256=digest, path=path)]
        board.document = dict(board.document, pieces=[*board.document['pieces'], piece.model_dump(mode='json')])
        board.version += 1
    return view(board)


@router.get('/{key}/images/{asset}')
def read_asset(key: str, asset: str, db: Session = Depends(get_db), user=Depends(lab.editor)):
    board = get_board(db, key, user)
    image = next((s for s in board.sources if s['id'] == asset), None)
    if asset == 'sheet' and board.archive:
        image = {'path': board.archive['sheet'], 'mime':'image/png'}
    if not image or not lab.archive_path(image['path']).is_file():
        raise HTTPException(404, '找不到原图或来源总图')
    return FileResponse(lab.archive_path(image['path']), media_type=image['mime'],
                        headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


@router.put('/{key}')
def save_board(key: str, version: int, document: str = Form(...),
               slices: list[UploadFile] = File(default=[]),
               db: Session = Depends(get_db), user=Depends(lab.editor)):
    if len(document.encode('utf8')) > 950000:
        raise HTTPException(413, '画板标注过多，请分批保存')
    try:
        layout = Layout.model_validate_json(document)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]['msg']) from exc
    board = get_board(db, key, user, version)
    validate_layout(layout, board.samples, board.sources)
    previous = {p['id']: Piece.model_validate(p) for p in board.document['pieces']}
    uploads = {s.filename: s for s in slices}
    if len(uploads) != len(slices):
        raise HTTPException(422, '切片文件重复')
    exports = {}
    with new_files(db) as write:
        for piece in layout.pieces:
            if not piece.strain:
                continue
            old = previous.get(piece.id)
            if not piece.gene and (not old or old.strain != piece.strain or old.gene):
                raise HTTPException(422, '请先勾选检测项，再分配胶片')
            # A beta.1 draft may be moved or saved before its historical calls are reviewed.
            # Do not accept new bindings or decisions without a reference snapshot.
            if piece.locked and not piece.bands:
                calls = [(l.id, l.mouse_id, l.result) for l in piece.lanes if l.result]
                if (not old or not old.locked or old.bands or old.gene != piece.gene
                        or old.strain != piece.strain or calls != [
                            (l.id, l.mouse_id, l.result) for l in old.lanes if l.result]):
                    raise HTTPException(422, '首次判读请先填写各基因型的条带大小')
            upload = uploads.pop(piece.id+'.png', None)
            if upload:
                content = read_upload(upload)
                check_png(content)
                folder = Path('鼠尾鉴定') / lab.safe_component(piece.strain) / board.recorded_on
                path = write(folder / f'切片_{board.id[:10]}_{uuid.uuid4().hex}.png', content)
                exports[piece.id] = {'path': path, 'sha256': hashlib.sha256(content).hexdigest()}
            elif old and old.pixels() == piece.pixels() and piece.id in board.exports:
                exports[piece.id] = board.exports[piece.id]
            else:
                raise HTTPException(422, '画板更改后需要重新生成切片')
        if uploads:
            raise HTTPException(422, '切片不属于此画板')
        retired = {v['path'] for v in board.exports.values()} - {v['path'] for v in exports.values()}
        board.exports = exports
        board.document = layout.model_dump(mode='json')
        board.version += 1
    lab.cleanup_files(retired)
    return {'version': board.version}


def build_batch(db, board, layout, strain, genes, user, write):
    """Convert bound lanes into the existing shared rows and per-gene page IDs."""
    pages, result_map, bindings = [], {}, []
    batch = GenotypingBatch(id=lab.reserve_id(db, GenotypingBatch, 'sequence:genotyping-batch'),
                            owner=user.username, strain=strain, data={},
                            title=f'{layout.title} · {strain}'[:160])
    db.add(batch)
    db.flush()
    for gene, pieces in genes.items():
        page_id = uuid.uuid4().hex
        page = dict(id=page_id, gene=gene, image_ids=[], annotations=[], notes='')
        pages.append(page)
        notes = []
        for idx, piece in enumerate(pieces, 1):
            path = board.exports[piece.id]['path']
            image_id = lab.reserve_id(db, GenotypingImage, 'sequence:genotyping-image')
            db.add(GenotypingImage(id=image_id, batch_id=batch.id, page_id=page_id,
                                   path=path, original_name=f'{gene}_切片{idx}.png', content_type='image/png'))
            db.flush()
            page['image_ids'].append(image_id)
            bindings.append(dict(image_id=image_id, **piece.model_dump(mode='json')))
            labels = []
            for i, lane in enumerate(piece.lanes, 1):
                if lane.result:
                    result_map.setdefault(lane.mouse_id, {})[page_id] = lane.result
                label = lane.role if not lane.mouse_id else next(
                    s['mouse_code'] for s in board.samples if s['id'] == lane.mouse_id)
                labels.append(f'{i} {label if label != "mouse" else "未绑定"} {lane.result}'.strip())
            reference = ' · '.join(f'{b.label} {b.size} bp' for b in piece.bands) or piece.reference
            notes.append(f'切片 {idx}  {reference}\n' + ' / '.join(labels))
        page['notes'] = '\n'.join(notes)[:10000]
    mice = {m.id: m for m in db.query(Mouse).filter(Mouse.id.in_(result_map.keys()))}
    samples = [dict(key=f'm{mid}', mouse_id=mid, mouse_code=mice[mid].mouse_code,
                    gender=mice[mid].gender if mice[mid].gender in ('M','F') else '未知',
                    dob=mice[mid].dob or None, cage_id=mice[mid].cage_id,
                    parents=mice[mid].parents or '', results=result_map[mid])
               for mid in layout.order if mid in result_map]
    batch.data = dict(samples=samples, pages=pages, sampled_at=None, recorded_on=board.recorded_on,
                      gel_board=board.id, gel_slices=bindings)
    lab.apply_batch_results(batch, db, user)
    db.flush()
    folder = Path('鼠尾鉴定') / lab.safe_component(strain) / board.recorded_on
    paths = [(folder / f'鉴定批次_{batch.id}.{ext}').as_posix() for ext in ('json', 'csv')]
    images = db.query(GenotypingImage).filter_by(batch_id=batch.id).all()
    batch.data = dict(batch.data, archive_directory=folder.as_posix(), data_files=paths,
                      _files=paths + [i.path for i in images])
    for path, content in zip(paths, lab.batch_snapshot_bytes(batch, images)):
        write(path, content)
    db.flush()
    return dict(id=batch.id, strain=strain, count=len(samples), directory=folder.as_posix())


@router.post('/{key}/archive')
def archive_board(key: str, version: int, sheet: UploadFile = File(...), overwrite: bool = False,
                  db: Session = Depends(get_db), user=Depends(lab.editor)):
    content = read_upload(sheet)
    check_png(content)
    board = get_board(db, key, user, version)
    layout = Layout.model_validate(with_targets(board.document))
    grouped = validate_layout(layout, board.samples, board.sources, final=True)
    current = {s['id']: s for s in current_samples(db, board.samples, user)}
    previous = {s['id']: s for s in board.samples}
    for piece in layout.pieces:
        for lane in piece.lanes:
            if not lane.result:
                continue
            row = current[lane.mouse_id]
            old = previous[lane.mouse_id]
            value = row['results'].get(piece.gene)
            if value != old['results'].get(piece.gene) or old['genes'] != row['genes']:
                raise HTTPException(409, f'{row["mouse_code"]} 的鉴定结果或基因配置已变化，已取消整次归档')
            if value and lane.result != value and not overwrite:
                raise HTTPException(409, '已有结果将被更新，请先确认复检差异')
    for i, source in enumerate(board.sources, 1):
        verify_image(source, f'原胶 {i} ')
    for piece in layout.pieces:
        if piece.strain:
            verify_image(board.exports.get(piece.id), f'{piece.strain} · {piece.gene} 的切片')
    with new_files(db) as write:
        batches = [build_batch(db, board, layout, strain, genes, user, write)
                   for strain, genes in grouped.items()]
        folder = source_folder(board)
        path = write(folder / '来源总图.png', content)
        board.archive = dict(sheet=path, sheet_sha256=hashlib.sha256(content).hexdigest(),
                             batches=batches, operator=user.username)
        board.version += 1
        manifest = dict(id=board.id, sources=board.sources, samples=board.samples,
                        document=with_targets(board.document), slices=board.exports, archive=board.archive)
        write(folder / '来源索引.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf8'))
    return view(board)
