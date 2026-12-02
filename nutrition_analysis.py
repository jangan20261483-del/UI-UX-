"""Actual daily/weekly calculations and deterministic Korean explanations."""
import math
import pandas as pd
from app_utils import PlanFileError, MEAL_LABELS

NUTRIENTS = {
    "calories [cal]": ("열량", "kcal", 0, 1),
    "totalCarbohydrate [g]": ("탄수화물", "g", None, 2),
    "protein [g]": ("단백질", "g", 7, 8),
    "totalFat [g]": ("지방", "g", None, 3),
    "saturatedFat [g]": ("포화지방", "g", None, 4),
    "sugars [g]": ("당류", "g", None, 5),
    "sodium [mg]": ("나트륨", "mg", None, 6),
    "dietaryFiber [g]": ("식이섬유", "g", 9, None),
}
DAYS = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]


def nutrient_limits(constraints, multiplier=1):
    import re
    values = [float(re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))[0])
              for value in constraints["Amount"].iloc[:10]]
    return {column: (values[lower] * multiplier if lower is not None else None,
                     values[upper] * multiplier if upper is not None else None)
            for column, (_, _, lower, upper) in NUTRIENTS.items()}


def totals(frame):
    data = frame[list(NUTRIENTS)].apply(pd.to_numeric, errors="coerce")
    if data.empty or data.isna().any().any() or not data.map(lambda x: math.isfinite(x) and x >= 0).all().all():
        raise PlanFileError("실제 영양성분이 누락되거나 유효하지 않아 계산할 수 없습니다.")
    return data.sum()


def analyze(frame, constraints, multiplier=1):
    amounts, limits = totals(frame), nutrient_limits(constraints, multiplier)
    rows = []
    for column, (label, unit, _, _) in NUTRIENTS.items():
        value = float(amounts[column])
        lower, upper = limits[column]
        status = "최소 기준 미달" if lower is not None and value < lower - 1e-6 else (
            "최대 기준 초과" if upper is not None and value > upper + 1e-6 else "정상 범위")
        reference = upper if upper is not None else lower
        rows.append({"영양소": label, "단위": unit, "실제 함량": value, "최소 기준": lower,
                     "최대 기준": upper, "기준 대비 (%)": value / reference * 100 if reference else 0,
                     "상태": status, "column": column})
    return pd.DataFrame(rows)


def violations(frame, constraints):
    summary = analyze(frame, constraints)
    return [f"{row['영양소']} {row['상태']} ({row['실제 함량']:.1f} {row['단위']})"
            for row in summary.to_dict("records") if row["상태"] != "정상 범위"]


def meal_period(role):
    return "아침" if role.startswith(("breakfast", "bf-")) else "점심" if role.startswith("lunch") else "저녁"


def meal_comparison(frame):
    result = frame.copy()
    result["식사"] = result["meal_type"].map(meal_period)
    return result.groupby("식사")[list(NUTRIENTS)].sum().reindex(["아침", "점심", "저녁"]).fillna(0)


def week_assignment(result):
    numbers = result["selected_numbers"]
    saved = result.get("week_assignment")
    return saved if saved and len(saved) == 7 and all(x in numbers for x in saved) else [numbers[i % len(numbers)] for i in range(7)]


def week_frame(result):
    return pd.concat([result["selected"][result["selected"]["meal_num"] == number]
                      for number in week_assignment(result)], ignore_index=True)


def explain_bundle(frame, constraints, profile):
    summary = analyze(frame, constraints)
    rows = summary.set_index("영양소")
    reasons = [f"이 식단은 실제 음식별 함량을 합산하여 8개 영양소의 최소·최대 기준을 검사했습니다."]
    for field, name, nutrient in (("hypertension", "고혈압", "나트륨"),
                                  ("prediabetes", "당뇨 전단계", "당류"),
                                  ("high_cholesterol", "고콜레스테롤", "포화지방")):
        if profile.get(field):
            row = rows.loc[nutrient]
            reasons.append(f"{name} 조건에 적용된 {nutrient} 상한 {row['최대 기준']:.1f} {row['단위']}에 대해 "
                           f"실제 합계는 {row['실제 함량']:.1f} {row['단위']}이며, {row['상태']}입니다.")
    protein = rows.loc["단백질"]
    reasons.append(f"단백질 {protein['실제 함량']:.1f} g은 적용 범위 "
                   f"{protein['최소 기준']:.1f}~{protein['최대 기준']:.1f} g와 비교해 {protein['상태']}입니다.")
    if profile.get("allergies"):
        reasons.append("선택 알레르겐 및 성분이 불명확한 복합 재료를 원문 재료명으로 걸렀습니다. 제품별 교차접촉 여부는 확인되지 않았습니다.")
    if profile.get("disliked_foods") or profile.get("excluded_ingredients"):
        reasons.append("직접 제외한 재료와 기피 식품을 원문·한국어 재료명으로 확인했습니다.")
    return reasons


def weekly_summary(result):
    """Daily failures remain visible even when weekly averages look normal."""
    rows = []
    for day, number in zip(DAYS, week_assignment(result)):
        frame = result['selected'][result['selected'].meal_num == number]
        actual = totals(frame)
        failures = violations(frame, result['constraints'])
        rows.append({'요일': day, '식단': number, **actual.to_dict(),
                     '판정': '정상 범위' if not failures else ' / '.join(failures)})
    daily = pd.DataFrame(rows)
    average = analyze(week_frame(result), result['constraints'], multiplier=7)
    for column in ('실제 함량', '최소 기준', '최대 기준'):
        average[column] = average[column] / 7
    return daily, average


def explain_food(row, frame, constraints):
    limits = nutrient_limits(constraints)
    total = totals(frame)
    return [f"{label} {float(row[column]):.1f} {unit} · 하루 식단 {float(total[column]):.1f} {unit} 중 "
            f"{float(row[column]) / total[column] * 100 if total[column] else 0:.1f}%"
            for column, label, unit in (("calories [cal]", "열량", "kcal"), ("sodium [mg]", "나트륨", "mg"),
                                       ("sugars [g]", "당류", "g"), ("saturatedFat [g]", "포화지방", "g"))]
