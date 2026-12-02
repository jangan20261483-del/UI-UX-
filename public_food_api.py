"""Credential-safe HTTPS clients for Korean public food APIs."""

from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPException
import json
from pathlib import Path
import re
import time
from urllib.parse import quote, unquote, urlencode
import xml.etree.ElementTree as ET

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib


SECRETS_PATH = Path(__file__).resolve().parent / ".streamlit" / "secrets.toml"
ENDPOINTS = {
    "mfds_recipe": ("openapi.foodsafetykorea.go.kr", "/api/{key}/COOKRCP01/json/{start}/{end}"),
    "mfds_nutrition": ("apis.data.go.kr", "/1471000/FoodNtrCpntDbInfo03/getFoodNtrCpntDbInq03"),
    "rda_foods": ("apis.data.go.kr", "/1390803/nics/AgriFood/MzenFoodCode1/getKoreanFoodList1"),
    "rda_nutrition": ("apis.data.go.kr", "/1390803/AgriFood/MzenFoodNutri1/getKoreanFoodIdntList1"),
}
API_LABELS = {
    "mfds_recipe": "식약처 조리식품 레시피",
    "mfds_nutrition": "식약처 식품영양성분",
    "rda_foods": "농촌진흥청 음식 목록",
    "rda_nutrition": "농촌진흥청 음식별 영양성분",
}
API_KEYS = {
    "mfds_recipe": "MFDS_RECIPE_API_KEY",
    "mfds_nutrition": "DATA_GO_KR_SERVICE_KEY",
    "rda_foods": "RDA_FOOD_LIST_API_KEY",
    "rda_nutrition": "RDA_NUTRITION_API_KEY",
}
REQUEST_TIMEOUT_SECONDS = 8
MAX_REQUEST_ATTEMPTS = 2
API_DOCS = {
    "mfds_recipe": "https://www.foodsafetykorea.go.kr/api/newDatasetDetail.do?svc_no=COOKRCP01",
    "mfds_nutrition": "https://www.data.go.kr/data/15127578/openapi.do",
    "rda_foods": "https://www.data.go.kr/data/15141900/openapi.do",
    "rda_nutrition": "https://www.data.go.kr/data/15143461/openapi.do",
}


class PublicFoodAPIError(RuntimeError):
    """Only fixed messages and validated codes may cross the UI boundary."""

    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


@dataclass
class FoodPage:
    items: list[dict]
    total: int


