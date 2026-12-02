import tempfile
import unittest
from pathlib import Path

from auth_store import AuthStore, AuthError, verify_password, token_hash

PASSWORD = 'A-test-password-2026!'


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.auth = AuthStore(Path(self.temp.name) / 'auth.sqlite3')

    def test_registration_hashing_and_case_insensitive_login_logout(self):
        uid = self.auth.register('Member@example.com', PASSWORD)
        second = self.auth.register('second@example.com', PASSWORD)
        with self.auth.connection() as db:
            rows = db.execute('SELECT password_hash, role FROM accounts ORDER BY email').fetchall()
        self.assertNotEqual(rows[0]['password_hash'], rows[1]['password_hash'])
        self.assertTrue(all(PASSWORD not in row['password_hash'] and verify_password(PASSWORD, row['password_hash']) for row in rows))
        token = self.auth.login('MEMBER@example.com', PASSWORD)
        self.assertEqual(self.auth.user(token), dict(id=uid, email='member@example.com', role='user'))
        with self.auth.connection() as db:
            self.assertEqual(db.execute('SELECT token_hash FROM auth_sessions').fetchone()[0], token_hash(token))
        self.auth.logout(token)
        with self.assertRaises(AuthError): self.auth.user(token)

    def test_invalid_duplicate_and_rate_limit(self):
        for email, pwd in [('bad', PASSWORD), ('a@example.com', 'short')]:
            with self.assertRaises(AuthError): self.auth.register(email, pwd)
        self.auth.register('a@example.com', PASSWORD)
        with self.assertRaises(AuthError): self.auth.register('A@example.com', PASSWORD)
        for _ in range(5):
            with self.assertRaises(AuthError): self.auth.login('a@example.com', 'wrong')
        with self.assertRaisesRegex(AuthError, '15분'): self.auth.login('a@example.com', PASSWORD)
        with self.auth.connection() as db:
            db.execute('UPDATE login_attempts SET window_start=0')
        self.assertEqual(self.auth.user(self.auth.login('a@example.com', PASSWORD))['role'], 'user')

    def test_expired_forged_and_inactive_sessions(self):
        uid = self.auth.register('a@example.com', PASSWORD)
        token = self.auth.login('a@example.com', PASSWORD)
        for invalid in [None, uid, 'x'*43]:
            with self.assertRaises(AuthError): self.auth.user(invalid)
        with self.auth.connection() as db: db.execute('UPDATE auth_sessions SET expires_at=0')
        with self.assertRaises(AuthError): self.auth.user(token)
        token = self.auth.login('a@example.com', PASSWORD)
        with self.auth.connection() as db: db.execute('UPDATE accounts SET active=0')
        with self.assertRaises(AuthError): self.auth.user(token)

    def test_admin_is_explicit_and_role_rechecked(self):
        self.auth.register('member@example.com', PASSWORD)
        token = self.auth.login('member@example.com', PASSWORD)
        with self.assertRaises(AuthError): self.auth.user(token, admin=True)
        self.auth.bootstrap_admin('operator@example.com', PASSWORD)
        admin = self.auth.login('operator@example.com', PASSWORD)
        self.assertEqual(self.auth.user(admin, admin=True)['role'], 'admin')
        with self.assertRaises(AuthError): self.auth.bootstrap_admin('other@example.com', PASSWORD)
