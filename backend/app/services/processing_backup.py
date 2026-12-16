"""Durable queue for a whole-colony workbook after a work day is confirmed."""
import copy
import datetime as dt
import logging
import os
import re
import tempfile
import threading
import uuid
from pathlib import Path

from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session

from backend.app.database import DATA_DIR, DB_PATH, SessionLocal
from backend.app.models.qiwulab import LabConfig, WorkPlan
from backend.app.services.database_backup import snapshot

ENV_KEY = 'QIWULAB_PROCESSING_BACKUP_DIR'
KEY_PREFIX = 'processing-excel:'
BEIJING = dt.timezone(dt.timedelta(hours=8))
WAIT = dt.timedelta(minutes=30)
POLL_SECONDS = 60
logger = logging.getLogger(__name__)


def local_now():
    return dt.datetime.now(BEIJING)


def parse_time(value):
    if not value:
        return None
    try:
        time = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return time.astimezone(BEIJING) if time.tzinfo else time.replace(tzinfo=BEIJING)


def output_dir():
    configured=os.getenv(ENV_KEY, '').strip()
    default=Path(DATA_DIR)/'processing-backups'
    return configured or (str(default.resolve()) if default.is_dir() else '')


def checked_dir(value):
    path = Path(value)
    if not value or not path.is_absolute() or not path.is_dir():
        raise ValueError('备份目录必须是已挂载、存在的绝对路径')
    return path.resolve()


def day_plans(db, day):
    rows = db.query(WorkPlan).filter(WorkPlan.scheduled_on == day).order_by(WorkPlan.id).all()
    plans = []
    for plan in rows:
        state = plan.status_data or {}
        if state.get('deleted_at'):
            continue
        # A blank, unissued draft is not an assigned work plan. Routine-only plans can be issued or confirmed.
        recorded = any((state.get(key) or {}).get('at') for key in ('email', 'processing', 'execution_closed'))
        if plan.items or recorded:
            plans.append(plan)
    return plans


def day_status(db, day):
    from backend.app.routers.workplans import execution_record

    plans = day_plans(db, day)
    times = {p.id: parse_time((execution_record(p) or {}).get('at')) for p in plans}
    waiting = [{'plan_id':p.id,'owner':p.owner,'strains':p.strains} for p in plans if times[p.id] is None]
    ready = max(times.values()) + WAIT if plans and not waiting else None
    return plans, waiting, ready


def entry(db, day):
    row = db.get(LabConfig, KEY_PREFIX+day)
    return row, copy.deepcopy(row.value) if row else {'revisions':[], 'pending':None}


def write_entry(db, day, row, state):
    if row:
        row.value = state
    else:
        db.add(LabConfig(key=KEY_PREFIX+day,value=state))


def schedule_after_confirmation(db, day):
    """Called under the same write transaction as the explicit work-plan confirmation."""
    row, state = entry(db, day)
    if not state['pending'] and not state['revisions']:
        state['pending'] = {'kind':'automatic','requested_at':local_now().isoformat()}
        write_entry(db, day, row, state)


def status(db, day, directory):
    _, state = entry(db, day)
    plans, waiting, ready = day_status(db, day)
    pending = state['pending']
    first_due = ready.isoformat() if ready and not state['revisions'] else None
    return {'on_date':day,'directory':directory,'configured':bool(directory),'plan_count':len(plans),
        'waiting':waiting,'ready_at':first_due,'revisions':state['revisions'],
        'pending':bool(pending),'error':pending.get('error','') if pending else ''}


def request_revision(db, day, directory, user):
    if not directory:
        raise HTTPException(409,'请先在容器中配置备份目录')
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    row, state = entry(db, day)
    plans, waiting, _ = day_status(db, day)
    if not plans or waiting:
        raise HTTPException(409,'请选择已有清单且全部确认完成的日期')
    if state['pending']:
        raise HTTPException(409,'该日期已有备份任务，请等待任务完成')
    state['pending'] = {'kind':'manual','requested_by':user,'requested_at':local_now().isoformat()}
    write_entry(db, day, row, state)
    db.commit()
    return status(db, day, directory)


def fingerprint(plans):
    return [[p.id,p.version] for p in plans]


def next_attempt(root, day, state):
    pattern = re.compile(re.escape(f'{day}_全组小鼠_处理后_v')+r'(\d+)\.xlsx')
    numbered = [r['number'] for r in state['revisions']]
    numbered.extend(int(match[1]) for path in root.iterdir() if (match:=pattern.fullmatch(path.name)))
    number = max(numbered,default=0)+1
    return {'number':number,'filename':f'{day}_全组小鼠_处理后_v{number:02}.xlsx','token':uuid.uuid4().hex}


