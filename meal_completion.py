"""Persistent completion flags, independent of plan bundles and intake amounts."""
from datetime import date, datetime, timezone, timedelta

from patient_store import PatientStoreError

PERIODS = ("아침", "점심", "저녁")


class MealCompletionStore:
    def __init__(self, store):
        self.store = store
        with store.connection() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS meal_completion (
                patient_id TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
                meal_date TEXT NOT NULL, period TEXT NOT NULL,
                completed INTEGER NOT NULL CHECK(completed IN (0,1)), updated_at TEXT NOT NULL,
                PRIMARY KEY(patient_id, meal_date, period))''')

    def _day(self, patient_id, day):
        self.store.get_patient(patient_id)
        try:
            return date.fromisoformat(str(day)).isoformat()
        except (ValueError, TypeError):
            raise PatientStoreError("식사 날짜를 확인해 주세요.") from None

    def states(self, patient_id, day):
        day = self._day(patient_id, day)
        with self.store.connection() as db:
            self.store.authorize_patient(db, patient_id)
            values = dict(db.execute('SELECT period, completed FROM meal_completion WHERE patient_id=? AND meal_date=?',
                                     (patient_id, day)).fetchall())
        return {period: bool(values.get(period, 0)) for period in PERIODS}

    def set_completed(self, patient_id, day, period, completed):
        day = self._day(patient_id, day)
        if period not in PERIODS or type(completed) is not bool:
            raise PatientStoreError("식사와 완료 상태를 확인해 주세요.")
        with self.store.connection() as db:
            self.store.authorize_patient(db, patient_id)
            db.execute('''INSERT INTO meal_completion VALUES(?,?,?,?,?)
                ON CONFLICT(patient_id, meal_date, period) DO UPDATE SET
                completed=excluded.completed, updated_at=excluded.updated_at''',
                (patient_id, day, period, int(completed), datetime.now(timezone.utc).isoformat()))


def render_completion(store, patient_id):
    import sqlite3
    import streamlit as st
    if not patient_id or store is None:
        return
    with st.expander("식사 완료 상태"):
        st.caption("환자·날짜·끼니별로 저장합니다. 완료 표시는 실제 섭취 영양량을 뜻하지 않습니다.")
        day = st.date_input("식사 날짜", value=datetime.now(timezone(timedelta(hours=9))).date(),
                            key=f"completion_day_{patient_id}")
        try:
            records = MealCompletionStore(store)
            states = records.states(patient_id, day)
            for period in PERIODS:
                key = f"completion_{patient_id}_{day.isoformat()}_{period}"
                # The database is authoritative on every render, including after failed writes.
                st.session_state[key] = states[period]
                def save(pid=patient_id, chosen_day=day, meal=period, widget=key):
                    try:
                        records.set_completed(pid, chosen_day, meal, st.session_state[widget])
                    except (PatientStoreError, OSError, sqlite3.Error):
                        st.session_state['completion_error'] = True
                st.checkbox(f"{period} 완료", key=key, on_change=save)
            if st.session_state.pop('completion_error', False):
                st.error("완료 상태를 저장하지 못했습니다. 저장된 상태를 다시 표시합니다.")
        except (PatientStoreError, OSError, sqlite3.Error):
            st.error("식사 완료 상태를 불러오지 못했습니다.")
