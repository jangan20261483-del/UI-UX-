"""Shared, defensive helpers for the HumbleNutri Streamlit pages."""

from __future__ import annotations

import ast
import math
import re
from typing import Any

import pandas as pd


PLAN_COLUMNS = {
    "meal_num",
    "meal_type",
    "title",
    "duration",
    "servingsPerRecipe",
    "servingSize [g]",
    "calories [cal]",
    "totalCarbohydrate [g]",
    "totalFat [g]",
    "saturatedFat [g]",
    "sugars [g]",
    "sodium [mg]",
    "protein [g]",
    "dietaryFiber [g]",
    "ingredients",
    "directions",
    "average_rating",
    "cholesterol [mg]",
    "rec_score",
}


class PlanFileError(ValueError):
    """An uploaded workbook is missing required HumbleNutri data."""


def localize_constraints(constraints: pd.DataFrame) -> pd.DataFrame:
    display = constraints.iloc[:10].copy()
    display["Nutrients"] = ["열량", "열량", "탄수화물", "총 지방", "포화지방", "당류",
                            "나트륨", "단백질", "단백질", "식이섬유"]
    display[" "] = ["이상", "이하", "이하", "이하", "이하", "이하", "이하", "이상", "이하", "이상"]
    display["Amount"] = display["Amount"].map(
        lambda value: re.sub(r"\d+\.\d+", lambda match: f"{float(match[0]):.1f}", str(value))
    )
    return display.rename(columns={"Nutrients": "영양소", " ": "제한", "Amount": "기준량"})


def bundle_label(value) -> str:
    return re.sub(r"^Daily Meals-(\d+)$", r"식단 묶음 \1", str(value))


def sorted_bundle_numbers(plans: pd.DataFrame) -> list[str]:
    """Sort bundle identifiers numerically so Daily Meals-10 follows Daily Meals-9."""
    return sorted(
        plans["meal_num"].dropna().astype(str).unique(),
        key=lambda value: (0, int(value.rsplit("-", 1)[-1])) if value.rsplit("-", 1)[-1].isdigit() else (1, value),
    )


def localize_plan(plan: pd.DataFrame) -> pd.DataFrame:
    labels = {
        "meal_num": "식단 묶음", "meal_type": "식사", "title": "음식",
        "servingSize [g]": "제공량 (g)", "calories [cal]": "열량 (kcal)",
        "protein [g]": "단백질 (g)", "sodium [mg]": "나트륨 (mg)",
        "data_source": "출처", "serving_basis": "제공량 기준",
        "nutrition_note": "영양성분 계산 방식",
    }
    display = plan[[name for name in labels if name in plan]].copy()
    if "meal_num" in display:
        display["meal_num"] = display["meal_num"].map(bundle_label)
    display["meal_type"] = display["meal_type"].map(MEAL_LABELS).fillna(display["meal_type"])
    return display.rename(columns=labels)


