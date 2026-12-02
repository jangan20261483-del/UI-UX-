"""Whole-catalog display checks; no patient records or API calls."""
import ast
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from localization import (PATH, translate, amount_ko, number_tokens,
                          ingredients_ko, _translate)
from meal_engine import load_demo_candidates

ROOT = Path(__file__).resolve().parents[1]


class LocalizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texts = json.loads(PATH.read_text(encoding="utf-8"))["texts"]
        cls.recipes = {}
        for path in (ROOT / "final_target_items").glob("*.pkl"):
            cls.recipes.update({row[0]: row for row in load_demo_candidates(str(path))})

    def test_entire_catalog_keeps_numeric_tokens(self):
        self.assertEqual(len(self.texts), 21067)
        failures = [source for source in self.texts if number_tokens(source) != number_tokens(translate(source))]
        self.assertEqual(failures, [])

    def test_every_original_amount_is_preserved(self):
        for row in self.recipes.values():
            original = ast.literal_eval(row[4])
            localized = ingredients_ko(row[4])
            before = [pair[1] for entries in original.values() for pair in entries]
            after = [pair[1] for entries in localized.values() for pair in entries]
            self.assertEqual(len(before), len(after))
            for source, result in zip(before, after):
                self.assertEqual(number_tokens(source), number_tokens(result), source)

    def test_every_recipe_has_a_display_translation(self):
        for row in self.recipes.values():
            self.assertIn(row[0], self.texts)
            for step in ast.literal_eval(row[3]):
                if any(c.isascii() and c.isalpha() for c in step):
                    self.assertIn(step, self.texts)
            for entries in ast.literal_eval(row[4]).values():
                for name, _ in entries:
                    if any(c.isascii() and c.isalpha() for c in name):
                        self.assertIn(name, self.texts)

    def test_cooking_terms_are_correct_and_not_invented(self):
        cases = {"Boiled eggs": "삶은 달걀", "Shredded Zucchini": "채 썬 주키니호박",
                 "Chicken and Brown Rice Soup": "닭고기 현미 수프",
                 "Sauteed Baby Spinach and Garlic": "어린 시금치 마늘 볶음",
                 "diced carrots": "깍둑썬 당근", "chopped fresh mushrooms": "다진 신선한 버섯"}
        for source, expected in cases.items():
            self.assertEqual(translate(source), expected)

    def test_model_number_change_is_never_accepted(self):
        _translate.cache_clear()
        source = "Preheat test oven to 350 F for 25 minutes."
        with patch("localization._dictionary", return_value={source: "오븐을 180도로 20분 가열합니다."}):
            result = _translate(source, -1)
        self.assertEqual(number_tokens(result), ["350", "25"])

    def test_unknown_ingredient_is_explicit(self):
        self.assertIn("원문 재료 미상", translate("$template2$"))
        self.assertIn("원문 용량 미상", amount_ko("1 cup $template3$"))
        self.assertEqual(number_tokens(amount_ko("1 cup $template3$")), ["1"])

    def test_colliding_translated_groups_keep_all_entries(self):
        original = {"Ingredients": [["salt", "1 teaspoon"]], "재료": [["water", "2 cups"]]}
        translated = ingredients_ko(original)
        self.assertEqual([row[1] for group in translated.values() for row in group], ["1 작은술", "2 컵"])

    def test_source_parser_quantity_marker(self):
        self.assertEqual(amount_ko("0.25 time(s) cup"), "0.25 컵")
        self.assertEqual(number_tokens(amount_ko("1 time(s) 14.5 ounce can")), ["1", "14.5"])


if __name__ == "__main__":
    unittest.main()
