"""Additive, transactional schema upgrades with a verified pre-upgrade backup."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import uuid

SCHEMA_VERSION = 3


def migrate_database(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version >= SCHEMA_VERSION:
            return
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables:
            folder = path.parent / 'backups' / ('schema3_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '_' + uuid.uuid4().hex[:8])
            folder.mkdir(parents=True)
            with closing(sqlite3.connect(folder / path.name)) as backup:
                db.backup(backup)
                if backup.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise sqlite3.DatabaseError('DB 백업 검증에 실패했습니다.')
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE')
        try:
            db.execute('''CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin')),
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), created_at TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS patients (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, profile TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
            columns = {row[1] for row in db.execute('PRAGMA table_info(patients)')}
            if 'owner_id' not in columns:
                # NULL is intentional: never claim legacy data for the first registrant/admin.
                db.execute('ALTER TABLE patients ADD COLUMN owner_id TEXT REFERENCES accounts(id)')
            db.execute('CREATE INDEX IF NOT EXISTS patients_owner ON patients(owner_id)')
            db.execute('''CREATE TABLE IF NOT EXISTS plan_history (
                id TEXT PRIMARY KEY, patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL, patient_snapshot TEXT NOT NULL, result TEXT NOT NULL)''')
            db.execute('CREATE INDEX IF NOT EXISTS history_patient_date ON plan_history(patient_id, created_at DESC)')
            db.execute('''CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
                expires_at REAL NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS login_attempts (
                identity_hash TEXT PRIMARY KEY, failures INTEGER NOT NULL, window_start REAL NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS password_resets (
                token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
                expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0)''')
            db.execute('''CREATE TABLE IF NOT EXISTS admin_audit (
                id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, action TEXT NOT NULL,
                target_id TEXT NOT NULL, created_at TEXT NOT NULL)''')
            db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
            if db.execute('PRAGMA foreign_key_check').fetchone():
                raise sqlite3.IntegrityError('기존 DB 참조 무결성 확인이 필요합니다.')
            db.commit()
        except BaseException:
            db.rollback()
            raise