def read_plan_workbook(uploaded_file: Any) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read and validate the two-sheet workbook exported by HumbleNutri."""
    if getattr(uploaded_file, "size", 0) > 10_000_000:
        raise PlanFileError("파일이 10 MB를 초과합니다. HumbleNutri에서 생성한 식단 Excel 파일을 선택해 주세요.")
    try:
        workbook = pd.ExcelFile(uploaded_file)
        if not {"Sheet1", "Sheet2"}.issubset(workbook.sheet_names):
            raise PlanFileError("필수 시트인 Sheet1(식단)과 Sheet2(영양 기준)를 찾지 못했습니다.")
        plans = pd.read_excel(workbook, sheet_name="Sheet1")
        constraints = pd.read_excel(workbook, sheet_name="Sheet2")
    except PlanFileError:
        raise
    except Exception as exc:
        raise PlanFileError("엑셀 파일을 읽을 수 없습니다. HumbleNutri에서 내려받은 .xlsx 파일인지 확인해 주세요.") from exc

    missing = sorted(PLAN_COLUMNS.difference(plans.columns))
    if missing:
        raise PlanFileError("식단 시트에 필요한 열이 없습니다: " + ", ".join(missing))
    if not {"Nutrients", "Amount"}.issubset(constraints.columns):
        raise PlanFileError("영양 기준 시트에 Nutrients와 Amount 열이 필요합니다.")
    if plans.empty:
        raise PlanFileError("식단 시트에 식단 데이터가 없습니다.")
    if constraints.empty or len(constraints) < 10:
        raise PlanFileError("영양 기준 시트의 항목이 부족합니다. HumbleNutri에서 새 파일을 내려받아 주세요.")
    expected_constraint_rows = [
        "Calories", "", "Carbohydrate", "Total Fat", "Saturated Fat", "Total Sugar",
        "Sodium", "Protein", "", "Fiber",
    ]
    actual_constraint_rows = constraints["Nutrients"].fillna("").astype(str).tolist()
    if actual_constraint_rows[:10] != expected_constraint_rows:
        raise PlanFileError("영양 기준 항목의 구성 순서가 이 앱의 Excel 형식과 다릅니다.")
    numeric_columns = {
        "duration", "average_rating", "servingsPerRecipe", "servingSize [g]",
        "calories [cal]", "saturatedFat [g]", "sugars [g]", "cholesterol [mg]", "sodium [mg]",
        "totalCarbohydrate [g]", "protein [g]", "dietaryFiber [g]", "totalFat [g]", "rec_score",
    }
    if "number_of_ratings" in plans.columns:
        numeric_columns.add("number_of_ratings")
    for column in numeric_columns:
        original = plans[column]
        converted = pd.to_numeric(original, errors="coerce")
        if (original.notna() & converted.isna()).any():
            raise PlanFileError(f"식단 시트의 {column} 열에 숫자가 아닌 값이 있습니다.")
        plans[column] = converted
    required_nutrients = {
        "calories [cal]", "totalCarbohydrate [g]", "totalFat [g]", "saturatedFat [g]",
        "sugars [g]", "sodium [mg]", "protein [g]", "dietaryFiber [g]",
    }
    for column in required_nutrients:
        if plans[column].isna().any() or not plans[column].map(lambda value: math.isfinite(value) and value >= 0).all():
            raise PlanFileError("필수 영양성분에 누락되거나 유효하지 않은 값이 있습니다.")
    constraint_targets(constraints)
    return plans, constraints


def parse_literal(value: Any, expected_type: type, field_name: str) -> Any:
    """Parse Python-literal recipe data without evaluating executable code."""
    if isinstance(value, expected_type):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field_name} 형식이 올바르지 않습니다.")
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"{field_name} 데이터를 해석할 수 없습니다.") from exc
    if not isinstance(parsed, expected_type):
        raise ValueError(f"{field_name} 데이터 형식이 올바르지 않습니다.")
    return parsed


def constraint_targets(constraints: pd.DataFrame) -> dict[str, float]:
    """Extract the fixed constraint rows from the workbook format this app exports."""
    raw = constraints["Amount"].astype(str).tolist()
    values: list[float] = []
    for item in raw:
        match = re.search(r"-?\d+(?:\.\d+)?", item.replace(",", ""))
        if not match:
            raise PlanFileError("영양 기준 시트의 Amount 값에서 숫자를 읽을 수 없습니다.")
        values.append(float(match.group()))
    if len(values) < 10 or any(not math.isfinite(value) or value <= 0 for value in values):
        raise PlanFileError("영양 기준은 유효한 양수여야 합니다.")
    return {
        "calories [cal]": values[1],
        "totalCarbohydrate [g]": values[2],
        "totalFat [g]": values[3],
        "saturatedFat [g]": values[4],
        "sugars [g]": values[5],
        "sodium [mg]": values[6],
        "protein [g]": values[7],
        "dietaryFiber [g]": values[9],
    }


def nutrition_progress(bundle: pd.DataFrame, constraints: pd.DataFrame) -> pd.DataFrame:
    """Summarize nutrient amounts against this export's caps and minimums."""
    targets = constraint_targets(constraints)
    roles = {
        "calories [cal]": ("열량", "상한", "limit"),
        "totalCarbohydrate [g]": ("탄수화물", "상한", "limit"),
        "totalFat [g]": ("총 지방", "상한", "limit"),
        "saturatedFat [g]": ("포화 지방", "상한", "limit"),
        "sugars [g]": ("당류", "상한", "limit"),
        "sodium [mg]": ("나트륨", "상한", "limit"),
        "protein [g]": ("단백질", "최소 기준", "minimum"),
        "dietaryFiber [g]": ("식이섬유", "최소 기준", "minimum"),
    }
    units = {"calories [cal]": "kcal", "sodium [mg]": "mg"}
    unknown_names = {
        "saturatedFat [g]": "saturated_fat_g", "sugars [g]": "sugar_g",
        "dietaryFiber [g]": "fiber_g",
    }
    rows = []
    for column, (label, target_label, direction) in roles.items():
        numeric = pd.to_numeric(bundle[column], errors="coerce")
        if numeric.isna().any() or not numeric.map(lambda value: math.isfinite(value) and value >= 0).all():
            raise PlanFileError("필수 영양성분에 누락되거나 유효하지 않은 값이 있습니다.")
        amount = numeric.sum()
        target = targets[column]
        percent = amount / target * 100 if target else 0
        compliant = amount <= target + 1e-6 if direction == "limit" else amount >= target - 1e-6
        unknown = bundle.get("unknown_nutrients", pd.Series(dtype=str)).fillna("").astype(str)
        if column in unknown_names and unknown.str.contains(unknown_names[column], regex=False).any():
            raise PlanFileError("미확인 영양성분이 표시된 식단은 비교할 수 없습니다. 확인된 자료로 다시 생성해 주세요.")
        rows.append({
            "영양소": f"{label} ({units.get(column, 'g')})",
            "식단 합계": round(float(amount), 1),
            "기준": round(float(target), 1),
            "기준 유형": target_label,
            "기준 충족": "충족" if compliant else "기준 벗어남",
            "기준 대비 (%)": round(float(percent), 1),
            "계산값 유형": "제공된 함량",
        })
    return pd.DataFrame(rows)


MEAL_LABELS = {
    "breakfast": "아침",
    "lunch": "점심 주 요리",
    "lunch-side": "점심 채소 반찬",
    "dinner-main": "저녁 주 요리",
    "dinner-side-wg": "저녁 통곡물 반찬",
    "dinner-side-vg": "저녁 채소 반찬",
    "bf-rice": "아침 밥", "bf-main": "아침 주찬", "bf-side": "아침 부찬",
    "lunch-rice": "점심 밥", "lunch-soup": "점심 국", "lunch-main": "점심 주찬",
    "dinner-rice": "저녁 밥", "dinner-soup": "저녁 국", "dinner-side": "저녁 부찬",
}


def bundle_meals(bundle: pd.DataFrame) -> pd.DataFrame:
    """Return bundle rows in the meal order used by the application."""
    order = {name: index for index, name in enumerate(
        ["breakfast", "lunch", "lunch-side", "dinner-main", "dinner-side-wg", "dinner-side-vg"]
    )}
    result = bundle.copy()
    result["meal_type"] = result["meal_type"].astype(str)
    result["_order"] = result["meal_type"].map(order).fillna(len(order))
    return result.sort_values("_order", kind="stable").drop(columns="_order").reset_index(drop=True)
