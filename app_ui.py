"""Shared navy layout and Korean navigation."""

import streamlit as st


def configure_page(title, icon):
    st.set_page_config(page_title=f"HumbleNutri | {title}", page_icon=icon, layout="wide")
    # Apply the product theme before the authentication gate.  The gate stops an
    # unauthenticated page, so styles placed after it never reached the login UI.
    st.markdown("""
    <style>
    :root {
        --hn-background: #F5F7FB;
        --hn-primary: #304F72;
        --hn-accent: #A9C7DA;
        --hn-text: #24364B;
    }
    /* 앱 전체 배경 및 글자 */
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
        background-color: var(--hn-background);
        color: var(--hn-text);
    }
    [data-testid="stHeader"] { background-color: var(--hn-background); }
    /* 사이드바 */
    [data-testid="stSidebar"], [data-testid="stSidebarContent"] {
        background-color: #FFFFFF;
    }
    [data-testid="stSidebarNavLink"] {
        border-radius: 10px;
        border: 1px solid transparent;
    }
    [data-testid="stSidebarNavLink"]:hover {
        background-color: #EAF1F8;
        border-color: var(--hn-accent);
    }
    [data-testid="stSidebarNavLink"][aria-current="page"] {
        background-color: #EAF1F8;
        border-color: var(--hn-accent);
    }
    /* 제목 */
    h1, h2, h3, h4, h5, h6 { color: var(--hn-primary) !important; }
    /* 기본 버튼과 폼 제출/다운로드 버튼 */
    .stButton > button,
    .stDownloadButton > button,
    [data-testid="stFormSubmitButton"] button {
        background-color: var(--hn-primary) !important;
        color: #FFFFFF !important;
        border: 1px solid var(--hn-primary) !important;
        border-radius: 12px !important;
        transition: background-color .18s ease, border-color .18s ease;
    }
    .stButton > button:hover,
    .stDownloadButton > button:hover,
    [data-testid="stFormSubmitButton"] button:hover {
        background-color: #557A9D !important;
        color: #FFFFFF !important;
        border-color: var(--hn-accent) !important;
    }
    .stButton > button:focus-visible,
    .stDownloadButton > button:focus-visible,
    [data-testid="stFormSubmitButton"] button:focus-visible {
        outline: 2px solid var(--hn-accent);
        outline-offset: 2px;
    }
    /* 입력 영역과 카드 */
    [data-testid="stForm"],
    [data-testid="stVerticalBlockBorderWrapper"] {
        background-color: #FFFFFF;
        border: 1px solid var(--hn-accent);
        border-radius: 14px;
    }
    [data-testid="stNumberInput"] input,
    [data-testid="stTextInput"] input {
        border-radius: 8px;
    }
    [data-testid="stDataFrame"] {
        border: 1px solid #D6E2EE;
        border-radius: 10px;
        overflow: hidden;
    }
    </style>
    """, unsafe_allow_html=True)
    from auth_ui import require_login
    require_login()

    st.markdown('''<style>
    .block-container {max-width: 1280px; padding-top: 4rem; padding-bottom: 3rem;}
    [data-testid="stMetric"] {background: #FFFFFF; padding: 1rem; border-radius: 12px;}
    .stApp {font-family: "Pretendard", "Noto Sans KR", "Malgun Gothic", sans-serif;}
    h1 {font-size:2.1rem !important; letter-spacing:-.055em; font-weight:750 !important;}
    h2,h3 {letter-spacing:-.035em;}
    [data-testid="stSidebarContent"] {border-right:1px solid #E0E7EF;}
    [data-testid="stForm"] {padding:1.5rem; border:1px solid #DFE7EF; box-shadow:0 5px 22px #304F7208;}
    [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stMetric"] {border-color:#DFE7EF; box-shadow:0 3px 14px #304F7206;}
    [data-testid="stExpander"] {border-color:#DFE7EF; background:#FFFFFF; border-radius:12px;}
    [data-testid="stTabs"] [role="tablist"] {gap:.5rem; border-bottom:1px solid #D6E2EE;}
    [data-testid="stTabs"] [aria-selected="true"] {color:#304F72; font-weight:700;}
    .hn-meal-heading {padding:1.1rem 1.2rem; margin:1rem 0; border-radius:14px; background:#304F72; color:#FFF;}
    .hn-meal-heading b {font-size:1.3rem; display:block; letter-spacing:-.025em;}
    .hn-meal-heading span {display:block; margin-top:.4rem; color:#DCE8F1; font-size:.85rem;}
    .hn-source-summary {padding:.85rem 1.1rem; background:#EAF1F8; color:#304F72; border:1px solid #D6E2EE; border-radius:12px; margin:.6rem 0 1rem; font-size:.9rem;}
    .hn-table {overflow-x:auto; margin:1rem 0; border:1px solid #D6E2EE; border-radius:12px; background:#FFF;}
    .hn-table table {width:100%; border-collapse:collapse; font-size:.87rem;}
    .hn-table th {background:#EAF1F8; color:#304F72; text-align:left; white-space:nowrap;}
    .hn-table th,.hn-table td {padding:.75rem; border:0; border-bottom:1px solid #EAF1F8;}
    .hn-nutrient {background:#FFF; padding:1.15rem; border:1px solid #D6E2EE; border-radius:14px; margin-bottom:1rem;}
    .hn-nutrient strong {display:block; font-size:1.6rem; color:#304F72; margin:.5rem 0;}
    .hn-nutrient small {font-size:.85rem; font-weight:400;}
    .hn-range {font-size:.82rem; color:#596B7D;}
    .hn-meter {height:7px; background:#EAF1F8; border-radius:9px; margin:.7rem 0; overflow:hidden;}
    .hn-meter span {height:100%; display:block; border-radius:9px;}
    .hn-bar-row {display:grid; grid-template-columns:4rem minmax(40px,1fr) 7rem; align-items:center; gap:1rem; margin:.9rem 0;}
    .hn-bar-track {height:18px; border-radius:6px; background:#EAF1F8; overflow:hidden;}
    .hn-bar-track span {display:block; height:100%; background:#304F72; border-radius:6px;}
    .hn-bars {background:#FFF; border-radius:14px; padding:1rem 1.25rem; border:1px solid #D6E2EE;}
    [data-testid="stTabs"] [role="tab"] {font-size:1rem; padding:.75rem;}
    [data-testid="stFileUploaderDropzoneInstructions"] > * {display:none;}
    [data-testid="stFileUploaderDropzoneInstructions"]::after {content:"Excel 파일 · 최대 20MB"; font-size:.9rem;}
    [data-testid="stFileUploaderDropzone"] button {font-size:0 !important;}
    [data-testid="stFileUploaderDropzone"] button > * {display:none;}
    [data-testid="stFileUploaderDropzone"] button::after {content:"파일 선택"; font-size:1rem;}
    @media (max-width: 640px) {
        .block-container {padding: 4rem 1rem 2rem;}
        h1 {font-size: 1.65rem !important; overflow-wrap: anywhere;}
        [data-testid="stHorizontalBlock"] {flex-wrap: wrap;}
        [data-testid="stColumn"] {width: 100% !important; flex: 1 1 100% !important; min-width: 0 !important;}
        [data-testid="stMetric"] {padding: 0.75rem;}
        button {min-height: 44px;}
        [data-testid="stForm"] {padding:1rem;}
        [data-testid="stTabs"] [role="tablist"] {overflow-x:auto; flex-wrap:nowrap;}
        [data-testid="stTabs"] [role="tab"] {white-space:nowrap; font-size:.88rem; padding:.65rem;}
        .hn-bar-row {grid-template-columns:3rem minmax(30px,1fr) 6rem; gap:.5rem;}
    }
    </style>''', unsafe_allow_html=True)
    with st.sidebar:
        st.title("HumbleNutri")
        st.caption("영양사 식단 관리")
        st.page_link("Home.py", label="식단 추천", icon="🥗")
        st.page_link("pages/4_Patients.py", label="환자 관리 · 식단 이력", icon="👤")
        st.page_link("pages/1_Get_Meal_Plan_Info.py", label="식단 분석", icon="📊")
        st.page_link("pages/2_Get_Recipe_Info.py", label="레시피 상세", icon="🍲")
        st.page_link("pages/3_About.py", label="이용 안내", icon="ℹ️")
        st.caption("환자 정보는 이 컴퓨터에 저장됩니다.")


