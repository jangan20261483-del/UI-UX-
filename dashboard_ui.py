"""Korean dashboard and meal cards, with no external requests."""
import html
import sqlite3
import pandas as pd
import streamlit as st

from app_utils import MEAL_LABELS, bundle_label
from localization import translate, ingredient_lines, directions_ko
from meal_changes import alternatives, replace_food
from meal_export import export_workbook, plan_display
from nutrition_analysis import analyze, totals, NUTRIENTS, DAYS, meal_period, meal_comparison, week_assignment, week_frame, explain_bundle, explain_food
from patient_store import PatientStoreError


def table(frame):
    st.markdown('<div class="hn-table">' + frame.to_html(index=False, escape=True, na_rep="자료 없음", float_format=lambda value: f"{value:,.1f}") + '</div>', unsafe_allow_html=True)


def nutrition_dashboard(frame, constraints, *, multiplier=1, key="nutrition"):
    summary = analyze(frame, constraints, multiplier)
    columns = st.columns(4)
    for i, row in enumerate(summary.to_dict("records")):
        low, high = row["최소 기준"], row["최대 기준"]
        range_text = f"{low:.1f}~{high:.1f}" if pd.notna(low) and pd.notna(high) else (
            f"{low:.1f} 이상" if pd.notna(low) else f"{high:.1f} 이하")
        color = "#427762" if row["상태"] == "정상 범위" else "#A66B21" if row["상태"] == "최소 기준 미달" else "#AD4956"
        with columns[i % 4]:
            st.markdown(f'''<div class="hn-nutrient"><div>{row['영양소']}</div><strong>{row['실제 함량']:,.1f} <small>{row['단위']}</small></strong>
                <div class="hn-range">기준 {range_text} {row['단위']}</div><div class="hn-meter"><span style="width:{min(row['기준 대비 (%)'],100):.2f}%;background:{color}"></span></div>
                <div style="color:{color}">{row['상태']} · {row['기준 대비 (%)']:.1f}%</div></div>''', unsafe_allow_html=True)
    st.caption("진행률은 상한이 있는 영양소는 상한, 식이섬유는 최소 기준 대비입니다. 범위 판정은 반올림 전 실제 수치로 계산합니다.")
    with st.expander("영양성분 수치 전체 보기"):
        table(summary.drop(columns="column"))


def bars(labels, values, unit):
    maximum = max(values) if values else 0
    rows = []
    for label, value in zip(labels, values):
        width = value / maximum * 100 if maximum else 0
        rows.append(f'<div class="hn-bar-row"><b>{html.escape(str(label))}</b><div class="hn-bar-track"><span style="width:{width:.2f}%"></span></div><span>{value:,.1f} {unit}</span></div>')
    st.markdown('<div class="hn-bars">' + ''.join(rows) + '</div>', unsafe_allow_html=True)


def comparison_dashboard(result, bundle):
    column = st.selectbox("식사·요일별 비교 영양소", list(NUTRIENTS),
                           format_func=lambda value: f"{NUTRIENTS[value][0]} ({NUTRIENTS[value][1]})")
    st.markdown("**아침·점심·저녁 비교**")
    meals = meal_comparison(bundle)
    bars(meals.index.tolist(), meals[column].tolist(), NUTRIENTS[column][1])
    st.markdown("**일주일 요일별 비교**")
    values = [float(totals(result["selected"][result["selected"]["meal_num"] == number])[column])
              for number in week_assignment(result)]
    bars(DAYS, values, NUTRIENTS[column][1])
    st.caption("주간 분석은 아래 7일 편성에 포함된 실제 식단 합계입니다. 동일 묶음을 배치한 날도 실제 섭취 계획으로 합산합니다.")
    table(pd.DataFrame({"요일": DAYS, "식단": [bundle_label(value) for value in week_assignment(result)]}))
    with st.expander("일별 제한 충족 여부·주간 일평균"):
        from nutrition_analysis import weekly_summary
        daily, average = weekly_summary(result)
        daily['식단'] = daily['식단'].map(bundle_label)
        table(daily.rename(columns={col: f'{label} ({unit})' for col, (label, unit, _, _) in NUTRIENTS.items()}))
        table(average.drop(columns='column').rename(columns={'실제 함량': '일평균 함량'}))
        st.caption('주간 평균이 정상이어도 특정 요일의 기준 미달·초과를 별도로 확인합니다.')


