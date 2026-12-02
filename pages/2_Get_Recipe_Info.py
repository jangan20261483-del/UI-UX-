import pandas as pd
import streamlit as st
from app_ui import configure_page, select_plan_data
from app_utils import MEAL_LABELS, bundle_label, sorted_bundle_numbers, PlanFileError
from dashboard_ui import table, bars
from localization import translate, ingredient_lines, directions_ko, literal
from nutrition_analysis import NUTRIENTS, totals

configure_page("레시피 상세", "🍲")
st.title("레시피 상세")
st.caption("음식명·재료·조리법은 한국어 표시용 데이터로 보여 주며, 계산에는 원본을 사용합니다.")
plans, constraints = select_plan_data()
numbers = sorted_bundle_numbers(plans)
with st.form("recipe_select"):
    number = st.selectbox("식사 묶음", numbers, format_func=bundle_label)
    # Keep all actual roles available for both the original and Korean layout.
    roles = list(dict.fromkeys(plans["meal_type"]))
    role = st.selectbox("레시피", roles, format_func=lambda value: MEAL_LABELS.get(value,value))
    submitted = st.form_submit_button("레시피 보기", type="primary")
if not submitted:
    st.info("식사 묶음과 레시피를 선택한 뒤 레시피 보기를 눌러 주세요.")
    st.stop()
selected = plans[(plans["meal_num"] == number) & (plans["meal_type"] == role)]
if selected.empty:
    st.warning("선택한 식사 묶음에 해당 레시피가 없습니다.")
    st.stop()
row = selected.iloc[0]
st.header(translate(row["title"]))
st.caption(f"출처: {row.get('data_source') or '기존 해외 내장 레시피'}")
weight = f"{row['servingSize [g]']:g} g" if pd.notna(row["servingSize [g]"]) else "자료 없음"
duration = f"{row['duration']:g}분" if row.get("duration_known",True) and pd.notna(row["duration"]) else "자료 없음"
st.caption(f"1회 제공량 {weight} · 원 레시피 {row['servingsPerRecipe']}인분 · 조리 시간 {duration}")
left,right=st.columns(2)
with left:
    st.subheader("재료")
    lines = ingredient_lines(row["ingredients"])
    if not lines:
        st.info("원자료에 재료가 제공되지 않았습니다.")
    for line in lines:
        st.write("• "+line)
with right:
    st.subheader("조리법")
    steps = directions_ko(row["directions"])
    if not steps:
        st.info("원자료에 조리법이 제공되지 않았습니다. 공식 조리법을 임의로 생성하지 않았습니다.")
    for index,step in enumerate(steps,1):
        st.write(f"{index}. {step}")
st.caption("자동 번역은 표시용이며 재료 용량과 영양 수치는 원본을 유지합니다. 원문이 불완전한 재료는 미상으로 표시합니다.")
with st.expander("원본 데이터 대조"):
    st.write(row["title"])
    st.write(row["ingredients"])
    for step in literal(row["directions"],list):
        st.write(step)
try:
    values=totals(selected)
    table(pd.DataFrame([{"영양소":label,"함량":values[column],"단위":unit} for column,(label,unit,_,_) in NUTRIENTS.items()]))
except PlanFileError as exc:
    st.error(str(exc))
