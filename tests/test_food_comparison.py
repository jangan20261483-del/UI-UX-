import copy
import unittest
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest
from nutrition_analysis import NUTRIENTS


class FoodComparisonTests(unittest.TestCase):
    def test_preview_has_all_nutrients_and_changes_only_target_day_without_mutation(self):
        rows = [dict(meal_num=day, meal_type='breakfast', title=name, **{key: amount for key in NUTRIENTS})
                for day, name, amount in [(1, '교체 대상', 10.), (1, '유지 음식', 20.), (2, '다른 날', 100.)]]
        result = {'selected': pd.DataFrame(rows)}
        original = copy.deepcopy(result)
        candidate = dict(title='대체 음식', allowed=True, reasons=[], row=dict(data_source='가상 자료',
                         **{key: 15. for key in NUTRIENTS}))
        script = '''import streamlit as st
from dashboard_ui import render_alternatives
render_alternatives(st.session_state['fixture'], 0, None)
'''
        app = AppTest.from_string(script)
        app.session_state['fixture'] = result
        with patch('dashboard_ui.alternatives', return_value=[candidate]), patch('dashboard_ui.table') as render:
            app.run()
        self.assertFalse(app.exception)
        comparison = render.call_args_list[-1].args[0]
        self.assertEqual(len(comparison), len(NUTRIENTS))
        self.assertTrue((comparison['변경 전'] == 30.).all())
        self.assertTrue((comparison['변경 후'] == 35.).all())
        self.assertTrue((comparison['차이'] == 5.).all())
        pd.testing.assert_frame_equal(result['selected'], original['selected'])
