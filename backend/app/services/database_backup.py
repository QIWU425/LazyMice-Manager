"""Consistent SQLite snapshots and validated, transactional restoration."""
import asyncio
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


class DatabaseMaintenanceMiddleware:
    """Drain API requests before restore; keep ordinary requests concurrent.

    The application runs with one worker, as in the supplied launch scripts.
    """
    def __init__(self, app):
        self.app = app
        self.condition = asyncio.Condition()
        self.active = 0
        self.restoring = False

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope['path'].startswith('/api/'):
            return await self.app(scope, receive, send)
        exclusive = scope['path'] == '/api/import-export/database/restore' and scope['method'] == 'POST'
        async with self.condition:
            await self.condition.wait_for(lambda: not self.restoring)
            if exclusive:
                self.restoring = True
                try:
                    await self.condition.wait_for(lambda: self.active == 0)
                except BaseException:
                    self.restoring = False
                    self.condition.notify_all()
                    raise
            else:
                self.active += 1
        try:
            await self.app(scope, receive, send)
        finally:
            async with self.condition:
                if exclusive:
                    self.restoring = False
                else:
                    self.active -= 1
                self.condition.notify_all()


def snapshot(source, target):
    # SQLite backup includes committed WAL pages, unlike copying the .db file.
    with closing(sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(str(target))) as dst:
            src.backup(dst)


# These tables can be created in the private staging copy of an older backup.
V2_NEW_TABLES = frozenset({
    'qiwulab_breeding_cycles', 'qiwulab_breeding_litters', 'qiwulab_breeding_litter_links',
    'qiwulab_gel_boards',
})


def validate_database(path, tables, *, allow_legacy=False):
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('数据库完整性检查失败')
            existing_tables = {
                row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            # A 2.0 backup has no board table. A batch linked to a board, however,
            # is evidence of a newer, incomplete backup rather than a 2.0 database.
            if (allow_legacy and 'qiwulab_gel_boards' not in existing_tables
                    and 'qiwulab_genotyping_batches' in existing_tables
                    and db.execute("SELECT 1 FROM qiwulab_genotyping_batches "
                                   "WHERE json_extract(data, '$.gel_board') IS NOT NULL LIMIT 1").fetchone()):
                raise ValueError('备份中的鉴定批次引用了画板，但缺少画板数据表，无法恢复')
            for table in tables:
                if table.name not in existing_tables:
                    if allow_legacy and table.name in V2_NEW_TABLES:
                        continue
                    raise ValueError(f'数据库缺少数据表：{table.name}，请使用当前版本导出的备份')
                columns = {row[1] for row in db.execute(f'PRAGMA table_info("{table.name}")')}
                optional_columns = {
                    'genotype_records': {'entry_order'},
                    'mice': {'status_before_genotyping'},
                }.get(table.name, set())
                if allow_legacy:
                    optional_columns = optional_columns | {
                        'qiwulab_colony_notes': {'deleted_at', 'deleted_by', 'version'},
                        'qiwulab_ear_reservations': {'predecessor_item_key', 'planned_count'},
                    }.get(table.name, set())
                if not {column.name for column in table.columns if column.name not in optional_columns}.issubset(columns):
                    raise ValueError(f'数据表 {table.name} 版本不兼容，请使用当前版本导出的备份')
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError('数据库存在无效的数据关联，无法恢复')
    except sqlite3.DatabaseError as exc:
        raise ValueError('文件不是有效的 SQLite 数据库，或数据库已损坏') from exc


def restore_database(source, target, safety_backup, tables, engine):
    tables = list(tables)
    validate_database(source, tables, allow_legacy=True)
    # Upgrade a private staging copy first: an incompatible archive must never
    # partially replace the live database or modify the uploaded source.
    from sqlalchemy import create_engine
    from backend.app.database import migrate_genotype_entry_order, migrate_mouse_genotyping_status
    from backend.app.services.v2_migrations import migrate_business_v2
    with tempfile.TemporaryDirectory(prefix='restore-stage-', dir=Path(safety_backup).parent) as folder:
        staged = Path(folder) / 'business.db'
        snapshot(source, staged)
        stage_engine = create_engine(f'sqlite:///{staged}')
        try:
            for table in tables:
                if table.name in V2_NEW_TABLES:
                    table.create(stage_engine, checkfirst=True)
            migrate_genotype_entry_order(stage_engine)
            migrate_mouse_genotyping_status(stage_engine)
            migrate_business_v2(stage_engine)
        finally:
            stage_engine.dispose()
        validate_database(staged, tables)
        engine.dispose()
        snapshot(target, safety_backup)
        # SQLite backup writes the destination transactionally, including WAL.
        snapshot(staged, target)
    engine.dispose()
