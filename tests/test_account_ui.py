import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from auth_store import AuthStore, AuthError
from patient_store import PatientStore, DEFAULT_PROFILE

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = 'UI-test-password-2026!'


def field(app, label):
    return next(item for item in app.text_input if item.label == label)


def button(app, label):
    return next(item for item in app.button if item.label == label)


class AccountUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'ui.sqlite3'
        env = patch.dict(os.environ, HUMBLENUTRI_DB_PATH=str(self.path))
        env.start()
        self.addCleanup(env.stop)
        self.auth = AuthStore(self.path)

    def test_every_page_requires_login(self):
        for page in ['Home.py', *[str(p.relative_to(ROOT)) for p in (ROOT / 'pages').glob('*.py')]]:
            with self.subTest(page=page):
                app = AppTest.from_file(str(ROOT / page)).run(timeout=15)
                self.assertFalse(app.exception)
                self.assertEqual(app.title[0].value, 'HumbleNutri 로그인')
                self.assertFalse(app.selectbox)

    def test_signup_login_logout_clears_patient_session(self):
        app = AppTest.from_file(str(ROOT / 'Home.py')).run()
        app.switch_page('pages/4_Patients.py').run()
        field(app, '가입 이메일').set_value('ui@example.com')
        field(app, '새 비밀번호 (12~128자)').set_value(PASSWORD)
        field(app, '비밀번호 확인').set_value(PASSWORD)
        button(app, '회원가입').click().run()
        self.assertTrue(app.success)
        field(app, '이메일').set_value('ui@example.com')
        field(app, '비밀번호').set_value(PASSWORD)
        button(app, '로그인').click().run()
        self.assertFalse(app.exception)
        token = app.session_state['auth_token']
        self.assertEqual(app.title[0].value, '환자 관리')
        app.session_state['sensitive_cached_payload'] = {'patient': 'fixture'}
        button(app, '로그아웃').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, 'HumbleNutri 로그인')
        with self.assertRaises(KeyError): app.session_state['sensitive_cached_payload']
        with self.assertRaises(AuthError): self.auth.user(token)

    def test_normal_member_cannot_open_admin_directly(self):
        self.auth.register('member@example.com', PASSWORD)
        app = AppTest.from_file(str(ROOT / 'Home.py')).run()
        app.session_state['auth_token'] = self.auth.login('member@example.com', PASSWORD)
        app.switch_page('pages/6_Admin.py').run()
        self.assertFalse(app.exception)
        self.assertIn('관리자 권한', app.error[0].value)

    def test_admin_page_lists_members_without_credential_fields(self):
        self.auth.register('member@example.com', PASSWORD)
        self.auth.bootstrap_admin('admin@example.com', PASSWORD)
        app = AppTest.from_file(str(ROOT / 'Home.py')).run()
        app.session_state['auth_token'] = self.auth.login('admin@example.com', PASSWORD)
        app.switch_page('pages/6_Admin.py').run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, '관리자 페이지')
        self.assertTrue(app.dataframe)
        self.assertNotIn('password_hash', app.dataframe[0].value.columns)
        self.assertEqual(len(app.selectbox[0].options), 1)

    def test_password_change_ui_logs_out_and_accepts_new_credentials(self):
        self.auth.register('member@example.com', PASSWORD)
        app = AppTest.from_file(str(ROOT / 'Home.py')).run()
        app.session_state['auth_token'] = self.auth.login('member@example.com', PASSWORD)
        app.switch_page('pages/5_Account.py').run()
        field(app, '현재 비밀번호').set_value(PASSWORD)
        field(app, '새 비밀번호 (12~128자)').set_value('New-UI-password-2026!')
        field(app, '새 비밀번호 확인').set_value('New-UI-password-2026!')
        button(app, '비밀번호 변경').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, 'HumbleNutri 로그인')
        self.assertTrue(app.success)
        field(app, '이메일').set_value('member@example.com')
        field(app, '비밀번호').set_value('New-UI-password-2026!')
        button(app, '로그인').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, '계정 · 비밀번호')

    def test_completion_ui_switch_and_new_session_persistence(self):
        self.auth.register('member@example.com', PASSWORD)
        token = self.auth.login('member@example.com', PASSWORD)
        store = PatientStore(self.path, session_token=token)
        a = store.save_patient('가상 A', DEFAULT_PROFILE)
        b = store.save_patient('가상 B', DEFAULT_PROFILE)
        script = '''import streamlit as st
from patient_store import PatientStore
from meal_completion import render_completion
render_completion(PatientStore(session_token=st.session_state['auth_token']), st.session_state['pid'])
'''
        app = AppTest.from_string(script)
        app.session_state['auth_token'], app.session_state['pid'] = token, a
        app.run()
        app.checkbox[0].check().run()
        self.assertTrue(app.checkbox[0].value)
        app.session_state['pid'] = b
        app.run()
        self.assertFalse(app.checkbox[0].value)
        app.session_state['pid'] = a
        app.run()
        self.assertTrue(app.checkbox[0].value)
        from datetime import timedelta
        original_day = app.date_input[0].value
        app.date_input[0].set_value(original_day - timedelta(days=1)).run()
        self.assertFalse(app.checkbox[0].value)
        app.date_input[0].set_value(original_day).run()
        self.assertTrue(app.checkbox[0].value)
        fresh = AppTest.from_string(script)
        fresh.session_state['auth_token'], fresh.session_state['pid'] = token, a
        fresh.run()
        self.assertFalse(fresh.exception)
        self.assertTrue(fresh.checkbox[0].value)
        fresh.checkbox[0].uncheck().run()
        app.run()
        self.assertFalse(app.checkbox[0].value)
