"""Atomic meal/day replacements using measured foods and unchanged daily limits."""
import copy
import uuid
import pandas as pd
from food_filters import evaluate_food
from nutrition_analysis import NUTRIENTS, meal_period, totals, violations


def preview_scope(result, target_number, donor_number, period=None, donor_plans=None):
    if period not in (None, '아침', '점심', '저녁'):
        raise ValueError('변경할 식사를 확인해 주세요.')
    original = result['selected']
    target = original[original.meal_num == target_number]
    donors = result['plans'] if donor_plans is None else donor_plans
    donor = donors[donors.meal_num == donor_number]
    if target.empty or donor.empty:
        raise ValueError('변경할 식단을 찾을 수 없습니다.')
    target_part = target if period is None else target[target.meal_type.map(meal_period) == period]
    donor_part = donor if period is None else donor[donor.meal_type.map(meal_period) == period]
    if donor_part.empty or set(target_part.meal_type) != set(donor_part.meal_type):
        raise ValueError('같은 식사 구성을 가진 대체 자료가 없습니다.')
    candidate = original.copy(deep=True)
    # Preserve original row positions and all untouched values.
    for index, old in target_part.iterrows():
        replacement = donor_part[donor_part.meal_type == old.meal_type]
        if len(replacement) != 1:
            raise ValueError('중복된 식사 역할이 있어 변경할 수 없습니다.')
        row = replacement.iloc[0]
        decision = evaluate_food(row.to_dict(), result['input_profile'])
        if not decision.allowed:
            raise ValueError('식품 제외 조건: ' + ', '.join(decision.reasons))
        for column in candidate:
            if column in ('meal_num', 'meal_type'):
                continue
            if isinstance(row.get(column), (list, dict)):
                candidate[column] = candidate[column].astype(object)
            candidate.at[index, column] = row.get(column)
    changed_day = candidate[candidate.meal_num == target_number]
    if target_part.title.tolist() == donor_part.title.tolist():
        raise ValueError('현재 식단과 같은 음식입니다.')
    failures = violations(changed_day, result['constraints'])
    nonrice = changed_day[~changed_day.meal_type.str.endswith('-rice')]
    if nonrice.title.duplicated().any():
        failures.append('하루 안에 같은 반찬이 반복됩니다.')
    if failures:
        raise ValueError(' / '.join(failures))
    before, after = totals(target), totals(changed_day)
    comparison = pd.DataFrame([{'영양소': label, '단위': unit, '변경 전': before[column],
                                '변경 후': after[column], '차이': after[column] - before[column]}
                               for column, (label, unit, _, _) in NUTRIENTS.items()])
    return candidate, comparison


def replace_scope(result, target_number, donor_number, period=None, donor_plans=None):
    frame, _ = preview_scope(result, target_number, donor_number, period, donor_plans)
    changed = copy.deepcopy(result)
    changed.update(selected=frame, plans=frame.copy(), history_id=uuid.uuid4().hex,
                   parent_history_id=result.get('history_id'),
                   event_type='한 끼 변경' if period else '하루 식단 변경')
    changed.pop('history_created_at', None)
    changed['change'] = {'meal_num': target_number, 'period': period or '하루 전체', 'donor': donor_number}
    return changed


def regenerated_candidates(result, target_number):
    from meal_engine import generate_plans
    p = result['input_profile']
    plans, _ = generate_plans(p['profile_id'], p['sex'], p['height_cm'], p['weight_kg'], p['age'],
                             p['after_surgery'], p['activity'], p['prediabetes'], p['high_cholesterol'], p['hypertension'],
                             result.get('food_source') != '기존 데모', p,
                             '한국식 우선' if result.get('meal_style') == '한국식 구성' else '기존 구성',
                             allow_foreign_fallback=result.get('allow_foreign_fallback', result.get('meal_style') != '한국식 구성'))
    allowed = []
    for number in plans.meal_num.unique():
        try:
            preview_scope(result, target_number, number, donor_plans=plans)
        except ValueError:
            continue
        allowed.append(number)
    return plans, allowed


def render_scope_changes(result, number, store, table):
    import streamlit as st
    import sqlite3
    from patient_store import PatientStoreError
    from app_utils import bundle_label
    with st.expander('한 끼·하루 식단 변경'):
        if st.button('현재 환자 조건으로 하루 다시 추천', key='scope_regenerate'):
            with st.spinner('같은 영양 제한과 제외 조건으로 다시 탐색합니다…'):
                plans, allowed = regenerated_candidates(result, number)
            if allowed:
                st.session_state['scope_generated'] = (result['history_id'], number, plans, allowed)
            else:
                st.info('동일 조건에서 현재 식단과 다른 검증된 하루 구성을 찾지 못했습니다. 기존 식단을 유지합니다.')
        generated = st.session_state.get('scope_generated')
        if generated and generated[:2] == (result['history_id'], number):
            _, _, plans, allowed = generated
            choice = st.selectbox('다시 추천한 하루', allowed, format_func=bundle_label, key='scope_generated_number')
            _, comparison = preview_scope(result, number, choice, donor_plans=plans)
            table(comparison)
            if st.button('다시 추천한 하루 적용', key='scope_generated_apply'):
                try:
                    changed = replace_scope(result, number, choice, donor_plans=plans)
                    if changed.get('patient_id'):
                        if store is None:
                            raise PatientStoreError('저장소를 사용할 수 없습니다.')
                        store.save_history(changed['patient_id'], changed['input_profile'], changed, changed['history_id'])
                except (ValueError, OSError, sqlite3.Error):
                    st.error('변경을 저장하지 못했습니다. 이전 식단을 유지합니다.')
                else:
                    st.session_state['humblenutri_result'] = changed
                    st.session_state.pop('scope_generated', None)
                    st.session_state.pop('replacement_target', None)
                    st.rerun()
        scope = st.selectbox('변경 범위', ['아침', '점심', '저녁', '하루 전체'], key='scope_period')
        numbers = list(result['plans'].meal_num.unique())
        donor = st.selectbox('대체 식단 묶음', numbers, format_func=bundle_label, key='scope_donor')
        st.caption('선택한 묶음이 여러 요일에 배치되어 있으면 해당 요일에 함께 반영됩니다. 요일 배치는 주간 편성에서 변경할 수 있습니다.')
        period = None if scope == '하루 전체' else scope
        try:
            _, comparison = preview_scope(result, number, donor, period)
        except ValueError as exc:
            st.info(str(exc))
            st.button('검증된 구성으로 변경', disabled=True, key='scope_apply')
        else:
            table(comparison)
            if st.button('검증된 구성으로 변경', key='scope_apply'):
                try:
                    changed = replace_scope(result, number, donor, period)
                    if changed.get('patient_id'):
                        if store is None:
                            raise PatientStoreError('저장소를 사용할 수 없습니다.')
                        store.save_history(changed['patient_id'], changed['input_profile'], changed, changed['history_id'])
                except (ValueError, OSError, sqlite3.Error):
                    st.error('변경을 저장하지 못했습니다. 이전 식단을 유지합니다.')
                else:
                    st.session_state['humblenutri_result'] = changed
                    st.session_state.pop('replacement_target', None)
                    st.session_state['meal_message'] = '식단을 변경하고 하루 영양 제한을 다시 검증했습니다.'
                    st.rerun()
