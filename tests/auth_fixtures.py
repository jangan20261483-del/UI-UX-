"""Real authenticated fixtures for legacy tests; never bypass authorization."""
from contextlib import contextmanager
import secrets
from unittest.mock import patch

from auth_store import AuthStore
from patient_store import PatientStore
from streamlit.testing.v1 import AppTest


def authenticated_store(path):
    auth = AuthStore(path)
    password = secrets.token_urlsafe(24)
    email = 'legacy-fixture@example.test'
    auth.register(email, password)
    return PatientStore(path, session_token=auth.login(email, password))


@contextmanager
def authenticated_context(store):
    with patch('patient_store.PatientStore', return_value=store), \
            patch('auth_ui.AuthStore', return_value=AuthStore(store.path)):
        yield


def authenticated_app(store, path, **kwargs):
    app = AppTest.from_file(path, **kwargs)
    app.session_state['auth_token'] = store.session_token
    return app