def render_alternatives(result, row_index, store):
    st.markdown("**대체 음식 선택**")
    options = alternatives(result, row_index)
    valid = [item for item in options if item["allowed"]]
    st.caption(f"대체 후보 {len(options)}개 · 모든 조건을 통과한 음식 {len(valid)}개")
    if not options:
        st.info("같은 식사 역할에 사용할 다른 음식의 검증된 자료가 없습니다.")
        return
    selected = st.selectbox("대체 음식", range(len(options)), key=f"replacement_{row_index}",
                            format_func=lambda i: f"{translate(options[i]['title'])} · {'선택 가능' if options[i]['allowed'] else '선택 불가'}")
    candidate = options[selected]
    if candidate["reasons"]:
        for reason in candidate["reasons"]:
            st.warning(reason)
    table(pd.DataFrame([{"음식": translate(candidate["title"]), "출처": candidate["row"]["data_source"],
                         **{f"{label} ({unit})": candidate["row"][column]
                            for column, (label, unit, _, _) in NUTRIENTS.items()}}]))
    current = result['selected'].loc[row_index]
    day = result['selected'][result['selected'].meal_num == current.meal_num]
    before = totals(day)
    after = before - current[list(NUTRIENTS)].astype(float) + pd.Series(candidate['row'])[list(NUTRIENTS)].astype(float)
    st.caption('음식 교체 전후 영양소 비교 · 선택한 하루 식단의 합계입니다.')
    table(pd.DataFrame([{'영양소': label, '단위': unit, '변경 전': before[column],
                         '변경 후': after[column], '차이': after[column] - before[column]}
                        for column, (label, unit, _, _) in NUTRIENTS.items()]))
    if not valid:
        st.info("현재 식단의 나머지 음식을 유지하면서 영양 제한·알레르기·기피·반복 조건을 모두 충족하는 대체 음식이 없습니다.")
    if st.button("이 음식으로 변경", key=f"apply_{row_index}", disabled=not candidate["allowed"], type="primary"):
        try:
            changed = replace_food(result, row_index, candidate["title"])
            if changed.get("patient_id"):
                if store is None:
                    raise PatientStoreError("환자 저장소를 사용할 수 없습니다.")
                store.save_history(changed["patient_id"], changed["input_profile"], changed, changed["history_id"])
        except (ValueError, PatientStoreError, OSError, sqlite3.Error):
            st.error("음식 변경 또는 이력 저장을 완료하지 못했습니다. 기존 식단을 유지했습니다.")
        else:
            st.session_state["humblenutri_result"] = changed
            st.session_state["meal_message"] = "음식을 변경하고 전체 식단의 영양성분을 다시 검증했습니다." + (" 환자 이력에 저장했습니다." if changed.get("patient_id") else "")
            st.session_state.pop("replacement_target", None)
            st.rerun()


def meal_cards(result, bundle, store):
    profile = result.get("input_profile", {})
    if profile.get("allergies"):
        st.warning("알레르기 제외 조건이 적용되었습니다. 표기 재료 검사만으로 안전을 보증할 수 없으며 제품 표시·교차접촉 정보는 별도 확인이 필요합니다.")
    for column, period in zip(st.columns(3), ["아침", "점심", "저녁"]):
        with column:
            meal = bundle[bundle["meal_type"].map(meal_period) == period]
            st.markdown(f'<div class="hn-meal-heading"><b>{period}</b><span>{len(meal)}가지 음식 · '
                        f'{meal["calories [cal]"].sum():,.1f} kcal · 단백질 {meal["protein [g]"].sum():.1f} g</span></div>', unsafe_allow_html=True)
            for index, row in meal.iterrows():
                with st.container(border=True):
                    st.caption(MEAL_LABELS.get(row["meal_type"], row["meal_type"]))
                    st.markdown(f"**{translate(row['title'])}**")
                    st.write(f"{float(row['calories [cal]']):.1f} kcal · 단백질 {float(row['protein [g]']):.1f} g")
                    st.caption(f"출처: {row.get('data_source') or '기존 해외 내장 레시피'}")
                    if pd.notna(row.get("servingSize [g]")):
                        st.caption(f"계산 기준 중량 {row['servingSize [g]']:g} g")
                    if row.get("serving_basis") and pd.notna(row.get("serving_basis")):
                        st.caption(f"원자료 기준: {row['serving_basis']}")
                    with st.expander("재료·조리법·추천 근거"):
                        st.markdown("**재료 · 원본 용량 유지**")
                        lines = ingredient_lines(row["ingredients"])
                        if not lines:
                            st.info("원자료에 재료가 제공되지 않았습니다.")
                        for line in lines:
                            st.write("• " + line)
                        st.markdown("**조리법**")
                        if not directions_ko(row['directions']):
                            st.info('원자료에 조리법이 제공되지 않았습니다. 공식 조리법을 임의로 생성하지 않았습니다.')
                        for i, step in enumerate(directions_ko(row["directions"]), 1):
                            st.write(f"{i}. {step}")
                        st.markdown("**음식별 추천 근거**")
                        for reason in explain_food(row, bundle, result["constraints"]):
                            st.write(reason)
                        st.caption("이 음식 단독의 효능이 아닌 하루 식단 내 실제 영양 기여량입니다.")
                    if st.button("대체 음식 보기", key=f"alternative_{index}"):
                        st.session_state["replacement_target"] = index
    target = st.session_state.get("replacement_target")
    if target in bundle.index:
        render_alternatives(result, target, store)


