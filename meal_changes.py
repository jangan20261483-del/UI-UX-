"""Single-food replacements validated against the complete daily bundle."""
import copy
import uuid
import pandas as pd

from food_filters import evaluate_food
from korean_foods import load_catalog
from meal_engine import FEATURE_COLUMNS, ROLE_GROUP, KOREAN_ROLES, candidate_groups, korean_groups
from nutrition_analysis import NUTRIENTS, violations
from patient_store import validate_profile


def alternatives(result, row_index):
    frame = result["selected"]
    current = frame.loc[row_index]
    profile = validate_profile(result["input_profile"])
    if result.get("meal_style") == "한국식 구성":
        groups, metadata = korean_groups(load_catalog()["foods"], profile)
        pool = groups.get(KOREAN_ROLES.get(current["meal_type"]), [])
    else:
        pool_by_name, metadata = {}, {}
        for threshold in range(5, 26, 5):
            groups, meta = candidate_groups(profile["profile_id"], threshold, True)
            metadata.update(meta)
            for item in groups.get(ROLE_GROUP.get(current["meal_type"]), []):
                pool_by_name[item[0]] = item
        pool = list(pool_by_name.values())
    same_day = frame[frame["meal_num"] == current["meal_num"]]
    other_names = set(same_day.drop(index=row_index)["title"])
    counts = frame.drop(index=row_index).groupby("title")["meal_num"].nunique()
    options = []
    for item in pool:
        if item[0] == current["title"]:
            continue
        decision = evaluate_food(item, profile)
        reasons = list(decision.reasons)
        staple = result.get("meal_style") == "한국식 구성" and KOREAN_ROLES.get(current["meal_type"]) == "rice"
        if item[0] in other_names and not staple:
            reasons.append("동일한 하루 식단에 이미 포함된 음식")
        if counts.get(item[0], 0) >= 2 and not staple:
            reasons.append("이미 두 개 식단 묶음에 포함되어 반복 제한 적용")
        row = dict(zip(FEATURE_COLUMNS[2:], item))
        row.update(metadata.get(item[0], {}))
        row.setdefault("data_source", "기존 해외 내장 레시피")
        row.setdefault("duration_known", True)
        trial = same_day[list(NUTRIENTS)].astype(float).copy()
        for column in NUTRIENTS:
            trial.at[row_index, column] = row[column]
        reasons.extend(violations(trial, result["constraints"]))
        options.append({"title": item[0], "row": row, "allowed": not reasons,
                        "reasons": reasons, "warnings": decision.warnings})
    return sorted(options, key=lambda value: (not value["allowed"], not bool(value["row"].get("food_id")),
                                              -float(value["row"].get("rec_score", 0))))


def replace_food(result, row_index, candidate_title):
    # Recompute at commit time; a stale selection must not bypass restrictions.
    chosen = next((item for item in alternatives(result, row_index) if item["title"] == candidate_title), None)
    if not chosen or not chosen["allowed"]:
        raise ValueError("현재 조건에서 선택할 수 없는 대체 음식입니다.")
    changed = copy.deepcopy(result)
    for column, default in (("data_source", "기존 해외 내장 레시피"), ("duration_known", True),
                            ("food_id", None), ("nutrition_note", None), ("serving_basis", None), ("unknown_nutrients", None)):
        if column not in changed["selected"]:
            changed["selected"][column] = default
    previous = changed["selected"].loc[row_index, "title"]
    for column in ("directions", "ingredients"):
        if isinstance(chosen["row"].get(column), (list, dict)):
            changed["selected"][column] = changed["selected"][column].astype(object)
    for column in changed["selected"].columns:
        if column in ("meal_num", "meal_type"):
            continue
        changed["selected"].at[row_index, column] = chosen["row"].get(column)
    changed["plans"] = changed["selected"].copy()
    changed["parent_history_id"] = result.get("history_id")
    changed["history_id"] = uuid.uuid4().hex
    changed["event_type"] = "음식 변경"
    changed["change"] = {"from": previous, "to": candidate_title,
                         "meal_num": changed["selected"].at[row_index, "meal_num"],
                         "meal_type": changed["selected"].at[row_index, "meal_type"]}
    changed.pop("history_created_at", None)
    return changed
