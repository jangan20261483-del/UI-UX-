"""Local SQLite persistence for patient profiles and immutable plan snapshots."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import uuid

import pandas as pd


DATABASE_PATH = Path(__file__).resolve().parent / ".local" / "patients.sqlite3"
DEFAULT_PROFILE = {
    "sex": "Female", "height_cm": 165.0, "weight_kg": 65.0, "age": 40,
    "activity": "Sedentary", "profile_id": 3958, "after_surgery": False,
    "prediabetes": False, "high_cholesterol": False, "hypertension": False,
    "allergies": [], "excluded_ingredients": [], "disliked_foods": [],
}
ACTIVITY_LEVELS = {
    "거의 운동하지 않음": "Sedentary", "가벼운 활동": "Lightly active",
    "중간 수준 활동": "Moderately active", "활동량이 많은 편": "Active",
    "매우 활동적": "Very active",
}
PROFILE_IDS = [159, 1738, 3958, 7933, 26472]


class PatientStoreError(ValueError):
    pass


def validate_profile(profile):
    result = {field: profile[field] for field in DEFAULT_PROFILE if field in profile}
    for field in ("allergies", "excluded_ingredients", "disliked_foods"):
        result.setdefault(field, [])  # Backward compatible with existing patient JSON.
    if set(result) != set(DEFAULT_PROFILE):
        raise PatientStoreError("환자 조건을 모두 입력해 주세요.")
    for field, minimum, maximum in (("height_cm", 120, 230), ("weight_kg", 30, 300), ("age", 18, 100)):
        value = result[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not minimum <= value <= maximum:
            raise PatientStoreError("키, 체중 또는 나이가 입력 범위를 벗어났습니다.")
    if int(result["age"]) != result["age"]:
        raise PatientStoreError("나이는 정수로 입력해 주세요.")
    if result["sex"] not in {"Female", "Male"} or result["activity"] not in ACTIVITY_LEVELS.values():
        raise PatientStoreError("성별 기준과 활동 수준을 확인해 주세요.")
    if result["profile_id"] not in PROFILE_IDS:
        raise PatientStoreError("선호 프로필을 확인해 주세요.")
    for name in ("after_surgery", "prediabetes", "high_cholesterol", "hypertension"):
        if not isinstance(result[name], bool):
            raise PatientStoreError("건강 조건을 확인해 주세요.")
    from food_filters import ALLERGENS
    for field in ("allergies", "excluded_ingredients", "disliked_foods"):
        values = result[field]
        if not isinstance(values, list) or len(values) > 30 or any(
                not isinstance(value, str) or not 1 <= len(value.strip()) <= 80 for value in values):
            raise PatientStoreError("제외 식품은 각 80자 이하, 최대 30개로 입력해 주세요.")
        result[field] = list(dict.fromkeys(value.strip() for value in values))
    if any(value not in ALLERGENS for value in result["allergies"]):
        raise PatientStoreError("알레르기 항목을 확인해 주세요.")
    return result


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


class PatientStore:
    def __init__(self, path=None, *, session_token=None):
        resolved = path or os.environ.get("HUMBLENUTRI_DB_PATH") or DATABASE_PATH
        self.path = Path(resolved)
        self.session_token = session_token
        from db_schema import migrate_database
        migrate_database(self.path)

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        try:
            with connection:
                connection.execute('BEGIN')
                yield connection
        finally:
            connection.close()

    def _principal(self, connection):
        from auth_store import session_user
        return session_user(connection, self.session_token)

    def authorize_patient(self, connection, patient_id):
        user = self._principal(connection)
        row = connection.execute('SELECT owner_id FROM patients WHERE id=?', (patient_id,)).fetchone()
        if row is None or (user['role'] != 'admin' and row['owner_id'] != user['id']):
            raise PatientStoreError('환자를 찾을 수 없거나 접근 권한이 없습니다.')
        return user

    def list_patients(self):
        with self.connection() as connection:
            user = self._principal(connection)
            return [dict(row) for row in connection.execute(
                "SELECT id, name, revision, updated_at FROM patients WHERE owner_id=? OR ?='admin' ORDER BY name, id",
                (user['id'], user['role'])
            )]

    def get_patient(self, patient_id):
        with self.connection() as connection:
            self.authorize_patient(connection, patient_id)
            row = connection.execute("SELECT * FROM patients WHERE id = ?", (patient_id,)).fetchone()
        if row is None:
            raise PatientStoreError("환자를 찾을 수 없습니다. 목록을 다시 불러와 주세요.")
        patient = dict(row)
        try:
            patient["profile"] = validate_profile(json.loads(patient["profile"]))
        except (ValueError, TypeError):
            raise PatientStoreError("저장된 환자 정보 형식을 읽을 수 없습니다.") from None
        return patient

    def save_patient(self, name, profile, *, patient_id=None, revision=None):
        name = name.strip()
        if not name or len(name) > 80:
            raise PatientStoreError("환자 이름 또는 관리용 별칭을 1~80자로 입력해 주세요.")
        payload = json.dumps(validate_profile(profile), ensure_ascii=False, allow_nan=False)
        now = _timestamp()
        with self.connection() as connection:
            user = self._principal(connection)
            if patient_id:
                self.authorize_patient(connection, patient_id)
                updated = connection.execute(
                    "UPDATE patients SET name=?, profile=?, revision=revision+1, updated_at=? "
                    "WHERE id=? AND revision=?",
                    (name, payload, now, patient_id, revision),
                )
                if updated.rowcount != 1:
                    raise PatientStoreError("다른 화면에서 환자 정보가 변경되었습니다. 다시 불러와 주세요.")
            else:
                patient_id = uuid.uuid4().hex
                connection.execute(
                    "INSERT INTO patients(id, name, profile, created_at, updated_at, owner_id) VALUES(?,?,?,?,?,?)",
                    (patient_id, name, payload, now, now, user['id']),
                )
        return patient_id

    def delete_patient(self, patient_id, revision):
        with self.connection() as connection:
            self.authorize_patient(connection, patient_id)
            deleted = connection.execute(
                "DELETE FROM patients WHERE id=? AND revision=?", (patient_id, revision)
            )
            if deleted.rowcount != 1:
                raise PatientStoreError("환자 정보가 변경되었습니다. 다시 불러온 뒤 삭제해 주세요.")

    def save_history(self, patient_id, profile, result, history_id):
        snapshot = json.dumps(validate_profile(profile), ensure_ascii=False, allow_nan=False)
        saved = {name: value for name, value in result.items()
                 if name not in {"plans", "selected", "constraints"}}
        saved.update(patient_id=patient_id, history_id=history_id)
        for name in ("selected", "constraints"):
            saved[name] = json.loads(result[name].to_json(orient="split", force_ascii=False))
            # JSON null alone cannot distinguish Python None from numeric NaN.
            # Preserve explicit missing metadata without modifying untouched rows.
            saved[name]["none_cells"] = {
                column: [position for position, value in enumerate(result[name][column]) if value is None]
                for column in result[name] if result[name][column].dtype == object
            }
        payload = json.dumps(saved, ensure_ascii=False, allow_nan=False)
        with self.connection() as connection:
            self.authorize_patient(connection, patient_id)
            try:
                connection.execute(
                    "INSERT INTO plan_history VALUES(?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                    (history_id, patient_id, _timestamp(), snapshot, payload),
                )
            except sqlite3.IntegrityError:
                raise PatientStoreError("환자가 삭제되어 식단 이력을 저장할 수 없습니다.") from None
            row = connection.execute("SELECT patient_id FROM plan_history WHERE id=?", (history_id,)).fetchone()
            if row["patient_id"] != patient_id:
                raise PatientStoreError("식단 이력의 환자 정보가 일치하지 않습니다.")

    def list_history(self, patient_id):
        with self.connection() as connection:
            self.authorize_patient(connection, patient_id)
            return [dict(row) for row in connection.execute(
                "SELECT id, created_at, patient_snapshot, json_extract(result, '$.event_type') AS event_type FROM plan_history "
                "WHERE patient_id=? ORDER BY created_at DESC", (patient_id,)
            )]

    def get_history(self, patient_id, history_id):
        with self.connection() as connection:
            self.authorize_patient(connection, patient_id)
            row = connection.execute(
                "SELECT * FROM plan_history WHERE patient_id=? AND id=?", (patient_id, history_id)
            ).fetchone()
        if row is None:
            raise PatientStoreError("저장된 식단을 찾을 수 없습니다.")
        try:
            result = json.loads(row["result"])
            for name in ("selected", "constraints"):
                split = result[name]
                result[name] = pd.DataFrame(split["data"], columns=split["columns"], index=split["index"])
                for column, positions in split.get("none_cells", {}).items():
                    if positions:
                        result[name][column] = result[name][column].astype(object)
                        for position in positions:
                            if not isinstance(position, int) or not 0 <= position < len(result[name]):
                                raise ValueError("invalid missing metadata position")
                            result[name].iat[position, result[name].columns.get_loc(column)] = None
                if result[name].empty:
                    raise ValueError("empty saved frame")
            for column in ("average_rating", "servingSize [g]", "cholesterol [mg]"):
                if column in result["selected"]:
                    result["selected"][column] = pd.to_numeric(result["selected"][column], errors="raise").astype(float)
            if not {"meal_num", "meal_type", "title", "ingredients", "directions"} <= set(result["selected"]):
                raise ValueError("missing saved columns")
            result["plans"] = result["selected"].copy()
            result["input_profile"] = validate_profile(json.loads(row["patient_snapshot"]))
        except (ValueError, TypeError, KeyError, AttributeError):
            raise PatientStoreError("저장된 식단 형식을 읽을 수 없습니다. 다른 이력을 선택해 주세요.") from None
        result.update(patient_id=patient_id, history_id=history_id)
        result["history_created_at"] = row["created_at"]
        return result
