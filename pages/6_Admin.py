import streamlit as st
import sqlite3
import pandas as pd
from app_ui import configure_page
from auth_store import AuthStore, AuthError

configure_page('관리자', '🔧')
try:
    auth = AuthStore()
    token = st.session_state.get('auth_token')
    accounts, patients, audit = auth.admin_overview(token)
except (AuthError, OSError, sqlite3.Error) as exc:
    st.error(str(exc) if isinstance(exc, AuthError) else '관리자 자료를 불러오지 못했습니다.')
    st.stop()
st.title('관리자 페이지')
st.subheader('회원 현황')
st.dataframe(pd.DataFrame(accounts).rename(columns={'email': '이메일', 'role': '권한', 'active': '활성',
    'created_at': '가입 시각 (UTC)', 'patient_count': '환자 수'}).drop(columns=['id'], errors='ignore'), hide_index=True)
members = {row['id']: row for row in accounts if row['role'] == 'user'}
if members:
    with st.form('member_status'):
        member = st.selectbox('관리할 회원', list(members), format_func=lambda key: members[key]['email'])
        active = st.selectbox('계정 상태', [True, False], format_func=lambda value: '활성' if value else '사용 중지')
        confirmed = st.checkbox('선택한 회원의 계정 상태를 변경합니다.')
        submitted = st.form_submit_button('회원 상태 저장')
    if submitted:
        if not confirmed:
            st.error('상태 변경 확인란을 선택해 주세요.')
        else:
            try:
                auth.set_member_active(token, member, active)
            except (AuthError, OSError, sqlite3.Error) as exc:
                st.error(str(exc) if isinstance(exc, AuthError) else '회원 상태를 저장하지 못했습니다.')
            else:
                st.rerun()
st.subheader('전체 환자 · 식단 기록')
st.caption('소유자 미지정 환자는 기존 데이터입니다. 일반 회원에게 공개하거나 자동 할당하지 않습니다.')
frame = pd.DataFrame(patients)
if not frame.empty:
    frame['owner_email'] = frame['owner_email'].fillna('소유자 미지정 (기존 데이터)')
    st.dataframe(frame.drop(columns='id').rename(columns={'name': '환자', 'owner_email': '소유 회원',
        'updated_at': '수정 시각 (UTC)', 'history_count': '식단 이력 수'}), hide_index=True)
st.page_link('pages/4_Patients.py', label='환자 정보 · 식단 이력 열기')
with st.expander('관리자 변경 기록 (최근 100건)'):
    if audit:
        st.dataframe(pd.DataFrame(audit), hide_index=True)
    else:
        st.caption('아직 변경 기록이 없습니다.')
