"""Apply the account schema, verifying legacy rows without exposing patient contents."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patient_store import DATABASE_PATH
from db_schema import migrate_database
import os


def fingerprints(path, columns=None):
    result, selected = {}, {}
    with closing(sqlite3.connect(path)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for name in ('patients', 'plan_history', 'intake_records', 'meal_completion'):
            if name not in tables:
                continue
            fields = columns[name] if columns is not None else [row[1] for row in db.execute(f'PRAGMA table_info({name})')]
            selected[name] = fields
            quoted = ','.join('"' + field.replace('"', '""') + '"' for field in fields)
            rows = sorted(db.execute(f'SELECT {quoted} FROM {name}').fetchall(), key=repr)
            result[name] = (len(rows), hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest())
    return result, selected


if __name__ == '__main__':
    path = Path(os.environ.get('HUMBLENUTRI_DB_PATH') or DATABASE_PATH)
    before, columns = fingerprints(path) if path.exists() else ({}, {})
    migrate_database(path)
    after, _ = fingerprints(path, columns)
    if before != after:
        raise SystemExit('기존 데이터 비교가 일치하지 않습니다. 마이그레이션 백업을 보존하고 확인하세요.')
    with closing(sqlite3.connect(path)) as db:
        print('schema:', db.execute('PRAGMA user_version').fetchone()[0])
        print('integrity:', db.execute('PRAGMA integrity_check').fetchone()[0])
        print('foreign_key_errors:', len(db.execute('PRAGMA foreign_key_check').fetchall()))
        print('unassigned_patients:', db.execute('SELECT COUNT(*) FROM patients WHERE owner_id IS NULL').fetchone()[0])
    print('legacy_rows_unchanged:', {name: count for name, (count, _) in before.items()})
