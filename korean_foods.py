"""Normalize public food records and adapt serving amounts to the existing LP."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unicodedata

from public_food_api import (
    API_LABELS, PublicFoodAPIError, fetch_mfds_foods, fetch_recipes, fetch_recipe_samples,
    fetch_rda_foods, fetch_rda_nutrients,
)


CACHE_PATH = Path(__file__).resolve().parent / ".cache" / "korean_foods.json"
REFRESH_LOCK = threading.Lock()
CATALOG_TTL = timedelta(days=7)
RDA_DETAIL_BATCH = 12
QUOTA_CODES = {"22", "23", "INFO-300", "INFO-310", "INFO-320", "ERROR-503", "429"}
FOOD_QUERIES = ("현미밥", "보리밥", "잡곡밥", "쌀밥", "국", "나물", "무침", "김치", "구이", "찜", "볶음", "조림", "생채", "샐러드", "두부")
REFRESH_JOB_LOCK = threading.Lock()
REFRESH_JOB = {"state": "idle", "api": "", "completed": 0, "total": 0, "message": ""}
NUTRIENTS = {
    "energy_kcal": "열량 (kcal)",
    "carbohydrate_g": "탄수화물 (g)",
    "protein_g": "단백질 (g)",
    "fat_g": "지방 (g)",
    "saturated_fat_g": "포화지방 (g)",
    "sugar_g": "당류 (g)",
    "sodium_mg": "나트륨 (mg)",
    "fiber_g": "식이섬유 (g)",
    "cholesterol_mg": "콜레스테롤 (mg)",
}
MFDS_FIELDS = dict(zip(NUTRIENTS, (
    "AMT_NUM1", "AMT_NUM6", "AMT_NUM3", "AMT_NUM4", "AMT_NUM24",
    "AMT_NUM7", "AMT_NUM13", "AMT_NUM8", "AMT_NUM23",
)))
RDA_FIELDS = dict(zip(NUTRIENTS, (
    "energy_Qy", "carbohydrate_Qy", "prot_Qy", "ntrfs_Qy", "fasatf_Qy",
    "sugar_Qy", "na_Qy", "fibtg_Qy", "chole_Qy",
)))


def number(value):
    """Missing, trace, non-finite and negative values remain unknown."""
    text = str(value if value is not None else "").strip().replace(",", "")
    if not re.fullmatch(r"\d+(?:\.\d+)?", text):
        return None
    amount = float(text)
    return amount if math.isfinite(amount) else None


def grams(value):
    text = str(value or "").strip().lower().replace(",", "")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(kg|g|㎏|ｇ|그램)?", text)
    if not match:
        return None
    amount = float(match[1]) * (1000 if match[2] in {"kg", "㎏"} else 1)
    return amount if 0 < amount <= 10000 else None


def _food(source, identifier, name, category, serving_g, basis):
    return {
        "id": f"{source}:{identifier}", "source": source, "name": str(name).strip(),
        "category": str(category).strip(), "serving_g": serving_g,
        "basis": basis, "nutrients": {name: None for name in NUTRIENTS},
        "ingredients": {}, "directions": [], "duration_min": None,
        "basis_verified": True,
    }


def normalize_recipe(row):
    food = _food("mfds_recipe", row.get("RCP_SEQ", ""), row.get("RCP_NM", ""),
                 row.get("RCP_PAT2", ""), grams(row.get("INFO_WGT")), "레시피 1인분")
    fields = {
        "energy_kcal": "INFO_ENG", "carbohydrate_g": "INFO_CAR", "protein_g": "INFO_PRO",
        "fat_g": "INFO_FAT", "sodium_mg": "INFO_NA",
    }
    food["nutrients"].update({name: number(row.get(field)) for name, field in fields.items()})
    ingredient_text = str(row.get("RCP_PARTS_DTLS") or "").strip()
    if ingredient_text:
        food["ingredients"] = {"원문 재료": [[ingredient_text, ""]]}
    food["directions"] = [
        str(row.get(f"MANUAL{index:02}") or "").strip()
        for index in range(1, 21) if str(row.get(f"MANUAL{index:02}") or "").strip()
    ]
    return food


def normalize_mfds(row):
    basis_g = grams(row.get("SERVING_SIZE"))
    # Prefer the provider's portion. Otherwise explicitly recommend the reference mass.
    portion_g = grams(row.get("DISH_ONE_SERVING")) or grams(row.get("NUTRI_AMOUNT_SERVING")) or basis_g
    food = _food("mfds_nutrition", row.get("FOOD_CD", ""), row.get("FOOD_NM_KR", ""),
                 row.get("FOOD_CAT1_NM", ""), portion_g,
                 f"제공량 {portion_g:g} g" if portion_g else "기준량 미확인")
    food["basis_verified"] = bool(basis_g and portion_g)
    for nutrient, field in MFDS_FIELDS.items():
        amount = number(row.get(field))
        if amount is not None and food["basis_verified"]:
            food["nutrients"][nutrient] = amount * portion_g / basis_g
    return food


def normalize_rda(row, detail):
    food = _food("rda_nutrition", row.get("food_Code", ""), row.get("food_Name", ""),
                 row.get("middle_Name") or row.get("large_Name", ""),
                 grams(row.get("food_Volume")), "농촌진흥청 제공 중량")
    components = detail.get("idnt_List") or []
    if isinstance(components, dict) and "item" in components:
        components = components["item"]
    if isinstance(components, dict):
        components = [components]
    if not isinstance(components, list):
        components = []
    food["ingredients"] = {"재료": [
        [str(item.get("food_Name", "")), f"{item.get('food_Weight', '')} g"]
        for item in components if isinstance(item, dict)
    ]}
    food["components"] = [
        {"food_code": item.get("food_Code", ""), "weight_g": grams(item.get("food_Weight")),
         "water_g": number(item.get("water_Qy")), "ash_g": number(item.get("ashs_Qy")),
         "nutrients": {name: number(item.get(field)) for name, field in RDA_FIELDS.items()}}
        for item in components if isinstance(item, dict)
    ]
    food["basis_verified"] = False
    # Validate the reported ingredient-weight basis against proximate mass
    # before summing the amounts for the published serving.
    for part in food["components"]:
        masses = [part["water_g"], part["ash_g"], *(part["nutrients"][key] for key in
                  ("protein_g", "fat_g", "carbohydrate_g"))]
        weight = part["weight_g"]
        if not weight or None in masses or abs(sum(masses) - weight) > max(0.35, weight * 0.05):
            return food
    parts = food["components"]
    if (not parts or len(parts) != len(components) or not food["serving_g"]
            or abs(sum(part["weight_g"] for part in parts) - food["serving_g"])
            > max(1, food["serving_g"] * 0.05)):
        return food
    food["basis_verified"] = True
    for key in NUTRIENTS:
        amounts = [part["nutrients"][key] for part in parts]
        if None not in amounts:
            food["nutrients"][key] = sum(amounts)
    return food


def normalize_name(name):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name)).casefold()


def deduplicate(foods):
    """Collapse repeated IDs and equivalent profiles, preserving source references."""
    by_id = {}
    for food in foods:
        if food["name"] and food["id"].split(":", 1)[-1]:
            by_id[food["id"]] = food
    unique = {}
    for food in by_id.values():
        signature = (
            normalize_name(food["name"]), food["serving_g"], food["basis_verified"],
            tuple(food["nutrients"].get(name) for name in NUTRIENTS),
            json.dumps(food["ingredients"], ensure_ascii=False, sort_keys=True),
        )
        if signature not in unique:
            food["source_ids"] = [food["id"]]
            unique[signature] = food
        else:
            target = unique[signature]
            target["source_ids"].append(food["id"])
            if food["directions"] and not target["directions"]:
                target["directions"] = food["directions"]
                target["ingredients"] = food["ingredients"]
    return list(unique.values())


def load_catalog(path=CACHE_PATH):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("version") == 1 and isinstance(data.get("foods"), list):
            data["foods"] = [food for food in data["foods"] if _valid_food(food)]
            raw = data.get("raw")
            data["raw"] = {api: [row for row in rows if isinstance(row, dict)]
                           for api, rows in (raw.items() if isinstance(raw, dict) else [])
                           if api in API_LABELS and isinstance(rows, list)}
            statuses = data.get("statuses")
            data["statuses"] = {api: status for api, status in (
                statuses.items() if isinstance(statuses, dict) else [])
                if api in API_LABELS and isinstance(status, dict)}
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return {"version": 1, "foods": [], "raw": {}, "statuses": {}}


def _valid_food(food):
    if not isinstance(food, dict) or food.get("source") not in tuple(API_LABELS):
        return False
    if not all(isinstance(food.get(key), str) for key in ("id", "name", "category", "basis")):
        return False
    if not isinstance(food.get("nutrients"), dict) or not isinstance(food.get("ingredients"), dict):
        return False
    if not isinstance(food.get("directions"), list) or not isinstance(food.get("basis_verified"), bool):
        return False
    if not all(isinstance(step, str) for step in food["directions"]):
        return False
    for value in [food.get("serving_g"), food.get("duration_min"), *food["nutrients"].values()]:
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))
                                  or not math.isfinite(value) or value < 0):
            return False
    return "serving_g" in food and "duration_min" in food


def _save_catalog(data, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         suffix=".json", delete=False) as handle:
            temporary = handle.name
            json.dump(data, handle, ensure_ascii=False, allow_nan=False)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _fresh(status, now, ttl=CATALOG_TTL):
    try:
        return status.get("ok") and timedelta(0) <= now - datetime.fromisoformat(status["checked_at"]) < ttl
    except (KeyError, TypeError, ValueError):
        return False


def check_api_connections(path=CACHE_PATH, progress_callback=None):
    """Perform one bounded request per provider without recollecting cached foods."""
    with REFRESH_LOCK:
        data = load_catalog(path)
        raw, statuses = data.setdefault("raw", {}), data["statuses"]
        now = datetime.now(timezone.utc).isoformat()
        rda_code = next((row.get("food_Code") for row in raw.get("rda_foods", []) if row.get("food_Code")), "D061010")
        checks = (
            ("mfds_recipe", lambda: fetch_recipes(1, 1)),
            ("mfds_nutrition", lambda: fetch_mfds_foods("쌀밥", rows=1)),
            ("rda_foods", lambda: fetch_rda_foods("밥", rows=1)),
            ("rda_nutrition", lambda: fetch_rda_nutrients(str(rda_code))),
        )
        for index, (api, operation) in enumerate(checks, 1):
            if progress_callback:
                progress_callback(api, index - 1, len(checks), "연결 확인 중")
            started = time.monotonic()
            previous = statuses.get(api, {})
            try:
                operation()
                statuses[api] = {**previous, "ok": True, "count": len(raw.get(api, [])),
                                 "checked_at": now, "message": f"연결 확인 성공 · {time.monotonic() - started:.1f}초", "code": ""}
            except PublicFoodAPIError as exc:
                statuses[api] = {**previous, "ok": False, "count": len(raw.get(api, [])),
                                 "checked_at": now, "message": str(exc), "code": exc.code}
            if progress_callback:
                progress_callback(api, index, len(checks), statuses[api]["message"])
        data["statuses"] = statuses
        _save_catalog(data, path)
        return data


def start_refresh_job(mode="check", path=CACHE_PATH):
    """Run bounded network work in the background so cached recommendations stay usable."""
    with REFRESH_JOB_LOCK:
        if REFRESH_JOB.get("state") == "running":
            return dict(REFRESH_JOB)
        REFRESH_JOB.update(state="running", api="", completed=0, total=4, message="갱신 준비 중")

    def progress(api, completed, total, message):
        with REFRESH_JOB_LOCK:
            REFRESH_JOB.update(api=api, completed=completed, total=total, message=message)

    def worker():
        try:
            if mode == "incremental":
                refresh_catalog(path, progress_callback=progress)
            else:
                check_api_connections(path, progress)
        except (OSError, PublicFoodAPIError) as exc:
            with REFRESH_JOB_LOCK:
                REFRESH_JOB.update(state="failed", message=str(exc))
        else:
            with REFRESH_JOB_LOCK:
                REFRESH_JOB.update(state="complete", completed=REFRESH_JOB.get("total", 4), message="기존 캐시는 유지한 채 갱신을 마쳤습니다.")

    threading.Thread(target=worker, name="humblenutri-refresh", daemon=True).start()
    return refresh_job_status()


def refresh_job_status():
    with REFRESH_JOB_LOCK:
        return dict(REFRESH_JOB)


def refresh_catalog(path=CACHE_PATH, force_rda=False, force=False, progress_callback=None):
    """Refresh independent providers and retain previously collected public records."""
    with REFRESH_LOCK:
        data = load_catalog(path)
        raw = data.setdefault("raw", {})
        statuses = data["statuses"]
        now = datetime.now(timezone.utc)
        checked_at = now.isoformat()
        if not force and not force_rda and all(api in raw and _fresh(statuses.get(api, {}), now) for api in API_LABELS):
            return data

        def collect(api, operation, *, refresh=False):
            if progress_callback:
                progress_callback(api, 0, 4, "필요한 데이터 확인 중")
            status = statuses.get(api, {})
            cooldown = timedelta(seconds=10) if status.get("code") in {"23", "429"} else timedelta(hours=1)
            if status.get("code") in QUOTA_CODES and _fresh({**status, "ok": True}, now, cooldown):
                return False
            if not force and not refresh and api in raw and _fresh(status, now):
                return False
            try:
                started = time.monotonic()
                items = operation()
                raw[api] = items
                statuses[api] = {"ok": True, "count": len(items), "checked_at": checked_at,
                                 "message": f"조회 성공 · {time.monotonic() - started:.1f}초", "code": ""}
            except PublicFoodAPIError as exc:
                statuses[api] = {"ok": False, "count": len(raw.get(api, [])),
                                 "checked_at": checked_at, "message": str(exc), "code": exc.code}

            if progress_callback:
                progress_callback(api, 1, 4, statuses[api]["message"])
            return True

        def recipes():
            items = []
            for start in range(1, 3001, 300):
                page = fetch_recipes(start, start + 299)
                items.extend(page.items)
                if not page.items or len(items) >= page.total:
                    break
            return items

        def search(fetch, id_field, rows):
            items = {}
            for name in FOOD_QUERIES:
                for page_no in (1, 2):
                    page = fetch(name, page=page_no, rows=rows)
                    items.update((row[id_field], row) for row in page.items if row.get(id_field))
                    if len(page.items) < rows or page_no * rows >= page.total:
                        break
            return list(items.values())

        def rda_nutrition():
            cached = {item["main_Food_Code"]: item for item in raw.get("rda_nutrition", [])
                      if item.get("main_Food_Code")}
            codes = [item["food_Code"] for item in raw.get("rda_foods", []) if item.get("food_Code")] or ["D061010"]
            previous = statuses.get("rda_nutrition", {})
            checked = previous.get("checked_codes", list(cached))
            progress = [code for code in checked if code in codes] if isinstance(checked, list) else []
            if force:
                progress = []
            pending = [code for code in codes if code not in progress]

            failure = None
            for index, code in enumerate(pending[:RDA_DETAIL_BATCH]):
                if index:
                    time.sleep(1)
                try:
                    records = fetch_rda_nutrients(code).items
                except PublicFoodAPIError as exc:
                    failure = exc
                    break
                cached.update((row["main_Food_Code"], row) for row in records
                              if row.get("main_Food_Code") == code)
                progress.append(code)
            items = [cached[code] for code in codes if code in cached]
            detail_progress.extend(progress)
            if failure or len(progress) < len(codes):
                raw["rda_nutrition"] = items
                raise failure or PublicFoodAPIError("일부 상세 자료를 저장했습니다. 다음 새로고침에서 이어서 조회합니다.", "PARTIAL")
            return items

        collect("mfds_recipe", recipes)
        if not statuses["mfds_recipe"]["ok"] and not raw.get("mfds_recipe"):
            try:
                raw["mfds_recipe"] = fetch_recipe_samples().items
                data["recipe_sample"] = True
            except PublicFoodAPIError:
                pass
        elif statuses["mfds_recipe"]["ok"]:
            data["recipe_sample"] = False
        statuses["mfds_recipe"]["sample"] = data.get("recipe_sample", False)
        statuses["mfds_recipe"]["count"] = len(raw.get("mfds_recipe", []))
        collect("mfds_nutrition", lambda: search(fetch_mfds_foods, "FOOD_CD", 30))
        def rda_list():
            existing = {row["food_Code"]: row for row in raw.get("rda_foods", []) if row.get("food_Code")}
            for row in search(fetch_rda_foods, "food_Code", 10):
                if row.get("food_Code"):
                    existing[row["food_Code"]] = row
            return list(existing.values())

        listing_checked = collect("rda_foods", rda_list, refresh=force or force_rda)
        detail_progress = []
        if collect("rda_nutrition", rda_nutrition, refresh=listing_checked and statuses["rda_foods"]["ok"]):
            statuses["rda_nutrition"]["checked_codes"] = detail_progress
        foods = [normalize_recipe(row) for row in raw.get("mfds_recipe", [])]
        foods.extend(normalize_mfds(row) for row in raw.get("mfds_nutrition", []))
        details = {row.get("main_Food_Code"): row for row in raw.get("rda_nutrition", [])}
        for row in raw.get("rda_foods", []):
            if row.get("food_Code") in details:
                foods.append(normalize_rda(row, details[row["food_Code"]]))
        data.update(foods=deduplicate(foods), statuses=statuses, checked_at=checked_at)
        _save_catalog(data, path)
        return data


def _roles(food):
    name, category = food["name"], food["category"]
    if any(word in name for word in ("현미밥", "보리밥", "잡곡밥", "귀리밥", "통밀")):
        return ["wg_items", "bf_items"]
    if any(word in category for word in ("밥", "죽", "빵")):
        return ["bf_items", "main_items"]
    vegetables = ("나물", "오이", "토마토", "가지", "배추", "시금치", "미역", "버섯", "무침", "샐러드",
                  "고구마", "감자", "김치", "더덕", "도라지", "콩나물", "숙주", "호박", "무", "파래",
                  "우엉", "연근", "고비", "고사리", "취나물", "고춧잎")
    if any(word in category for word in ("나물", "생채", "숙채", "김치")):
        return ["vg_items"]
    if (("채소" in category or "해조류" in category)
            and not any(word in name for word in ("돼지", "소고기", "쇠고기", "닭", "오리", "새우", "오징어", "참치", "연어", "어묵", "게맛살"))):
        return ["vg_items"]
    if any(word in category for word in ("무침", "반찬")) and any(word in name for word in vegetables) and "육류" not in category:
        return ["vg_items"]
    if any(word in category for word in ("국", "탕", "찌개", "찜", "구이", "볶음", "조림", "면", "반찬", "무침")):
        return ["main_items"]
    return []


def make_candidates(foods):
    groups = {name: [] for name in ("bf_items", "wg_items", "vg_items", "main_items")}
    metadata = {}
    # Prefer more complete measurements for duplicate display names.
    ranked = sorted((food for food in foods if _valid_food(food)), key=lambda food: (
        sum(value is not None for value in food["nutrients"].values()),
        bool(food["directions"]), food["id"]), reverse=True)
    seen = set()
    for food in ranked:
        nutrients = food["nutrients"]
        required = ("energy_kcal", "carbohydrate_g", "protein_g", "fat_g", "sodium_mg",
                    "saturated_fat_g", "sugar_g", "fiber_g")
        roles = _roles(food)
        name_key = normalize_name(food["name"])
        if (not food["basis_verified"] or not roles or name_key in seen
                or any(nutrients.get(name) is None for name in required)
                or nutrients["energy_kcal"] <= 0):
            continue
        seen.add(name_key)
        bounds = dict(nutrients)
        description = f"{API_LABELS[food['source']]} · {food['basis']}"
        note = "제공된 영양성분 사용"
        item = (
            food["name"], description, food["duration_min"] or 0, food["directions"],
            food["ingredients"], len(food["directions"]), len(food["ingredients"]),
            float("nan"), 0, 1, food["serving_g"] or float("nan"),
            bounds["energy_kcal"], bounds["saturated_fat_g"], bounds["sugar_g"],
            bounds["cholesterol_mg"] if bounds["cholesterol_mg"] is not None else float("nan"),
            bounds["sodium_mg"], bounds["carbohydrate_g"], bounds["protein_g"],
            bounds["fiber_g"], bounds["fat_g"], 0, 0, 0,
        )
        for role in roles:
            groups[role].append(item)
        metadata[food["name"]] = {
            "data_source": API_LABELS[food["source"]], "food_id": food["id"],
            "nutrition_note": note, "serving_basis": food["basis"],
            "duration_known": food["duration_min"] is not None,
            "unknown_nutrients": ",".join(name for name, value in nutrients.items() if value is None),
        }
    return groups, metadata


if __name__ == "__main__":
    catalog = refresh_catalog()
    for api, status in catalog["statuses"].items():
        print(API_LABELS[api], status["message"], status["count"])
    groups, metadata = make_candidates(catalog["foods"])
    print("통합 음식", len(catalog["foods"]), "추천 후보", len(metadata))
    print("출처별 음식", dict(Counter(food["source"] for food in catalog["foods"])))
