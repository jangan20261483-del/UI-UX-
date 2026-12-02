import streamlit as st
from app_ui import configure_page, select_plan_data
from app_utils import bundle_label, sorted_bundle_numbers, PlanFileError
from dashboard_ui import table, nutrition_dashboard, bars
from meal_export import plan_display
from nutrition_analysis import NUTRIENTS, meal_comparison

configure_page("식단 분석", "📊")
st.title("식단 분석")
st.caption("현재 식단이나 기존 Excel 파일의 실제 영양성분을 분석합니다.")
plans, constraints = select_plan_data()
numbers = sorted_bundle_numbers(plans)
with st.form("bundle_select"):
    number = st.selectbox("분석할 식사 묶음", numbers, format_func=bundle_label)
    submitted = st.form_submit_button("분석 보기", type="primary")
if not submitted:
    st.info("식사 묶음을 선택한 뒤 분석 보기를 눌러 주세요.")
    st.stop()
bundle = plans[plans["meal_num"] == number]
try:
    nutrition_dashboard(bundle, constraints)
    nutrient = st.selectbox("식사별 비교 영양소", list(NUTRIENTS), format_func=lambda value: NUTRIENTS[value][0])
    meals = meal_comparison(bundle)
    bars(meals.index.tolist(), meals[nutrient].tolist(), NUTRIENTS[nutrient][1])
    st.subheader("레시피별 영양 정보")
    table(plan_display(bundle))
except PlanFileError as exc:
    st.error(str(exc))
