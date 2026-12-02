import copy
from io import BytesIO
import json
import pickle
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from streamlit.testing.v1 import AppTest

from app_utils import PlanFileError, read_plan_workbook, nutrition_progress
from constraints import IBW_constraints
from korean_foods import deduplicate, load_catalog, make_candidates, normalize_mfds, normalize_recipe, number, refresh_catalog
from optimize_LP import LP_MealBundle
from food_filters import ALLERGENS, evaluate_food
from localization import amount_ko, translate
from meal_changes import alternatives, replace_food
from meal_export import export_workbook
from meal_engine import candidate_groups, korean_bundles, KOREAN_ROLES
from nutrition_analysis import analyze, totals, week_frame, week_assignment, explain_bundle, explain_food, violations
from patient_store import DEFAULT_PROFILE, PatientStoreError
from auth_fixtures import authenticated_store as PatientStore, authenticated_context, authenticated_app
from public_food_api import PublicFoodAPIError, _decode, _portal_page, _recipe_page
ROOT = Path(__file__).resolve().parents[1]


class PatientTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.store = PatientStore(Path(self.folder.name) / "patients.sqlite3")

    def tearDown(self):
        self.folder.cleanup()

    def test_crud_revision_and_isolation(self):
        patient_id = self.store.save_patient("가상 환자", DEFAULT_PROFILE)
        patient = self.store.get_patient(patient_id)
        changed = dict(DEFAULT_PROFILE, weight_kg=70.0, hypertension=True)
        self.store.save_patient("가상 환자 수정", changed, patient_id=patient_id, revision=patient["revision"])
        self.assertEqual(self.store.get_patient(patient_id)["profile"]["weight_kg"], 70)
        with self.assertRaises(PatientStoreError):
            self.store.save_patient("충돌", changed, patient_id=patient_id, revision=1)
        self.store.delete_patient(patient_id, 2)
        self.assertEqual(self.store.list_patients(), [])

    def test_invalid_input(self):
        with self.assertRaises(PatientStoreError):
            self.store.save_patient("", DEFAULT_PROFILE)
        with self.assertRaises(PatientStoreError):
            self.store.save_patient("가상", dict(DEFAULT_PROFILE, weight_kg=float("nan")))

    def test_legacy_patient_migration_and_filter_persistence(self):
        old = {key: value for key, value in DEFAULT_PROFILE.items()
               if key not in {"allergies", "excluded_ingredients", "disliked_foods"}}
        patient_id = self.store.save_patient("이전 형식 가상 환자", old)
        loaded = self.store.get_patient(patient_id)
        self.assertEqual(loaded["profile"]["allergies"], [])
        updated = dict(loaded["profile"], allergies=["우유", "메밀"], excluded_ingredients=["고수"], disliked_foods=["버섯"])
        self.store.save_patient("가상 환자", updated, patient_id=patient_id, revision=1)
        self.assertEqual(self.store.get_patient(patient_id)["profile"], updated)


