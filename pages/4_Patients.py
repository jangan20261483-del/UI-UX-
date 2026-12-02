"""Local patient management and recommendation history."""

from datetime import datetime, timedelta, timezone
import sqlite3
import pandas as pd

import streamlit as st

from app_ui import configure_page
from patient_store import PatientStore, PatientStoreError, DEFAULT_PROFILE
from profile_form import profile_fields
from dashboard_ui import table
from nutrition_analysis import NUTRIENTS, totals, week_frame


configure_page("환자 관리 · 식단 이력", "👤")
st.title("환자 관리")
st.caption("환자 정보와 식단 이력은 이 컴퓨터의 로컬 데이터베이스에 저장됩니다.")
try:
    store = PatientStore(session_token=st.session_state.get('auth_token'))
    patients = store.list_patients()
except (OSError, sqlite3.Error, PatientStoreError):
    st.error("로컬 저장소를 열 수 없습니다. 저장 폴더의 접근 권한을 확인해 주세요.")
    st.stop()
names = {row["id"]: row["name"] for row in patients}
if "manage_next_id" in st.session_state:
    st.session_state["managed_patient_id"] = st.session_state.pop("manage_next_id")
elif "managed_patient_id" not in st.session_state:
    st.session_state["managed_patient_id"] = st.session_state.get("humblenutri_result", {}).get("patient_id", "")
if st.session_state.get("managed_patient_id", "") not in names:
    st.session_state["managed_patient_id"] = ""
if "patient_message" in st.session_state:
    st.success(st.session_state.pop("patient_message"))
patient_id = st.selectbox("환자 선택", [""] + list(names),
                          format_func=lambda value: names.get(value, "새 환자 등록"),
                          key="managed_patient_id")
try:
    patient = store.get_patient(patient_id) if patient_id else None
except (PatientStoreError, OSError, sqlite3.Error):
    st.error("환자 정보를 읽지 못했습니다. 목록을 새로고침해 주세요.")
    st.stop()
revision = patient["revision"] if patient else 0
with st.form("patient_editor"):
    name = st.text_input("이름 또는 관리용 별칭", value=patient["name"] if patient else "",
                         max_chars=80, key=f"name_{patient_id}_{revision}")
    profile = profile_fields(patient["profile"] if patient else DEFAULT_PROFILE,
                              prefix=f"edit_{patient_id}_{revision}")
    save = st.form_submit_button("환자 정보 수정" if patient else "환자 등록", type="primary")
if save:
    try:
        saved_id = store.save_patient(name, profile, patient_id=patient_id or None, revision=revision)
    except PatientStoreError as exc:
        st.error(str(exc))
    except (OSError, sqlite3.Error):
        st.error("환자 정보를 저장하지 못했습니다. 로컬 저장소를 확인해 주세요.")
    else:
        st.session_state["manage_next_id"] = saved_id
        st.session_state["patient_message"] = "환자 정보를 저장했습니다."
        st.rerun()

if patient:
    from meal_completion import render_completion
    render_completion(store, patient_id)
    if st.button("이 환자로 식단 추천", type="primary"):
        st.session_state["active_patient_id"] = patient_id
        st.session_state.pop("humblenutri_result", None)
        st.switch_page("Home.py")

    st.subheader("식단 추천 이력")
    try:
        history = store.list_history(patient_id)
    except (PatientStoreError, OSError, sqlite3.Error):
        st.error("식단 이력을 읽지 못했습니다. 로컬 저장소를 확인해 주세요.")
        history = []
    if history:
        labels = {
            row["id"]: datetime.fromisoformat(row["created_at"]).astimezone(
                timezone(timedelta(hours=9))).strftime("%Y년 %m월 %d일 %H시 %M분 %S초") + " · " + (row.get("event_type") or "추천")
            for row in history
        }
        history_id = st.selectbox("저장된 식단", list(labels), format_func=labels.get)
        st.caption(f"이 환자의 추천 이력 {len(history)}건 · 한국 시간")
        if st.button("선택한 식단 불러오기"):
            try:
                result = store.get_history(patient_id, history_id)
            except PatientStoreError as exc:
                st.error(str(exc))
            except (OSError, sqlite3.Error):
                st.error("식단 이력을 읽지 못했습니다. 로컬 저장소를 확인해 주세요.")
            else:
                st.session_state["active_patient_id"] = patient_id
                st.session_state["humblenutri_result"] = result
                st.session_state.pop("view_bundle", None)
                st.session_state.pop("replacement_target", None)
                st.switch_page("Home.py")
        if len(history) >= 2:
            with st.expander("과거 식단과 현재 식단 비교"):
                before_id = st.selectbox("이전 식단", list(labels), index=1, format_func=labels.get)
                after_id = st.selectbox("비교할 식단", list(labels), index=0, format_func=labels.get)
                try:
                    before = store.get_history(patient_id, before_id)
                    after = store.get_history(patient_id, after_id)
                    before_values = totals(week_frame(before)) / 7
                    after_values = totals(week_frame(after)) / 7
                    table(pd.DataFrame([{"영양소": label, "단위": unit, "이전 일평균": before_values[column],
                                         "비교 일평균": after_values[column], "차이": after_values[column] - before_values[column]}
                                        for column, (label, unit, _, _) in NUTRIENTS.items()]))
                    st.caption("각 이력의 실제 7일 편성을 기준으로 계산한 일평균입니다. 입력 조건이 달랐을 수 있으므로 증감 자체를 건강 개선으로 해석하지 않습니다.")
                except (PatientStoreError, ValueError, OSError, sqlite3.Error):
                    st.error("저장된 식단의 비교 자료를 읽지 못했습니다.")
    else:
        st.info("이 환자로 식단을 생성하면 추천 당시 조건과 결과가 자동으로 저장됩니다.")

    from intake_store import render_intake
    try:
        render_intake(store, patient_id, history, table)
    except (PatientStoreError, OSError, sqlite3.Error, ValueError) as exc:
        st.error(str(exc) if isinstance(exc, PatientStoreError) else "섭취 기록을 읽거나 저장하지 못했습니다. 이전 기록은 유지됩니다.")

    with st.expander("환자 삭제"):
        confirm = st.checkbox("이 환자의 정보와 모든 식단 이력을 삭제합니다.",
                              key=f"delete_{patient_id}_{revision}")
        if st.button("환자 및 식단 이력 삭제", disabled=not confirm):
            try:
                store.delete_patient(patient_id, revision)
            except PatientStoreError as exc:
                st.error(str(exc))
            except (OSError, sqlite3.Error):
                st.error("삭제하지 못했습니다. 로컬 저장소를 확인해 주세요.")
            else:
                if (st.session_state.get("active_patient_id") == patient_id
                        or st.session_state.get("humblenutri_result", {}).get("patient_id") == patient_id):
                    st.session_state["active_patient_id"] = ""
                    st.session_state.pop("humblenutri_result", None)
                st.session_state["manage_next_id"] = ""
                st.session_state["patient_message"] = "환자 정보와 식단 이력을 삭제했습니다."
                st.rerun()
