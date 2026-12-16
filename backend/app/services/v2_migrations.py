"""Idempotent, data-preserving upgrades for installations using code bind mounts."""


def migrate_business_v2(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql('BEGIN IMMEDIATE')
        note_columns = {row[1] for row in conn.exec_driver_sql('PRAGMA table_info(qiwulab_colony_notes)')}
        if note_columns:
            for name, definition in (
                ('deleted_at', 'DATETIME'), ('deleted_by', "VARCHAR(64) NOT NULL DEFAULT ''"),
                ('version', 'INTEGER NOT NULL DEFAULT 1'),
            ):
                if name not in note_columns:
                    conn.exec_driver_sql(f'ALTER TABLE qiwulab_colony_notes ADD COLUMN {name} {definition}')
        columns = {row[1]: row for row in conn.exec_driver_sql('PRAGMA table_info(qiwulab_ear_reservations)')}
        if not columns:
            return
        for name, definition in (('predecessor_item_key', 'VARCHAR(64)'), ('planned_count', 'INTEGER')):
            if name not in columns:
                conn.exec_driver_sql(f'ALTER TABLE qiwulab_ear_reservations ADD COLUMN {name} {definition}')
        if columns['first'][3]:
            # No other table references reservations; preserve IDs, constraints and prefix index.
            conn.exec_driver_sql('''CREATE TABLE qiwulab_ear_reservations_v2 (
                id INTEGER NOT NULL PRIMARY KEY,
                plan_id INTEGER NOT NULL REFERENCES qiwulab_work_plans(id),
                item_key VARCHAR(64) NOT NULL UNIQUE,
                prefix VARCHAR(16) NOT NULL,
                first INTEGER, last INTEGER,
                width INTEGER NOT NULL DEFAULT 1,
                closed BOOLEAN NOT NULL DEFAULT 0,
                predecessor_item_key VARCHAR(64), planned_count INTEGER
            )''')
            names = 'id,plan_id,item_key,prefix,first,last,width,closed,predecessor_item_key,planned_count'
            conn.exec_driver_sql(f'INSERT INTO qiwulab_ear_reservations_v2 ({names}) SELECT {names} FROM qiwulab_ear_reservations')
            conn.exec_driver_sql('DROP TABLE qiwulab_ear_reservations')
            conn.exec_driver_sql('ALTER TABLE qiwulab_ear_reservations_v2 RENAME TO qiwulab_ear_reservations')
            conn.exec_driver_sql('CREATE INDEX ix_qiwulab_ear_reservations_prefix ON qiwulab_ear_reservations(prefix)')
        conn.exec_driver_sql('UPDATE qiwulab_ear_reservations SET planned_count=last-first+1 WHERE planned_count IS NULL AND first IS NOT NULL AND last IS NOT NULL')


def migrate_account_profile(engine):
    with engine.begin() as conn:
        columns = {row[1] for row in conn.exec_driver_sql('PRAGMA table_info(users)')}
        if not columns:
            return
        for name, definition in (
            ('email', "VARCHAR(128) NOT NULL DEFAULT ''"),
            ('phone', "VARCHAR(64) NOT NULL DEFAULT ''"),
            ('token_version', 'INTEGER NOT NULL DEFAULT 0'),
        ):
            if name not in columns:
                conn.exec_driver_sql(f'ALTER TABLE users ADD COLUMN {name} {definition}')
