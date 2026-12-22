from __future__ import annotations
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
TEST_DB = BACKEND / 'test_clinicos.db'
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ['ENVIRONMENT'] = 'test'
os.environ['DATABASE_URL'] = f'sqlite+aiosqlite:///{TEST_DB.as_posix()}'
os.environ['SYNC_DATABASE_URL'] = f'sqlite:///{TEST_DB.as_posix()}'
os.environ['FIELD_ENCRYPTION_KEY'] = 'bG-KOsBRVfW1hLOLUEMe8sFkcmd2WCfRli1IiXBsZck='
os.environ['SECRET_KEY'] = 'test-only-secret-key-32-bytes-long-change-me'
os.environ['BOOTSTRAP_ADMIN_EMAIL'] = 'admin@clinicos.example.com'
os.environ['BOOTSTRAP_ADMIN_PASSWORD'] = 'ClinicOS!ChangeMe2026'
os.environ['CREATE_TABLES_ON_START'] = 'true'
os.environ['ALLOWED_ORIGINS'] = 'http://localhost:5173'

from app.main import app
from app.core.database import sync_engine, async_engine

@pytest.fixture(scope='session')
def client():
    with TestClient(app) as test_client:
        yield test_client
    sync_engine.dispose()
    if async_engine is not None:
        async_engine.sync_engine.dispose()
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except PermissionError:
            pass

@pytest.fixture(scope='session')
def admin_token(client):
    response = client.post('/api/v1/auth/token', data={
        'username': 'admin@clinicos.example.com',
        'password': 'ClinicOS!ChangeMe2026',
    })
    assert response.status_code == 200, response.text
    return response.json()['access_token']

@pytest.fixture
def admin_headers(admin_token):
    return {'Authorization': f'Bearer {admin_token}'}

@pytest.fixture
def create_patient(client, admin_headers):
    counter = {'value': 0}
    def _create(**overrides):
        counter['value'] += 1
        payload = {
            'mrn': f'TEST-{counter["value"]:05d}',
            'first_name': 'Demo',
            'last_name': f'Patient{counter["value"]}',
            'date_of_birth': '1990-01-01',
            'sex': 'unspecified',
            'phone': '+923001234567',
            'email': f'test{counter["value"]}@example.com',
            'blood_type': 'O+',
        }
        payload.update(overrides)
        response = client.post('/api/v1/patients', json=payload, headers=admin_headers)
        assert response.status_code == 201, response.text
        return response.json()
    return _create
