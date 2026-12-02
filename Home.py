"""HumbleNutri local patient-centred healthy-meal platform."""
from datetime import datetime, timedelta, timezone
import sqlite3
import uuid
import streamlit as st

from app_ui import configure_page
from app_utils import MEAL_LABELS
from constraints import calc_bmi, get_ibw
from dashboard_ui import render_result, table
from korean_foods import NUTRIENTS, load_catalog, make_candidates, normalize_name, refresh_job_status, start_refresh_job
from meal_engine import generate_plans, select_diverse, load_demo_candidates, FEATURE_COLUMNS
from patient_store import PatientStore, PatientStoreError, DEFAULT_PROFILE, validate_profile
from profile_form import profile_fields, profile_summary
from public_food_api import API_LABELS, API_DOCS, PublicFoodAPIError

configure_page("환자 맞춤 건강식 관리", "🥗")
st.title("환자 맞춤 건강식 관리")
st.caption("HumbleNutri · 환자 조건부터 식단 변경, 영양 분석, 이력까지 한 곳에서")
st.warning("연구·시연용 도구입니다. 기존 계산식에 기반한 식단을 실제 환자에게 적용하기 전 담당 영양사가 원자료와 기준을 검토해야 합니다.")

catalog = load_catalog()
with st.expander("국내 음식 데이터와 API 연동 상태", expanded=False):
    st.caption("추천에는 검증된 로컬 캐시를 사용합니다. 아래 조회 시각은 서버 확인 시각이며, 실패해도 이전 수집 자료를 보존합니다.")
    st.caption("연결 확인은 API별 1회만 호출합니다. 증분 갱신은 누락·만료 자료만 처리하며 기존 음식과 추천은 계속 사용할 수 있습니다.")
    left, right, status_col = st.columns([1, 1, 1])
    with left:
        if st.button("API 연결 상태 확인 (빠름)"):
            start_refresh_job("check")
    with right:
        if st.button("필요한 데이터만 증분 갱신"):
            start_refresh_job("incremental")
    with status_col:
        if st.button("갱신 상태 새로고침"):
            pass
    job = refresh_job_status()
    if job["state"] == "running":
        total = max(1, int(job.get("total", 1)))
        st.progress(min(1.0, job.get("completed", 0) / total), text=f"처리 중: {API_LABELS.get(job.get('api'), '준비')} · {job.get('message', '')}")
    elif job["state"] == "failed":
        st.warning("갱신에 실패했습니다. 기존 국내 음식 캐시와 식단 추천은 그대로 유지됩니다.")
    elif job["state"] == "complete":
        st.success(job.get("message", "갱신 완료"))
    mode = '캐시 기반 실행 · 연결 확인/증분 갱신은 백그라운드 처리'
    st.caption('실행 상태: ' + mode)
    table(__import__("pandas").DataFrame([{
        "기관·자료": label,
        "상태": "성공" if catalog["statuses"].get(api, {}).get("ok") else "확인 필요",
        "수집 건수": catalog["statuses"].get(api, {}).get("count", 0),
        "자료 구분": "공개 예시" if catalog["statuses"].get(api, {}).get('sample') else (
            "공공데이터 캐시 (실시간 조회와 구분)" if catalog["statuses"].get(api, {}).get('count', 0) else "미수집"),
        "마지막 조회 (UTC)": catalog["statuses"].get(api, {}).get("checked_at", "미확인"),
        "결과": catalog["statuses"].get(api, {}).get("message", "조회 이력 없음"),
    } for api, label in API_LABELS.items()]))
    _, eligible = make_candidates(catalog["foods"])
    st.caption(f"통합 음식 {len(catalog['foods'])}건 · 필수 영양성분을 확인한 추천 후보 {len(eligible)}건")
    st.caption('음식 목록은 지정 검색어별 최대 2페이지를 수집한 범위입니다. 전체 포털 자료 수집을 뜻하지 않습니다. 농촌진흥청 상세 자료는 이 목록의 음식 코드별로 이어받습니다.')
    if catalog.get("recipe_sample"):
        st.info("식품안전나라 공개 샘플 5건은 키 인증 성공과 별개입니다. 미제공 영양성분을 보충하지 않고 추천에서 제외합니다.")
    for api, label in API_LABELS.items():
        st.markdown(f"[{label} 공식 명세]({API_DOCS[api]})")
    query = normalize_name(st.text_input("수집된 국내 음식 검색", max_chars=60))
    if query:
        matches = [food for food in catalog["foods"] if query in normalize_name(food["name"])][:20]
        if not matches:
            st.caption("로컬에 수집된 음식 중 일치하는 항목이 없습니다.")
        else:
            selection = st.selectbox("음식 상세", range(len(matches)), format_func=lambda index: (
                f"{matches[index]['name']} · {API_LABELS[matches[index]['source']]}"))
            food = matches[selection]
            st.caption(food["basis"])
            for key, label in NUTRIENTS.items():
                amount = food["nutrients"].get(key)
                if amount is not None:
                    st.text(f"{label} {amount:.2f}")
            for entries in food["ingredients"].values():
                for ingredient, amount in entries:
                    st.text(f"{ingredient} {amount}".strip())
            for step in food["directions"]:
                st.text(step)

