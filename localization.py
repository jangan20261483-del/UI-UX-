"""Display-only Korean translations. Original recipes and numbers stay unchanged."""
import ast
from functools import lru_cache
import json
from pathlib import Path
import re

PATH = Path(__file__).resolve().parent / "data" / "ko_translations.json"
OVERRIDES = {
    "Company Baby Potatoes": "손님상용 알감자 요리",
    "Pan-Roasted Broccoli": "팬에 구운 브로콜리",
    "(Panera Bread) Black Bean Soup": "파네라 브레드식 검은콩 수프",
    "Balsamic Green Beans": "발사믹 그린빈",
    "Sauteed Baby Spinach and Garlic": "어린 시금치 마늘 볶음",
    "Chili's Spicy Garlic & Lime Shrimp": "칠리스식 매콤한 마늘 라임 새우",
    "Guacamole Salad (Barefoot Contessa) Ina Garten": "이나 가튼의 과카몰레 샐러드 (베어풋 콘테사)",
    "Garlic Broccoli Spears": "마늘 브로콜리 줄기 요리",
    "Chicken Taco Wraps for Oamc": "미리 만들어 보관하는 닭고기 타코 랩",
    "Skillet Sauteed Corn": "팬에 볶은 옥수수", "Asparagus, Oven-Roasted": "오븐에 구운 아스파라거스",
    "Chili Colorado": "칠리 콜로라도", "Pecan Havarti Quesadilla With Pear Preserves": "피칸 하바르티 케사디야와 배 프리저브잼",
    "Balsamic Spinach": "발사믹 시금치", "Havana Beans": "아바나식 콩 요리",
    "Low-Fat Homestyle Refried Beans": "저지방 가정식 으깬 콩 볶음",
    "Cauliflower Rice - Low Carb": "콜리플라워 라이스 · 저탄수화물",
    "Shrimp Diablo for Two": "두 사람을 위한 매운 디아블로 새우", "Drop Biscuits - Teboller": "드롭 비스킷 · 테볼레르",
    "Spicy Garlic Kale With Sauteed Red Peppers": "매콤한 마늘 케일과 홍고추 볶음",
    "Cabbage Toran": "양배추 토란 (인도식 볶음)", "Seasoned Potato Slices": "양념한 감자 슬라이스",
    "Lemon & Butter Braised Beet Greens": "레몬 버터로 조린 비트 잎", "Leftover Meatloaf Chili": "남은 미트로프로 만든 칠리",
    "Yogurt Dip for Fruit": "과일용 요거트 딥소스", "Seasoned Green Beans OAMC": "미리 만들어 보관하는 양념 그린빈",
    "Hot, but Sweet Corn & Potato Chowder": "매콤달콤 옥수수 감자 차우더",
    "Avocado With Groundnut Dressing": "땅콩 드레싱을 곁들인 아보카도",
    "Tomato and Avocado Salad a La Caribe": "카리브식 토마토 아보카도 샐러드",
    "Spanish Lentil Soup With Chorizo": "초리소를 넣은 스페인식 렌틸콩 수프",
    "Sauteed Apple, Onion N' Bell Pepper": "사과·양파·피망 볶음", "Garbanzo Salad": "병아리콩 샐러드",
    "Baked Chicken Fajitas": "오븐에 구운 닭고기 파히타", "Garlic Green Beans": "마늘 그린빈",
    "Picnic Corn-Zucchini Salad": "소풍용 옥수수 주키니호박 샐러드", "Super Black Beans and Rice": "검은콩과 밥",
    "Shredded Zucchini": "채 썬 주키니호박", "Chicken and Brown Rice Soup": "닭고기 현미 수프",
    "Spinach With Corn and Tomatoes": "옥수수와 토마토를 넣은 시금치", "Homemade Low Calorie Potato Chips": "집에서 만든 저열량 감자칩",
    "Boiled eggs": "삶은 달걀", "Simple Poached Eggs": "간단한 수란",
    "Microwave Poached Eggs": "전자레인지 수란", "brown rice": "현미",
    "olive oil": "올리브유", "salt": "소금", "black pepper": "후추",
    "Ingredients": "재료", "For the sauce": "소스", "For the dressing": "드레싱",
    "Finishing": "마무리", "GARNISH": "고명", "Enjoy!  ;).": "맛있게 드세요.",
    "celery (minced, 1 celery stalk)": "셀러리 (다진 것, 셀러리 줄기 1개)",
    "couscous, precooked": "미리 익힌 쿠스쿠스", "cumin (ditto)": "쿠민 (동일)",
    "horseradish": "서양고추냉이", "noodles": "국수", "pepper": "후추",
    "chicken": "닭고기", "beef": "소고기", "pork": "돼지고기", "garlic": "마늘",
    "onion": "양파", "onions": "양파", "water": "물", "sugar": "설탕",
    "brown sugar": "황설탕", "flour": "밀가루", "milk": "우유", "eggs": "달걀",
    "egg": "달걀", "butter": "버터", "rice": "쌀", "parsley": "파슬리",
    "cilantro": "고수", "cumin": "쿠민", "coriander": "고수", "basil": "바질",
    "thyme": "타임", "oregano": "오레가노", "rosemary": "로즈메리",
    "tomatoes": "토마토", "tomato": "토마토", "potatoes": "감자", "potato": "감자",
    "mushrooms": "버섯", "mushroom": "버섯", "spinach": "시금치", "broccoli": "브로콜리",
    "soy sauce": "간장", "lemon juice": "레몬즙", "lime juice": "라임즙",
    "vegetable oil": "식물성 기름", "canola oil": "카놀라유", "sesame oil": "참기름",
}
UNITS = {
    "tablespoons": "큰술", "tablespoon": "큰술", "teaspoons": "작은술", "teaspoon": "작은술",
    "cups": "컵", "cup": "컵", "ounces": "온스", "ounce": "온스", "oz": "온스",
    "pounds": "파운드", "pound": "파운드", "lbs": "파운드", "lb": "파운드",
    "cloves": "쪽", "clove": "쪽", "slices": "장", "slice": "장", "pinch": "꼬집",
    "cans": "캔", "can": "캔", "packages": "봉지", "package": "봉지",
    "bunches": "단", "bunch": "단", "large": "큰 것", "medium": "중간 것", "small": "작은 것",
    "to taste": "기호에 맞게", "for garnish": "고명용", "optional": "선택", "divided": "나누어 사용",
    "or": "또는", "about": "약", "time(s)": "개", "grams": "g", "gram": "g",
    "kilograms": "kg", "kilogram": "kg", "milliliters": "mL", "milliliter": "mL",
    "liters": "L", "liter": "L", "gallons": "갤런", "gallon": "갤런",
    "quarts": "쿼트", "quart": "쿼트", "pints": "파인트", "pint": "파인트",
    "tbsp": "큰술", "tbs": "큰술", "tbl": "큰술", "tsp": "작은술", "tsps": "작은술",
    "fluid ounces": "액량 온스", "fluid ounce": "액량 온스", "fl oz": "액량 온스",
    "qt": "쿼트", "qts": "쿼트", "pkg": "봉지", "pkgs": "봉지", "grms": "g",
    "degrees": "도", "degree": "도", "deg": "도", "fahrenheit": "화씨",
}
GLOSSARY = json.loads((PATH.parent / "ko_glossary.json").read_text(encoding="utf-8"))
OVERRIDES.update(json.loads((PATH.parent / "ko_reviewed_titles.json").read_text(encoding="utf-8")))
GLOSSARY_PATTERN = re.compile(r"(?<![A-Za-z])(?=[A-Za-zÀ-ž])(" + "|".join(
    re.escape(term) for term in sorted(GLOSSARY, key=len, reverse=True)) + r")(?![A-Za-z])", re.I)
