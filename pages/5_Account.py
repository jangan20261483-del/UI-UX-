import streamlit as st
import sqlite3
from app_ui import configure_page
from auth_store import AuthStore, AuthError
from auth_ui import clear_session

configure_page('계정 · 비밀번호', '🔐')
st.title('계정 · 비밀번호')
st.caption('비밀번호를 변경하면 모든 기기의 로그인 세션이 만료됩니다.')
with st.form('change_password', clear_on_submit=True):
    current = st.text_input('현재 비밀번호', type='password', max_chars=128)
    new = st.text_input('새 비밀번호 (12~128자)', type='password', max_chars=128)
    confirmation = st.text_input('새 비밀번호 확인', type='password', max_chars=128)
    submitted = st.form_submit_button('비밀번호 변경')
if submitted:
    try:
        if new != confirmation:
            raise AuthError('새 비밀번호 확인이 일치하지 않습니다.')
        AuthStore().change_password(st.session_state.get('auth_token'), current, new)
    except (AuthError, OSError, sqlite3.Error) as exc:
        st.error(str(exc) if isinstance(exc, AuthError) else '비밀번호를 변경하지 못했습니다.')
    else:
        clear_session()
        st.session_state['password_changed'] = True
        st.rerun()
st.subheader('비밀번호 재설정')
st.info('이메일 발송 환경이 연결되지 않아 비밀번호 분실 시 이메일 재설정은 아직 제공하지 않습니다.')
