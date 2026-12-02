"""Server-side credentials, revocable sessions and account authorization."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import uuid

from db_schema import migrate_database
from patient_store import DATABASE_PATH, PatientStoreError


class AuthError(PatientStoreError):
    pass


def normalize_email(email):
    email = str(email).strip().casefold()
    if len(email) > 254 or not re.fullmatch(r'[a-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}', email):
        raise AuthError('이메일 주소를 확인해 주세요.')
    return email


def hash_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise AuthError('비밀번호는 12~128자로 입력해 주세요.')
    salt = secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode('utf-8'), salt=salt, n=131072, r=8, p=1,
                           maxmem=256 * 1024 * 1024, dklen=32)
    return 'scrypt$131072$8$1$' + salt.hex() + '$' + value.hex()


def verify_password(password, encoded):
    if not isinstance(password, str) or len(password) > 128:
        return False
    try:
        algorithm, n, r, p, salt, expected = encoded.split('$')
        if (algorithm, n, r, p) != ('scrypt', '131072', '8', '1'):
            return False
        value = hashlib.scrypt(password.encode('utf-8'), salt=bytes.fromhex(salt), n=131072, r=8, p=1,
                               maxmem=256 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(value, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def session_user(db, token, *, admin=False):
    if not isinstance(token, str) or not 32 <= len(token) <= 128:
        raise AuthError('로그인이 필요합니다.')
    row = db.execute('''SELECT a.id, a.email, a.role FROM accounts a JOIN auth_sessions s ON a.id=s.account_id
                        WHERE s.token_hash=? AND s.expires_at>? AND a.active=1''',
                     (token_hash(token), time.time())).fetchone()
    if row is None:
        raise AuthError('로그인이 만료되었습니다. 다시 로그인해 주세요.')
    user = dict(row)
    if admin and user['role'] != 'admin':
        raise AuthError('관리자 권한이 필요합니다.')
    return user


class AuthStore:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get('HUMBLENUTRI_DB_PATH') or DATABASE_PATH)
        migrate_database(self.path)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def register(self, email, password):
        email, encoded = normalize_email(email), hash_password(password)
        uid = uuid.uuid4().hex
        try:
            with self.connection() as db:
                db.execute('INSERT INTO accounts(id,email,password_hash,created_at) VALUES(?,?,?,?)',
                           (uid, email, encoded, datetime.now(timezone.utc).isoformat()))
        except sqlite3.IntegrityError:
            raise AuthError('이 이메일로 가입할 수 없습니다. 로그인 정보를 확인해 주세요.') from None
        return uid

    def ensure_demo_accounts(self):
        """Create local-only evaluation accounts once, without replacing accounts already present."""
        accounts = (
            ('demo.user@humblenutri.local', 'HumbleNutriDemo2026!', 'user'),
            ('demo.admin@humblenutri.local', 'HumbleNutriAdmin2026!', 'admin'),
        )
        with self.connection() as db:
            for email, password, role in accounts:
                exists = db.execute('SELECT 1 FROM accounts WHERE email=?', (email,)).fetchone()
                if exists is None:
                    db.execute('INSERT INTO accounts(id,email,password_hash,role,created_at) VALUES(?,?,?,?,?)',
                               (uuid.uuid4().hex, email, hash_password(password), role,
                                datetime.now(timezone.utc).isoformat()))

    def login(self, email, password):
        email = normalize_email(email)
        identity, now = token_hash(email), time.time()
        error = None
        with self.connection() as db:
            # Serialize failures so parallel attempts cannot bypass the limit.
            db.execute('BEGIN IMMEDIATE')
            attempt = db.execute('SELECT * FROM login_attempts WHERE identity_hash=?', (identity,)).fetchone()
            if attempt and attempt['failures'] >= 5 and now - attempt['window_start'] < 900:
                raise AuthError('로그인 시도가 많습니다. 15분 후 다시 시도해 주세요.')
            row = db.execute('SELECT * FROM accounts WHERE email=?', (email,)).fetchone()
            # Equal work for unknown identities, without storing a shared password.
            encoded = row['password_hash'] if row else 'scrypt$131072$8$1$' + '00' * 16 + '$' + '00' * 32
            valid = verify_password(password, encoded)
            if not valid or row is None or not row['active']:
                fresh = not attempt or now - attempt['window_start'] >= 900
                db.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)',
                           (identity, 1 if fresh else attempt['failures'] + 1, now if fresh else attempt['window_start']))
                error = '이메일 또는 비밀번호를 확인해 주세요.'
            else:
                db.execute('DELETE FROM login_attempts WHERE identity_hash=?', (identity,))
                token = secrets.token_urlsafe(32)
                db.execute('INSERT INTO auth_sessions VALUES(?,?,?)', (token_hash(token), row['id'], now + 12 * 3600))
        if error:
            raise AuthError(error)
        return token

    def user(self, token, *, admin=False):
        with self.connection() as db:
            return session_user(db, token, admin=admin)

    def logout(self, token):
        with self.connection() as db:
            db.execute('DELETE FROM auth_sessions WHERE token_hash=?', (token_hash(token),))

    def change_password(self, token, current_password, new_password):
        encoded = hash_password(new_password)
        error = None
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            user = session_user(db, token)
            identity, now = token_hash(user['email']), time.time()
            attempt = db.execute('SELECT * FROM login_attempts WHERE identity_hash=?', (identity,)).fetchone()
            if attempt and attempt['failures'] >= 5 and now - attempt['window_start'] < 900:
                raise AuthError('비밀번호 확인 시도가 많습니다. 15분 후 다시 시도해 주세요.')
            row = db.execute('SELECT password_hash FROM accounts WHERE id=?', (user['id'],)).fetchone()
            if not verify_password(current_password, row['password_hash']):
                fresh = not attempt or now - attempt['window_start'] >= 900
                db.execute('INSERT OR REPLACE INTO login_attempts VALUES(?,?,?)',
                           (identity, 1 if fresh else attempt['failures'] + 1, now if fresh else attempt['window_start']))
                error = '현재 비밀번호를 확인해 주세요.'
            else:
                db.execute('UPDATE accounts SET password_hash=? WHERE id=?', (encoded, user['id']))
                db.execute('DELETE FROM auth_sessions WHERE account_id=?', (user['id'],))
                db.execute('UPDATE password_resets SET used=1 WHERE account_id=?', (user['id'],))
                db.execute('DELETE FROM login_attempts WHERE identity_hash=?', (identity,))
        if error:
            raise AuthError(error)

    def bootstrap_admin(self, email, password):
        """Local operator CLI only. No first-registrant promotion or default credentials."""
        email, encoded = normalize_email(email), hash_password(password)
        uid = uuid.uuid4().hex
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM accounts WHERE role='admin'").fetchone():
                raise AuthError('관리자 계정이 이미 있습니다.')
            try:
                db.execute("INSERT INTO accounts(id,email,password_hash,role,created_at) VALUES(?,?,?,'admin',?)",
                           (uid, email, encoded, datetime.now(timezone.utc).isoformat()))
            except sqlite3.IntegrityError:
                raise AuthError('이미 등록된 이메일입니다. 별도의 관리자 이메일을 사용해 주세요.') from None
        return uid

    def admin_overview(self, token):
        with self.connection() as db:
            session_user(db, token, admin=True)
            accounts = [dict(row) for row in db.execute('''SELECT a.id,a.email,a.role,a.active,a.created_at,
                (SELECT COUNT(*) FROM patients p WHERE p.owner_id=a.id) AS patient_count
                FROM accounts a ORDER BY a.created_at''')]
            patients = [dict(row) for row in db.execute('''SELECT p.id,p.name,a.email AS owner_email,
                p.updated_at,(SELECT COUNT(*) FROM plan_history h WHERE h.patient_id=p.id) AS history_count
                FROM patients p LEFT JOIN accounts a ON a.id=p.owner_id ORDER BY p.name,p.id''')]
            audit = [dict(row) for row in db.execute('SELECT actor_id,action,target_id,created_at FROM admin_audit ORDER BY created_at DESC LIMIT 100')]
        return accounts, patients, audit

    def set_member_active(self, token, account_id, active):
        if type(active) is not bool:
            raise AuthError('회원 상태를 확인해 주세요.')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            actor = session_user(db, token, admin=True)
            row = db.execute('SELECT role FROM accounts WHERE id=?', (account_id,)).fetchone()
            if row is None or row['role'] != 'user':
                raise AuthError('일반 회원 계정만 상태를 변경할 수 있습니다.')
            db.execute('UPDATE accounts SET active=? WHERE id=?', (int(active), account_id))
            if not active:
                db.execute('DELETE FROM auth_sessions WHERE account_id=?', (account_id,))
            db.execute('INSERT INTO admin_audit VALUES(?,?,?,?,?)',
                       (uuid.uuid4().hex, actor['id'], 'member_enabled' if active else 'member_disabled',
                        account_id, datetime.now(timezone.utc).isoformat()))
