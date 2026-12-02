"""Regression checks for composed breakfasts and strict domestic-first selection."""
import unittest
from unittest.mock import patch

import pandas as pd

from food_filters import evaluate_food
from korean_foods import load_catalog, make_candidates
from meal_engine import (FEATURE_COLUMNS, KOREAN_ROLES, candidate_groups, generate_plans,
                         is_plain_rice, korean_role, select_diverse)
from meal_changes import alternatives, replace_food
from nutrition_analysis import violations
from optimize_LP import LP_MealBundle
from patient_store import DEFAULT_PROFILE


def generate(profile, domestic=True):
    return generate_plans(profile['profile_id'], profile['sex'], profile['height_cm'], profile['weight_kg'],
                          profile['age'], profile['after_surgery'], profile['activity'], profile['prediabetes'],
                          profile['high_cholesterol'], profile['hypertension'], domestic, profile, '한국식 우선')


class BreakfastRegressionTests(unittest.TestCase):
    def test_culinary_roles_do_not_make_vegetables_the_main(self):
        for name, category, role in [('달걀찜_채소', '찜류', 'main'), ('두부조림', '조림류', 'main'),
                                     ('당근볶음', '볶음류', 'side'), ('애호박찜', '찜류', 'side'),
                                     ('잡곡밥(강낭콩)', '밥류', 'rice'), ('된장국', '국류', 'soup'),
                                     ('갈비찜', '육류찜', 'main'), ('갈비구이_왕갈비_양념', '구이류', 'main'),
                                     ('닭고기채소무침', '육류무침', 'main'), ('굴비구이', '어패류구이', 'main'),
                                     ('김치볶음밥(콩나물)', '비빔밥 및 볶음밥류', None),
                                     ('나물비빔밥', '비빔밥 및 볶음밥류', None)]:
            self.assertEqual(korean_role({'name': name, 'category': category}), role)

    def test_failed_korean_and_fallback_preserves_failure_diagnostics(self):
        with patch('meal_engine.korean_bundles', return_value=[]), \
             patch('meal_engine.LP_MealBundle', return_value=([], {})):
            plans, _ = generate(DEFAULT_PROFILE, True)
        self.assertTrue(plans.empty)
        self.assertIn('조합을 찾지 못했습니다', plans.attrs['source_notice'])
        self.assertNotIn('내장 데이터로 대체했습니다', plans.attrs['source_notice'])

    def test_disallow_foreign_fallback_stops_without_foreign_recipes(self):
        with patch('meal_engine.korean_bundles', return_value=[]):
            plans, _ = generate_plans(
                DEFAULT_PROFILE['profile_id'], DEFAULT_PROFILE['sex'], DEFAULT_PROFILE['height_cm'],
                DEFAULT_PROFILE['weight_kg'], DEFAULT_PROFILE['age'], DEFAULT_PROFILE['after_surgery'],
                DEFAULT_PROFILE['activity'], DEFAULT_PROFILE['prediabetes'], DEFAULT_PROFILE['high_cholesterol'],
                DEFAULT_PROFILE['hypertension'], True, DEFAULT_PROFILE, '한국식 우선',
                allow_foreign_fallback=False,
            )
        self.assertTrue(plans.empty)
        self.assertIn('해외 내장 레시피 자동 대체를 허용하지 않아', plans.attrs['source_notice'])
        self.assertEqual(plans.attrs['foreign_count'], 0)

    def test_required_titles_ordering_is_deterministic(self):
        groups, _ = candidate_groups(3958, 25, False)
        profile = dict(gender='Female', height=165, weight=65, age=40, after_surgery=False,
                       activity_level='Sedentary', pre_diabetes=False, high_cholesterol=False, hypertension=False)
        titles = sorted({groups['bf_items'][0][0], groups['main_items'][0][0]})
        first, _ = LP_MealBundle(**groups, **profile, required_titles=titles, prefer_domestic=True, max_bundles=2)
        second, _ = LP_MealBundle(**groups, **profile, required_titles=list(reversed(titles)), prefer_domestic=True, max_bundles=2)
        self.assertEqual([[r[k][0] for k in sorted(r) if k != 'objective_value'] for r in first],
                         [[r[k][0] for k in sorted(r) if k != 'objective_value'] for r in second])

    def test_fallback_cannot_put_plain_rice_in_single_breakfast(self):
        groups, _ = candidate_groups(3958, 25, False)
        measured = groups['bf_items'][0]
        rice = ('현미밥', *measured[1:])  # Structural test only; no production data altered.
        with patch('meal_engine.make_candidates', return_value=({'bf_items': [rice], 'wg_items': [rice]}, {})):
            combined, _ = candidate_groups(3958, 25, True)
        self.assertFalse(any(is_plain_rice(item[0]) for item in combined['bf_items']))
        self.assertIn(rice, combined['wg_items'])

    def test_explicit_demo_source_does_not_call_domestic_solver(self):
        with patch('meal_engine.korean_groups') as domestic, patch('meal_engine.LP_MealBundle', return_value=([], {})):
            generate(DEFAULT_PROFILE, False)
        domestic.assert_not_called()

    def test_staple_repeat_does_not_discard_otherwise_distinct_days(self):
        rows = []
        for i in range(3):
            rows += [{'meal_num': f'Daily Meals-{i+1}', 'meal_type': 'bf-rice', 'title': '현미밥', 'rec_score': 0},
                     {'meal_num': f'Daily Meals-{i+1}', 'meal_type': 'bf-main', 'title': f'시험 주찬 {i}', 'rec_score': 0}]
        selected, numbers = select_diverse(pd.DataFrame(rows))
        self.assertEqual(len(numbers), 3)
        self.assertEqual(len(selected), 6)

    def test_domestic_count_precedes_foreign_score_without_changing_limits(self):
        groups, _ = candidate_groups(3958, 25, False)
        profile = dict(gender='Female', height=165, weight=65, age=40, after_surgery=False,
                       activity_level='Sedentary', pre_diabetes=False, high_cholesterol=False, hypertension=False)
        baseline, _ = LP_MealBundle(**groups, **profile, max_bundles=1)
        role_groups = {'breakfast': 'bf_items', 'lunch': 'main_items', 'lunch-side': 'vg_items',
                       'dinner-main': 'main_items', 'dinner-side-wg': 'wg_items', 'dinner-side-vg': 'vg_items'}
        copies = {key: [] for key in groups}
        domestic = set()
        for role, group in role_groups.items():
            item = baseline[0][role]
            title = f'국내 우선 시험 {role}'
            domestic.add(title)
            copies[group].extend([(*item[:22], 100), (title, *item[1:22], 0)])
        result, _ = LP_MealBundle(**copies, **profile, required_titles=domestic, prefer_domestic=True, max_bundles=1)
        self.assertEqual(sum(item[0] in domestic for role, item in result[0].items() if role != 'objective_value'), 6)


class CachedPublicDataIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if len(load_catalog()['foods']) < 100:
            raise unittest.SkipTest('Collected public data is not installed; offline unit checks still run.')
        cls.plans, cls.limits = generate(DEFAULT_PROFILE)
        cls.selected, cls.numbers = select_diverse(cls.plans)

    def test_actual_domestic_days_have_complete_meals_and_strict_nutrients(self):
        self.assertEqual(self.plans.attrs['meal_style'], '한국식 구성')
        self.assertTrue(self.numbers)
        for _, day in self.selected.groupby('meal_num'):
            self.assertEqual(set(day['meal_type']), set(KOREAN_ROLES))
            self.assertEqual(len(day[day['meal_type'].str.startswith('bf-')]), 3)
            self.assertTrue(day['food_id'].notna().all())
            self.assertEqual(violations(day, self.limits), [])
        nonrice = self.selected[~self.selected['meal_type'].str.endswith('-rice')]
        self.assertLessEqual(int(nonrice.groupby('title')['meal_num'].nunique().max()), 2)

    def test_actual_portions_and_nutrients_are_unchanged(self):
        groups, _ = make_candidates(load_catalog()['foods'])
        originals = {item[0]: item for group in groups.values() for item in group}
        from nutrition_analysis import NUTRIENTS
        for _, row in self.selected.iterrows():
            for column in NUTRIENTS:
                self.assertEqual(row[column], originals[row['title']][FEATURE_COLUMNS.index(column) - 2])

    def test_domestic_replacement_keeps_constraints(self):
        result = {'selected': self.selected, 'plans': self.plans, 'constraints': self.limits,
                  'input_profile': DEFAULT_PROFILE, 'meal_style': '한국식 구성', 'selected_numbers': self.numbers}
        replacement = None
        for index in self.selected.index:
            options = alternatives(result, index)
            for choice in options:
                if not choice['allowed']:
                    self.assertTrue(choice['reasons'])
            allowed = [choice for choice in options if choice['allowed']]
            if allowed:
                replacement = index, allowed[0]['title']
                break
        self.assertIsNotNone(replacement)
        changed = replace_food(result, *replacement)
        for _, day in changed['selected'].groupby('meal_num'):
            self.assertEqual(violations(day, self.limits), [])
        self.assertTrue(changed['selected']['food_id'].notna().all())

    def test_actual_allergy_pools_never_assume_unknown_ingredients_safe(self):
        from meal_engine import korean_groups
        from food_filters import ALLERGENS
        for allergen in ALLERGENS:
            profile = dict(DEFAULT_PROFILE, allergies=[allergen])
            groups, _ = korean_groups(load_catalog()['foods'], profile)
            for group in groups.values():
                for item in group:
                    self.assertTrue(evaluate_food(item, profile).allowed)
                    self.assertTrue(item[4])

    def test_milk_and_wheat_allergy_produces_domestic_korean_meals(self):
        profile = dict(DEFAULT_PROFILE, allergies=['우유', '밀'])
        plans, limits = generate(profile, True)
        self.assertEqual(plans.attrs['meal_style'], '한국식 구성')
        self.assertTrue(plans['food_id'].notna().all())
        self.assertEqual(plans.attrs['foreign_count'], 0)
        for _, day in plans.groupby('meal_num'):
            self.assertEqual(violations(day, limits), [])


if __name__ == '__main__':
    unittest.main()
