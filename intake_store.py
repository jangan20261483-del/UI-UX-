"""Patient-scoped local intake records; planned values are never called actual intake."""
import json
import math
import uuid
from datetime import date, datetime, timedelta, timezone
import pandas as pd
from nutrition_analysis import NUTRIENTS, meal_period, totals
from patient_store import PatientStoreError


class IntakeStore:
    def __init__(self, store):
        self.store = store
        with store.connection() as connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS intake_records (
                id TEXT PRIMARY KEY, patient_id TEXT NOT NULL, history_id TEXT NOT NULL,
                eaten_on TEXT NOT NULL, period TEXT NOT NULL, recorded_at TEXT NOT NULL,
                payload TEXT NOT NULL,
                UNIQUE(patient_id, eaten_on, period),
                FOREIGN KEY(patient_id) REFERENCES patients(id) ON DELETE CASCADE,
                FOREIGN KEY(history_id) REFERENCES plan_history(id) ON DELETE CASCADE)''')

    def record(self, patient_id, history_id, number, eaten_on, period, fractions):
        try:
            day = date.fromisoformat(str(eaten_on))
        except ValueError:
            raise PatientStoreError('섭취 날짜가 올바르지 않습니다.') from None
        if day > date.today() or period not in ('아침', '점심', '저녁'):
            raise PatientStoreError('섭취 날짜와 식사를 확인해 주세요.')
        result = self.store.get_history(patient_id, history_id)  # Enforces patient ownership.
        frame = result['selected']
        frame = frame[(frame.meal_num == number) & (frame.meal_type.map(meal_period) == period)].copy()
        if frame.empty or set(fractions) != set(frame.index):
            raise PatientStoreError('섭취 음식과 기록 대상이 일치하지 않습니다.')
        foods = []
        for index, row in frame.iterrows():
            portion = fractions[index]
            if isinstance(portion, bool) or not isinstance(portion, (int, float)) or not math.isfinite(portion) or not 0 <= portion <= 3:
                raise PatientStoreError('실제 섭취 비율은 0~300%로 입력해 주세요.')
            foods.append({'title': row.title, 'fraction': portion, 'source': row.get('data_source')})
            for column in NUTRIENTS:
                frame.at[index, column] = float(row[column]) * portion
        payload = json.dumps({'foods': foods, 'nutrients': totals(frame).to_dict(), 'meal_num': number},
                             ensure_ascii=False, allow_nan=False)
        with self.store.connection() as connection:
            self.store.authorize_patient(connection, patient_id)
            # No silent overwrite: one record per patient/date/meal.
            try:
                connection.execute('INSERT INTO intake_records VALUES(?,?,?,?,?,?,?)',
                                   (uuid.uuid4().hex, patient_id, history_id, day.isoformat(), period,
                                    datetime.now(timezone.utc).isoformat(), payload))
            except __import__('sqlite3').IntegrityError:
                raise PatientStoreError('이미 기록한 날짜·식사이거나 저장 대상이 변경되었습니다.') from None

    def list_records(self, patient_id):
        self.store.get_patient(patient_id)
        with self.store.connection() as connection:
            self.store.authorize_patient(connection, patient_id)
            rows = connection.execute('SELECT eaten_on,period,payload FROM intake_records WHERE patient_id=? ORDER BY eaten_on DESC,period',
                                      (patient_id,)).fetchall()
        try:
            return [{'날짜': row['eaten_on'], '식사': row['period'], **json.loads(row['payload'])['nutrients']} for row in rows]
        except (ValueError, TypeError, KeyError):
            raise PatientStoreError('섭취 기록을 읽지 못했습니다.') from None


def render_intake(store, patient_id, history, table):
    import streamlit as st
    from localization import translate
    with st.expander('실제 섭취 기록'):
        records = IntakeStore(store)
        st.caption('추천 이력의 실제 음식에 대해 섭취한 비율을 직접 기록합니다. 기록하지 않은 식사는 섭취량 0으로 간주하지 않습니다.')
        if history:
            history_labels = {
                row['id']: datetime.fromisoformat(row['created_at']).astimezone(
                    timezone(timedelta(hours=9))).strftime('%Y년 %m월 %d일 %H시 %M분 %S초') + ' · ' + (row.get('event_type') or '추천')
                for row in history
            }
            hid = st.selectbox('섭취 기준 식단 이력', list(history_labels),
                               format_func=history_labels.get, key=f'intake_history_{patient_id}')
            result = store.get_history(patient_id, hid)
            from app_utils import bundle_label
            number = st.selectbox('섭취한 식단 묶음', result['selected_numbers'], format_func=bundle_label, key=f'intake_day_{patient_id}')
            period = st.selectbox('섭취한 끼니', ['아침', '점심', '저녁'], key=f'intake_period_{patient_id}')
            frame = result['selected']
            frame = frame[(frame.meal_num == number) & (frame.meal_type.map(meal_period) == period)]
            with st.form(f'intake_form_{patient_id}_{hid}_{number}_{period}'):
                day = st.date_input('실제 섭취 날짜', value=date.today(), max_value=date.today())
                fractions = {index: st.number_input(translate(row.title) + ' · 섭취 비율 (%)', 0, 300, 100, 10,
                                                    key=f'intake_{patient_id}_{hid}_{number}_{index}') / 100
                             for index, row in frame.iterrows()}
                if st.form_submit_button('섭취 기록 저장'):
                    records.record(patient_id, hid, number, day, period, fractions)
                    st.success('실제 섭취 기록을 로컬에 저장했습니다.')
        values = records.list_records(patient_id)
        if values:
            data = pd.DataFrame(values)
            table(data.rename(columns={col: f'{label} ({unit})' for col, (label, unit, _, _) in NUTRIENTS.items()}))
            st.caption('표는 기록된 식사의 합산 근거입니다. 하루 전체 섭취 및 치료 효과를 의미하지 않습니다.')
        else:
            st.info('저장된 실제 섭취 기록이 없습니다.')
