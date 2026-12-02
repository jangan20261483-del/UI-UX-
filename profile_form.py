"""Shared patient input fields for editing and meal recommendation."""

import streamlit as st
import re
from food_filters import ALLERGENS
from patient_store import ACTIVITY_LEVELS, DEFAULT_PROFILE, PROFILE_IDS


def profile_summary(profile):
    activity = next(label for label, value in ACTIVITY_LEVELS.items() if value == profile["activity"])
    conditions = [label for name, label in (
        ("after_surgery", "수술 후 회복"), ("prediabetes", "당뇨 전단계"),
        ("high_cholesterol", "고콜레스테롤"), ("hypertension", "고혈압"),
    ) if profile[name]]
    return (
        f"{'여성' if profile['sex'] == 'Female' else '남성'} · {profile['age']}세 · "
        f"{profile['height_cm']:g} cm · {profile['weight_kg']:g} kg · {activity} · "
        f"건강 조건: {', '.join(conditions) if conditions else '선택 없음'}"
    )


def profile_fields(profile=None, *, prefix="profile"):
    profile = {**DEFAULT_PROFILE, **(profile or {})}
    first, second, third = st.columns(3)
    values = {}
    with first:
        gender = st.selectbox("계산 모델의 성별 기준", ["여성", "남성"],
                              index=int(profile["sex"] == "Male"), key=f"{prefix}_sex")
        values["sex"] = "Male" if gender == "남성" else "Female"
        values["height_cm"] = st.number_input("키 (cm)", 120.0, 230.0, float(profile["height_cm"]), 0.5, key=f"{prefix}_height")
        values["weight_kg"] = st.number_input("체중 (kg)", 30.0, 300.0, float(profile["weight_kg"]), 0.5, key=f"{prefix}_weight")
    with second:
        values["age"] = st.number_input("나이", 18, 100, int(profile["age"]), key=f"{prefix}_age")
        activity = st.selectbox("활동 수준", list(ACTIVITY_LEVELS),
                                index=list(ACTIVITY_LEVELS.values()).index(profile["activity"]), key=f"{prefix}_activity")
        values["activity"] = ACTIVITY_LEVELS[activity]
        values["profile_id"] = st.selectbox("추천 선호 데모 프로필", PROFILE_IDS,
                                           index=PROFILE_IDS.index(profile["profile_id"]),
                                           format_func=lambda value: f"데모 프로필 {PROFILE_IDS.index(value) + 1}",
                                           key=f"{prefix}_preference")
    with third:
        for field, label in (("after_surgery", "수술 후 회복 단계"), ("prediabetes", "당뇨 전단계"),
                             ("high_cholesterol", "고콜레스테롤"), ("hypertension", "고혈압")):
            answer = st.selectbox(label, ["아니요", "예"], index=int(profile[field]), key=f"{prefix}_{field}")
            values[field] = answer == "예"
    st.markdown("**알레르기와 식품 제외 조건**")
    st.caption('현재 계산 모델은 당뇨 전단계·고혈압·고콜레스테롤·수술 후 회복 조건을 지원합니다. 진단된 당뇨, 신장질환의 단계·투석 여부 등 별도 처방은 구현되어 있지 않으므로 전문가 확인이 필요합니다.')
    values["allergies"] = st.multiselect("알레르기 (의학적 제외 조건)", list(ALLERGENS),
                                          default=profile.get("allergies", []), key=f"{prefix}_allergies",
                                          placeholder="해당하는 알레르기를 선택하세요", select_all=False)
    first, second = st.columns(2)
    with first:
        excluded = st.text_area("직접 제외할 식재료", value=", ".join(profile.get("excluded_ingredients", [])),
                                placeholder="예: 고수, 돼지고기", key=f"{prefix}_excluded", max_chars=2400)
    with second:
        disliked = st.text_area("기피 음식·식재료 (기호 조건)", value=", ".join(profile.get("disliked_foods", [])),
                                placeholder="예: 버섯, 가지", key=f"{prefix}_disliked", max_chars=2400)
    values["excluded_ingredients"] = [value.strip() for value in re.split(r"[,\n]", excluded) if value.strip()]
    values["disliked_foods"] = [value.strip() for value in re.split(r"[,\n]", disliked) if value.strip()]
    st.caption("쉼표나 줄바꿈으로 구분합니다. 알레르기 설정 시 성분이 불명확한 음식도 제외합니다. 제품 표시와 교차접촉 여부는 별도 확인이 필요합니다.")
    return values