NUMBER_PATTERN = re.compile(r"\d+(?:[./]\d+)*|[½¼¾⅓⅔⅛⅜⅝⅞]")
STANDARD_SYMBOLS = {"g", "mg", "kg", "ml", "l", "cm", "mm", "kcal", "f", "c", "x"}


def _clean_entities(text):
    return (text.replace("&reg;", "®").replace("&amp;", "&")
            .replace("&quot;", '"').replace("&apos;", "'"))


def glossary_ko(text):
    """Replace known words only; unknown words remain visible for review."""
    text = _clean_entities(text)
    text = re.sub(r"\$template\d+\$", "[원문 재료 미상]", text)
    text = re.sub(r"\$notetemplate\d+\$", "[원문 참고]", text)
    if re.search(r"\bgarlic\b", text, re.I):
        text = re.sub(r"\bgarlic cloves?\b", "마늘", text, flags=re.I)
    return GLOSSARY_PATTERN.sub(lambda match: GLOSSARY[match.group().lower()], text)


def number_tokens(text):
    return NUMBER_PATTERN.findall(re.sub(r"\$(?:note)?template\d+\$", "", str(text)))


def unresolved_words(text):
    return [word for word in re.findall(r"[A-Za-z]+(?:['-][A-Za-z]+)*", text)
            if word.lower() not in STANDARD_SYMBOLS]


