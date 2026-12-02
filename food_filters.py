"""Conservative ingredient exclusions, independent from display translations."""
from dataclasses import dataclass, field
import re
import unicodedata
from localization import literal, translate

ALLERGENS = {
    "우유": ["milk", "butter", "cream", "cheese", "yogurt", "yoghurt", "whey", "casein", "ghee", "우유", "버터", "치즈", "크림", "유청", "요거트"],
    "달걀": ["egg", "eggs", "mayonnaise", "meringue", "albumin", "달걀", "계란", "마요네즈", "난백", "난황"],
    "밀": ["wheat", "flour", "bread", "breadcrumbs", "pasta", "spaghetti", "macaroni", "couscous", "semolina", "bulgur", "soy sauce", "밀가루", "통밀", "빵", "파스타", "국수", "간장"],
    "대두": ["soy", "soya", "soybean", "tofu", "tempeh", "edamame", "miso", "대두", "두부", "간장", "된장", "콩기름", "두유"],
    "땅콩": ["peanut", "peanuts", "groundnut", "groundnuts", "땅콩"],
    "견과류": ["almond", "almonds", "walnut", "walnuts", "cashew", "cashews", "pecan", "pecans", "pistachio", "hazelnut", "macadamia", "pine nuts", "호두", "아몬드", "캐슈", "잣", "피스타치오", "견과", "헤이즐넛"],
    "갑각류": ["shrimp", "shrimps", "prawn", "prawns", "crab", "lobster", "crayfish", "새우", "꽃게", "대게", "게살", "랍스터", "가재"],
    "메밀": ["buckwheat", "soba", "메밀"],
}
# Ingredient aliases follow the source names; they are not clinical diagnoses.
# References: https://www.foodallergy.org/living-food-allergy/food-allergy-essentials/common-allergens/milk
# https://www.foodauthority.nsw.gov.au/consumer/food-allergies/food-allergens/tree-nuts
ALLERGENS["우유"] += ["buttermilk", "caseinate", "caseinates", "curd", "curds", "kefir", "lactoglobulin", "lactalbumin", "dairy", "parmesan", "mozzarella", "feta", "ricotta", "cheddar", "gouda", "brie", "mascarpone", "버터밀크", "카제인", "분유", "유제품"]
ALLERGENS["견과류"] += ["nuts", "nut", "pistachios", "hazelnuts", "macadamias", "brazil nuts", "pine nut", "pinenuts", "marzipan", "praline", "피칸", "브라질너트", "마카다미아"]
ALLERGENS["대두"] += ["soybeans", "tamari", "shoyu", "soyflour", "soyprotein", "콩가루", "대두유"]
ALLERGENS["밀"] += ["spelt", "durum", "farro", "seitan", "orzo", "tortilla", "tortillas", "noodles", "cracker", "crackers", "wheatmeal", "gluten", "수제비", "또띠아"]
ALLERGENS["달걀"] += ["albumen", "ovalbumin", "eggwhite", "eggwhites", "eggnog", "흰자", "노른자"]
ALLERGENS["갑각류"] += ["crabs", "lobsters", "crawfish", "krill", "새우젓", "크릴"]
ALIASES = {
    "소고기": ["beef", "steak"], "쇠고기": ["beef", "steak"], "돼지고기": ["pork", "bacon", "ham"],
    "닭고기": ["chicken"], "생선": ["fish", "salmon", "tuna", "cod"], "버섯": ["mushroom", "mushrooms"],
    "고수": ["cilantro", "coriander"], "양파": ["onion", "onions"], "마늘": ["garlic"],
    "토마토": ["tomato", "tomatoes"], "오이": ["cucumber"], "가지": ["eggplant", "aubergine"],
    "브로콜리": ["broccoli"], "시금치": ["spinach"], "옥수수": ["corn"], "당근": ["carrot", "carrots"],
}
AMBIGUOUS = re.compile(r"\$template\d+\$|unknown|seasoning mix|soup mix|cake mix|dressing|sauce|stock|broth|chocolate|margarine|pesto|bread|pasta|육수|소스|드레싱|양념장|초콜릿|마가린|페스토", re.I)


def match_term(term, text):
    term = unicodedata.normalize("NFKC", str(term)).casefold().strip()
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    if re.search(r"[가-힣]", term):
        return term in text
    return bool(re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", text))


@dataclass
class FilterDecision:
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def evaluate_food(item, profile):
    if not any(profile.get(key) for key in ("allergies", "excluded_ingredients", "disliked_foods")):
        return FilterDecision(True)
    title = item[0] if not isinstance(item, dict) else item["title"]
    raw = item[4] if not isinstance(item, dict) else item.get("ingredients")
    ingredients = literal(raw, dict)
    names = [str(entry[0]) for entries in ingredients.values() if isinstance(entries, (list, tuple))
             for entry in entries if isinstance(entry, (list, tuple)) and len(entry) == 2]
    source = " ".join([title, *names])
    display = " ".join(translate(name) for name in [title, *names]) if profile.get("excluded_ingredients") or profile.get("disliked_foods") else ""
    reasons, warnings = [], []
    allergies = profile.get("allergies", [])
    for allergy in allergies:
        if any(match_term(term, source) for term in ALLERGENS.get(allergy, [allergy])):
            reasons.append(f"알레르기 제외: {allergy}")
    if allergies and (not names or AMBIGUOUS.search(" ".join(names))):
        reasons.append("알레르기 성분을 확인하기 어려운 재료 또는 복합 양념 포함")
    for key, label in (("excluded_ingredients", "직접 제외 재료"), ("disliked_foods", "기피 식품")):
        for term in profile.get(key, []):
            aliases = [term, *ALIASES.get(term, []), *ALLERGENS.get(term, [])]
            if any(match_term(alias, source) or match_term(alias, display) for alias in aliases):
                reasons.append(f"{label}: {term}")
        if profile.get(key) and (not names or "$template" in source):
            reasons.append("원문 재료가 불완전하여 제외 조건 확인 불가")
    if allergies and not reasons:
        warnings.append("표기 재료에서 선택 알레르겐이 검출되지 않았습니다. 제품 표시·교차접촉 정보는 미확인이므로 안전 보증이 아닙니다.")
    return FilterDecision(not reasons, list(dict.fromkeys(reasons)), warnings)


def filter_candidates(groups, profile):
    filtered, rejected = {}, {}
    for role, items in groups.items():
        filtered[role] = []
        for item in items:
            decision = evaluate_food(item, profile)
            if decision.allowed:
                filtered[role].append(item)
            else:
                rejected[item[0]] = decision.reasons
    return filtered, rejected