def published_time(path, token):
    """Recover a complete file if the previous worker stopped before recording success."""
    if not path.is_file():
        return None
    try:
        workbook = load_workbook(path,read_only=True)
        try:
            sheet = workbook['总清单']
            return sheet['B3'].value if sheet['B5'].value==token else None
        finally:
            workbook.close()
    except Exception:
        return None


def complete_attempt(db, day, row, state, attempt, exported_at):
    pending = state['pending']
    revision = {k:attempt[k] for k in ('number','filename')}
    revision.update(exported_at=exported_at,kind=pending['kind'],requested_by=pending.get('requested_by',''))
    state['revisions'].append(revision)
    state['pending'] = None
    write_entry(db, day, row, state)
    db.commit()


def publish_workbook(source, destination):
    """Expose a complete workbook without replacing a file already at the destination."""
    with source.open('r+b') as file:
        os.fsync(file.fileno())
    if os.name=='nt':
        source.rename(destination)  # Windows rename fails when the destination is already present.
    else:
        os.link(source,destination)
        directory=os.open(destination.parent,os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def process_day(day, directory, *, sessions=SessionLocal, db_path=DB_PATH, clock=local_now):
    from backend.app.services.processing_workbook import write_workbook

    root = checked_dir(directory)
    with sessions() as db:
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
        row, state = entry(db, day)
        pending = state['pending']
        if not pending:
            return
        attempt = pending.get('attempt')
        if attempt:
            prior = published_time(root/attempt['filename'], attempt['token'])
            if prior:
                complete_attempt(db,day,row,state,attempt,prior)
                return
        plans, waiting, ready = day_status(db, day)
        if not plans or waiting or (not state['revisions'] and clock()<ready):
            return
        basis = fingerprint(plans)
        if not attempt or (root/attempt['filename']).exists():
            attempt = next_attempt(root,day,state)
        pending['attempt'] = attempt
        write_entry(db,day,row,state)
        db.commit()

    with tempfile.TemporaryDirectory(prefix='.qiwulab-processing-',dir=root) as staging:
        db_copy = Path(staging)/'source.db'
        xlsx = Path(staging)/'backup.xlsx'
        snapshot(db_path, db_copy)
        captured = clock().astimezone(BEIJING)
        engine = create_engine(URL.create('sqlite', database=str(db_copy)))
        try:
            with Session(engine) as source:
                plans, waiting, _ = day_status(source,day)
                if waiting or fingerprint(plans)!=basis:
                    return
                write_workbook(source,plans,day,captured,attempt['token'],xlsx)
        finally:
            engine.dispose()

        with sessions() as db:
            db.connection().exec_driver_sql('BEGIN IMMEDIATE')
            row,state = entry(db,day)
            plans,waiting,_ = day_status(db,day)
            if waiting or fingerprint(plans)!=basis or (state['pending'] or {}).get('attempt')!=attempt:
                return
            publish_workbook(xlsx,root/attempt['filename'])
            complete_attempt(db,day,row,state,attempt,captured.isoformat(timespec='seconds'))


def process_pending(directory, *, sessions=SessionLocal, db_path=DB_PATH, clock=local_now):
    with sessions() as db:
        rows = db.query(LabConfig).filter(LabConfig.key.startswith(KEY_PREFIX)).all()
        days = [r.key[len(KEY_PREFIX):] for r in rows if r.value.get('pending')]
    for day in sorted(days):
        try:
            process_day(day,directory,sessions=sessions,db_path=db_path,clock=clock)
        except Exception as exc:
            logger.exception('全组 Excel 备份失败 %s',day)
            with sessions() as db:
                db.connection().exec_driver_sql('BEGIN IMMEDIATE')
                row,state = entry(db,day)
                if state['pending']:
                    state['pending']['error'] = str(exc)[:400]
                    write_entry(db,day,row,state)
                    db.commit()


class ProcessingBackupWorker:
    def __init__(self):
        self.finished = threading.Event()
        self.thread = None

    def start(self):
        if self.thread:
            return
        self.finished.clear()
        self.thread = threading.Thread(target=self.run,name='processing-excel-backup',daemon=True)
        self.thread.start()

    def run(self):
        while not self.finished.is_set():
            try:
                if directory:=output_dir():
                    process_pending(directory)
            except Exception:
                logger.exception('读取全组备份任务失败')
            self.finished.wait(POLL_SECONDS)

    def stop(self):
        self.finished.set()
        if self.thread:
            self.thread.join()
            self.thread = None
