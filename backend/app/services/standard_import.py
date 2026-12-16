"""Initial setup from a complete workbook. No replace, merge, or implicit startup import."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import secrets
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from backend.app.auth import get_password_hash
from backend.app.auth_database import AUTH_DB_PATH
from backend.app.database import engine, get_business_tables
from backend.app.models.models import (
    User, Mouse, Cage, Strain, Claimer, GenotypeRecord, TodoReminder, Room, MouseStatus,
)
from backend.app.models.qiwulab import (
    LabConfig, MouseProfile, CageProfile, Rack, WorkPlan, DutyDay,
)
from backend.app.services import breeding_transitions as breeding
from backend.app.services.ear_boxes import assign_box, read_boxes, BOXES_KEY
from backend.app.services.lab_time import lab_today
from backend.app.services.litter_registration import register_litter
from backend.app.services.owner_service import EUTHANASIA_OWNER_NAME
from backend.app.services.standard_book import HEADERS, demo_rows
from backend.app.services.standard_validation import parse_workbook

IMPORT_KEY = 'standard-initialization-v1'
COLORS = ('#365ba4', '#3779df', '#049a7a', '#9b5ac8', '#d25c2c', '#087d8b')


def _empty_database(db):
    allowed = {model.__tablename__ for model in (LabConfig, Rack, Room, MouseStatus, Claimer)}
    for table in get_business_tables():
        if table.name not in allowed and db.execute(select(1).select_from(table).limit(1)).first():
            raise HTTPException(409, '标准模板仅用于空库建档。当前已有业务数据，未写入任何记录。')
    if db.query(Claimer.id).filter(Claimer.name != EUTHANASIA_OWNER_NAME).first():
        raise HTTPException(409, '当前已有课题组成员，不能初始化演示或标准工作簿。')
    for key in ('strain-managers', BOXES_KEY, 'ear-tag-baselines'):
        row = db.get(LabConfig, key)
        if row and row.value:
            raise HTTPException(409, '现有负责人或耳标配置需要保留，不能重复初始化。')
    settings = db.get(LabConfig, 'settings')
    if settings and settings.value.get('strain_genes'):
        raise HTTPException(409, '已有基因配置，不能用标准工作簿覆盖。')


def _accounts(conn, db, rows, operator, passwords):
    existing = {r.username.casefold(): r for r in conn.exec_driver_sql(
        'SELECT id,username,display_name,role,is_active,token_version FROM setup_accounts.users'
    )}
    current = existing.get(operator.username.casefold())
    if (not current or not current.is_active or current.role != 'admin' or current.id != operator.id
            or current.token_version != operator.token_version):
        raise HTTPException(403, '账号权限已更新，请重新登录后再试')
    if passwords is not None and len(existing) != 1:
        raise HTTPException(409, '本地演示需要全新的账号库')
    members = {}
    created = []
    for idx, row in enumerate(rows):
        login, label = row['账号'], row['显示名']
        role = 'admin' if row['角色'] == '管理员' else 'researcher'
        account = existing.get(login.casefold())
        if account:
            if not account.is_active or account.role != role or account.username != login:
                row.fail('已存在的账号已停用，或角色、大小写不匹配')
            if (account.display_name or login) != label:
                row.fail('已有账号的显示名与本人资料不一致')
        else:
            if role == 'admin':
                row.fail('管理员必须已经存在，Excel 不支持新增管理员')
            password = secrets.token_urlsafe(15)
            conn.exec_driver_sql(
                'INSERT INTO setup_accounts.users '
                '(username,hashed_password,role,display_name,email,phone,is_active,token_version,created_at) '
                'VALUES (?,?,?,?,?,?,?,?,?)',
                (login, get_password_hash(password), 'researcher', label, row['邮箱'], '', 1,
                 secrets.randbits(60) + 1, datetime.now(timezone.utc).replace(tzinfo=None).isoformat(' ')),
            )
            created.append(login)
            if passwords is not None:
                passwords[login] = password
        members[login] = Claimer(name=label, role=row['角色'], email=row['邮箱'], color=COLORS[idx % len(COLORS)])
        db.add(members[login])
    db.flush()
    return members, created


def _cages(db, rows):
    from backend.app.routers.qiwulab import add_room, normalize_cage_code
    racks = {(r.room, r.name): r for r in db.query(Rack)}
    cages = {}
    for row in rows:
        room, name, code = row['房间'], row['笼架'], row['笼号']
        if normalize_cage_code(code) != code:
            row.fail('请填写不带旧系统前缀的笼号')
        add_room(db, room)
        rack = racks.get((room, name))
        if rack is None:
            rack = Rack(room=room, name=name, rows=9, columns=8)
            racks[(room, name)] = rack
            db.add(rack)
        number, column = int(row['行号']), ord(row['列号']) - 65
        if number > rack.rows or column >= rack.columns:
            row.fail('所选位置超出了已有笼架范围')
        cage = Cage(cage_code=code, strain=row['品系编号'], room=room, gender=row['性别'], capacity=int(row['容量']))
        db.add(cage)
        db.flush()
        position = (rack.rows - number) * rack.columns + column
        db.add(CageProfile(cage_id=cage.id, kind=row['笼型'], position=position, rack_id=rack.id))
        cages[code] = cage
    db.flush()
    return cages


def _animals(db, rows, members, cages, teams, genes):
    mice = {}
    tests = 0
    for row in rows:
        cage = cages[row['笼号']]
        strain, tag = cage.strain, row['耳标']
        owner = members.get(row['领取人账号'])
        parents = '；'.join(f'{field}：{row[field]}' for field in ('父本','母本') if row[field])
        if len(parents) > 128:
            row.fail('双亲的耳标合计过长')
        mouse = Mouse(
            cage_id=cage.id, mouse_code=tag, strain=strain, gender=row['性别'], dob=row['出生日期'],
            parents=parents, genotype_1=row['结果一'], genotype_2=row['结果二'], test_date=row['鉴定日期'] or None,
            owner_id=owner.id if owner else None, owner_name=owner.name if owner else None,
            source_room=cage.room, status='已领用' if owner else '在笼', notes=row['备注'],
        )
        db.add(mouse)
        mice[tag] = mouse
    db.flush()
    for row in rows:
        mouse = mice[row['耳标']]
        person = teams[mouse.strain][0]
        results = {g: v for g, v in zip(genes[mouse.strain], (mouse.genotype_1, mouse.genotype_2)) if v}
        db.add(MouseProfile(mouse_id=mouse.id, responsible=person, generation=row['代次'], gene_results=results))
        if results:
            tests += 1
            db.add(GenotypeRecord(
                mouse_code=mouse.mouse_code, mouse_id=mouse.id, test_date=mouse.test_date, gender=mouse.gender,
                strain=mouse.strain, genotype_1=mouse.genotype_1, genotype_2=mouse.genotype_2, entry_order=tests,
                op_record='标准工作簿导入', dob=mouse.dob, parents=mouse.parents,
            ))
    db.flush()
    return mice, tests


def _family(db, tables, cages, operator):
    for row in tables['笼位']:
        if row['笼型'] != '繁育笼':
            continue
        c = cages[row['笼号']]
        state = breeding.capture(db, [c.id])[c.id]
        parents = [{'id': m.id, 'sex': m.gender} for m in c.mice]
        ids = [p['id'] for p in parents]
        breeding.start_cycle(db, state, {'parents': parents, 'triggers': ids},
                             SimpleNamespace(parent_ids=ids), operator, row['合笼日期'])
    for row in sorted(tables['整窝'], key=lambda r:r['出生日期']):
        c = cages[row['笼号']]
        data = SimpleNamespace(birth_date=row.day('出生日期'), count=int(row['未编号数量']),
                               parents=None, generation=row['代次'] or None, notes=row['备注'])
        register_litter(db, c, data, author=operator.username)
        db.flush()
    for row in tables['耳标盒']:
        prefix = row['前缀']
        assign_box(db, prefix, cages[row['所属笼号']], operator, int(row['首号']), read_boxes(db, prefix)['version'])


def _demo_actions(db, cages, mice, operator):
    """Existing domain APIs create the same plan snapshots used by the UI."""
    from backend.app.routers.workplans import append_item, ItemInput
    today = lab_today()
    db.add(DutyDay(on_date=today.isoformat(), people=[{'username': x, 'name': x} for x in ('jack','Luccy')],
                   updated_by=operator.username, note='虚构演示排班'))
    for name, strain, index, title in [
        ('jack','106',0,'核对 106 品系鉴定结果'),
        ('Luccy','309',1,'更新 309 品系笼卡'),
        ('Tank','410',2,'确认 410 品系随访记录'),
    ]:
        c = cages[strain+'-1']
        db.add(TodoReminder(title=title, cage_id=c.id, due_at=(today + timedelta(days=index)).isoformat()+'T14:30'))
        plan = WorkPlan(owner=name, scheduled_on=today.isoformat(), strains=[strain], items=[], excluded_feeding=[],
                        status_data={'execution_review': True})
        db.add(plan)
        db.flush()
        manager = SimpleNamespace(username=name, role='researcher', display_name=name, is_active=True)
        if strain == '106':
            tasks = [
                dict(kind='tail', cage_id=cages['106-4'].id, mouse_ids=[mice[x].id for x in ('QA011','QA012')]),
                dict(kind='custom', cage_id=cages['106-3'].id, text='复核笼卡与系统登记，记录有差异的编号。'),
            ]
        else:
            tasks = [dict(kind='feedback', cage_id=c.id,
                          text='确认本周观察记录是否齐全。' if strain == '309' else '核对亲本耳标及笼位标签。')]
        for payload in tasks:
            append_item(db, plan, ItemInput(version=plan.version, **payload), manager)
            plan.version += 1
            db.flush()


def _result(tables, filename, tests, created, demo):
    records = [
        dict(status='added', type=name, identifier=' · '.join(str(row[k]) for k in HEADERS[name][:2]),
             sheet=name, filename=filename, row=row.number, changes=[])
        for name, rows in tables.items() for row in rows
    ]
    details = {
        'mice_imported': len(tables['小鼠']), 'cages_imported': len(tables['笼位']),
        'claimers_imported': len(tables['成员']), 'strains_imported': len(tables['品系']),
        'litters_imported': len(tables['整窝']), 'boxes_imported': len(tables['耳标盒']),
        'genotypes_imported': tests, 'created_accounts': created, 'errors': [],
        'report': {'records': records, 'summary': {'added':len(records), 'updated':0, 'skipped':0, 'removed':0},
                   'ignored_sheets': []},
    }
    message = f"已建档 {len(tables['品系'])} 个品系、{len(tables['笼位'])} 个笼位、{len(tables['小鼠'])} 只小鼠、{len(tables['整窝'])} 窝幼鼠"
    return dict(success=True, standard=True, demo=demo, file_count=1, imported_count=len(records), details=details,
                file_summaries=[], message=message)


def _apply(conn, db, tables, operator, sha, filename, demo, passwords):
    if db.get(LabConfig, IMPORT_KEY):
        raise HTTPException(409, '本库已完成首次建档，不能重复导入。现有数据已保留。')
    _empty_database(db)
    members, created = _accounts(conn, db, tables['成员'], operator, passwords)
    teams = {row['品系编号']: [row['负责人账号']] for row in tables['品系']}
    genes = {row['品系编号']: [v for v in (row['基因一'], row['基因二']) if v] for row in tables['品系']}
    row = db.get(LabConfig, 'strain-managers') or LabConfig(key='strain-managers')
    row.value = teams
    db.add(row)
    settings = db.get(LabConfig, 'settings')
    settings.value = {**settings.value, 'strain_genes': genes}
    for r in tables['品系']:
        db.add(Strain(name=r['品系编号'], notes=r['说明']))
    cages = _cages(db, tables['笼位'])
    mice, tests = _animals(db, tables['小鼠'], members, cages, teams, genes)
    _family(db, tables, cages, operator)
    if demo:
        _demo_actions(db, cages, mice, operator)
    db.add(LabConfig(key=IMPORT_KEY, value={'sha256': sha, 'by': operator.username,
                                          'date': lab_today().isoformat(), 'demo': demo}))
    db.flush()
    return _result(tables, filename, tests, created, demo)


def import_standard(blob, filename, operator, *, startup_passwords=None):
    tables = parse_workbook(blob)
    digest = hashlib.sha256(blob).hexdigest()
    # Compare normalized rows with generated fixtures. A renamed or replaced
    # template on disk must never trigger synthetic tasks for customer data.
    first_dob = date.fromisoformat(tables['小鼠'][0]['出生日期'])
    example = demo_rows(first_dob + timedelta(days=164)) if first_dob.year >= 2025 else {}
    demo = bool(example) and all(
        [[row[k] for k in HEADERS[name]] for row in rows] == [[str(v) for v in group] for group in example[name]]
        for name, rows in tables.items()
    )
    if startup_passwords is not None and not demo:
        raise HTTPException(409, '本地演示必须使用随附的示例工作簿')
    secrets_out = {} if startup_passwords is not None else None
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql('ATTACH DATABASE ? AS setup_accounts', (str(AUTH_DB_PATH),))
            conn.commit()
            try:
                conn.exec_driver_sql('BEGIN IMMEDIATE')
                with Session(bind=conn, autoflush=False, join_transaction_mode='rollback_only') as db:
                    result = _apply(conn, db, tables, operator, digest, filename, demo, secrets_out)
                    db.commit()
                conn.commit()
            finally:
                if conn.in_transaction():
                    conn.rollback()
                try:
                    conn.exec_driver_sql('DETACH DATABASE setup_accounts')
                except Exception:
                    conn.invalidate()
                    raise
    except IntegrityError as exc:
        raise HTTPException(409, '存在重复键或关联冲突，本次建档已取消') from exc
    except OperationalError as exc:
        raise HTTPException(409, '数据库忙或无法写入，请核对当前状态后再试') from exc
    if startup_passwords is not None:
        startup_passwords.update(secrets_out)
    return result