try:
    store = PatientStore(session_token=st.session_state.get('auth_token'))
    patients = store.list_patients()
except (OSError, sqlite3.Error, PatientStoreError):
    store, patients = None, []
    st.warning("로컬 환자 저장소를 열 수 없습니다. 저장 없이 식단을 추천할 수 있습니다.")
names = {row["id"]: row["name"] for row in patients}
if st.session_state.get("active_patient_id", "") not in names:
    st.session_state["active_patient_id"] = ""

def clear_plan():
    st.session_state.pop("humblenutri_result", None)
    st.session_state.pop("replacement_target", None)
    st.session_state.pop("view_bundle", None)

patient_id = st.selectbox("저장된 환자 불러오기", [""] + list(names),
                          format_func=lambda value: names.get(value, "환자 저장 없이 추천"),
                          key="active_patient_id", on_change=clear_plan)
try:
    patient = store.get_patient(patient_id) if patient_id else None
except (PatientStoreError, OSError, sqlite3.Error):
    st.error("환자 정보를 불러오지 못했습니다. 환자 선택을 변경하거나 새로고침해 주세요.")
    st.stop()
st.page_link("pages/4_Patients.py", label="환자 등록 · 수정 · 이력 관리", icon="👤")
loaded = st.session_state.get("humblenutri_result", {})
historical = loaded.get("history_created_at") and loaded.get("patient_id") == patient_id
initial = loaded["input_profile"] if historical else patient["profile"] if patient else DEFAULT_PROFILE
if patient:
    with st.container(border=True):
        st.markdown(f"**{patient['name']}**")
        st.caption(profile_summary(initial))
        st.caption("알레르기: " + (", ".join(initial.get("allergies", [])) or "선택 없음"))
with st.expander("환자 조건과 추천 설정", expanded=not bool(loaded)):
    with st.form("patient_profile"):
        food_source = st.selectbox("추천 음식", ["국내 음식 포함", "기존 데모"])
        meal_style = st.selectbox("식단 구성", ["한국식 우선", "기존 구성"],
                                  help="확인된 국내 밥·국·주찬·부찬으로 구성하고, 자료가 부족하면 이유를 표시하고 기존 구성으로 대체합니다.")
        allow_foreign_fallback = st.checkbox(
            "한국식 구성이 불가능할 때 기존 구성(해외 내장 레시피 포함 가능)으로 대체 허용",
            value=True,
            help="해제하면 국내 공공데이터 한국식 조합이 불가능할 때 해외 내장 레시피를 섞지 않고 부족 사유만 안내합니다.",
        )
        profile = profile_fields(initial, prefix=f"recommend_{patient_id}_{patient['revision'] if patient else 0}_{loaded.get('history_id', '') if historical else ''}")
        submitted = st.form_submit_button("추천 식단 생성", type="primary")