def select_plan_data():
    from app_utils import PlanFileError, read_plan_workbook
    current = st.session_state.get("humblenutri_result")
    options = ["현재 식단", "Excel 파일"] if current else ["Excel 파일"]
    # A newly generated/loaded plan must not inherit a prior page's Excel-only choice.
    # Keep an existing choice for the same plan, while making the current plan the default.
    source_key = f"analysis_source_{current.get('history_id', 'upload') if current else 'upload'}"
    # A cleared/revoked patient plan can leave an old radio value in the Streamlit session.
    # Reset only this internal selector before the widget is created so it never has a value
    # that is absent from the currently allowed data sources.
    for key in list(st.session_state):
        if key.startswith('analysis_source_') and st.session_state.get(key) not in options:
            st.session_state.pop(key, None)
    selected = st.radio("분석 자료", options, horizontal=True, key=source_key)
    if selected == "현재 식단":
        return current["selected"].copy(), current["constraints"].copy()
    uploaded = st.file_uploader("식단 Excel 파일 선택", type=["xlsx"], accept_multiple_files=False,
                                max_upload_size=20)
    if uploaded is None:
        st.info("식단 추천에서 생성하거나 환자 이력에서 불러온 식단을 사용할 수 있습니다.")
        st.stop()
    try:
        return read_plan_workbook(uploaded)
    except PlanFileError as exc:
        st.error(str(exc))
        st.stop()
