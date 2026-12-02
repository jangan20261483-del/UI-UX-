import copy
import io
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from openpyxl import load_workbook
from intake_store import IntakeStore
from meal_scope import preview_scope, replace_scope, regenerated_candidates
from meal_engine import generate_plans, select_diverse, balance_korean_bundle, FEATURE_COLUMNS, failure_diagnostics, ROLE_GROUP, candidate_groups
from patient_store import PatientStore, PatientStoreError, DEFAULT_PROFILE
from auth_fixtures import authenticated_store, authenticated_context, authenticated_app
from nutrition_analysis import NUTRIENTS, totals, weekly_summary, week_frame, violations, meal_period
from meal_export import export_workbook


class PlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = DEFAULT_PROFILE
        plans, limits = generate_plans(p['profile_id'],p['sex'],p['height_cm'],p['weight_kg'],p['age'],p['after_surgery'],p['activity'],p['prediabetes'],p['high_cholesterol'],p['hypertension'],True,p,'한국식 우선')
        selected, numbers = select_diverse(plans)
        cls.result = dict(plans=plans,selected=selected,selected_numbers=numbers,constraints=limits,
                          input_profile=p,history_id='original',meal_style=plans.attrs['meal_style'],food_source='국내 음식 포함')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = authenticated_store(Path(self.temp.name)/'test.sqlite3')
        self.pid = self.store.save_patient('가상 환자 A',DEFAULT_PROFILE)
        self.other = self.store.save_patient('가상 환자 B',DEFAULT_PROFILE)
        self.store.save_history(self.pid,DEFAULT_PROFILE,self.result,'original')
        self.intakes = IntakeStore(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def fractions(self):
        frame = self.result['selected']
        return {index:0.5 for index,row in frame.iterrows() if row.meal_num==self.result['selected_numbers'][0] and meal_period(row.meal_type)=='아침'}

    def record(self, **kwargs):
        params=dict(patient_id=self.pid,history_id='original',number=self.result['selected_numbers'][0],
                    eaten_on=date.today(),period='아침',fractions=self.fractions())
        params.update(kwargs)
        self.intakes.record(**params)

    def test_intake_actual_fraction_and_patient_isolation(self):
        self.record()
        rows=self.intakes.list_records(self.pid)
        self.assertEqual(len(rows),1)
        expected=totals(self.result['selected'].loc[list(self.fractions())])*0.5
        for column in NUTRIENTS:self.assertAlmostEqual(rows[0][column],expected[column])
        self.assertEqual(self.intakes.list_records(self.other),[])
        with self.assertRaises(PatientStoreError):self.record(patient_id=self.other)

    def test_intake_invalid_and_duplicate_preserve_original(self):
        for invalid in (float('nan'),float('inf'),-1,4,True):
            with self.assertRaises(PatientStoreError):self.record(fractions={index:invalid for index in self.fractions()})
        with self.assertRaises(PatientStoreError):self.record(eaten_on=date.today()+timedelta(days=1))
        with self.assertRaises(PatientStoreError):self.record(fractions={})
        self.record()
        before=self.intakes.list_records(self.pid)
        with self.assertRaises(PatientStoreError):self.record()
        self.assertEqual(before,self.intakes.list_records(self.pid))

    def test_sqlite_backup_restores_intake_and_history(self):
        import sqlite3
        self.record()
        restored=Path(self.temp.name)/'restored.sqlite3'
        from contextlib import closing
        with self.store.connection() as source, closing(sqlite3.connect(restored)) as dest:source.backup(dest)
        other=PatientStore(restored, session_token=self.store.session_token)
        self.assertEqual(IntakeStore(other).list_records(self.pid),self.intakes.list_records(self.pid))
        self.assertEqual(len(other.list_history(self.pid)),1)

    def test_scope_replacement_atomic_and_limits(self):
        result=copy.deepcopy(self.result)
        first,second=result['selected_numbers'][:2]
        changed=replace_scope(result,first,second)
        self.assertEqual(violations(changed['selected'][changed['selected'].meal_num==first],result['constraints']),[])
        pd.testing.assert_frame_equal(result['selected'],self.result['selected'])
        self.assertEqual(changed['parent_history_id'],'original')
        with self.assertRaises(ValueError):replace_scope(result,first,first)

    def test_scope_rechecks_allergies_and_rejects_bad_nutrients(self):
        result=copy.deepcopy(self.result); first,second=result['selected_numbers'][:2]
        result['input_profile']=dict(DEFAULT_PROFILE,excluded_ingredients=[result['selected'].query('meal_num == @second').iloc[0].title])
        with self.assertRaises(ValueError):replace_scope(result,first,second)
        result=copy.deepcopy(self.result)
        result['plans'].loc[result['plans'].meal_num==second,'sodium [mg]']=99999
        with self.assertRaises(ValueError):replace_scope(result,first,second)

    def test_one_meal_preview_changes_only_that_meal(self):
        result=self.result; first=result['selected_numbers'][0]
        found=False
        for donor in result['selected_numbers'][1:]:
            for period in ('아침','점심','저녁'):
                try:frame,comparison=preview_scope(result,first,donor,period)
                except ValueError:continue
                untouched=~((frame.meal_num==first)&(frame.meal_type.map(meal_period)==period))
                pd.testing.assert_frame_equal(frame[untouched],result['selected'][untouched],check_dtype=False)
                self.assertEqual(len(comparison),8);found=True;break
            if found:break
        self.assertTrue(found)

    def test_weekly_and_excel_match_actual_values(self):
        daily,average=weekly_summary(self.result)
        actual=totals(week_frame(self.result))/7
        for row in average.to_dict('records'):self.assertAlmostEqual(row['실제 함량'],actual[row['column']])
        book=load_workbook(io.BytesIO(export_workbook(self.result)),data_only=True)
        self.assertEqual(book['주간일평균'].max_row,9)
        self.assertAlmostEqual(book['주간일평균']['C2'].value,float(actual['calories [cal]']))
        self.assertTrue((daily['판정']=='정상 범위').all())

    def test_week_average_never_hides_daily_violation(self):
        result=copy.deepcopy(self.result)
        result['selected'].loc[0,'sodium [mg]']=10000
        daily,_=weekly_summary(result)
        self.assertTrue(daily['판정'].str.contains('최대 기준 초과').any())

    def test_balancing_preserves_every_food_and_daily_nutrient(self):
        frame=self.result['selected'];day=frame[frame.meal_num==self.result['selected_numbers'][0]]
        bundle={row.meal_type:tuple(row[column] for column in FEATURE_COLUMNS[2:]) for _,row in day.iterrows()}
        balanced=balance_korean_bundle(bundle)
        self.assertEqual(sorted(x[0] for x in bundle.values()),sorted(x[0] for x in balanced.values()))
        for col in NUTRIENTS:
            index=FEATURE_COLUMNS.index(col)-2
            self.assertAlmostEqual(sum(x[index] for x in bundle.values()),sum(x[index] for x in balanced.values()))

    def test_failure_explains_empty_roles(self):
        groups,_=candidate_groups(3958,25,False);groups['bf_items']=[]
        reasons=failure_diagnostics(groups,DEFAULT_PROFILE,ROLE_GROUP)
        self.assertIn('아침',reasons[0])

    def test_intake_ui_save_and_patient_switch(self):
        from streamlit.testing.v1 import AppTest
        with authenticated_context(self.store):
            app=authenticated_app(self.store,str(Path(__file__).resolve().parents[1]/'Home.py'))
            app.run(timeout=30)
            app.session_state['managed_patient_id']=self.pid
            app.switch_page('pages/4_Patients.py').run(timeout=30)
            self.assertFalse(app.exception)
            next(b for b in app.button if b.label=='섭취 기록 저장').click().run(timeout=30)
            self.assertFalse(app.exception)
            self.assertEqual(len(self.intakes.list_records(self.pid)),1)
            next(b for b in app.selectbox if b.label=='환자 선택').set_value(self.other).run(timeout=30)
            self.assertFalse(app.exception)
            self.assertEqual(self.intakes.list_records(self.other),[])

    def test_scope_ui_is_rendered_without_changing_design(self):
        from streamlit.testing.v1 import AppTest
        script='''import streamlit as st
from meal_scope import render_scope_changes
from dashboard_ui import table
render_scope_changes(st.session_state['test_result'], st.session_state['test_result']['selected_numbers'][0], None, table)
'''
        app=AppTest.from_string(script)
        app.session_state['test_result']=copy.deepcopy(self.result)
        app.run(timeout=30)
        self.assertFalse(app.exception)
        self.assertTrue(any(b.label=='현재 환자 조건으로 하루 다시 추천' for b in app.button))
        next(b for b in app.button if b.label=='현재 환자 조건으로 하루 다시 추천').click().run(timeout=60)
        self.assertFalse(app.exception)
        self.assertIn('scope_generated',app.session_state)


if __name__=='__main__':unittest.main()
