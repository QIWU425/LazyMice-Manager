"""Portable, local-only full data backup and first-start verification (stdlib)."""
import argparse
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DATABASES = ('mouse-manager.db', 'accounts.db')
MANIFEST = 'migration-manifest.json'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def tables(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError(f'Database integrity check failed: {path.name}')
        result = {}
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            quoted = '"' + name.replace('"', '""') + '"'
            rows = db.execute(f'SELECT * FROM {quoted} ORDER BY rowid').fetchall()
            encoded = json.dumps(rows, ensure_ascii=False, default=str, separators=(',', ':')).encode()
            result[name] = {'rows': len(rows), 'sha256': hashlib.sha256(encoded).hexdigest()}
        return result


def source_files(source):
    files = []
    for path in source.rglob('*'):
        if path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError('Backup does not follow links outside the data folder')
        if path.is_file() and path.name not in (MANIFEST, '.service-running.lock') and not path.name.endswith(('-wal', '-shm')):
            files.append(path)
    return files


def backup(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.is_relative_to(source):
        raise ValueError('Backup destination must be outside the source data folder')
    for name in (*DATABASES, '.secret_key'):
        if not (source / name).is_file():
            raise ValueError(f'Missing required data file: {name}')
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {'created_at': datetime.now(timezone.utc).isoformat(), 'databases': {}, 'files': {}}
    paths = source_files(source)
    for path in paths:
        relative = path.relative_to(source)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative.as_posix() in DATABASES:
            with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as original, closing(sqlite3.connect(target)) as copied:
                original.backup(copied)
                copied.execute('PRAGMA journal_mode=DELETE')
            manifest['databases'][path.name] = tables(target)
        else:
            shutil.copy2(path, target)
            manifest['files'][relative.as_posix()] = digest(target)
    # Do not declare a successful cross-file snapshot if writers changed data
    # during the copy. The caller must retry in a quiet maintenance window.
    if {p.relative_to(source).as_posix() for p in paths} != {p.relative_to(source).as_posix() for p in source_files(source)}:
        raise RuntimeError('Source files changed during backup; retry without concurrent writes')
    for name, expected in manifest['databases'].items():
        if tables(source / name) != expected:
            raise RuntimeError('Database changed during backup; retry without concurrent writes')
    for name, expected in manifest['files'].items():
        if digest(source / name) != expected:
            raise RuntimeError('Attachment changed during backup; retry without concurrent writes')
    (destination / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


def verify(data):
    data = Path(data).resolve()
    manifest = json.loads((data / MANIFEST).read_text(encoding='utf-8'))
    for name, expected in manifest['databases'].items():
        if tables(data / name) != expected:
            raise ValueError(f'Database records differ from migration snapshot: {name}')
    for name, expected in manifest['files'].items():
        path = (data / name).resolve()
        if not path.is_relative_to(data) or not path.is_file() or digest(path) != expected:
            raise ValueError(f'Missing or changed file: {name}')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    create = sub.add_parser('backup')
    create.add_argument('--source', required=True)
    create.add_argument('--destination', required=True)
    check = sub.add_parser('verify')
    check.add_argument('--data', default='/app/data')
    args = parser.parse_args()
    result = backup(args.source, args.destination) if args.command == 'backup' else verify(args.data)
    print(json.dumps({'status': 'ok', 'tables': sum(len(t) for t in result['databases'].values()),
                      'files': len(result['files']), 'snapshot_utc': result['created_at']}))
