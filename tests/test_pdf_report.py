from io import BytesIO
from pathlib import Path
import tempfile
import unittest

import pandas as pd
from pypdf import PdfReader
from auth_store import AuthStore, AuthError
from patient_store import PatientStore, PatientStoreError, DEFAULT_PROFILE
from nutrition_analysis import NUTRIENTS
from meal_pdf import export_pdf

PASSWORD = 'PDF-fixture-password-2026!'


def report_fixture():
    roles = ['bf-rice', 'bf-main', 'bf-side', 'lunch-rice', 'lunch-soup', 'lunch-main', 'lunch-side',
             'dinner-rice', 'dinner-soup', 'dinner-main', 'dinner-side']
    names = ['현미밥', '달걀찜', '시금치나물', '현미밥', '무국', '두부구이', '오이나물',
             '현미밥', '배추국', '생선구이', '버섯볶음']
    rows = [dict(meal_num=1, meal_type=role, title=name, ingredients={}, directions=[], data_source='가상 테스트 자료',
                 **{col: 100.0 + i if col == 'calories [cal]' else 10.0 for col in NUTRIENTS})
            for i, (role, name) in enumerate(zip(roles, names))]
    return dict(selected=pd.DataFrame(rows), constraints=pd.DataFrame({'Amount': [1.0]*10}),
                selected_numbers=[1], input_profile=DEFAULT_PROFILE, history_id='pdf-history')


class PDFTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'report.sqlite3'
        self.auth = AuthStore(self.path)
        self.auth.register('pdf@example.com', PASSWORD)
        self.token = self.auth.login('pdf@example.com', PASSWORD)
        self.store = PatientStore(self.path, session_token=self.token)
        self.pid = self.store.save_patient('가상 환자 <검증> & 보고서', DEFAULT_PROFILE)
        self.result = report_fixture()
        self.store.save_history(self.pid, DEFAULT_PROFILE, self.result, 'pdf-history')
        self.result.update(patient_id=self.pid)

    def test_korean_content_totals_pages_and_embedded_font(self):
        data = export_pdf(self.result, self.store)
        reader = PdfReader(BytesIO(data))
        text = '\n'.join(page.extract_text() for page in reader.pages)
        self.assertEqual(len(reader.pages), 8)
        for phrase in ['주간 식단 보고서', '가상 환자 <검증> & 보고서', '월요일', '일요일', '현미밥', '8,085.0', '1,155.0']:
            self.assertIn(phrase, text)
        self.assertNotIn(PASSWORD, text)
        fonts = reader.pages[0]['/Resources']['/Font'].get_object()
        self.assertTrue(any('/FontFile2' in font.get_object().get('/FontDescriptor', {}) for font in fonts.values()))

    def test_foreign_and_revoked_exports_denied_and_snapshot_reloaded(self):
        self.auth.register('other@example.com', PASSWORD)
        other = PatientStore(self.path, session_token=self.auth.login('other@example.com', PASSWORD))
        with self.assertRaises(PatientStoreError): export_pdf(self.result, other)
        changed = dict(self.result, selected=self.result['selected'].assign(title='주입된 다른 식단'))
        text = '\n'.join(page.extract_text() for page in PdfReader(BytesIO(export_pdf(changed, self.store))).pages)
        self.assertNotIn('주입된 다른 식단', text)
        self.auth.logout(self.token)
        with self.assertRaises(AuthError): export_pdf(self.result, self.store)

    def test_download_button_uses_deferred_generation(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('''import streamlit as st
from meal_pdf import render_pdf_download
render_pdf_download(st.session_state['result'], st.session_state['store'])
''')
        app.session_state['result'] = self.result
        app.session_state['store'] = self.store
        app.run()
        self.assertFalse(app.exception)
        download = app.get('download_button')[0].proto
        self.assertEqual(download.label, '주간 식단 보고서 PDF 다운로드')
        self.assertTrue(download.deferred_file_id)


if __name__ == '__main__':
    unittest.main()
