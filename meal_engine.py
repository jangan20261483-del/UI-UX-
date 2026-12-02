"""Recommendation service preserving the original nutritional equations and LP."""
from functools import lru_cache
import io
from pathlib import Path
import pickle
import pickletools
import re
from itertools import permutations, product
from collections import Counter

import pandas as pd
import pulp

from constraints import IBW_constraints
from food_filters import filter_candidates
from korean_foods import load_catalog, make_candidates
from optimize_LP import LP_MealBundle
from patient_store import DEFAULT_PROFILE, validate_profile

DATA_DIR = Path(__file__).resolve().parent / "final_target_items"
FEATURE_COLUMNS = [
    "meal_num", "meal_type", "title", "description", "duration", "directions", "ingredients",
    "direction_size", "ingredients_sizes", "average_rating", "number_of_ratings", "servingsPerRecipe",
    "servingSize [g]", "calories [cal]", "saturatedFat [g]", "sugars [g]", "cholesterol [mg]",
    "sodium [mg]", "totalCarbohydrate [g]", "protein [g]", "dietaryFiber [g]", "totalFat [g]",
    "RRR_macro", "nutri_score", "rec_score",
]
ROLE_GROUP = {"breakfast": "bf_items", "lunch": "main_items", "lunch-side": "vg_items",
              "dinner-main": "main_items", "dinner-side-wg": "wg_items", "dinner-side-vg": "vg_items"}
KOREAN_ROLES = {"bf-rice": "rice", "bf-main": "main", "bf-side": "side", "lunch-rice": "rice",
                "lunch-soup": "soup", "lunch-main": "main", "lunch-side": "side", "dinner-rice": "rice",
                "dinner-soup": "soup", "dinner-main": "main", "dinner-side": "side"}


def is_plain_rice(title):
    """Staples belong in a composed meal, never the single-item breakfast slot."""
    name = re.sub(r"[\s_]+", "", str(title)).lower()
    return any(word in name for word in ("쌀밥", "현미밥", "보리밥", "잡곡밥", "흑미밥", "귀리밥")) or name in {
        "brownrice", "whiterice", "cookedrice", "steamedrice", "boiledrice", "plainrice"}


def korean_role(food):
    category, name = food["category"], food["name"]
    if any(word in category for word in ("국", "탕", "찌개")):
        return "soup"
    # Mixed/fried rice bowls belong in one-bowl meals, never as a side dish with separate rice.
    if "밥" in category or any(word in name for word in ("볶음밥", "비빔밥")):
        return "rice" if is_plain_rice(name) else None
    if "육류" in category and any(word in category for word in ("무침", "찜", "구이", "조림", "볶음", "전")):
        return "main"
    if any(word in category for word in ("나물", "무침", "생채", "숙채", "김치")):
        return "side"
    if any(word in category for word in ("찜", "구이", "조림", "볶음", "전류")):
        # Culinary roles use the published name, never invented nutrient values.
        proteins = ("두부", "달걀", "계란", "메추리알", "쇠고기", "소고기", "돼지", "삼겹", "갈비", "닭", "오리",
                    "불고기", "장조림", "런천미트", "생선", "고등어", "갈치", "꽁치", "삼치", "장어", "조기", "가자미",
                    "연어", "참치", "굴비", "넙치", "노가리", "노래미", "농어", "코다리", "붕어", "아귀", "병어", "양미리",
                    "오징어", "낙지", "주꾸미", "쭈꾸미", "문어", "새우", "조개", "꼬막", "전복", "홍합", "꽃게", "게살",
                    "게맛살", "꼴뚜기", "북어", "황태", "명태", "동태", "대구", "임연수", "해물", "육전", "동그랑땡")
        return "main" if any(word in name for word in proteins) else "side"
    return None


def culinary_family(title):
    for family, words in (
        ('달걀', ('달걀', '계란')), ('두부', ('두부',)), ('닭·오리', ('닭', '오리')),
        ('돼지고기', ('돼지', '삼겹', '제육')), ('소고기', ('소고기', '쇠고기', '육전')),
        ('생선', ('생선', '고등어', '갈치', '조기', '삼치', '연어', '참치', '동태', '북어', '장어')),
        ('해산물', ('해물', '조개', '새우', '오징어', '낙지', '전복', '홍합', '꼬막'))):
        if any(word in title for word in words):
            return family
    return None


