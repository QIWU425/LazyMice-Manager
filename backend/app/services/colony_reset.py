"""Offline, auditable business-data replacement. Authentication stays in place.

Run preview first, stop the application container, then run apply in a maintenance
container with the same data bind mount. No application server may run concurrently.
No files are deleted: displaced files remain in upgrade-backups for rollback.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import uuid

from backend.app.services.runtime_lock import DataDirectoryLock

DATABASE='mouse-manager.db'
KEEP={DATABASE,DATABASE+'-wal',DATABASE+'-shm','accounts.db','accounts.db-wal','accounts.db-shm',
      '.secret_key','.service-running.lock','upgrade-staging','upgrade-backups'}


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def within(path,root):
    path=Path(path).absolute();root=Path(root).resolve()
    if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):raise ValueError('不接受符号链接或目录联接')
    resolved=path.resolve()
    if not resolved.is_relative_to(root) or resolved==root:raise ValueError('路径必须位于指定数据目录内部')
    return resolved


def plain_tree(path,root):
    within(path,root)
    if path.is_dir():
        for item in path.rglob('*'):within(item,root)


@contextlib.contextmanager
def readonly(path):
    with contextlib.closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        yield db


@contextlib.contextmanager
def writable(path,timeout=1):
    with contextlib.closing(sqlite3.connect(path,timeout=timeout)) as db:
        with db:yield db


def validate_database(path):
    with readonly(path) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('数据库完整性检查失败')
        if db.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('数据库存在无效关联')
        return {name:db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def inspect_stage(data_dir,stage):
    root=Path(data_dir).resolve()
    staging=within(stage,root/'upgrade-staging')
    manifest_path=within(staging/'rebuild-manifest.json',staging)
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('format')!=1 or manifest.get('blockers'):raise ValueError('重建清单不兼容或仍有未裁决冲突')
    database=within(staging/manifest['database'],staging)
    if database.name!=DATABASE or digest(database)!=manifest['sha256']:raise ValueError('暂存数据库哈希不一致')
    counts=validate_database(database)
    if counts!=manifest['counts']:raise ValueError('暂存数据库逐表对账不一致')
    if 'users' in counts or 'system_settings' in counts:raise ValueError('暂存业务库不得携带账号表')
    return staging,manifest


def file_state(root,names):
    return {name:digest(root/name) for name in names if (root/name).is_file()}


def current_fingerprint(root):
    state=file_state(root,(DATABASE,DATABASE+'-wal','accounts.db','accounts.db-wal','.secret_key'))
    state['entries']=sorted(p.name for p in root.iterdir() if p.name not in ('upgrade-staging','upgrade-backups','.service-running.lock'))
    return hashlib.sha256(json.dumps(state,sort_keys=True).encode()).hexdigest()


def safe_config(key):
    # An allowlist prevents hidden mouse-ID maps or old counters crossing a reset.
    return key in {'settings','strain-managers','extra_rooms','mark-colors','mark-presets'}


def preview(data_dir,stage):
    root=Path(data_dir).resolve();staging,manifest=inspect_stage(root,stage)
    if not (root/DATABASE).is_file() or not (root/'accounts.db').is_file():raise ValueError('需要现有业务库和独立账号库；不支持首次空库安装')
    plain_tree(root/DATABASE,root);plain_tree(root/'accounts.db',root)
    displaced=[p.name for p in root.iterdir() if p.name not in KEEP]
    for name in displaced:plain_tree(root/name,root)
    old_counts=validate_database(root/DATABASE)
    with readonly(root/DATABASE) as db:
        config_keys=[k for k, in db.execute('SELECT key FROM qiwulab_config') if safe_config(k)]
    token=hashlib.sha256((current_fingerprint(root)+manifest['sha256']).encode()).hexdigest()
    return {'preview_token':token,'stage':str(staging),'before_counts':old_counts,'after_counts':manifest['counts'],
            'preserved':['accounts.db','.secret_key','claimers','rooms','qiwulab_racks','matching cage positions'],
            'preserved_config_keys':config_keys,'moved_to_backup':displaced,'summary':manifest['summary'],
            'warning':'必须停止原应用容器，再以维护命令执行；preview 不更改业务数据。'}


def assert_stopped(root,confirmed):
    if not confirmed:raise ValueError('必须明确 --confirm-service-stopped，且先停止原应用容器')
    # The shared OS lock protects current versions, this also detects older servers.
    proc=Path('/proc')
    if os.name!='nt' and proc.is_dir():
        for path in proc.glob('[0-9]*/cmdline'):
            if path.parent.name==str(os.getpid()):continue
            try:command=path.read_bytes().replace(b'\0',b' ').decode(errors='ignore')
            except (OSError,PermissionError):continue
            if ('uvicorn' in command or 'gunicorn' in command) and ('backend' in command or 'app.main' in command):
                raise RuntimeError('检测到应用服务进程；先停止原服务')
    with socket.socket() as probe:
        probe.settimeout(.2)
        if probe.connect_ex(('127.0.0.1',8000))==0:raise RuntimeError('本维护容器中 8000 端口仍在运行服务')
    # Checkpoint and switch to DELETE mode require absence of active DB users.
    for name in (DATABASE,'accounts.db'):
        if not (root/name).exists():continue
        with writable(root/name,timeout=0.1) as db:
            if db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0]:raise RuntimeError('数据库仍被占用')
            if db.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower()!='delete':raise RuntimeError('数据库仍被占用')
            db.execute('BEGIN EXCLUSIVE');db.rollback()


def backup_sqlite(source,target):
    with readonly(source) as src,writable(target) as dst:src.backup(dst)


def preserve_configuration(current,new):
    """Only copy configuration, never current business rows or authentication."""
    with readonly(current) as old,writable(new) as db:
        old.row_factory=sqlite3.Row
        for table in ('claimers','rooms','qiwulab_racks'):
            db.execute(f'DELETE FROM "{table}"')
            cols={r[1] for r in db.execute(f'PRAGMA table_info("{table}")')}
            rows=old.execute(f'SELECT * FROM "{table}"').fetchall()
            for row in rows:
                names=[c for c in row.keys() if c in cols]
                db.execute(f'INSERT INTO "{table}" ({",".join(names)}) VALUES ({",".join("?" for _ in names)})',[row[c] for c in names])
        for row in old.execute('SELECT key,value FROM qiwulab_config'):
            if safe_config(row['key']):db.execute('INSERT OR REPLACE INTO qiwulab_config(key,value) VALUES (?,?)',tuple(row))
        # Preserve shared choices without retaining old per-mouse mark assignments.
        if old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qiwulab_mouse_marks'").fetchone():
            presets={};colors=set()
            row=db.execute("SELECT value FROM qiwulab_config WHERE key='mark-presets'").fetchone()
            if row:
                for value in json.loads(row[0]):presets[value['label']]=value
            row=db.execute("SELECT value FROM qiwulab_config WHERE key='mark-colors'").fetchone()
            if row:colors.update(json.loads(row[0]))
            for row in old.execute('SELECT label,color FROM qiwulab_mouse_marks ORDER BY id'):
                if row['label']:presets[row['label']]={'label':row['label'],'color':row['color']}
                if row['color']:colors.add(row['color'])
            for key,value in (('mark-presets',list(presets.values())),('mark-colors',sorted(colors))):
                db.execute('INSERT OR REPLACE INTO qiwulab_config(key,value) VALUES (?,?)',(key,json.dumps(value,ensure_ascii=False)))
        # Match normalized cage names, keeping fresh IDs and current physical placement.
        positions={}
        for row in old.execute('SELECT c.cage_code,c.room,p.rack_id,p.position FROM cages c LEFT JOIN qiwulab_cage_profiles p ON p.cage_id=c.id'):
            code=re.sub(r'^VI[-_]','',row['cage_code'],flags=re.I)
            if code in positions:raise ValueError('现有笼号重复，无法安全保留位置')
            positions[code]=row
        valid_rooms={r[0] for r in db.execute('SELECT name FROM rooms')}
        fallback=next(iter(sorted(valid_rooms)),None)
        if not fallback:raise ValueError('现有房间配置为空')
        for cage_id,code,room in db.execute('SELECT id,cage_code,room FROM cages').fetchall():
            if code in positions:
                row=positions[code]
                db.execute('UPDATE cages SET room=? WHERE id=?',(row['room'],cage_id))
                db.execute('UPDATE qiwulab_cage_profiles SET rack_id=?,position=? WHERE cage_id=?',(row['rack_id'],row['position'],cage_id))
            elif room not in valid_rooms:db.execute('UPDATE cages SET room=? WHERE id=?',(fallback,cage_id))
        row=db.execute("SELECT value FROM qiwulab_config WHERE key='strain-managers'").fetchone()
        teams=json.loads(row[0]) if row else {}
        for strain,team in teams.items():
            db.execute('UPDATE qiwulab_mouse_profiles SET responsible=? WHERE mouse_id IN (SELECT id FROM mice WHERE strain=?)',(team[0] if team else '',strain))
        db.commit()
    validate_database(new)


def write_journal(path,value):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)


def apply(data_dir,stage,preview_token,confirmed=False):
    root=Path(data_dir).resolve()
    with DataDirectoryLock(root):
        report=preview(root,stage)
        if report['preview_token']!=preview_token:raise ValueError('数据或暂存内容已变化，请重新 preview')
        assert_stopped(root,confirmed)
        account_state=file_state(root,('accounts.db','.secret_key'))
        stamp=dt.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
        backup=root/'upgrade-backups'/stamp
        within(backup,root);backup.mkdir(parents=True,exist_ok=False)
        (backup/'original-files').mkdir()
        backup_sqlite(root/DATABASE,backup/DATABASE)
        backup_sqlite(root/'accounts.db',backup/'accounts.db')
        if (root/'.secret_key').exists():shutil.copy2(root/'.secret_key',backup/'.secret_key')
        ready=Path(report['stage'])/('prepared-'+stamp+'.db')
        shutil.copy2(Path(report['stage'])/DATABASE,ready)
        preserve_configuration(root/DATABASE,ready)
        prepared_counts=validate_database(ready)
        journal={'format':1,'status':'prepared','created_at':dt.datetime.now().isoformat(),'account_state':account_state,
                 'displaced':report['moved_to_backup'],'moved':[],'before_counts':report['before_counts'],
                 'after_counts':prepared_counts,'new_sha256':digest(ready),'backup_sha256':digest(backup/DATABASE)}
        journal_file=backup/'reset-journal.json';write_journal(journal_file,journal)
        try:
            for name in journal['displaced']:
                # Record intention before move; rollback checks both locations.
                journal['moving']=name;write_journal(journal_file,journal)
                os.replace(root/name,backup/'original-files'/name)
                journal['moved'].append(name);journal.pop('moving',None);write_journal(journal_file,journal)
            journal['status']='switching';write_journal(journal_file,journal)
            os.replace(ready,root/DATABASE)
            journal['status']='applied';write_journal(journal_file,journal)
            if account_state!=file_state(root,('accounts.db','.secret_key')):raise RuntimeError('账号或密钥文件发生意外变更')
            if validate_database(root/DATABASE)!=prepared_counts:raise RuntimeError('切换后对账失败')
        except BaseException:
            _restore(root,backup,journal,automatic=True)
            raise
        return {'status':'applied','backup':str(backup),'counts':prepared_counts,'accounts_unchanged':True}


def _restore(root,backup,journal,automatic=False):
    if digest(backup/DATABASE)!=journal['backup_sha256']:raise ValueError('备份数据库校验失败')
    if (root/DATABASE).exists():
        archive=backup/('after-reset-'+uuid.uuid4().hex[:8]+'.db')
        backup_sqlite(root/DATABASE,archive)
    temporary=root/'upgrade-staging'/('rollback-'+uuid.uuid4().hex+'.db')
    temporary.parent.mkdir(exist_ok=True);shutil.copy2(backup/DATABASE,temporary)
    os.replace(temporary,root/DATABASE)
    for name in journal['displaced']:
        original=within(backup/'original-files'/name,backup)
        if not original.exists():continue
        destination=within(root/name,root)
        if destination.exists():
            changed=backup/'after-reset-files';changed.mkdir(exist_ok=True)
            os.replace(destination,changed/(name+'-'+uuid.uuid4().hex[:8]))
        os.replace(original,destination)
    validate_database(root/DATABASE)
    journal['status']='auto-rolled-back' if automatic else 'rolled-back'
    write_journal(backup/'reset-journal.json',journal)


def rollback(data_dir,backup_dir,confirmed=False):
    root=Path(data_dir).resolve();backup=within(backup_dir,root/'upgrade-backups')
    plain_tree(backup,root)
    with DataDirectoryLock(root):
        assert_stopped(root,confirmed)
        journal=json.loads((backup/'reset-journal.json').read_text(encoding='utf-8'))
        if journal['status'] in ('rolled-back','auto-rolled-back'):raise ValueError('此备份已经回退')
        account_state=file_state(root,('accounts.db','.secret_key'))
        _restore(root,backup,journal)
        if account_state!=file_state(root,('accounts.db','.secret_key')):raise RuntimeError('回退过程账号文件发生变化')
        return {'status':'rolled-back','accounts_unchanged':True,'counts':validate_database(root/DATABASE)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('preview','apply','rollback'))
    parser.add_argument('--data-dir',required=True)
    parser.add_argument('--stage');parser.add_argument('--backup');parser.add_argument('--preview-token')
    parser.add_argument('--confirm-service-stopped',action='store_true')
    args=parser.parse_args()
    if args.action=='preview':result=preview(args.data_dir,args.stage)
    elif args.action=='apply':result=apply(args.data_dir,args.stage,args.preview_token,args.confirm_service_stopped)
    else:result=rollback(args.data_dir,args.backup,args.confirm_service_stopped)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