def load_key(name: str) -> str:
    # Read fresh so saving a corrected key needs no process restart.
    try:
        settings = tomllib.loads(SECRETS_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise PublicFoodAPIError("로컬 인증키 설정 파일을 읽을 수 없습니다.", "CONFIG") from None
    value = settings.get(name, "")
    if not isinstance(value, str) or not value.strip():
        raise PublicFoodAPIError(f"{name} 인증키를 설정해 주세요.", "MISSING_KEY")
    value = unquote(value.strip())
    if not value.isascii() or any(character.isspace() for character in value):
        raise PublicFoodAPIError(f"{name}에 실제 발급된 인증키를 입력해 주세요.", "INVALID_KEY_FORMAT")
    return value


def _xml_value(element):
    children = list(element)
    if not children:
        return (element.text or "").strip()
    result = {}
    for child in children:
        name = child.tag.rsplit("}", 1)[-1]
        value = _xml_value(child)
        if name in result:
            if not isinstance(result[name], list):
                result[name] = [result[name]]
            result[name].append(value)
        else:
            result[name] = value
    return result


def _decode(payload: bytes) -> dict:
    try:
        text = payload.decode("utf-8-sig").strip()
        if text.startswith("<"):
            if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
                raise ValueError
            root = ET.fromstring(text)
            result = {root.tag.rsplit("}", 1)[-1]: _xml_value(root)}
        else:
            result = json.loads(text)
        if isinstance(result, dict):
            return result
    except (ValueError, UnicodeError, ET.ParseError):
        pass
    raise PublicFoodAPIError("공공데이터 응답 형식을 읽을 수 없습니다.", "FORMAT")


def _check_code(code) -> None:
    code = str(code).strip()
    if code in {"0", "00", "0000", "200", "INFO-000"}:
        return
    safe_code = code if re.fullmatch(r"[A-Z0-9_-]{1,24}", code) else "UPSTREAM"
    if code in {"20", "30", "31", "101", "INFO-100", "INFO-110", "INFO-120", "INFO-400", "INFO-600"}:
        message = "인증키와 해당 API의 활용신청 승인 상태를 확인해 주세요."
    elif code in {"22", "23", "INFO-300", "INFO-310", "INFO-320", "ERROR-503"}:
        message = "API 호출 한도에 도달했습니다. 잠시 후 다시 시도해 주세요."
    else:
        message = "공공데이터 서버가 요청을 처리하지 못했습니다."
    raise PublicFoodAPIError(f"{message} ({safe_code})", safe_code)


def _request(host: str, path: str, params: dict | None = None) -> dict:
    """Never redirect, print authenticated URLs, or expose upstream error text."""
    target = path + ("?" + urlencode(params) if params else "")
    for attempt in range(MAX_REQUEST_ATTEMPTS):
        connection = HTTPSConnection(host, timeout=REQUEST_TIMEOUT_SECONDS)
        try:
            connection.request("GET", target, headers={"Accept": "application/json, application/xml"})
            response = connection.getresponse()
            status = response.status
            payload = response.read(16_000_001)
        except (OSError, HTTPException):
            if attempt + 1 < MAX_REQUEST_ATTEMPTS:
                time.sleep(0.5)
                continue
            raise PublicFoodAPIError("공공데이터 서버 연결에 실패했습니다.", "CONNECTION") from None
        finally:
            connection.close()
        if status >= 500 and attempt + 1 < MAX_REQUEST_ATTEMPTS:
            time.sleep(0.5)
            continue
        if len(payload) > 16_000_000:
            raise PublicFoodAPIError("공공데이터 응답 크기가 너무 큽니다.", "SIZE")
        try:
            data = _decode(payload)
        except PublicFoodAPIError:
            if status != 200:
                raise PublicFoodAPIError(f"공공데이터 HTTP 오류 ({status})", str(status)) from None
            raise
        envelope = data.get("OpenAPI_ServiceResponse") or {}
        if not isinstance(envelope, dict):
            raise PublicFoodAPIError("공공데이터 응답 구조가 명세와 다릅니다.", "FORMAT")
        gateway = envelope.get("cmmMsgHeader") or {}
        if not isinstance(gateway, dict):
            raise PublicFoodAPIError("공공데이터 응답 구조가 명세와 다릅니다.", "FORMAT")
        if gateway:
            _check_code(gateway.get("returnReasonCode", "UPSTREAM"))
        if status != 200:
            raise PublicFoodAPIError(f"공공데이터 HTTP 오류 ({status})", str(status))
        return data
    raise PublicFoodAPIError("공공데이터 서버 연결에 실패했습니다.", "CONNECTION")


def _records(value) -> list[dict]:
    if value in (None, ""):
        return []
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise PublicFoodAPIError("공공데이터 항목 형식이 올바르지 않습니다.", "FORMAT")
    return value


def _portal_page(api: str, params: dict) -> FoodPage:
    host, path = ENDPOINTS[api]
    data = _request(host, path, {**params, "serviceKey": load_key(API_KEYS[api])})
    result = data.get("response", data)
    try:
        header = result["header"]
        _check_code(header.get("resultCode", header.get("result_Code", "")))
        body = result.get("body") or {}
        items = body.get("items") or []
        if isinstance(items, dict) and "item" in items:
            items = items["item"]
        records = _records(items)
        total = int(body.get("totalCount", body.get("total_Count", len(records))) or 0)
        return FoodPage(records, total)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise PublicFoodAPIError("공공데이터 응답 구조가 명세와 다릅니다.", "FORMAT") from None


def fetch_recipes(start: int = 1, end: int = 100) -> FoodPage:
    if start < 1 or end < start or end - start >= 1000:
        raise ValueError("레시피 조회는 1부터 시작하며 한 번에 최대 1000건입니다.")
    host, template = ENDPOINTS["mfds_recipe"]
    path = template.format(key=quote(load_key(API_KEYS["mfds_recipe"]), safe=""), start=start, end=end)
    return _recipe_page(_request(host, path))


def fetch_recipe_samples() -> FoodPage:
    """The provider's public five-row sample, explicitly distinct from key validation."""
    return _recipe_page(_request("openapi.foodsafetykorea.go.kr", "/api/sample/COOKRCP01/json/1/5"))


def _recipe_page(data) -> FoodPage:
    try:
        result = data.get("COOKRCP01", {})
        if result.get("RESULT", {}).get("CODE") == "INFO-200":
            return FoodPage([], 0)
        _check_code(result.get("RESULT", {}).get("CODE", ""))
        records = _records(result.get("row"))
        return FoodPage(records, int(result.get("total_count") or 0))
    except (ValueError, TypeError, AttributeError):
        raise PublicFoodAPIError("레시피 응답 구조가 명세와 다릅니다.", "FORMAT") from None


def fetch_mfds_foods(food_name: str = "", *, page: int = 1, rows: int = 100) -> FoodPage:
    if page < 1 or not 1 <= rows <= 100:
        raise ValueError("식품 조회 범위를 확인해 주세요.")
    params = {"pageNo": page, "numOfRows": rows, "type": "json"}
    if food_name.strip():
        params["FOOD_NM_KR"] = food_name.strip()
    return _portal_page("mfds_nutrition", params)


def search_food(food_name: str, *, page: int = 1, rows: int = 10) -> list[dict]:
    """Keep the original lookup entry point available to existing callers."""
    if not food_name.strip():
        raise ValueError("식품명을 입력해 주세요.")
    return fetch_mfds_foods(food_name, page=page, rows=rows).items


def fetch_rda_foods(food_name: str = "", *, page: int = 1, rows: int = 100) -> FoodPage:
    if page < 1 or not 1 <= rows <= 100:
        raise ValueError("농촌진흥청 음식 조회 범위를 확인해 주세요.")
    params = {"Page_No": page, "Page_Size": rows}
    if food_name.strip():
        params["food_Name"] = food_name.strip()
    return _portal_page("rda_foods", params)


def fetch_rda_nutrients(food_code: str) -> FoodPage:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", food_code):
        raise ValueError("유효한 농촌진흥청 음식 코드가 필요합니다.")
    return _portal_page("rda_nutrition", {"food_Code": food_code})