def render_result(result, store=None):
    if "meal_message" in st.session_state:
        st.success(st.session_state.pop("meal_message"))
    if result.get("source_notice"):
        st.info(result["source_notice"])
    st.caption(f"실제 추천 구성: {result.get('meal_style', '기존 구성')} · 식품 제외 조건으로 걸러진 후보 {result.get('excluded_count', 0)}개")
    number = st.selectbox("확인할 하루 식단", result["selected_numbers"], format_func=bundle_label, key="view_bundle")
    bundle = result["selected"][result["selected"]["meal_num"] == number]
    domestic = int(bundle["food_id"].notna().sum()) if "food_id" in bundle else 0
    foreign = len(bundle) - domestic
    if foreign and result.get("food_source") == "국내 음식 포함":
        st.warning(f"현재 확인 중인 식단 묶음에는 국내 공공데이터 {domestic}개 외에 기존 해외 내장 레시피 {foreign}개가 포함되어 있습니다. 자동 번역과 원자료는 레시피 상세에서 대조할 수 있습니다.")
    st.markdown(f'<div class="hn-source-summary">공공데이터 음식 {domestic}/{len(bundle)}개 · '
                f'원자료 영양성분·제공량 유지 · 세 끼 합계 {bundle["calories [cal]"].sum():,.1f} kcal</div>', unsafe_allow_html=True)
    meals_tab, nutrition_tab, reasons_tab, export_tab = st.tabs(
        ["식단·음식 변경", "영양 대시보드", "추천 근거", "주간 편성·내보내기"],
        key="result_section", on_change="rerun")
    with meals_tab:
        from meal_completion import render_completion
        render_completion(store, result.get("patient_id"))
        meal_cards(result, bundle, store)
        from meal_scope import render_scope_changes
        render_scope_changes(result, number, store, table)
    with nutrition_tab:
        scope = st.radio("분석 기간", ["선택한 하루", "일주일 합계"], horizontal=True)
        nutrition_dashboard(bundle if scope == "선택한 하루" else week_frame(result), result["constraints"],
                            multiplier=1 if scope == "선택한 하루" else 7)
        comparison_dashboard(result, bundle)
    with reasons_tab:
        for reason in explain_bundle(bundle, result["constraints"], result.get("input_profile", {})):
            st.write("• " + reason)
        st.caption("기존 영양 계산식과 입력 조건에 대한 설명이며 질환 치료 효과를 주장하지 않습니다.")
    with export_tab:
        assignment = week_assignment(result)
        with st.form("weekly_assignment"):
            cols = st.columns(4)
            chosen = [cols[i % 4].selectbox(day, result["selected_numbers"], index=result["selected_numbers"].index(assignment[i]),
                                           format_func=bundle_label, key=f"weekday_{i}") for i, day in enumerate(DAYS)]
            submitted = st.form_submit_button("주간 편성 저장")
        if submitted:
            import copy, uuid
            changed = copy.deepcopy(result)
            changed.update(week_assignment=chosen, event_type="주간 편성 변경", parent_history_id=result.get("history_id"), history_id=uuid.uuid4().hex)
            changed.pop("history_created_at", None)
            try:
                if changed.get("patient_id"):
                    if store is None:
                        raise PatientStoreError("환자 저장소를 사용할 수 없습니다.")
                    store.save_history(changed["patient_id"], changed["input_profile"], changed, changed["history_id"])
            except (PatientStoreError, OSError, sqlite3.Error):
                st.error("주간 편성을 저장하지 못했습니다. 기존 편성을 유지했습니다.")
            else:
                st.session_state["humblenutri_result"] = changed
                st.session_state["meal_message"] = "주간 편성을 저장했습니다."
                st.rerun()
        table(plan_display(result["selected"]))
        try:
            workbook = export_workbook(result)
        except (ValueError, TypeError, OSError):
            st.error("Excel 파일을 만들지 못했습니다. 현재 식단은 유지됩니다. 원자료와 저장 공간을 확인해 주세요.")
        else:
            st.download_button("선택된 식단을 Excel로 다운로드", data=workbook,
                               file_name="HumbleNutri_건강식_식단.xlsx", type="primary",
                               on_click="ignore",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.caption("표시용 한국어 시트와 분석 호환용 원본 숨김 시트를 함께 저장합니다. 영양 수치는 원본 그대로 유지합니다.")
        try:
            from meal_pdf import render_pdf_download
            render_pdf_download(result, store)
        except ImportError:
            st.error('PDF 생성 라이브러리를 설치해 주세요: reportlab')