@lru_cache(maxsize=2)
def _dictionary(stamp):
    try:
        return json.loads(PATH.read_text(encoding="utf-8")).get("texts", {})
    except (OSError, ValueError):
        return {}


def translate(text):
    text = str(text or "").strip()
    if text in OVERRIDES:
        return OVERRIDES[text]
    stamp = PATH.stat().st_mtime_ns if PATH.exists() else 0
    return _translate(text, stamp)


@lru_cache(maxsize=45000)
def _translate(text, stamp):
    literal_translation = glossary_ko(text)
    # Short noun phrases (food names and ingredients) are more reliable with a
    # complete culinary dictionary than an unconstrained model's invented names.
    if (len(text.split()) <= 12 and not re.search(r"[.!?;]", re.sub(r"\d+\.\d+", "", text))
            and not unresolved_words(literal_translation) and re.search(r"[가-힣]", literal_translation)):
        return re.sub(r"\s+", " ", literal_translation).strip()
    result = _dictionary(stamp).get(text, text)
    result = glossary_ko(result)
    if "grease" in text.lower() and "greek" not in text.lower():
        result = re.sub(r"그리스어?", "기름칠", result)
    if "dumpling" in text.lower():
        result = result.replace("쓰레기통", "만두")
    if "eggplant" in text.lower() and "egg" not in re.sub(r"eggplant", "", text.lower()):
        result = result.replace("계란", "가지")
    # Never hide a changed/missing quantity behind a fluent-looking translation.
    if number_tokens(text) != number_tokens(result):
        result = glossary_ko(text)
    result = re.sub(r"\$template\d+\$", "[원문 재료 미상]", result)
    result = re.sub(r"\$notetemplate\d+\$", "[원문 참고]", result)
    if "$template" in text and "원문 재료 미상" not in result:
        result += " [원문 재료 미상]"
    return result


def amount_ko(text):
    result = str(text or "").strip()
    result = re.sub(r"\$template\d+\$", "[원문 용량 미상]", result)
    # The source parser inserts time(s) between a quantity and its unit.
    # Suppress that marker only when an explicit unit follows it; keep ambiguous
    # double quantities visible instead of choosing one of them.
    units = r"(?:cups?|tablespoons?|teaspoons?|tsp|tbsp|tbs|ounces?|oz|pounds?|lbs?|g|kg|ml|liters?|quarts?|pints?)"
    result = re.sub(r"time\(s\)\s+(?=" + units + r"\b)", "", result, flags=re.I)
    result = re.sub(r"time\(s\)(?=\s*\d)", "[원문 수량 표기]", result)
    for source in sorted(UNITS, key=len, reverse=True):
        result = re.sub(r"(?<![a-z])" + re.escape(source) + r"(?![a-z])", UNITS[source], result, flags=re.I)
    result = glossary_ko(result)
    return re.sub(r"\$template\d+\$", "[원문 용량 미상]", result)


def literal(value, expected):
    if isinstance(value, expected):
        return value
    try:
        result = ast.literal_eval(value)
        return result if isinstance(result, expected) else expected()
    except (ValueError, SyntaxError, TypeError):
        return expected()


def ingredients_ko(value):
    groups = {}
    for i, (group, entries) in enumerate(literal(value, dict).items(), 1):
        label = translate(group)
        if label in groups:
            label += f" (원문 구분 {i})"
        groups[label] = [[translate(name), amount_ko(amount)] for name, amount in entries]
    return groups


def directions_ko(value):
    return [translate(step) for step in literal(value, list)]


def ingredient_lines(value):
    return [f"{amount} {name}".strip() for entries in ingredients_ko(value).values() for name, amount in entries]