class AllergyTests(unittest.TestCase):
    def test_common_allergen_derivatives(self):
        for allergen, ingredient in [("우유", "buttermilk"), ("우유", "sodium caseinate"),
                                      ("대두", "tamari"), ("밀", "durum semolina"),
                                      ("견과류", "pistachios"), ("갑각류", "crabs"), ("달걀", "albumen")]:
            with self.subTest(ingredient=ingredient):
                self.assertFalse(evaluate_food({"title": "재료 검사", "ingredients": {"": [[ingredient, "1 g"]]}},
                                              dict(DEFAULT_PROFILE, allergies=[allergen])).allowed)

    def test_eight_major_allergens_are_excluded(self):
        ingredients = ["whole milk", "eggs", "wheat flour", "tofu", "peanuts", "almonds", "shrimp", "buckwheat"]
        for allergen, ingredient in zip(ALLERGENS, ingredients):
            with self.subTest(allergen=allergen):
                decision = evaluate_food({"title": "시험용 재료 검사", "ingredients": {"": [[ingredient, ""]]}},
                                         dict(DEFAULT_PROFILE, allergies=[allergen]))
                self.assertFalse(decision.allowed)

    def test_unknown_ingredients_and_preferences(self):
        profile = dict(DEFAULT_PROFILE, allergies=["우유"])
        for ingredient in ("$template2$", "seasoning mix", "sauce"):
            self.assertFalse(evaluate_food({"title": "검사", "ingredients": {"": [[ingredient, ""]]}}, profile).allowed)
        self.assertFalse(evaluate_food({"title": "검사", "ingredients": {}}, profile).allowed)
        self.assertFalse(evaluate_food({"title": "검사", "ingredients": {"": [["mushrooms", ""]]}},
                                      dict(DEFAULT_PROFILE, disliked_foods=["버섯"])).allowed)
        self.assertFalse(evaluate_food({"title": "검사", "ingredients": {"": [["cilantro", ""]]}},
                                      dict(DEFAULT_PROFILE, excluded_ingredients=["고수"])).allowed)

    def test_no_false_safe_claim_or_eggplant_match(self):
        decision = evaluate_food({"title": "Eggplant", "ingredients": {"": [["eggplant", ""]]}},
                                 dict(DEFAULT_PROFILE, allergies=["달걀"]))
        self.assertTrue(decision.allowed)
        self.assertTrue(decision.warnings)

    def test_quantity_localization_keeps_original_numbers(self):
        self.assertEqual(amount_ko("1 1/2 cups"), "1 1/2 컵")
        self.assertEqual(amount_ko("2 tablespoons"), "2 큰술")
        self.assertEqual(amount_ko("14.5 ounces"), "14.5 온스")


