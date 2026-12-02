"""Streamlit authentication gate shared by every application page."""
import sqlite3
import streamlit as st

from auth_store import AuthStore, AuthError


def clear_session(token=None):
    # Clear patient snapshots, uploads, widget values and cached download payloads on account changes.
    st.session_state.clear()
    if token:
        st.session_state['auth_token'] = token


def require_login():
    try:
        auth = AuthStore()
        auth.ensure_demo_accounts()
        token = st.session_state.get('auth_token')
        if token:
            try:
                user = auth.user(token)
            except AuthError:
                clear_session()
                st.info('로그인이 만료되었습니다. 다시 로그인해 주세요.')
            else:
                # Recheck authorization before rendering any in-memory patient snapshot.
                cached = st.session_state.get('humblenutri_result', {})
                if cached.get('patient_id'):
                    from patient_store import PatientStore, PatientStoreError
                    try:
                        PatientStore(session_token=token).get_patient(cached['patient_id'])
                    except PatientStoreError:
                        st.session_state.pop('humblenutri_result', None)
                        st.session_state.pop('replacement_target', None)
                with st.sidebar:
                    st.caption(user['email'] + (' · 관리자' if user['role'] == 'admin' else ' · 회원'))
                    st.page_link('pages/5_Account.py', label='계정 · 비밀번호')
                    if user['role'] == 'admin':
                        st.page_link('pages/6_Admin.py', label='관리자 페이지')
                    if st.button('로그아웃', key='auth_logout'):
                        auth.logout(token)
                        clear_session()
                        st.rerun()
                return user
        st.title('HumbleNutri 로그인')
        if st.session_state.pop('password_changed', False):
            st.success('비밀번호를 변경했습니다. 새 비밀번호로 로그인해 주세요.')
        login, signup = st.tabs(['로그인', '회원가입'])
        with login:
            st.info('교수님 시연 계정 · 일반: demo.user@humblenutri.local / HumbleNutriDemo2026! · 관리자: demo.admin@humblenutri.local / HumbleNutriAdmin2026!')
            with st.form('auth_login', clear_on_submit=True):
                email = st.text_input('이메일', max_chars=254)
                password = st.text_input('비밀번호', type='password', max_chars=128)
                submitted = st.form_submit_button('로그인', type='primary')
            if submitted:
                try:
                    token = auth.login(email, password)
                except AuthError as exc:
                    st.error(str(exc))
                else:
                    clear_session(token)
                    st.rerun()
            st.caption('비밀번호 재설정 이메일은 발송 환경 연결 전까지 지원하지 않습니다.')
        with signup:
            with st.form('auth_signup', clear_on_submit=True):
                email = st.text_input('가입 이메일', max_chars=254)
                password = st.text_input('새 비밀번호 (12~128자)', type='password', max_chars=128)
                confirmation = st.text_input('비밀번호 확인', type='password', max_chars=128)
                submitted = st.form_submit_button('회원가입')
            if submitted:
                try:
                    if password != confirmation:
                        raise AuthError('비밀번호 확인이 일치하지 않습니다.')
                    auth.register(email, password)
                except AuthError as exc:
                    st.error(str(exc))
                else:
                    st.success('가입했습니다. 로그인해 주세요.')
    except (OSError, sqlite3.Error):
        st.error('계정 저장소를 열 수 없습니다. 관리자에게 문의해 주세요.')
    st.stop()
