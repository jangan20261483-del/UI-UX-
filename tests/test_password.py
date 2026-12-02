import tempfile
import unittest
from pathlib import Path
from auth_store import AuthStore, AuthError, verify_password

OLD = 'Original-password-2026!'
NEW = 'Changed-password-2026!'


class PasswordTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.auth = AuthStore(Path(self.temp.name) / 'password.sqlite3')
        self.uid = self.auth.register('member@example.com', OLD)
        self.token = self.auth.login('member@example.com', OLD)

    def test_change_revokes_all_sessions_and_old_password(self):
        other = self.auth.login('member@example.com', OLD)
        self.auth.change_password(self.token, OLD, NEW)
        for token in [self.token, other]:
            with self.assertRaises(AuthError): self.auth.user(token)
        with self.assertRaises(AuthError): self.auth.login('member@example.com', OLD)
        self.assertEqual(self.auth.user(self.auth.login('member@example.com', NEW))['id'], self.uid)
        with self.auth.connection() as db:
            encoded = db.execute('SELECT password_hash FROM accounts').fetchone()[0]
        self.assertNotIn(NEW, encoded)
        self.assertTrue(verify_password(NEW, encoded))

    def test_wrong_current_password_and_invalid_new_leave_credentials_unchanged(self):
        with self.assertRaises(AuthError): self.auth.change_password(self.token, 'wrong', NEW)
        with self.assertRaises(AuthError): self.auth.change_password(self.token, OLD, 'short')
        with self.assertRaises(AuthError): self.auth.change_password('forged-token'*4, OLD, NEW)
        self.assertEqual(self.auth.user(self.token)['id'], self.uid)
        self.assertTrue(self.auth.login('member@example.com', OLD))

    def test_current_password_attempts_are_limited(self):
        for _ in range(5):
            with self.assertRaises(AuthError): self.auth.change_password(self.token, 'wrong', NEW)
        with self.assertRaisesRegex(AuthError, '15분'):
            self.auth.change_password(self.token, OLD, NEW)