class APIDataTests(unittest.TestCase):
    def test_malformed_cache_and_response(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "foods.json"
            path.write_text('invalid', encoding="utf-8")
            self.assertEqual(load_catalog(path)["foods"], [])
            path.write_text(json.dumps({"version": 1, "foods": [None, {"source": []}],
                                        "raw": None, "statuses": []}), encoding="utf-8")
            self.assertEqual(load_catalog(path)["foods"], [])
            self.assertEqual(load_catalog(path)["statuses"], {})
        for data in ({"COOKRCP01": None}, {"COOKRCP01": {"RESULT": []}}):
            with self.assertRaises(PublicFoodAPIError):
                _recipe_page(data)

    def test_failed_refresh_preserves_public_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "foods.json"
            recipe = {"RCP_SEQ": "cache-test", "RCP_NM": "테스트용 캐시 음식"}
            path.write_text(json.dumps({"version": 1, "foods": [],
                                        "raw": {"mfds_recipe": [recipe]}, "statuses": {}}), encoding="utf-8")
            error = PublicFoodAPIError("테스트 연결 실패", "CONNECTION")
            with patch("korean_foods.fetch_recipes", side_effect=error), \
                    patch("korean_foods.fetch_mfds_foods", side_effect=error), \
                    patch("korean_foods.fetch_rda_foods", side_effect=error), \
                    patch("korean_foods.fetch_rda_nutrients", side_effect=error):
                result = refresh_catalog(path)
            self.assertEqual(result["raw"]["mfds_recipe"], [recipe])
            self.assertEqual(len(result["statuses"]), 4)
            self.assertTrue(all(not row["ok"] for row in result["statuses"].values()))
            self.assertEqual(make_candidates(result["foods"])[1], {})

    def test_formats_and_auth_errors_are_safe(self):
        xml = b'<response><header><result_Code>200</result_Code></header><body><items><item><food_Code>A1</food_Code></item><item><food_Code>A2</food_Code></item></items><total_Count>2</total_Count></body></response>'
        with patch("public_food_api.load_key", return_value="test-key"), patch("public_food_api._request", return_value=_decode(xml)):
            page = _portal_page("rda_foods", {"Page_No": 1, "Page_Size": 2})
            self.assertEqual(page.total, 2)
            self.assertEqual(len(page.items), 2)
        response = {"response": {"header": {"resultCode": "30", "resultMsg": "secret-value"}}}
        with patch("public_food_api.load_key", return_value="test-key"), patch("public_food_api._request", return_value=response):
            with self.assertRaises(PublicFoodAPIError) as error:
                _portal_page("mfds_nutrition", {})
            self.assertNotIn("secret-value", str(error.exception))
        with self.assertRaises(PublicFoodAPIError):
            _decode(b'<!DOCTYPE a [<!ENTITY a "x">]><a>&a;</a>')

    def test_missing_nutrients_are_excluded(self):
        recipe = normalize_recipe({"RCP_SEQ": "test", "RCP_NM": "가상 레시피",
                                   "RCP_PAT2": "밥", "INFO_ENG": "100", "INFO_CAR": "20",
                                   "INFO_PRO": "3", "INFO_FAT": "1", "INFO_NA": "10"})
        self.assertIsNone(recipe["nutrients"]["fiber_g"])
        self.assertEqual(make_candidates([recipe])[1], {})
        self.assertEqual(number(0), 0)
        self.assertIsNone(number("미제공"))

    def test_serving_conversion_and_deduplication(self):
        # Synthetic arithmetic fixture only. It is never added to the runtime catalog.
        row = {"FOOD_CD": "test", "FOOD_NM_KR": "가상 밥", "FOOD_CAT1_NM": "밥류",
               "SERVING_SIZE": "100g", "DISH_ONE_SERVING": "200g",
               "AMT_NUM1": "100", "AMT_NUM6": "20", "AMT_NUM3": "3", "AMT_NUM4": "1",
               "AMT_NUM24": "0.2", "AMT_NUM7": "1", "AMT_NUM13": "10", "AMT_NUM8": "2"}
        food = normalize_mfds(row)
        self.assertEqual(food["nutrients"]["energy_kcal"], 200)
        self.assertEqual(food["nutrients"]["sodium_mg"], 20)
        self.assertEqual(len(deduplicate([food, copy.deepcopy(food)])), 1)
        candidates, metadata = make_candidates([food])
        self.assertEqual(candidates["bf_items"][0][11], 200)
        self.assertEqual(len(metadata), 1)
        row["SERVING_SIZE"] = "100ml"
        self.assertEqual(make_candidates([normalize_mfds(row)])[1], {})


class AppWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.store = PatientStore(Path(cls.folder.name) / "test.sqlite3")
        cls.patient_id = cls.store.save_patient("가상 검증 환자", DEFAULT_PROFILE)
        empty_catalog = {"foods": [], "statuses": {}}
        with authenticated_context(cls.store), patch(
                "korean_foods.load_catalog", return_value=empty_catalog), patch(
                "meal_engine.load_catalog", return_value=empty_catalog):
            app = authenticated_app(cls.store, str(ROOT / "Home.py"), default_timeout=90)
            app.session_state["active_patient_id"] = cls.patient_id
            app.run()
            next(button for button in app.button if button.label == "추천 식단 생성").click().run(timeout=90)
        if app.exception or app.error:
            raise AssertionError([error.message for error in app.exception] + [error.value for error in app.error])
        cls.result = app.session_state["humblenutri_result"]

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_fallback_and_original_constraints(self):
        result = self.result
        self.assertEqual(result["food_source"], "기존 데모")
        self.assertTrue(result["source_notice"])
        energy, low, high, sugar, carb, satfat, sodium, fiber = IBW_constraints(
            "Female", 165, 65, 40, False, "Sedentary", False, False, False)
        self.assertEqual(result["selected"]["meal_num"].nunique(), 6)
        for _, bundle in result["selected"].groupby("meal_num"):
            self.assertEqual(len(bundle), 6)
            totals = bundle.sum(numeric_only=True)
            self.assertGreaterEqual(totals["calories [cal]"] + 1e-6, energy * .75)
            self.assertLessEqual(totals["calories [cal]"], energy + 1e-6)
            self.assertGreaterEqual(totals["protein [g]"] + 1e-6, low)
            self.assertLessEqual(totals["protein [g]"], high + 1e-6)
            for name, limit in (("sugars [g]", sugar), ("totalCarbohydrate [g]", carb),
                                ("saturatedFat [g]", satfat), ("sodium [mg]", sodium),
                                ("totalFat [g]", energy * .3 / 9)):
                self.assertLessEqual(totals[name], limit + 1e-6)
            self.assertGreaterEqual(totals["dietaryFiber [g]"] + 1e-6, fiber)
            self.assertTrue((nutrition_progress(bundle, result["constraints"])["기준 충족"] == "충족").all())

    def test_history_roundtrip_and_retry(self):
        rows = self.store.list_history(self.patient_id)
        self.assertEqual(len(rows), 1)
        self.store.save_history(self.patient_id, DEFAULT_PROFILE, self.result, rows[0]["id"])
        self.assertEqual(len(self.store.list_history(self.patient_id)), 1)
        restored = self.store.get_history(self.patient_id, rows[0]["id"])
        pd.testing.assert_frame_equal(restored["selected"], self.result["selected"], check_dtype=False)
        other = self.store.save_patient("다른 가상 환자", DEFAULT_PROFILE)
        with self.assertRaises(PatientStoreError):
            self.store.get_history(other, rows[0]["id"])
        self.store.save_history(other, DEFAULT_PROFILE, self.result, "delete-test")
        self.store.delete_patient(other, 1)
        with self.store.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM plan_history WHERE patient_id=?", (other,)).fetchone()[0], 0)
        with self.assertRaises(PatientStoreError):
            self.store.list_history(other)

    def test_corrupt_history_shows_safe_error(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "corrupt.sqlite3")
            patient_id = store.save_patient("가상 데이터 검사", DEFAULT_PROFILE)
            store.save_history(patient_id, DEFAULT_PROFILE, self.result, "damaged")
            self.assertEqual(store.get_history(patient_id, "damaged")["patient_id"], patient_id)
            with store.connection() as connection:
                connection.execute("UPDATE plan_history SET result=? WHERE id=?", ('{"selected": null}', "damaged"))
            with self.assertRaisesRegex(PatientStoreError, "저장된 식단 형식"):
                store.get_history(patient_id, "damaged")

    def test_dashboard_tab_persistence_and_weekly_save(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "weekly.sqlite3")
            patient_id = store.save_patient("가상 주간 환자", DEFAULT_PROFILE)
            result = copy.deepcopy(self.result)
            result["patient_id"] = patient_id
            with authenticated_context(store):
                app = authenticated_app(store, str(ROOT / "Home.py"), default_timeout=90)
                app.session_state["active_patient_id"] = patient_id
                app.session_state["humblenutri_result"] = result
                app.session_state["result_section"] = "영양 대시보드"
                app.run()
                next(radio for radio in app.radio if radio.label == "분석 기간").set_value("일주일 합계").run()
                self.assertFalse(app.exception)
                self.assertEqual(app.session_state["result_section"], "영양 대시보드")
                next(box for box in app.selectbox if box.label == "월요일").set_value(result["selected_numbers"][-1])
                next(button for button in app.button if button.label == "주간 편성 저장").click().run()
                self.assertFalse(app.exception)
                saved = app.session_state["humblenutri_result"]
                self.assertEqual(saved["week_assignment"][0], result["selected_numbers"][-1])
                restored = store.get_history(patient_id, saved["history_id"])
                self.assertEqual(restored["week_assignment"], saved["week_assignment"])

    def test_patient_page_crud(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "patient-ui.sqlite3")
            with authenticated_context(store):
                app = authenticated_app(store, str(ROOT / "Home.py")).run()
                app.switch_page("pages/4_Patients.py").run()
                next(button for button in app.button if button.label == "환자 등록").click().run()
                self.assertTrue(app.error)
                app.text_input[0].set_value("가상 UI 환자")
                next(button for button in app.button if button.label == "환자 등록").click().run()
                patient = store.list_patients()[0]
                self.assertFalse(app.exception)
                next(item for item in app.number_input if item.label == "나이").set_value(48)
                next(button for button in app.button if button.label == "환자 정보 수정").click().run()
                self.assertEqual(store.get_patient(patient["id"])["profile"]["age"], 48)
                store.save_history(patient["id"], DEFAULT_PROFILE, self.result, "ui-delete")
                app.run()
                delete_button = next(button for button in app.button if button.label == "환자 및 식단 이력 삭제")
                self.assertTrue(delete_button.disabled)
                next(box for box in app.checkbox if box.label == "이 환자의 정보와 모든 식단 이력을 삭제합니다.").check().run()
                next(button for button in app.button if button.label == "환자 및 식단 이력 삭제").click().run()
                self.assertFalse(app.exception)
                self.assertEqual(store.list_patients(), [])
                with store.connection() as connection:
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM plan_history WHERE patient_id=?", (patient["id"],)).fetchone()[0], 0)
                with self.assertRaises(PatientStoreError):
                    store.list_history(patient["id"])

    def test_storage_failure_leaves_anonymous_recommendation_available(self):
        with authenticated_context(self.store), patch("patient_store.PatientStore", side_effect=OSError("test")):
            app = authenticated_app(self.store, str(ROOT / "Home.py")).run()
        self.assertFalse(app.exception)
        self.assertTrue(any("저장소" in warning.value for warning in app.warning))
        self.assertTrue(any(button.label == "추천 식단 생성" for button in app.button))

    def test_analysis_pages_and_workbook_errors(self):
        output = BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            self.result["selected"].to_excel(writer, sheet_name="Sheet1", index=False)
            self.result["constraints"].to_excel(writer, sheet_name="Sheet2", index=False)
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "analysis-ui.sqlite3")
            with authenticated_context(store):
                for path in ("pages/1_Get_Meal_Plan_Info.py", "pages/2_Get_Recipe_Info.py"):
                    app = authenticated_app(store, str(ROOT / "Home.py")).run()
                    app.switch_page(path).run()
                    app.file_uploader[0].upload("test.xlsx", output.getvalue()).run()
                    next(button for button in app.button if button.label in ("분석 보기", "레시피 보기")).click().run()
                    self.assertFalse(app.exception)
                    self.assertFalse(app.error)
                    app.file_uploader[0].upload("broken.xlsx", b"invalid").run()
                    self.assertTrue(app.error)
                    self.assertFalse(app.exception)
                    current = authenticated_app(store, str(ROOT / "Home.py")).run()
                    # Analysis pages only need an in-memory plan; do not claim a patient owned by
                    # a different test session, because the authentication gate correctly drops it.
                    current.session_state["humblenutri_result"] = {**self.result, "patient_id": ""}
                    current.switch_page(path).run()
                    next(button for button in current.button if button.label in ("분석 보기", "레시피 보기")).click().run()
                    self.assertFalse(current.exception)
                    self.assertFalse(current.error)
        bad_limits = self.result["constraints"].copy()
        bad_limits.loc[0, "Amount"] = "invalid"
        with self.assertRaises(PlanFileError):
            nutrition_progress(self.result["selected"], bad_limits)

    def test_sorted_bundle_numbers_and_missing_recipe_metadata(self):
        from app_utils import sorted_bundle_numbers
        frame = pd.DataFrame({"meal_num": ["Daily Meals-10", "Daily Meals-2", "Daily Meals-1"]})
        self.assertEqual(sorted_bundle_numbers(frame), ["Daily Meals-1", "Daily Meals-2", "Daily Meals-10"])
        empty_meta = copy.deepcopy(self.result)
        empty_meta["selected"] = empty_meta["selected"].copy()
        empty_meta["selected"]["ingredients"] = [{} for _ in range(len(empty_meta["selected"]))]
        empty_meta["selected"]["directions"] = [[] for _ in range(len(empty_meta["selected"]))]
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "recipe-empty.sqlite3")
            with authenticated_context(store):
                app = authenticated_app(store, str(ROOT / "Home.py")).run()
                app.session_state["humblenutri_result"] = {**empty_meta, "patient_id": ""}
                app.switch_page("pages/2_Get_Recipe_Info.py").run()
                next(button for button in app.button if button.label in ("분석 보기", "레시피 보기")).click().run()
        self.assertFalse(app.exception)
        info_texts = [item.value for item in app.info]
        self.assertTrue(any("재료가 제공되지 않았습니다" in text for text in info_texts))
        self.assertTrue(any("조리법이 제공되지 않았습니다" in text for text in info_texts))

    def test_dashboard_daily_weekly_and_all_limit_states(self):
        bundle = self.result["selected"].query("meal_num == 'Daily Meals-1'")
        current = analyze(bundle, self.result["constraints"])
        self.assertEqual(set(current["상태"]), {"정상 범위"})
        low = bundle.copy()
        low["protein [g]"] = 0
        self.assertEqual(analyze(low, self.result["constraints"]).set_index("영양소").loc["단백질", "상태"], "최소 기준 미달")
        high = bundle.copy()
        high["sodium [mg]"] = 99999  # Error fixture only, never runtime food data.
        self.assertEqual(analyze(high, self.result["constraints"]).set_index("영양소").loc["나트륨", "상태"], "최대 기준 초과")
        expected = sum((totals(self.result["selected"][self.result["selected"]["meal_num"] == number])
                        for number in week_assignment(self.result)))
        pd.testing.assert_series_equal(totals(week_frame(self.result)), expected, check_names=False)

    def test_korean_excel_roundtrip_and_original_numbers(self):
        payload = export_workbook(self.result)
        plans, limits = read_plan_workbook(BytesIO(payload))
        pd.testing.assert_frame_equal(plans[list(totals(plans).index)],
                                      self.result["selected"][list(totals(plans).index)], check_dtype=False)
        from openpyxl import load_workbook
        book = load_workbook(BytesIO(payload))
        self.assertEqual(book["Sheet1"].sheet_state, "hidden")
        self.assertEqual(book["Sheet2"].sheet_state, "hidden")
        self.assertEqual(book.active.title, "식단")
        self.assertEqual(book["식단"]["A1"].value, "식단 번호")
        self.assertTrue(book["식단"]["A2"].value.startswith("식단 묶음"))

    def test_recommendation_explanations_use_actual_values(self):
        bundle = self.result["selected"].query("meal_num == 'Daily Meals-1'")
        profile = dict(DEFAULT_PROFILE, hypertension=True, prediabetes=True, high_cholesterol=True)
        text = " ".join(explain_bundle(bundle, self.result["constraints"], profile))
        self.assertIn(f"{totals(bundle)['sodium [mg]']:.1f}", text)
        self.assertIn("나트륨", text)
        self.assertNotIn("치료합니다", text)
        self.assertIn(f"{bundle.iloc[0]['calories [cal]']:.1f}", " ".join(explain_food(bundle.iloc[0], bundle, self.result["constraints"])))

    def test_replacement_and_history_snapshot(self):
        index = self.result["selected"].index[0]
        choices = alternatives(self.result, index)
        valid = next(choice for choice in choices if choice["allowed"])
        invalid = next(choice for choice in choices if not choice["allowed"])
        with self.assertRaises(ValueError):
            replace_food(self.result, index, invalid["title"])
        original = self.result["selected"].copy(deep=True)
        changed = replace_food(self.result, index, valid["title"])
        pd.testing.assert_frame_equal(self.result["selected"], original)
        # Replacing an older string-only recipe with structured domestic data can
        # widen the recipe columns while preserving every untouched value.
        pd.testing.assert_frame_equal(changed["selected"].drop(index=index), original.drop(index=index),
                                      check_dtype=False)
        self.assertNotEqual(changed["selected"].at[index, "title"], original.at[index, "title"])
        bundle = changed["selected"][changed["selected"]["meal_num"] == original.at[index, "meal_num"]]
        self.assertFalse(violations(bundle, changed["constraints"]))
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "history.sqlite3")
            patient_id = store.save_patient("가상 변경 환자", DEFAULT_PROFILE)
            store.save_history(patient_id, DEFAULT_PROFILE, changed, changed["history_id"])
            restored = store.get_history(patient_id, changed["history_id"])
            self.assertEqual(restored["event_type"], "음식 변경")
            pd.testing.assert_frame_equal(restored["selected"], changed["selected"], check_dtype=False)

    def test_z_food_change_ui_and_saved_history(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PatientStore(Path(directory) / "ui-change.sqlite3")
            patient_id = store.save_patient("가상 대체 환자", DEFAULT_PROFILE)
            result = copy.deepcopy(self.result)
            result["patient_id"] = patient_id
            with authenticated_context(store):
                app = authenticated_app(store, str(ROOT / "Home.py"), default_timeout=90)
                app.session_state["active_patient_id"] = patient_id
                app.session_state["humblenutri_result"] = result
                app.run()
                next(button for button in app.button if button.label == "대체 음식 보기").click().run()
                apply = next(button for button in app.button if button.label == "이 음식으로 변경")
                self.assertFalse(apply.disabled)
                apply.click().run()
                self.assertFalse(app.exception)
                self.assertFalse(app.error)
                self.assertEqual(len(store.list_history(patient_id)), 1)
                self.assertEqual(app.session_state["humblenutri_result"]["event_type"], "음식 변경")


class SolverIntegrationTests(unittest.TestCase):
    def test_korean_meal_structure_with_existing_measured_foods(self):
        # Structural fixture: existing measurements, broad test-only limits.
        groups, _ = candidate_groups(3958, 25, False)
        korean = {"rice": groups["wg_items"][:1], "soup": groups["main_items"][:2],
                  "main": groups["main_items"][2:5], "side": groups["vg_items"][:3]}
        limits = pd.DataFrame({"Amount": ["0", "100000", "100000", "100000", "100000", "100000", "100000", "0", "100000", "0"]})
        with patch("meal_engine.profile_constraints", return_value=limits):
            bundles = korean_bundles(korean, DEFAULT_PROFILE, maximum=1)
        self.assertEqual(set(bundles[0]), set(KOREAN_ROLES))
        self.assertEqual(len(bundles[0]), 11)

    def test_domestic_candidate_is_selected_without_relaxing_limits(self):
        # Reuse an existing recipe's measurements; the renamed candidate is test-only.
        inputs = {}
        for role, pattern in (("bf_items", "bf_items"), ("wg_items", "app_items_wg"),
                              ("vg_items", "app_items_vegie"), ("main_items", "main_items")):
            filename = {"bf_items": "bf_items_3958_filtered_t25.pkl",
                        "wg_items": "app_items_3958_wg_t25.pkl",
                        "vg_items": "app_items_3958_vegie_t25.pkl",
                        "main_items": "main_items_3958_filtered_t25.pkl"}[role]
            with (ROOT / "final_target_items" / filename).open("rb") as handle:
                inputs[role] = pickle.load(handle)
        profile = dict(gender="Female", height=165, weight=65, age=40,
                       after_surgery=False, activity_level="Sedentary", pre_diabetes=False,
                       high_cholesterol=False, hypertension=False)
        baseline, _ = LP_MealBundle(**inputs, **profile, max_bundles=1)
        self.assertTrue(baseline)
        source = baseline[0]["breakfast"]
        renamed = ("가상 통합 시험 음식", *source[1:])
        inputs["bf_items"] = [renamed if item[0] == source[0] else item for item in inputs["bf_items"]]
        result, _ = LP_MealBundle(**inputs, **profile, required_titles={renamed[0]}, max_bundles=1)
        self.assertTrue(result)
        self.assertEqual(result[0]["breakfast"][0], renamed[0])
        self._assert_limits(result[0], profile)

    def test_combined_health_restrictions(self):
        inputs = {}
        for role, filename in {
            "bf_items": "bf_items_3958_filtered_t25.pkl", "wg_items": "app_items_3958_wg_t25.pkl",
            "vg_items": "app_items_3958_vegie_t25.pkl", "main_items": "main_items_3958_filtered_t25.pkl",
        }.items():
            with (ROOT / "final_target_items" / filename).open("rb") as handle:
                inputs[role] = pickle.load(handle)
        profile = dict(gender="Female", height=165, weight=65, age=40,
                       after_surgery=True, activity_level="Sedentary", pre_diabetes=True,
                       high_cholesterol=True, hypertension=True)
        result, _ = LP_MealBundle(**inputs, **profile, max_bundles=1)
        self.assertTrue(result)
        self._assert_limits(result[0], profile)

    def _assert_limits(self, bundle, profile):
        energy, low, high, sugar, carb, satfat, sodium, fiber = IBW_constraints(**profile)
        totals = {index: sum(item[index] for role, item in bundle.items() if role != "objective_value")
                  for index in (11, 12, 13, 15, 16, 17, 18, 19)}
        self.assertGreaterEqual(totals[11] + 1e-6, energy * .75)
        self.assertGreaterEqual(totals[17] + 1e-6, low)
        self.assertGreaterEqual(totals[18] + 1e-6, fiber)
        for index, limit in ((11, energy), (12, satfat), (13, sugar), (15, sodium),
                             (16, carb), (17, high), (19, energy * .3 / 9)):
            self.assertLessEqual(totals[index], limit + 1e-6)


if __name__ == "__main__":
    unittest.main()
