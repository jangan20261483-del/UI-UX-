import tempfile
import unittest
from pathlib import Path
from auth_store import AuthStore, AuthError
from patient_store import PatientStore, DEFAULT_PROFILE

PASSWORD = 'Admin-test-password-2026!'


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'admin.sqlite3'
        self.auth = AuthStore(self.path)
        self.uid = self.auth.register('member@example.com', PASSWORD)
        self.admin_id = self.auth.bootstrap_admin('admin@example.com', PASSWORD)
        self.member = self.auth.login('member@example.com', PASSWORD)
        self.admin = self.auth.login('admin@example.com', PASSWORD)
        self.store = PatientStore(self.path, session_token=self.member)
        self.pid = self.store.save_patient('가상 환자', DEFAULT_PROFILE)

    def test_member_cannot_read_overview_or_change_account_status(self):
        with self.assertRaises(AuthError): self.auth.admin_overview(self.member)
        with self.assertRaises(AuthError): self.auth.set_member_active(self.member, self.uid, False)
        self.assertEqual(self.auth.user(self.member)['id'], self.uid)

    def test_disable_revokes_sessions_preserves_data_and_records_audit(self):
        self.auth.set_member_active(self.admin, self.uid, False)
        with self.assertRaises(AuthError): self.auth.user(self.member)
        with self.assertRaises(AuthError): self.auth.login('member@example.com', PASSWORD)
        accounts, patients, audit = self.auth.admin_overview(self.admin)
        self.assertEqual(patients[0]['id'], self.pid)
        self.assertEqual(patients[0]['owner_email'], 'member@example.com')
        self.assertEqual(audit[0]['action'], 'member_disabled')
        self.auth.set_member_active(self.admin, self.uid, True)
        renewed = self.auth.login('member@example.com', PASSWORD)
        self.assertEqual(PatientStore(self.path, session_token=renewed).get_patient(self.pid)['name'], '가상 환자')
        with self.assertRaises(AuthError): self.auth.user(self.member)

    def test_admin_protected_and_no_hashes_or_tokens_in_overview(self):
        with self.assertRaises(AuthError): self.auth.set_member_active(self.admin, self.admin_id, False)
        accounts, _, _ = self.auth.admin_overview(self.admin)
        for row in accounts:
            self.assertNotIn('password_hash', row)
            self.assertNotIn('token_hash', row)