@lru_cache(maxsize=128)
def load_demo_candidates(path):
    class PrimitiveOnlyUnpickler(pickle.Unpickler):
        def find_class(self, module, name):
            raise pickle.UnpicklingError("Unsupported recipe object")
    payload = Path(path).read_bytes()
    allowed = {"PROTO", "FRAME", "EMPTY_LIST", "MEMOIZE", "MARK", "SHORT_BINUNICODE", "BINFLOAT",
               "BINUNICODE", "BININT1", "TUPLE", "APPENDS", "STOP", "BINGET", "LONG_BINGET", "BININT2"}
    if len(payload) > 1_000_000 or any(opcode.name not in allowed for opcode, _, _ in pickletools.genops(payload)):
        raise ValueError("추천 데이터 형식이 올바르지 않습니다.")
    items = PrimitiveOnlyUnpickler(io.BytesIO(payload)).load()
    if not isinstance(items, list) or any(not isinstance(row, (list, tuple)) or len(row) != 23 for row in items):
        raise ValueError("추천 데이터 열 구성이 올바르지 않습니다.")
    return items


def candidate_groups(profile_id, threshold=25, include_domestic=True):
    filenames = {"bf_items": f"bf_items_{profile_id}_filtered_t{threshold}.pkl",
                 "wg_items": f"app_items_{profile_id}_wg_t{threshold}.pkl",
                 "vg_items": f"app_items_{profile_id}_vegie_t{threshold}.pkl",
                 "main_items": f"main_items_{profile_id}_filtered_t{threshold}.pkl"}
    groups = {role: list(load_demo_candidates(str(DATA_DIR / name))) for role, name in filenames.items()}
    domestic, metadata = make_candidates(load_catalog()["foods"]) if include_domestic else ({}, {})
    for role, items in domestic.items():
        groups[role] = list({item[0]: item for item in groups[role] + items}.values())
    groups["bf_items"] = [item for item in groups["bf_items"] if not is_plain_rice(item[0])]
    return groups, metadata


def profile_constraints(profile):
    calorie, low, high, sugar, carb, satfat, sodium, fiber = IBW_constraints(
        profile["sex"], profile["height_cm"], profile["weight_kg"], profile["age"],
        profile["after_surgery"], profile["activity"], profile["prediabetes"],
        profile["high_cholesterol"], profile["hypertension"])
    values = [calorie * .75, calorie, carb, calorie * .3 / 9, satfat, sugar, sodium, low, high, fiber]
    return pd.DataFrame({"Nutrients": ["Calories", "", "Carbohydrate", "Total Fat", "Saturated Fat", "Total Sugar",
                                       "Sodium", "Protein", "", "Fiber"],
                         " ": ["more than"] + ["less than"] * 6 + ["more than", "less than", "more than"],
                         "Amount": [f"{value} ({'kcal' if i < 2 else 'mg' if i == 6 else 'g'})"
                                    for i, value in enumerate(values)]})


def korean_groups(foods, profile, return_rejections=False):
    adapted, metadata = make_candidates(foods)
    items = {item[0]: item for group in adapted.values() for item in group}
    groups = {name: [] for name in ("rice", "soup", "main", "side")}
    for food in foods:
        if food["name"] not in items or metadata[food["name"]]["food_id"] != food["id"]:
            continue
        role = korean_role(food)
        if role is None:
            continue
        groups[role].append(items[food["name"]])
    filtered, rejected = filter_candidates(groups, profile)
    return (filtered, metadata, rejected) if return_rejections else (filtered, metadata)


