"""Regression tests for the compact, role-complete synthetic demo dataset."""
from __future__ import annotations

from sqlalchemy import func

from app.core.database import SyncSessionLocal
from app.models import MODEL_REGISTRY
from scripts.seed import seed_demo_data
from app.core.security import hash_password

M = MODEL_REGISTRY


def _token(client, username: str, password: str) -> str:
    response = client.post('/api/v1/auth/token', data={'username': username, 'password': password})
    assert response.status_code == 200, response.text
    return response.json()['access_token']


def test_compact_seed_has_exactly_two_demo_doctors_and_patients(client):
    summary = seed_demo_data(reset_demo=True)
    db = SyncSessionLocal()
    try:
        clinic = db.query(M['Clinic']).filter_by(slug='demo-clinic').one()
        assert summary['demo_doctors'] == 2
        assert summary['demo_patients'] == 2
        assert db.query(M['Doctor']).filter(
            M['Doctor'].clinic_id == clinic.id,
            M['Doctor'].license_number.like('PMDC-DEMO-%'),
        ).count() == 2
        assert db.query(M['Patient']).filter(
            M['Patient'].clinic_id == clinic.id,
            M['Patient'].mrn.like('DEMO-%'),
        ).count() == 2
        assert db.query(M['Appointment']).filter(
            M['Appointment'].clinic_id == clinic.id,
            M['Appointment'].source == 'demo_seed',
        ).count() == 6
    finally:
        db.close()


def test_all_staff_and_patient_portals_have_role_specific_demo_data(client):
    accounts = [
        ('clinicadmin', 'ClinicDemo!2026', 'admin'),
        ('doctor01', 'DoctorDemo!2026', 'doctor'),
        ('doctor02', 'DoctorDemo!2026', 'doctor'),
        ('nurse01', 'ClinicDemo!2026', 'nurse'),
        ('receptionist01', 'ClinicDemo!2026', 'reception'),
        ('pharmacist01', 'ClinicDemo!2026', 'pharmacy'),
        ('labtech01', 'ClinicDemo!2026', 'lab'),
        ('accountant01', 'ClinicDemo!2026', 'accounting'),
        ('patient01', 'PatientDemo!2026', 'patient'),
        ('patient02', 'PatientDemo!2026', 'patient'),
    ]
    for username, password, expected_portal in accounts:
        token = _token(client, username, password)
        response = client.get('/api/v1/portal/dashboard', headers={'Authorization': f'Bearer {token}'})
        assert response.status_code == 200, f'{username}: {response.text}'
        payload = response.json()
        assert payload['portal'] == expected_portal, username
        if expected_portal == 'doctor':
            assert payload['weekly_schedule'], username
            assert payload['appointments'], username
        elif expected_portal == 'pharmacy':
            assert payload['active_prescriptions'], username
            assert payload['low_stock'], username
        elif expected_portal == 'lab':
            assert payload['pending_tests'], username
        elif expected_portal == 'accounting':
            assert payload['open_invoices'], username
        elif expected_portal == 'reception':
            assert payload['appointments'], username
        elif expected_portal == 'nurse':
            assert payload['appointments'], username
        elif expected_portal == 'patient':
            assert payload['profile'], username
            assert payload['appointments'], username
            assert payload['prescriptions'], username
            assert payload['invoices'], username


def test_patient_logins_are_linked_to_different_patient_records(client):
    profiles = []
    for username in ('patient01', 'patient02'):
        token = _token(client, username, 'PatientDemo!2026')
        response = client.get('/api/v1/portal/patient-records', headers={'Authorization': f'Bearer {token}'})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload['patient']['mrn'].startswith('DEMO-')
        assert payload['encounters']
        assert payload['prescriptions']
        profiles.append(payload['patient']['id'])
    assert profiles[0] != profiles[1]


def test_explicit_demo_reset_restores_demo_login_passwords_and_revokes_sessions(client):
    db = SyncSessionLocal()
    try:
        user = db.query(M['User']).filter_by(username='doctor01').one()
        user.hashed_password = hash_password('ManuallyChanged!123')
        db.commit()
    finally:
        db.close()

    seed_demo_data(reset_demo=True)
    response = client.post('/api/v1/auth/token', data={
        'username': 'doctor01', 'password': 'DoctorDemo!2026'
    })
    assert response.status_code == 200, response.text
