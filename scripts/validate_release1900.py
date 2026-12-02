"""Local release measurements using synthetic profiles and published food values."""
import json
import sys
import time
from pathlib import Path
from unittest.mock import patch
from collections import Counter
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from patient_store import DEFAULT_PROFILE
from meal_engine import generate_plans, balance_korean_bundle, FEATURE_COLUMNS, select_diverse
from korean_foods import load_catalog, make_candidates
from nutrition_analysis import NUTRIENTS, totals, violations, meal_comparison
from meal_export import export_workbook

OUT = ROOT / '.local' / 'validation1900'
OUT.mkdir(parents=True, exist_ok=True)


def generate(profile):
    return generate_plans(*(profile[k] for k in ('profile_id', 'sex', 'height_cm', 'weight_kg', 'age',
        'after_surgery', 'activity', 'prediabetes', 'high_cholesterol', 'hypertension')),
        True, profile, '한국식 우선')


def balance_score(frame):
    meals = meal_comparison(frame)
    return sum(((meals[col] / meals[col].sum() - 1 / 3) ** 2).sum()
               for col in ('calories [cal]', 'protein [g]'))


def main():
    report = {}
    started = time.perf_counter()
    catalog = load_catalog()
    groups, metadata = make_candidates(catalog['foods'])
    report['catalog_adapter_seconds'] = time.perf_counter() - started
    report['normalized_foods'] = len(catalog['foods'])
    report['eligible_foods'] = len(metadata)
    source = {food['id']: food for food in catalog['foods']}
    mapping = dict(zip(NUTRIENTS, ('energy_kcal', 'carbohydrate_g', 'protein_g', 'fat_g',
                                  'saturated_fat_g', 'sugar_g', 'sodium_mg', 'fiber_g')))
    # Same generated foods before/after permutation: no cross-run solver bias.
    with patch('meal_engine.balance_korean_bundle', side_effect=lambda bundle: bundle):
        started = time.perf_counter()
        original, limits = generate(DEFAULT_PROFILE)
        report['generation_without_balance_seconds'] = time.perf_counter() - started
    paired = []
    started = time.perf_counter()
    for number, day in original.groupby('meal_num'):
        bundle = {row.meal_type: tuple(row[col] for col in FEATURE_COLUMNS[2:]) for _, row in day.iterrows()}
        balanced = balance_korean_bundle(bundle)
        after = pd.DataFrame([(number, role, *item) for role, item in balanced.items()], columns=FEATURE_COLUMNS)
        pd.testing.assert_series_equal(totals(day), totals(after), check_exact=False, rtol=1e-12)
        assert balance_score(after) <= balance_score(day) + 1e-12
        paired.append({'bundle': str(number), 'before_score': balance_score(day), 'after_score': balance_score(after),
                       'before_kcal': meal_comparison(day)['calories [cal]'].tolist(),
                       'after_kcal': meal_comparison(after)['calories [cal]'].tolist()})
    report['balance_and_verification_seconds'] = time.perf_counter() - started
    report['same_food_balance_comparison'] = paired
    report['profiles'] = []
    for label, overrides in (
            ('가상 기본', {}), ('가상 복합 제한', dict(after_surgery=True, prediabetes=True, high_cholesterol=True, hypertension=True)),
            ('가상 달걀 알레르기', {'allergies': ['달걀']}), ('가상 우유·밀 알레르기', {'allergies': ['우유', '밀']})):
        profile = {**DEFAULT_PROFILE, **overrides}
        started = time.perf_counter()
        plans, limits = generate(profile)
        failures = [failure for _, day in plans.groupby('meal_num') for failure in violations(day, limits)]
        assert not failures
        matched = 0
        for _, row in plans.iterrows():
            food = source.get(row.get('food_id'))
            if food:
                for column, nutrient in mapping.items():
                    assert abs(row[column] - food['nutrients'][nutrient]) < 1e-8
                matched += 1
        report['profiles'].append({'name': label, 'seconds': time.perf_counter() - started,
            'bundles': int(plans.meal_num.nunique()), 'rows': len(plans), 'matched_domestic_rows': matched,
            'violations': failures, 'style': plans.attrs.get('meal_style'),
            'sources': dict(Counter(plans.get('data_source', []))),
            'source_notice': plans.attrs.get('source_notice', '')})
        if not overrides:
            selected, numbers = select_diverse(plans)
            result = dict(selected=selected, plans=plans, selected_numbers=numbers, constraints=limits,
                          input_profile=profile, history_id='synthetic-release')
            payload = export_workbook(result)
            (OUT / 'synthetic-release.xlsx').write_bytes(payload)
    (OUT / 'release-measurements.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