def failure_diagnostics(groups, profile, roles):
    """Necessary bounds explain proven shortages without relaxing any constraint."""
    from nutrition_analysis import nutrient_limits, NUTRIENTS
    missing = sorted({group for group in roles.values() if not groups.get(group)})
    labels = {'rice': '밥', 'soup': '국', 'main': '주찬', 'side': '부찬', 'bf_items': '아침',
              'main_items': '주요리', 'wg_items': '곡류', 'vg_items': '채소 반찬'}
    if missing:
        return ['영양 자료·식품 제외 조건 적용 후 후보가 없는 구성: ' + '·'.join(labels.get(x, x) for x in missing)]
    reasons = []
    for column, (low, high) in nutrient_limits(profile_constraints(profile)).items():
        index = FEATURE_COLUMNS.index(column) - 2
        minimum = sum(min(item[index] for item in groups[group]) for group in roles.values())
        maximum = sum(max(item[index] for item in groups[group]) for group in roles.values())
        label, unit = NUTRIENTS[column][:2]
        if high is not None and minimum > high:
            reasons.append(f'{label}: 가장 낮은 후보 조합도 {minimum:.1f} {unit}으로 상한 {high:.1f} {unit} 초과')
        if low is not None and maximum < low:
            reasons.append(f'{label}: 가장 높은 후보 조합도 {maximum:.1f} {unit}으로 하한 {low:.1f} {unit} 미달')
    return reasons or ['각 영양 제한·중복 제한·식품 제외 조건을 동시에 만족하는 조합을 찾지 못했습니다.']


def balance_korean_bundle(bundle):
    """Reassign measured dishes only within identical roles; daily totals stay exact."""
    slots = {group: [role for role, value in KOREAN_ROLES.items() if value == group]
             for group in ('rice', 'main', 'side', 'soup')}
    if set(bundle) != set(KOREAN_ROLES):
        return bundle
    def score(plan):
        energy = [sum(item[11] for role, item in plan.items() if role.startswith(prefix))
                  for prefix in ('bf-', 'lunch-', 'dinner-')]
        protein = [sum(item[17] for role, item in plan.items() if role.startswith(prefix))
                   for prefix in ('bf-', 'lunch-', 'dinner-')]
        # Equal distribution is a planning preference, never a clinical threshold.
        return sum(sum((value / sum(values) - 1 / 3) ** 2 for value in values)
                   for values in (energy, protein) if sum(values))
    best, best_score = bundle, score(bundle)
    pools = [list(permutations([bundle[role] for role in roles])) for roles in slots.values()]
    for arrangement in product(*pools):
        candidate = {role: item for roles, items in zip(slots.values(), arrangement) for role, item in zip(roles, items)}
        value = score(candidate)
        if value < best_score - 1e-12:
            best, best_score = candidate, value
    return {role: best[role] for role in KOREAN_ROLES}


def korean_bundles(groups, profile, maximum=6):
    if any(not groups[group] for group in KOREAN_ROLES.values()):
        return []
    from nutrition_analysis import nutrient_limits, NUTRIENTS
    limits = nutrient_limits(profile_constraints(profile))
    indexes = {column: FEATURE_COLUMNS.index(column) - 2 for column in NUTRIENTS}
    all_choices = [(role, item) for role, group in KOREAN_ROLES.items() for item in groups[group]]
    problem = pulp.LpProblem("KoreanMeals", pulp.LpMaximize)
    variables = {i: pulp.LpVariable(f"food_{i}", cat="Binary") for i in range(len(all_choices))}
    # Prefer familiar breakfast mains without changing any nutrient/portion value.
    problem += pulp.lpSum(variables[i] * (item[22] + 1 + (
        .01 if role == "bf-main" and any(word in item[0] for word in ("두부", "달걀", "계란")) else 0))
        for i, (role, item) in enumerate(all_choices))
    # Reward diversity when feasible; never remove a nutritionally valid solution.
    coverage = []
    for field, classifier in (('family', culinary_family), ('method', lambda title: next(
            (word for word in ('찜', '구이', '조림', '볶음', '전') if word in title), None))):
        labels = {classifier(item[0]) for role, item in all_choices if role.endswith('-main')} - {None}
        for index, label in enumerate(sorted(labels)):
            covered = pulp.LpVariable(f'{field}_covered_{index}', cat='Binary')
            problem += covered <= pulp.lpSum(variables[i] for i, (role, item) in enumerate(all_choices)
                                            if role.endswith('-main') and classifier(item[0]) == label)
            coverage.append(covered)
    problem.setObjective(problem.objective + .001 * pulp.lpSum(coverage))
    for role in KOREAN_ROLES:
        problem += pulp.lpSum(variables[i] for i, (name, _) in enumerate(all_choices) if name == role) == 1
    for column, (low, high) in limits.items():
        amount = pulp.lpSum(variables[i] * item[indexes[column]] for i, (_, item) in enumerate(all_choices))
        if low is not None:
            problem += amount >= low
        if high is not None:
            problem += amount <= high
    for title in sorted({item[0] for _, item in all_choices}):
        rice = any(item[0] == title for item in groups["rice"])
        problem += pulp.lpSum(variables[i] for i, (_, item) in enumerate(all_choices) if item[0] == title) <= (3 if rice else 1)
    bundles, appearances = [], Counter()
    rice_titles = {item[0] for item in groups["rice"]}
    for _ in range(maximum):
        problem.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=30))
        if problem.status != pulp.LpStatusOptimal:
            break
        chosen = [i for i, variable in variables.items() if pulp.value(variable) > .5]
        bundles.append(balance_korean_bundle({all_choices[i][0]: all_choices[i][1] for i in chosen}))
        problem += pulp.lpSum(variables[i] for i in chosen) <= len(chosen) - 1
        appearances.update({all_choices[i][1][0] for i in chosen} - rice_titles)
        for title, count in appearances.items():
            if count == 2:
                problem += pulp.lpSum(variables[i] for i, (_, item) in enumerate(all_choices)
                                      if item[0] == title) == 0
    return bundles