if submitted:
    clear_plan()
    try:
        profile = validate_profile(profile)
        with st.spinner("식품 제외 조건과 영양 제한을 확인하고 있습니다…"):
            plans, constraints = generate_plans(
                profile["profile_id"], profile["sex"], profile["height_cm"], profile["weight_kg"], profile["age"],
                profile["after_surgery"], profile["activity"], profile["prediabetes"],
                profile["high_cholesterol"], profile["hypertension"],
                include_domestic=food_source == "국내 음식 포함", restrictions=profile,
                meal_style=meal_style, allow_foreign_fallback=allow_foreign_fallback)
        if plans.empty:
            st.error("현재 영양·알레르기·기피 조건을 모두 만족하는 식단이 없습니다. 제외 조건을 임의로 완화하지 않았습니다.")
            if plans.attrs.get('source_notice'):
                st.info(plans.attrs['source_notice'])
        else:
            selected, numbers = select_diverse(plans)
            result = {
                "plans": plans, "selected": selected, "constraints": constraints, "selected_numbers": numbers,
                "bmi": calc_bmi(profile["height_cm"], profile["weight_kg"]), "sex": profile["sex"],
                "height_cm": profile["height_cm"], "weight_kg": profile["weight_kg"], "age": profile["age"],
                "activity": profile["activity"], "patient_id": patient_id, "input_profile": profile,
                "source_notice": plans.attrs.get("source_notice", ""), "food_source": plans.attrs.get("source_used", "기존 데모"),
                "meal_style": plans.attrs.get("meal_style", "기존 구성"), "excluded_count": plans.attrs.get("excluded_count", 0),
                "allow_foreign_fallback": allow_foreign_fallback,
                "recipe_sample": catalog.get("recipe_sample", False), "history_id": uuid.uuid4().hex, "event_type": "새 추천",
            }
            st.session_state["humblenutri_result"] = result
            if patient_id:
                try:
                    store.save_history(patient_id, profile, result, result["history_id"])
                except (PatientStoreError, OSError, sqlite3.Error):
                    st.warning("식단은 생성했지만 이력을 저장하지 못했습니다. Excel로 보관한 뒤 로컬 저장소를 확인해 주세요.")
                else:
                    st.success("환자별 식단 이력을 이 컴퓨터에 저장했습니다.")
    except PatientStoreError as exc:
        st.error(str(exc))
    except FileNotFoundError:
        st.error("필요한 내장 추천 데이터 파일을 찾지 못했습니다.")
    except Exception:
        st.error("식단 생성 중 오류가 발생했습니다. 입력 조건과 원자료를 확인해 주세요.")

result = st.session_state.get("humblenutri_result")
if result:
    st.divider()
    if result.get("history_created_at"):
        moment = datetime.fromisoformat(result["history_created_at"]).astimezone(timezone(timedelta(hours=9)))
        st.info(f"{moment:%Y년 %m월 %d일 %H시 %M분}에 저장한 식단입니다. 추천 당시 조건으로 표시합니다.")
    st.caption("추천 당시 조건 · " + profile_summary(result["input_profile"]))
    left, middle, right, weight = st.columns(4)
    left.metric("체질량지수 (BMI)", f"{result['bmi']:.1f}")
    middle.metric("생성된 하루 식단", f"{len(result['selected_numbers'])}묶음")
    right.metric("선택된 음식", f"{len(result['selected'])}개")
    weight.metric("계산된 이상 체중 참고값", f"{get_ibw(result['sex'], result['height_cm'], result['weight_kg'], result['bmi']):.1f} kg")
    render_result(result, store)
