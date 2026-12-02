import tempfile
import unittest
from pathlib import Path

from patient_store import PatientStore, PatientStoreError, DEFAULT_PROFILE
from meal_completion import MealCompletionStore, PERIODS
from auth_store import AuthStore


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'test.sqlite3'
        auth = AuthStore(self.path)
        auth.register('completion@example.com', 'Completion-test-2026!')
        self.token = auth.login('completion@example.com', 'Completion-test-2026!')
        self.store = PatientStore(self.path, session_token=self.token)
        self.a = self.store.save_patient('가상 A', DEFAULT_PROFILE)
        self.b = self.store.save_patient('가상 B', DEFAULT_PROFILE)
        self.records = MealCompletionStore(self.store)

    def test_patient_date_and_period_isolation(self):
        self.records.set_completed(self.a, '2026-12-01', '아침', True)
        self.assertEqual(self.records.states(self.a, '2026-12-01'), dict(zip(PERIODS, [True, False, False])))
        self.assertFalse(any(self.records.states(self.b, '2026-12-01').values()))
        self.assertFalse(any(self.records.states(self.a, '2026-12-02').values()))

    def test_reopen_persistence_and_uncheck(self):
        self.records.set_completed(self.a, '2026-12-01', '점심', True)
        reopened = MealCompletionStore(PatientStore(self.path, session_token=self.token))
        self.assertTrue(reopened.states(self.a, '2026-12-01')['점심'])
        reopened.set_completed(self.a, '2026-12-01', '점심', False)
        self.assertFalse(MealCompletionStore(PatientStore(self.path, session_token=self.token)).states(self.a, '2026-12-01')['점심'])

    def test_invalid_write_preserves_state(self):
        self.records.set_completed(self.a, '2026-12-01', '저녁', True)
        for pid, day, period, value in [('missing', '2026-12-01', '저녁', False),
                                      (self.a, 'invalid', '저녁', False),
                                      (self.a, '2026-12-01', 'invalid', False),
                                      (self.a, '2026-12-01', '저녁', 1)]:
            with self.assertRaises(PatientStoreError):
                self.records.set_completed(pid, day, period, value)
        self.assertTrue(self.records.states(self.a, '2026-12-01')['저녁'])