def generate_plans(profile_id, sex, height_cm, weight_kg, age, after_surgery, activity,
                   prediabetes, high_cholesterol, hypertension, include_domestic=False,
                   restrictions=None, meal_style="기존 구성", allow_foreign_fallback=True):
    profile = validate_profile({**DEFAULT_PROFILE, **(restrictions or {}), "profile_id": profile_id, "sex": sex,
        "height_cm": height_cm, "weight_kg": weight_kg, "age": age, "after_surgery": after_surgery,
        "activity": activity, "prediabetes": prediabetes, "high_cholesterol": high_cholesterol, "hypertension": hypertension})
    foods = load_catalog()["foods"]
    _, metadata = make_candidates(foods) if include_domestic else ({}, {})
    notices, rejected, bundles = [], {}, []
    actual_style = "기존 구성"
    if meal_style == "한국식 우선" and include_domestic:
        groups, korean_metadata, failures = korean_groups(foods, profile, return_rejections=True)
        rejected.update(failures)
        bundles = korean_bundles(groups, profile)
        if bundles:
            metadata, actual_style = korean_metadata, "한국식 구성"
            include_domestic = True
        else:
            missing = [label for role, label in (("rice", "밥"), ("soup", "국"), ("main", "주찬"), ("side", "부찬")) if not groups[role]]
            reason = "제외 조건 적용 후 확인된 " + "·".join(missing) + " 자료 부족" if missing else "국내 음식만으로 모든 영양 제한을 충족하는 조합 없음"
            detail_diag = failure_diagnostics(groups, profile, KOREAN_ROLES)
            if not allow_foreign_fallback:
                notices.append(reason + ": 사용자가 해외 내장 레시피 자동 대체를 허용하지 않아 추천을 중단했습니다.")
                notices.extend(detail_diag)
                empty = pd.DataFrame(columns=FEATURE_COLUMNS)
                empty.attrs.update(source_used="국내 음식 포함", source_notice=" ".join(notices),
                                   meal_style="한국식 구성(미생성)", excluded_count=len(rejected), foreign_count=0)
                return empty, profile_constraints(profile)
            notices.append(reason + ": 영양 제한을 유지한 기존 구성으로 대체했습니다. 밥만 있는 아침은 제외했습니다.")
            notices.extend(detail_diag)
    if include_domestic and not metadata:
        if not allow_foreign_fallback:
            notices.append("추천에 사용할 국내 음식의 영양 자료가 부족하며 해외 내장 레시피 대체를 허용하지 않았습니다.")
            empty = pd.DataFrame(columns=FEATURE_COLUMNS)
            empty.attrs.update(source_used="국내 음식 포함", source_notice=" ".join(notices),
                               meal_style="국내 전용(미생성)", excluded_count=len(rejected), foreign_count=0)
            return empty, profile_constraints(profile)
        notices.append("현재 추천에 사용할 국내 음식의 영양 자료가 부족하여 기존 내장 데이터로 생성했습니다.")
        include_domestic = False
    if not bundles:
        for threshold in range(5, 26, 5):
            groups, metadata = candidate_groups(profile_id, threshold, include_domestic)
            groups, failures = filter_candidates(groups, profile)
            rejected.update(failures)
            if any(not values for values in groups.values()):
                continue
            eligible_domestic = sorted(set(metadata) & {item[0] for items in groups.values() for item in items})
            found, _ = LP_MealBundle(**groups, gender=sex, height=height_cm, weight=weight_kg, age=age,
                after_surgery=after_surgery, activity_level=activity, pre_diabetes=prediabetes,
                high_cholesterol=high_cholesterol, hypertension=hypertension,
                required_titles=eligible_domestic if include_domestic else None,
                prefer_domestic=include_domestic,
                max_bundles=6 if include_domestic else 50)
            bundles.extend(found)
            if include_domestic and len(bundles) >= 6:
                break
    if not bundles and include_domestic:
        plans, limits = generate_plans(profile_id, sex, height_cm, weight_kg, age, after_surgery,
            activity, prediabetes, high_cholesterol, hypertension, False, profile, "기존 구성")
        fallback_notice = plans.attrs.get("source_notice", "")
        if plans.empty:
            plans.attrs["source_notice"] = " ".join(part for part in [*notices, fallback_notice] if part)
        else:
            plans.attrs["source_notice"] = " ".join([*notices, "국내 음식을 포함한 조합이 영양·식품 제외 조건을 충족하지 않아 내장 데이터로 대체했습니다."])
        return plans, limits
    rows = [(f"Daily Meals-{i}", role, *item) for i, bundle in enumerate(bundles, 1)
            for role, item in bundle.items() if role != "objective_value" and item is not None]
    if not bundles:
        notices.extend(failure_diagnostics(groups, profile, ROLE_GROUP))
    plans = pd.DataFrame(rows, columns=FEATURE_COLUMNS)
    for column in ("data_source", "food_id", "nutrition_note", "serving_basis", "duration_known", "unknown_nutrients"):
        plans[column] = plans["title"].map(lambda name: metadata.get(name, {}).get(column))
    plans["data_source"] = plans["data_source"].fillna("기존 해외 내장 레시피")
    plans["duration_known"] = plans["duration_known"].fillna(True).astype(bool)
    foreign_count = int((plans["data_source"] == "기존 해외 내장 레시피").sum()) if not plans.empty else 0
    plans.attrs.update(source_used="국내 음식 포함" if include_domestic else "기존 데모",
                       source_notice=" ".join(notices), meal_style=actual_style,
                       excluded_count=len(rejected), foreign_count=foreign_count)
    return plans, profile_constraints(profile)


def select_diverse(plans, maximum=6):
    groups = [(number, group) for number, group in plans.groupby("meal_num", sort=False)]
    counts, selected, signatures = Counter(), [], set()
    staples = set(plans.loc[plans["meal_type"].isin([role for role, group in KOREAN_ROLES.items() if group == "rice"]), "title"])
    while groups and len(selected) < maximum:
        groups.sort(key=lambda pair: (sum(counts[title] for title in pair[1]["title"]),
                                      -float(pair[1]["rec_score"].sum())))
        number, group = groups.pop(0)
        signature = tuple(sorted(group["title"]))
        if signature in signatures or any(counts[title] >= 2 for title in set(group["title"]) - staples):
            continue
        selected.append(number)
        counts.update(set(group["title"]) - staples)
        signatures.add(signature)
    result = plans[plans["meal_num"].isin(selected)].copy().reset_index(drop=True)
    rename = {old: f"Daily Meals-{i + 1}" for i, old in enumerate(selected)}
    result["meal_num"] = result["meal_num"].map(rename)
    return result, list(rename.values())
