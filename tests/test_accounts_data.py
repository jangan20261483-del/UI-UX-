import json
from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from auth_store import AuthStore, AuthError
from db_schema import migrate_database
from intake_store import IntakeStore
from meal_completion import MealCompletionStore
from nutrition_analysis import NUTRIENTS
from patient_store import DEFAULT_PROFILE, PatientStore, PatientStoreError

PASSWORD = 'Account-fixture-2026!'


def plan_fixture():
    frame = pd.DataFrame([dict(meal_num=1, meal_type='breakfast', title='시험 음식',
                               ingredients={}, directions=[], **{key: 1.0 for key in NUTRIENTS})])
    return dict(selected=frame, constraints=pd.DataFrame({'limit': [1.0]}), selected_numbers=[1],
                input_profile=DEFAULT_PROFILE, history_id='history-a')


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'data.sqlite3'
        self.auth = AuthStore(self.path)
        self.uid = self.auth.register('a@example.com', PASSWORD)
        self.auth.register('b@example.com', PASSWORD)
        self.token = self.auth.login('a@example.com', PASSWORD)
        self.a = PatientStore(self.path, session_token=self.token)
        self.b = PatientStore(self.path, session_token=self.auth.login('b@example.com', PASSWORD))
        self.pid = self.a.save_patient('회원 A 환자', DEFAULT_PROFILE)
        self.other = self.b.save_patient('회원 B 환자', DEFAULT_PROFILE)
        self.result = plan_fixture()
        self.a.save_history(self.pid, DEFAULT_PROFILE, self.result, 'history-a')

    def test_cross_member_crud_history_completion_intake_denied(self):
        self.assertEqual([p['id'] for p in self.b.list_patients()], [self.other])
        actions = [lambda: self.b.get_patient(self.pid),
                   lambda: self.b.save_patient('changed', DEFAULT_PROFILE, patient_id=self.pid, revision=1),
                   lambda: self.b.delete_patient(self.pid, 1),
                   lambda: self.b.list_history(self.pid),
                   lambda: self.b.get_history(self.pid, 'history-a'),
                   lambda: self.b.save_history(self.pid, DEFAULT_PROFILE, self.result, 'illegal'),
                   lambda: MealCompletionStore(self.b).states(self.pid, '2026-12-01'),
                   lambda: MealCompletionStore(self.b).set_completed(self.pid, '2026-12-01', '아침', True),
                   lambda: IntakeStore(self.b).list_records(self.pid),
                   lambda: IntakeStore(self.b).record(self.pid, 'history-a', 1, '2020-01-01', '아침', {0: 1.0})]
        for action in actions:
            with self.assertRaises(PatientStoreError): action()
        self.assertEqual(self.a.get_patient(self.pid)['name'], '회원 A 환자')
        self.assertEqual(len(self.a.list_history(self.pid)), 1)
        with self.assertRaises(PatientStoreError): self.b.get_history(self.other, 'history-a')

    def test_owner_history_persists_and_revoked_session_cannot_read_or_write(self):
        reopened = PatientStore(self.path, session_token=self.token)
        self.assertEqual(reopened.get_history(self.pid, 'history-a')['selected'].iloc[0].title, '시험 음식')
        self.auth.logout(self.token)
        for action in [lambda: reopened.list_patients(), lambda: reopened.get_patient(self.pid),
                       lambda: reopened.save_patient('새 환자', DEFAULT_PROFILE),
                       lambda: reopened.list_history(self.pid)]:
            with self.assertRaises(AuthError): action()
        with self.assertRaises(AuthError): PatientStore(self.path).list_patients()

    def test_unassigned_legacy_visible_only_to_admin_and_never_auto_claimed(self):
        with self.a.connection() as db: db.execute('UPDATE patients SET owner_id=NULL WHERE id=?', (self.pid,))
        self.assertEqual(self.a.list_patients(), [])
        self.auth.bootstrap_admin('admin@example.com', PASSWORD)
        admin = PatientStore(self.path, session_token=self.auth.login('admin@example.com', PASSWORD))
        self.assertEqual(len(admin.list_patients()), 2)
        self.assertIsNone(admin.get_patient(self.pid)['owner_id'])
        self.assertEqual(len(admin.list_history(self.pid)), 1)


class MigrationTests(unittest.TestCase):
    def test_backup_and_additive_upgrade_preserve_all_legacy_payloads(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'legacy.sqlite3'
            with closing(sqlite3.connect(path)) as db:
                db.executescript('''CREATE TABLE patients(id TEXT PRIMARY KEY, name TEXT, profile TEXT,
                    revision INTEGER, created_at TEXT, updated_at TEXT);
                    CREATE TABLE plan_history(id TEXT PRIMARY KEY, patient_id TEXT, created_at TEXT,
                    patient_snapshot TEXT, result TEXT); PRAGMA user_version=2;''')
                db.execute('INSERT INTO patients VALUES(?,?,?,?,?,?)', ('legacy', '이전 환자', json.dumps(DEFAULT_PROFILE), 3, 'old', 'old'))
                db.execute('INSERT INTO plan_history VALUES(?,?,?,?,?)', ('old-history', 'legacy', 'old', '{}', '{"preserved":true}'))
                before = db.execute('SELECT * FROM patients').fetchall(), db.execute('SELECT * FROM plan_history').fetchall()
                db.commit()
            migrate_database(path)
            backups = list((Path(folder) / 'backups').glob('*/legacy.sqlite3'))
            self.assertEqual(len(backups), 1)
            with closing(sqlite3.connect(backups[0])) as db:
                self.assertEqual(db.execute('SELECT * FROM patients').fetchall(), before[0])
                self.assertEqual(db.execute('SELECT * FROM plan_history').fetchall(), before[1])
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 2)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual([row[:-1] for row in db.execute('SELECT * FROM patients')], before[0])
                self.assertIsNone(db.execute('SELECT owner_id FROM patients').fetchone()[0])
                self.assertEqual(db.execute('SELECT * FROM plan_history').fetchall(), before[1])
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            migrate_database(path)
            self.assertEqual(len(list((Path(folder) / 'backups').glob('*/legacy.sqlite3'))), 1)
