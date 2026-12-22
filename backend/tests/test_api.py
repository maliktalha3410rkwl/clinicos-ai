from __future__ import annotations
from datetime import date, datetime, time, timedelta
from sqlalchemy import select, func
from app.models import (
    Base, User, Role, UserRole, Department, Doctor, Branch, DoctorSchedule,
    AppointmentType, Patient, MLPredictionRequest, FeatureSnapshot,
    MLPredictionResult, RiskAlert, AuditLog, Admission,
)
from app.core.database import SyncSessionLocal
from app.core.security import hash_password


def test_schema_has_78_related_tables():
    assert len(Base.metadata.tables) >= 42
    assert len(Base.metadata.tables) >= 78
    for table in Base.metadata.tables.values():
        assert any(column.foreign_keys for column in table.columns), table.name


def test_health_and_api_documentation(client):
    health = client.get('/health')
    assert health.status_code == 200
    assert health.json()['database'] == 'connected'
    assert client.get('/docs').status_code == 200
    assert client.get('/redoc').status_code == 200
    schema = client.get('/openapi.json').json()
    assert schema['info']['title'] == 'ClinicOS AI'
    assert '/api/v1/admin/models' in schema['paths']


def test_auth_protection_and_patient_portal_isolation(client, admin_headers):
    assert client.get('/api/v1/patients').status_code == 401
    first = client.post('/api/v1/auth/register', json={
        'username':'portal_first','email':'portal-first@example.com','password':'PortalPass!2026',
        'full_name':'Portal First','phone':'+923001112233'
    })
    assert first.status_code == 201, first.text
    second = client.post('/api/v1/auth/register', json={
        'username':'portal_second','email':'portal-second@example.com','password':'PortalPass!2026',
        'full_name':'Portal Second','phone':'+923001112244'
    })
    assert second.status_code == 201, second.text
    login = client.post('/api/v1/auth/token', data={'username':'portal_first','password':'PortalPass!2026'})
    assert login.status_code == 200, login.text
    headers = {'Authorization':f"Bearer {login.json()['access_token']}"}
    me = client.get('/api/v1/patients/portal/me', headers=headers)
    assert me.status_code == 200
    first_id = me.json()['id']
    own_record = client.get('/api/v1/portal/patient-records', headers=headers)
    assert own_record.status_code == 200, own_record.text
    assert own_record.json()['patient']['id'] == first_id
    second_login = client.post('/api/v1/auth/token', data={'username':'portal_second','password':'PortalPass!2026'})
    assert second_login.status_code == 200
    second_headers = {'Authorization':f"Bearer {second_login.json()['access_token']}"}
    second_me = client.get('/api/v1/patients/portal/me', headers=second_headers).json()
    assert second_me['id'] != first_id
    second_record = client.get('/api/v1/portal/patient-records', headers=second_headers)
    assert second_record.status_code == 200, second_record.text
    assert second_record.json()['patient']['id'] == second_me['id']
    assert second_record.json()['patient']['id'] != first_id
    assert client.get(f'/api/v1/patients/{second_me["id"]}', headers=headers).status_code == 404
    own_list = client.get('/api/v1/patients', headers=headers)
    assert own_list.status_code == 200
    assert [p['id'] for p in own_list.json()] == [first_id]
    assert client.get('/api/v1/admin/models', headers=headers).status_code == 403
    assert client.post('/api/v1/ml/predict-risk', json={
        'patient_id':first_id,'prediction_type':'no_show','features':{'lead_time_days':10}
    }, headers=headers).status_code == 403


def test_patient_crud_validation_duplicate_and_audit(client, admin_headers, create_patient):
    patient = create_patient(mrn='MRN-UNIQUE-1')
    assert client.get(f"/api/v1/patients/{patient['id']}", headers=admin_headers).status_code == 200
    duplicate = client.post('/api/v1/patients', json={
        'mrn':'MRN-UNIQUE-1','first_name':'Duplicate','last_name':'Record'
    }, headers=admin_headers)
    assert duplicate.status_code == 409
    invalid = client.post('/api/v1/patients', json={
        'mrn':'MRN-INVALID-1','first_name':'Bad','last_name':'Blood','blood_type':'X+' 
    }, headers=admin_headers)
    assert invalid.status_code == 422
    updated = client.patch(f"/api/v1/patients/{patient['id']}", json={'first_name':'Updated'}, headers=admin_headers)
    assert updated.status_code == 200, updated.text
    assert updated.json()['first_name'] == 'Updated'
    deleted = client.delete(f"/api/v1/patients/{patient['id']}", headers=admin_headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/patients/{patient['id']}", headers=admin_headers).status_code == 404
    with SyncSessionLocal() as db:
        assert db.scalar(select(func.count(AuditLog.id)).where(AuditLog.table_name=='patients', AuditLog.record_id==str(patient['id']))) >= 3


def test_appointment_double_booking_and_state_machine(client, admin_headers, create_patient):
    patient = create_patient(mrn='MRN-APPT-1')
    with SyncSessionLocal() as db:
        clinic = db.query(__import__('app.models',fromlist=['Clinic']).Clinic).filter_by(slug='demo-clinic').one()
        department = db.query(Department).filter_by(name='General Medicine').one()
        role = db.query(Role).filter_by(name='Doctor').one()
        staff = User(username='doctor_test', email='doctor_test@clinicos.test', hashed_password=hash_password('DoctorPass!2026'),
                     full_name='Doctor Test', is_active=True, clinic_id=clinic.id)
        db.add(staff); db.flush()
        db.add(UserRole(user_id=staff.id, role_id=role.id, clinic_id=clinic.id))
        doctor = Doctor(user_id=staff.id, department_id=department.id, license_number='LIC-TEST-001',
                        consultation_fee=1500, years_experience=8, is_accepting_patients=True, clinic_id=clinic.id)
        db.add(doctor); db.flush()
        branch = db.query(Branch).filter_by(clinic_id=clinic.id).first()
        if not branch:
            branch = Branch(clinic_id=clinic.id, name='Test Branch', address='Demo Road, Lahore')
            db.add(branch); db.flush()
        appt_type = db.query(AppointmentType).filter_by(name='General Consultation').one()
        appt_day = date.today() + timedelta(days=1)
        db.add(DoctorSchedule(doctor_id=doctor.id, branch_id=branch.id, weekday=appt_day.weekday(),
                              starts_at=time(9,0), ends_at=time(17,0), slot_minutes=30, clinic_id=clinic.id))
        doctor_id = doctor.id
        appt_type_id = appt_type.id
        db.commit()
    availability = client.get(
        f'/api/v1/appointments/availability?date={appt_day.isoformat()}&appointment_type_id={appt_type_id}&doctor_id={doctor_id}',
        headers=admin_headers,
    )
    assert availability.status_code == 200, availability.text
    available_slots = availability.json()['doctors'][0]['slots']
    assert any(slot['starts_at'].endswith('09:00:00') and slot['available'] for slot in available_slots)
    starts = datetime.combine(appt_day, time(10,0))
    ends = starts + timedelta(minutes=30)
    payload = {'patient_id':patient['id'],'doctor_id':doctor_id,'appointment_type_id':appt_type_id,
               'starts_at':starts.isoformat(),'ends_at':ends.isoformat(),'reason':'Routine consultation'}
    first = client.post('/api/v1/appointments', json=payload, headers=admin_headers)
    assert first.status_code == 201, first.text
    second = client.post('/api/v1/appointments', json=payload, headers=admin_headers)
    assert second.status_code == 409, second.text
    appointment_id = first.json()['id']
    filtered = client.get(f'/api/v1/appointments?status=scheduled&doctor_id={doctor_id}&patient_id={patient["id"]}&limit=10', headers=admin_headers)
    assert filtered.status_code == 200 and len(filtered.json()) == 1
    no_show_score = client.post(f'/api/v1/ml/predictions/no-show/{appointment_id}', headers=admin_headers, json={})
    assert no_show_score.status_code == 200, no_show_score.text
    suggestions = client.get('/api/v1/appointments/overbooking-suggestions', headers=admin_headers)
    assert suggestions.status_code == 200
    moved_start = datetime.combine(appt_day, time(11,0))
    moved_end = moved_start + timedelta(minutes=30)
    rescheduled = client.patch(f'/api/v1/appointments/{appointment_id}', headers=admin_headers,
        json={'starts_at':moved_start.isoformat(),'ends_at':moved_end.isoformat()})
    assert rescheduled.status_code == 200, rescheduled.text
    outside = client.patch(f'/api/v1/appointments/{appointment_id}', headers=admin_headers,
        json={'starts_at':datetime.combine(appt_day,time(8,0)).isoformat(),
              'ends_at':datetime.combine(appt_day,time(8,30)).isoformat()})
    assert outside.status_code == 422
    for next_status in ('confirmed','checked_in','completed'):
        response = client.patch(f'/api/v1/appointments/{appointment_id}/status', json={'status':next_status}, headers=admin_headers)
        assert response.status_code == 200, response.text
    invalid_transition = client.patch(f'/api/v1/appointments/{appointment_id}/status', json={'status':'cancelled'}, headers=admin_headers)
    assert invalid_transition.status_code == 409


def test_ml_prediction_persistence_and_high_risk_alert(client, admin_headers, create_patient):
    patient = create_patient(mrn='MRN-ML-1')
    response = client.post('/api/v1/ml/predict-risk', headers=admin_headers, json={
        'patient_id':patient['id'], 'prediction_type':'no_show',
        'features':{'lead_time_days':180,'prior_no_show_rate':1,'age_years':85,'day_of_week':6,
                    'reminder_sent':0,'distance_km':80,'has_insurance':0,'appointment_type_code':4}
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['risk_tier'] == 'high'
    assert 0 <= result['risk_probability'] <= 1
    assert 'not a diagnosis' in result['disclaimer']
    with SyncSessionLocal() as db:
        assert db.scalar(select(func.count(MLPredictionRequest.id)).where(MLPredictionRequest.patient_id==patient['id'])) == 1
        assert db.scalar(select(func.count(FeatureSnapshot.id))) >= 1
        assert db.scalar(select(func.count(MLPredictionResult.id))) >= 1
        assert db.scalar(select(func.count(RiskAlert.id)).where(RiskAlert.patient_id==patient['id'])) == 1
    history = client.get(f"/api/v1/ml/predictions/{patient['id']}", headers=admin_headers)
    assert history.status_code == 200
    assert len(history.json()) == 1


def test_admin_generic_crud_restore_and_audit(client, admin_headers):
    created = client.post('/api/v1/admin/departments', headers=admin_headers, json={
        'name':'Admin Test Department','code':'ATD'
    })
    assert created.status_code == 201, created.text
    record_id = created.json()['id']
    updated = client.patch(f'/api/v1/admin/departments/{record_id}', headers=admin_headers, json={'description':'Updated from admin console'})
    assert updated.status_code == 200, updated.text
    deleted = client.delete(f'/api/v1/admin/departments/{record_id}', headers=admin_headers)
    assert deleted.status_code == 204
    assert client.get(f'/api/v1/admin/departments/{record_id}', headers=admin_headers).status_code == 404
    restored = client.post(f'/api/v1/admin/departments/{record_id}/restore', headers=admin_headers)
    assert restored.status_code == 200, restored.text
    audit = client.get('/api/v1/admin/audit-logs?table_name=departments', headers=admin_headers)
    assert audit.status_code == 200
    actions = [row['action'] for row in audit.json()]
    assert {'create','update','soft_delete','restore'}.issubset(set(actions))
    no_confirm = client.delete(f'/api/v1/admin/departments/{record_id}/permanent', headers=admin_headers)
    assert no_confirm.status_code == 400


def test_permission_denied_and_not_found(client, admin_headers):
    patient_login = client.post('/api/v1/auth/register', json={
        'username':'portal_denied','email':'portal-denied@example.com','password':'PortalPass!2026','full_name':'Denied User'
    })
    assert patient_login.status_code == 201
    token = client.post('/api/v1/auth/token', data={'username':'portal_denied','password':'PortalPass!2026'}).json()['access_token']
    headers={'Authorization':f'Bearer {token}'}
    assert client.post('/api/v1/admin/roles', json={'name':'Should Fail'}, headers=headers).status_code == 403
    assert client.get('/api/v1/patients/99999999', headers=admin_headers).status_code == 404


def test_admin_catalog_export_settings_and_bulk_actions(client, admin_headers):
    catalog = client.get('/api/v1/admin/models', headers=admin_headers)
    assert catalog.status_code == 200
    assert catalog.json()['count'] >= 78
    exported = client.get('/api/v1/admin/departments/export.csv', headers=admin_headers)
    assert exported.status_code == 200
    assert 'text/csv' in exported.headers['content-type']
    setting = client.post('/api/v1/admin/settings', headers=admin_headers, json={
        'key':'ml_threshold_high','value':0.82
    })
    assert setting.status_code == 200, setting.text
    settings = client.get('/api/v1/admin/settings', headers=admin_headers)
    assert settings.status_code == 200
    assert any(x['key']=='ml_threshold_high' and x['value']==0.82 for x in settings.json())
    one = client.post('/api/v1/admin/departments', headers=admin_headers, json={'name':'Bulk Dept A','code':'BDA'})
    two = client.post('/api/v1/admin/departments', headers=admin_headers, json={'name':'Bulk Dept B','code':'BDB'})
    assert one.status_code == two.status_code == 201
    bulk = client.post('/api/v1/admin/departments/bulk', headers=admin_headers,
                       json={'ids':[one.json()['id'],two.json()['id']],'action':'soft_delete'})
    assert bulk.status_code == 200 and bulk.json()['updated']==2
    restore = client.post('/api/v1/admin/departments/bulk', headers=admin_headers,
                          json={'ids':[one.json()['id'],two.json()['id']],'action':'restore'})
    assert restore.status_code == 200 and restore.json()['updated']==2
    assert client.get('/api/v1/admin/departments?search=Bulk').status_code != 200  # protected without token
    assert client.get('/api/v1/admin/departments?search=Bulk',headers=admin_headers).status_code == 200


def test_facility_resource_factory_full_crud(client, admin_headers):
    listing = client.get('/api/v1/facility/departments?limit=100', headers=admin_headers)
    assert listing.status_code == 200, listing.text
    created = client.post('/api/v1/facility/departments', headers=admin_headers,
                          json={'name':'Factory Department','code':'FCT'})
    assert created.status_code == 201, created.text
    record_id = created.json()['id']
    detail = client.get(f'/api/v1/facility/departments/{record_id}', headers=admin_headers)
    assert detail.status_code == 200
    updated = client.patch(f'/api/v1/facility/departments/{record_id}', headers=admin_headers,
                           json={'description':'Updated by facility API'})
    assert updated.status_code == 200, updated.text
    deleted = client.delete(f'/api/v1/facility/departments/{record_id}', headers=admin_headers)
    assert deleted.status_code == 204
    assert client.get(f'/api/v1/facility/departments/{record_id}', headers=admin_headers).status_code == 404


def test_admin_reset_password_force_logout_and_refresh_rotation(client, admin_headers):
    registered = client.post('/api/v1/auth/register', json={
        'username':'reset_target','email':'reset-target@example.com','password':'OldPassword!2026',
        'full_name':'Reset Target'
    })
    assert registered.status_code == 201
    old_login = client.post('/api/v1/auth/token', data={'username':'reset_target','password':'OldPassword!2026'})
    assert old_login.status_code == 200
    old_refresh = old_login.json()['refresh_token']
    reset = client.post(f"/api/v1/admin/users/{registered.json()['id']}/reset-password", headers=admin_headers,
                        json={'new_password':'NewPassword!2026'})
    assert reset.status_code == 200, reset.text
    assert reset.json()['sessions_revoked'] >= 1
    assert client.post('/api/v1/auth/token',data={'username':'reset_target','password':'OldPassword!2026'}).status_code == 401
    new_login = client.post('/api/v1/auth/token',data={'username':'reset_target','password':'NewPassword!2026'})
    assert new_login.status_code == 200
    rotated = client.post('/api/v1/auth/refresh',json={'refresh_token':new_login.json()['refresh_token']})
    assert rotated.status_code == 200
    assert rotated.json()['refresh_token'] != new_login.json()['refresh_token']
    logout = client.post('/api/v1/auth/logout',headers={'Authorization':f"Bearer {rotated.json()['access_token']}"},
                         json={'refresh_token':rotated.json()['refresh_token']})
    assert logout.status_code == 204
    assert client.post('/api/v1/auth/refresh',json={'refresh_token':rotated.json()['refresh_token']}).status_code == 401
    assert client.post('/api/v1/auth/forgot-password').status_code == 202


def test_impersonation_banner_permissions_end_and_token_revocation(client, admin_headers):
    target = client.post('/api/v1/auth/register', json={
        'username':'impersonated_user','email':'impersonated@example.com','password':'ImpersonatePass!2026',
        'full_name':'Impersonated User'
    })
    assert target.status_code == 201
    start = client.post(f"/api/v1/admin/users/{target.json()['id']}/impersonate", headers=admin_headers,
                        json={'reason':'Support issue investigation'})
    assert start.status_code == 200, start.text
    token = start.json()['access_token']
    acting_headers={'Authorization':f'Bearer {token}'}
    profile = client.get('/api/v1/auth/me',headers=acting_headers)
    assert profile.status_code == 200
    assert profile.json()['is_impersonating'] is True
    assert profile.json()['impersonated_by'] == 'ClinicOS Platform Admin'
    assert client.get('/api/v1/admin/models',headers=acting_headers).status_code == 403
    ended = client.post(f"/api/v1/admin/impersonation/{start.json()['session_id']}/end",headers=acting_headers,json={})
    assert ended.status_code == 200, ended.text
    restored_headers={'Authorization':f"Bearer {ended.json()['access_token']}"}
    restored = client.get('/api/v1/auth/me',headers=restored_headers)
    assert restored.status_code == 200
    assert restored.json()['is_superuser'] is True
    assert client.get('/api/v1/auth/me',headers=acting_headers).status_code == 401


def test_ml_batch_and_validation(client, admin_headers, create_patient):
    patient = create_patient(mrn='MRN-BATCH-1')
    item={'patient_id':patient['id'],'prediction_type':'no_show','features':{
        'lead_time_days':30,'prior_no_show_rate':0.1,'age_years':45,'day_of_week':2,
        'reminder_sent':1,'distance_km':5,'has_insurance':1,'appointment_type_code':1}}
    batch=client.post('/api/v1/ml/predict-risk/batch',headers=admin_headers,json={'items':[item]})
    assert batch.status_code == 200, batch.text
    assert batch.json()['count']==1
    invalid=client.post('/api/v1/ml/predict-risk',headers=admin_headers,json={
        'patient_id':patient['id'],'prediction_type':'no_show','features':{'lead_time_days':10}}
    )
    assert invalid.status_code == 422
    missing=client.post('/api/v1/ml/predict-risk',headers=admin_headers,json={
        'patient_id':999999,'prediction_type':'no_show','features':item['features']})
    assert missing.status_code == 404


def test_admin_permission_matrix_and_permanent_delete(client, admin_headers):
    matrix=client.get('/api/v1/admin/permissions/matrix',headers=admin_headers)
    assert matrix.status_code==200
    role=next(x for x in matrix.json()['roles'] if x['name']=='Lab Technician')
    original=[g['permission_id'] for g in matrix.json()['grants'] if g['role_id']==role['id'] and g['enabled']]
    updated=client.put('/api/v1/admin/permissions/matrix',headers=admin_headers,json={
        'role_id':role['id'],'permission_ids':original
    })
    assert updated.status_code==200,updated.text
    duplicate=client.put('/api/v1/admin/permissions/matrix',headers=admin_headers,json={
        'role_id':role['id'],'permission_ids':[1,1]
    })
    assert duplicate.status_code==422
    missing=client.put('/api/v1/admin/permissions/matrix',headers=admin_headers,json={
        'role_id':999999,'permission_ids':[]
    })
    assert missing.status_code==404
    created=client.post('/api/v1/admin/departments',headers=admin_headers,json={'name':'Permanent Dept','code':'PDT'})
    assert created.status_code==201
    rid=created.json()['id']
    assert client.delete(f'/api/v1/admin/departments/{rid}',headers=admin_headers).status_code==204
    deleted_list=client.get('/api/v1/admin/departments?include_deleted=true&search=Permanent',headers=admin_headers)
    assert deleted_list.status_code==200
    hard=client.delete(f'/api/v1/admin/departments/{rid}/permanent?confirm=true',headers=admin_headers)
    assert hard.status_code==204
    assert client.get(f'/api/v1/admin/departments/{rid}?include_deleted=true',headers=admin_headers).status_code==404


def test_readmission_prediction_endpoint(client, admin_headers, create_patient):
    patient=create_patient(mrn='MRN-READMIT-1')
    with SyncSessionLocal() as db:
        admission=Admission(patient_id=patient['id'],admitted_at=datetime.utcnow()-timedelta(days=5),
                           admission_type='emergency',prior_admissions_at_admit=2,
                           clinic_id=db.query(__import__('app.models',fromlist=['Clinic']).Clinic).filter_by(slug='demo-clinic').one().id)
        db.add(admission);db.commit();admission_id=admission.id
    prediction=client.post(f'/api/v1/ml/predictions/readmission/{admission_id}',headers=admin_headers,json={})
    assert prediction.status_code==200,prediction.text
    assert prediction.json()['risk_tier'] in {'low','medium','high'}
    history=client.get(f"/api/v1/ml/predictions/{patient['id']}",headers=admin_headers)
    assert history.status_code==200 and history.json()
    assert history.json()[0]['prediction_type']=='readmission'


def test_ml_retrain_is_admin_protected(client, admin_headers):
    result=client.post('/api/v1/ml/retrain',headers=admin_headers,json={})
    assert result.status_code==200,result.text
    assert result.json()['status']=='retrained'
    assert result.json()['training_data']=='synthetic_non_patient_data'


def test_tenant_admin_cannot_cross_clinic_write_and_can_edit_local_rbac(client):
    from app.core.database import SyncSessionLocal
    from app.core.security import hash_password
    from app.models import Clinic, User, UserRole, Role, Branch
    with SyncSessionLocal() as db:
        bootstrap=db.query(User).filter(User.email=='admin@clinicos.example.com').one()
        clinic=db.query(Clinic).filter(Clinic.slug=='demo-clinic').one()
        other=Clinic(name='Other Test Clinic',slug='other-test-clinic',owner_user_id=bootstrap.id)
        db.add(other); db.flush()
        other_user=User(username='otherclinicuser',email='otherclinicuser@example.com',hashed_password=hash_password('OtherClinic!Pass2026'),
                        full_name='Other Clinic User',is_active=True,clinic_id=other.id)
        db.add(other_user); db.flush()
        remote_branch=Branch(clinic_id=other.id,name='Private Remote Branch')
        local_admin=User(username='tenantadmin',email='tenantadmin@example.com',hashed_password=hash_password('TenantAdmin!Pass2026'),
                         full_name='Tenant Admin',is_active=True,clinic_id=clinic.id)
        db.add_all([remote_branch,local_admin]); db.flush()
        admin_role=db.query(Role).filter(Role.name=='Admin').one()
        db.add(UserRole(user_id=local_admin.id,role_id=admin_role.id,clinic_id=clinic.id))
        remote_user_id=other_user.id; remote_branch_id=remote_branch.id; other_id=other.id
        db.commit()
    login=client.post('/api/v1/auth/token',data={'username':'tenantadmin','password':'TenantAdmin!Pass2026'})
    assert login.status_code==200,login.text
    headers={'Authorization':f"Bearer {login.json()['access_token']}"}
    # The API ignores a client-supplied clinic_id and uses the authenticated tenant.
    created=client.post('/api/v1/admin/branches',headers=headers,json={'name':'Local Admin Branch','clinic_id':other_id})
    assert created.status_code==201,created.text
    assert created.json()['clinic_id']!=other_id
    listing=client.get('/api/v1/admin/branches?limit=100',headers=headers)
    assert listing.status_code==200
    assert all(x['clinic_id']!=other_id for x in listing.json()['items'])
    # Bulk actions are tenant-scoped as well, so cross-clinic ids are ignored.
    bulk=client.post('/api/v1/admin/branches/bulk',headers=headers,json={'ids':[remote_branch_id],'action':'soft_delete'})
    assert bulk.status_code==200 and bulk.json()['updated']==0
    assert client.post(f'/api/v1/admin/users/{remote_user_id}/force-logout',headers=headers).status_code==404
    # Clinic administrators can edit only clinic-scoped role grants.
    matrix=client.get('/api/v1/admin/permissions/matrix',headers=headers)
    assert matrix.status_code==200
    role=next(x for x in matrix.json()['roles'] if x['name']=='Lab Technician')
    grants=[g['permission_id'] for g in matrix.json()['grants'] if g['role_id']==role['id'] and g['enabled']]
    updated=client.put('/api/v1/admin/permissions/matrix',headers=headers,json={'role_id':role['id'],'permission_ids':grants})
    assert updated.status_code==200,updated.text


def test_admin_user_directory_exposes_email_but_never_password_hash(client, admin_headers):
    response = client.get('/api/v1/admin/users?limit=50', headers=admin_headers)
    assert response.status_code == 200, response.text
    admin = next(row for row in response.json()['items'] if row['username'] == 'superadmin')
    assert admin['email']
    assert admin['role_names'] == ['Super Admin']
    assert 'hashed_password' not in admin
    assert 'token_hash' not in admin
    registered = client.post('/api/v1/auth/register', json={
        'username': 'directory_patient', 'email': 'directory-patient@example.com',
        'password': 'DirectoryPass!2026', 'full_name': 'Directory Patient'
    })
    assert registered.status_code == 201, registered.text
    updated = client.get('/api/v1/admin/users?search=directory_patient&limit=50', headers=admin_headers)
    assert updated.status_code == 200
    patient_account = next(row for row in updated.json()['items'] if row['username'] == 'directory_patient')
    assert patient_account['role_names'] == ['Patient']


def test_admin_role_is_seeded_with_every_resource_permission(client, admin_headers):
    from app.models import Permission, RolePermission
    with SyncSessionLocal() as db:
        role = db.query(Role).filter_by(name='Admin').one()
        permission_count = db.query(Permission).count()
        grant_count = db.query(RolePermission).filter_by(role_id=role.id).count()
    assert permission_count > 0
    assert grant_count == permission_count



def test_pharmacy_checkout_prescription_dispensing_and_stock_ledger(client, admin_headers, create_patient):
    from decimal import Decimal
    from app.models import (
        Clinic, Department, Medication, InventoryItem, Invoice, Payment, StockMovement, Sale, SaleItem,
        Doctor, Encounter, Prescription, PrescriptionItem,
    )
    patient = create_patient(mrn='MRN-PHARMACY-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        department = db.query(Department).filter_by(name='General Medicine').one()
        medicine = Medication(
            department_id=department.id, generic_name='Test Pharmacy Amoxicillin',
            brand_name='ClinicOS Test', strength='500 mg', dosage_form='capsule',
            unit_price=Decimal('25.00'), is_active=True, clinic_id=clinic.id,
        )
        db.add(medicine); db.flush()
        inventory = InventoryItem(
            clinic_id=clinic.id, medication_id=medicine.id, sku='TEST-PHARMACY-001',
            name='Test Pharmacy Amoxicillin 500 mg', quantity_on_hand=10,
            reorder_level=2, unit_cost=Decimal('12.00'),
        )
        doctor_user = User(username='doctor_pharmacy_test', email='doctor-pharmacy-test@clinicos.test',
                           hashed_password=hash_password('DoctorPharmacy!2026'), full_name='Doctor Pharmacy Test',
                           is_active=True, clinic_id=clinic.id)
        db.add_all([inventory, doctor_user]); db.flush()
        doctor = Doctor(user_id=doctor_user.id, department_id=department.id,
                        license_number='LIC-PHARMACY-001', consultation_fee=1000,
                        years_experience=5, is_accepting_patients=True, clinic_id=clinic.id)
        db.add(doctor); db.flush()
        encounter = Encounter(patient_id=patient['id'], doctor_id=doctor.id,
                              started_at=datetime.utcnow(), status='in_progress',
                              chief_complaint='Test prescription', clinic_id=clinic.id)
        db.add(encounter); db.flush()
        prescription = Prescription(encounter_id=encounter.id, patient_id=patient['id'],
                                    doctor_id=doctor.id, status='active',
                                    issued_at=datetime.utcnow(), clinic_id=clinic.id)
        db.add(prescription); db.flush()
        db.add(PrescriptionItem(prescription_id=prescription.id, medication_id=medicine.id,
                                dose='1 capsule', route='oral', frequency='twice daily',
                                duration_days=3, quantity=3, instructions='After meals', clinic_id=clinic.id))
        inventory_id = inventory.id
        prescription_id = prescription.id
        db.commit()

    sale = client.post('/api/v1/pharmacy/checkout', headers=admin_headers, json={
        'patient_id': patient['id'], 'items': [{'inventory_item_id': inventory_id, 'quantity': 2}],
        'payment_method': 'cash', 'amount_paid': 50, 'tax': 0, 'discount': 0,
    })
    assert sale.status_code == 201, sale.text
    assert sale.json()['total'] == 50.0
    assert sale.json()['status'] == 'paid'
    assert sale.json()['sale_id'] > 0
    assert sale.json()['change_due'] == 0.0
    sales_report = client.get('/api/v1/pharmacy/sales-report', headers=admin_headers)
    assert sales_report.status_code == 200, sales_report.text
    assert any(row['sale_id'] == sale.json()['sale_id'] for row in sales_report.json()['items'])
    stock_report = client.get('/api/v1/pharmacy/stock-report', headers=admin_headers)
    assert stock_report.status_code == 200, stock_report.text
    assert stock_report.json()['item_count'] >= 1

    dispense = client.post(f'/api/v1/pharmacy/prescriptions/{prescription_id}/dispense',
                           headers=admin_headers, json={'payment_method': 'cash'})
    assert dispense.status_code == 201, dispense.text
    assert dispense.json()['prescription_id'] == prescription_id
    assert dispense.json()['total'] == 75.0
    with SyncSessionLocal() as db:
        current = db.get(InventoryItem, inventory_id)
        assert current.quantity_on_hand == 5
        assert db.get(Prescription, prescription_id).status == 'dispensed'
        assert db.query(Invoice).count() == 2
        assert db.query(Payment).count() == 2
        assert db.query(StockMovement).filter_by(inventory_item_id=inventory_id).count() == 2
        assert db.query(Sale).count() == 2
        assert db.query(SaleItem).count() == 2

    cash_change = client.post('/api/v1/pharmacy/checkout', headers=admin_headers, json={
        'patient_id': patient['id'], 'items': [{'inventory_item_id': inventory_id, 'quantity': 1}],
        'payment_method': 'cash', 'amount_paid': 100,
    })
    assert cash_change.status_code == 201, cash_change.text
    assert cash_change.json()['total'] == 25.0
    assert cash_change.json()['amount_received'] == 100.0
    assert cash_change.json()['change_due'] == 75.0

    too_many = client.post('/api/v1/pharmacy/checkout', headers=admin_headers, json={
        'patient_id': patient['id'], 'items': [{'inventory_item_id': inventory_id, 'quantity': 100}],
        'payment_method': 'cash',
    })
    assert too_many.status_code == 409, too_many.text


def test_laboratory_queue_result_entry_and_verification(client, admin_headers, create_patient):
    from decimal import Decimal
    from app.models import Clinic, Department, Doctor, Encounter, LabTestCatalog, LabOrder, LabOrderItem, LabResult
    patient = create_patient(mrn='MRN-LAB-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        department = db.query(Department).filter_by(name='General Medicine').one()
        staff = User(username='doctor_lab_test', email='doctor-lab-test@clinicos.test',
                     hashed_password=hash_password('DoctorLab!2026'), full_name='Doctor Lab Test',
                     is_active=True, clinic_id=clinic.id)
        db.add(staff); db.flush()
        doctor = Doctor(user_id=staff.id, department_id=department.id, license_number='LIC-LAB-001',
                        consultation_fee=1000, years_experience=5, is_accepting_patients=True,
                        clinic_id=clinic.id)
        db.add(doctor); db.flush()
        encounter = Encounter(patient_id=patient['id'], doctor_id=doctor.id, started_at=datetime.utcnow(),
                              status='in_progress', chief_complaint='Laboratory test', clinic_id=clinic.id)
        test = LabTestCatalog(department_id=department.id, name='ClinicOS Test CBC', code='CT-CBC-001',
                              unit='g/dL', reference_range='12-16', price=Decimal('500'), clinic_id=clinic.id)
        db.add_all([encounter, test]); db.flush()
        order = LabOrder(encounter_id=encounter.id, ordered_by_id=staff.id, priority='routine',
                         status='ordered', clinic_id=clinic.id)
        db.add(order); db.flush()
        item = LabOrderItem(lab_order_id=order.id, test_id=test.id, status='pending', clinic_id=clinic.id)
        db.add(item); db.flush()
        item_id = item.id
        db.commit()

    queue = client.get('/api/v1/diagnostics/lab-queue', headers=admin_headers)
    assert queue.status_code == 200, queue.text
    assert any(row['item_id'] == item_id for row in queue.json())
    result = client.post(f'/api/v1/diagnostics/lab-order-items/{item_id}/result', headers=admin_headers, json={
        'numeric_value': 13.2, 'unit': 'g/dL', 'reference_range': '12-16',
        'flag': 'normal', 'comments': 'Synthetic test result', 'verify': True,
    })
    assert result.status_code == 201, result.text
    assert result.json()['verified'] is True
    with SyncSessionLocal() as db:
        lab_result = db.query(LabResult).filter_by(lab_order_item_id=item_id).one()
        assert lab_result.numeric_value == 13.2
        assert lab_result.verified_by_id is not None



def test_clinician_can_complete_visit_and_patient_gets_followup_in_own_record(client, admin_headers, create_patient):
    from app.models import Clinic, Department, Doctor, Encounter, DischargeSummary
    patient = create_patient(mrn='MRN-DISCHARGE-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        department = db.query(Department).filter_by(name='General Medicine').one()
        staff = User(username='doctor_discharge_test', email='doctor-discharge-test@clinicos.test',
                     hashed_password=hash_password('DoctorDischarge!2026'), full_name='Doctor Discharge Test',
                     is_active=True, clinic_id=clinic.id)
        db.add(staff); db.flush()
        doctor = Doctor(user_id=staff.id, department_id=department.id, license_number='LIC-DISCHARGE-001',
                        consultation_fee=1000, years_experience=5, is_accepting_patients=True,
                        clinic_id=clinic.id)
        db.add(doctor); db.flush()
        encounter = Encounter(patient_id=patient['id'], doctor_id=doctor.id, started_at=datetime.utcnow(),
                              status='in_progress', chief_complaint='Follow-up consultation', clinic_id=clinic.id)
        db.add(encounter); db.flush()
        encounter_id = encounter.id
        db.commit()
    response = client.post(f'/api/v1/encounters/{encounter_id}/complete', headers=admin_headers, json={
        'summary': 'Patient reviewed; continue prescribed care plan.',
        'follow_up_instructions': 'Return in two weeks or sooner if symptoms worsen.',
    })
    assert response.status_code == 200, response.text
    timeline = client.get(f'/api/v1/encounters/{encounter_id}/timeline', headers=admin_headers)
    assert timeline.status_code == 200, timeline.text
    assert timeline.json()['encounter']['status'] == 'completed'
    assert timeline.json()['encounter']['follow_up_instructions'].startswith('Return in two weeks')
    with SyncSessionLocal() as db:
        summary = db.query(DischargeSummary).filter_by(encounter_id=encounter_id).one()
        assert summary.summary.startswith('Patient reviewed')
        assert summary.follow_up_instructions.startswith('Return in two weeks')


def test_admin_overview_user_role_assignment_and_deactivation_are_audited(client, admin_headers):
    from app.models import Role, User, UserRole, RefreshToken, AuditLog
    registered = client.post('/api/v1/auth/register', json={
        'username': 'managed_user', 'email': 'managed-user@example.com',
        'password': 'ManagedUser!2026', 'full_name': 'Managed User'
    })
    assert registered.status_code == 201, registered.text
    user_id = registered.json()['id']
    with SyncSessionLocal() as db:
        nurse_role_id = db.query(Role).filter_by(name='Nurse').one().id
    assigned = client.put(f'/api/v1/admin/users/{user_id}/roles', headers=admin_headers,
                          json={'role_ids': [nurse_role_id]})
    assert assigned.status_code == 200, assigned.text
    directory = client.get(f'/api/v1/admin/users?search=managed_user&limit=10', headers=admin_headers)
    assert directory.status_code == 200
    assert directory.json()['items'][0]['role_names'] == ['Nurse']
    login = client.post('/api/v1/auth/token', data={'username': 'managed_user', 'password': 'ManagedUser!2026'})
    assert login.status_code == 200
    deactivated = client.patch(f'/api/v1/admin/users/{user_id}/status', headers=admin_headers,
                               json={'is_active': False})
    assert deactivated.status_code == 200, deactivated.text
    assert deactivated.json()['is_active'] is False
    # Deactivated users can no longer use an access token to access protected routes.
    user_headers = {'Authorization': f"Bearer {login.json()['access_token']}"}
    assert client.get('/api/v1/portal/dashboard', headers=user_headers).status_code == 401
    with SyncSessionLocal() as db:
        actions = db.query(AuditLog.action).filter(AuditLog.record_id == str(user_id)).all()
    assert any(action[0] == 'user_roles_assigned' for action in actions)
    assert any(action[0] == 'user_status_changed' for action in actions)
    overview = client.get('/api/v1/admin/overview', headers=admin_headers)
    assert overview.status_code == 200, overview.text
    assert {'patients', 'doctors', 'appointments_today', 'revenue_today',
            'low_stock_medicines', 'pending_payments'} <= set(overview.json()['stats'])
    assert len(overview.json()['trends']['revenue']) == 7
    assert 'recent_activity' in overview.json()
    revenue_report = client.get('/api/v1/billing/revenue-report', headers=admin_headers)
    assert revenue_report.status_code == 200, revenue_report.text
    assert {'daily_revenue', 'revenue_by_doctor', 'total_revenue'} <= set(revenue_report.json())


def test_admin_cannot_assign_super_admin_role_or_modify_platform_matrix_as_tenant_admin(client):
    from app.models import Clinic, User, UserRole, Role
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        admin_user = User(username='local_rbac_admin', email='local-rbac-admin@example.com',
                          hashed_password=hash_password('LocalAdmin!2026'), full_name='Local RBAC Admin',
                          is_active=True, clinic_id=clinic.id)
        db.add(admin_user); db.flush()
        admin_role = db.query(Role).filter_by(name='Admin').one()
        super_role = db.query(Role).filter_by(name='Super Admin').one()
        db.add(UserRole(user_id=admin_user.id, role_id=admin_role.id, clinic_id=clinic.id))
        target = User(username='role_target', email='role-target@example.com',
                      hashed_password=hash_password('RoleTarget!2026'), full_name='Role Target',
                      is_active=True, clinic_id=clinic.id)
        db.add(target); db.commit()
        target_id, super_role_id = target.id, super_role.id
    login = client.post('/api/v1/auth/token', data={'username': 'local_rbac_admin', 'password': 'LocalAdmin!2026'})
    assert login.status_code == 200, login.text
    headers = {'Authorization': f"Bearer {login.json()['access_token']}"}
    assign = client.put(f'/api/v1/admin/users/{target_id}/roles', headers=headers, json={'role_ids': [super_role_id]})
    assert assign.status_code == 403, assign.text
    matrix = client.get('/api/v1/admin/permissions/matrix', headers=headers)
    assert matrix.status_code == 200
    super_admin_role = next(role for role in matrix.json()['roles'] if role['name'] == 'Super Admin')
    grants = [grant['permission_id'] for grant in matrix.json()['grants']
              if grant['role_id'] == super_admin_role['id'] and grant['enabled']]
    update = client.put('/api/v1/admin/permissions/matrix', headers=headers,
                        json={'role_id': super_admin_role['id'], 'permission_ids': grants})
    assert update.status_code == 403, update.text


def test_doctor_can_manage_own_availability_and_overlaps_are_rejected(client):
    from app.models import Clinic, Branch
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        department = db.query(Department).filter_by(name='General Medicine').one()
        branch = db.query(Branch).filter_by(clinic_id=clinic.id).first()
        if not branch:
            branch = Branch(clinic_id=clinic.id, name='Availability Test Branch')
            db.add(branch); db.flush()
        doctor_user = User(username='availability_doctor', email='availability-doctor@example.com',
                           hashed_password=hash_password('Availability!2026'), full_name='Availability Doctor',
                           is_active=True, clinic_id=clinic.id)
        db.add(doctor_user); db.flush()
        doctor_role = db.query(Role).filter_by(name='Doctor').one()
        db.add(UserRole(user_id=doctor_user.id, role_id=doctor_role.id, clinic_id=clinic.id))
        doctor = Doctor(user_id=doctor_user.id, department_id=department.id,
                        license_number='LIC-AVAIL-01', consultation_fee=1500,
                        years_experience=5, is_accepting_patients=True, clinic_id=clinic.id)
        db.add(doctor); db.commit()
    login = client.post('/api/v1/auth/token', data={'username': 'availability_doctor', 'password': 'Availability!2026'})
    assert login.status_code == 200, login.text
    headers = {'Authorization': f"Bearer {login.json()['access_token']}"}
    created = client.post('/api/v1/appointments/my-availability', headers=headers, json={
        'weekday': 0, 'starts_at': '09:00:00', 'ends_at': '12:00:00', 'slot_minutes': 30
    })
    assert created.status_code == 201, created.text
    schedule_id = created.json()['id']
    listing = client.get('/api/v1/appointments/my-availability', headers=headers)
    assert listing.status_code == 200 and any(item['id'] == schedule_id for item in listing.json())
    earnings = client.get('/api/v1/billing/my-earnings', headers=headers)
    assert earnings.status_code == 200, earnings.text
    assert earnings.json()['doctor_id'] > 0
    overlap = client.post('/api/v1/appointments/my-availability', headers=headers, json={
        'weekday': 0, 'starts_at': '11:00:00', 'ends_at': '13:00:00', 'slot_minutes': 30
    })
    assert overlap.status_code == 409, overlap.text
    removed = client.delete(f'/api/v1/appointments/my-availability/{schedule_id}', headers=headers)
    assert removed.status_code == 204
    assert client.get('/api/v1/appointments/my-availability', headers=headers).json() == []


def test_receptionist_can_read_and_collect_invoice_payment(client, create_patient):
    from decimal import Decimal
    from app.models import Clinic, Invoice, Role, User, UserRole, Payment
    patient = create_patient(mrn='MRN-RECEPTION-BILL-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        receptionist = User(username='billing_receptionist', email='billing-receptionist@example.com',
                            hashed_password=hash_password('ReceptionBill!2026'),
                            full_name='Billing Receptionist', is_active=True, clinic_id=clinic.id)
        db.add(receptionist); db.flush()
        role = db.query(Role).filter_by(name='Receptionist').one()
        db.add(UserRole(user_id=receptionist.id, role_id=role.id, clinic_id=clinic.id))
        invoice = Invoice(patient_id=patient['id'], invoice_number='INV-RECEPTION-TEST-001',
                          subtotal=Decimal('1000.00'), tax=Decimal('0.00'), discount=Decimal('0.00'),
                          total=Decimal('1000.00'), status='unpaid', clinic_id=clinic.id)
        db.add(invoice); db.commit(); invoice_id = invoice.id
    login = client.post('/api/v1/auth/token', data={'username':'billing_receptionist','password':'ReceptionBill!2026'})
    assert login.status_code == 200, login.text
    headers = {'Authorization': f"Bearer {login.json()['access_token']}"}
    listing = client.get('/api/v1/billing/invoices?limit=100', headers=headers)
    assert listing.status_code == 200, listing.text
    assert any(row['id'] == invoice_id for row in listing.json())
    payment = client.post(f'/api/v1/billing/invoices/{invoice_id}/payments', headers=headers, json={
        'amount': 400, 'method': 'cash', 'reference': 'FRONTDESK-CASH-001'
    })
    assert payment.status_code == 200, payment.text
    assert payment.json()['payment_status'] == 'posted'
    assert payment.json()['balance_due'] == 600.0
    receipt = client.get(f'/api/v1/billing/invoices/{invoice_id}/receipt', headers=headers)
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()['paid'] == 400.0
    with SyncSessionLocal() as db:
        saved = db.query(Payment).filter_by(invoice_id=invoice_id).one()
        assert saved.status == 'posted' and saved.method == 'cash'


def test_patient_invoice_portal_lists_only_own_bill_and_records_payment(client, create_patient):
    from decimal import Decimal
    from app.models import Clinic, Invoice
    registered = client.post('/api/v1/auth/register', json={
        'username': 'bill_portal_patient', 'email': 'bill-portal-patient@example.com',
        'password': 'PortalBill!2026', 'full_name': 'Bill Portal Patient'
    })
    assert registered.status_code == 201, registered.text
    token = client.post('/api/v1/auth/token', data={
        'username': 'bill_portal_patient', 'password': 'PortalBill!2026'
    })
    assert token.status_code == 200, token.text
    headers = {'Authorization': f"Bearer {token.json()['access_token']}"}
    own_profile = client.get('/api/v1/patients/portal/me', headers=headers)
    assert own_profile.status_code == 200, own_profile.text
    own_patient_id = own_profile.json()['id']
    other_patient = create_patient(mrn='MRN-BILL-OTHER-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        own_invoice = Invoice(patient_id=own_patient_id, invoice_number='INV-PORTAL-OWN-001',
                              subtotal=Decimal('900.00'), tax=Decimal('0'), discount=Decimal('0'),
                              total=Decimal('900.00'), status='unpaid', clinic_id=clinic.id)
        other_invoice = Invoice(patient_id=other_patient['id'], invoice_number='INV-PORTAL-OTHER-001',
                                subtotal=Decimal('700.00'), tax=Decimal('0'), discount=Decimal('0'),
                                total=Decimal('700.00'), status='unpaid', clinic_id=clinic.id)
        db.add_all([own_invoice, other_invoice]); db.commit()
        own_invoice_id, other_invoice_id = own_invoice.id, other_invoice.id
    listing = client.get('/api/v1/billing/my-invoices', headers=headers)
    assert listing.status_code == 200, listing.text
    assert [row['id'] for row in listing.json()] == [own_invoice_id]
    denied = client.post(f'/api/v1/billing/my-invoices/{other_invoice_id}/pay', headers=headers, json={
        'amount': 100, 'method': 'cash'
    })
    assert denied.status_code == 404
    paid = client.post(f'/api/v1/billing/my-invoices/{own_invoice_id}/pay', headers=headers, json={
        'amount': 300, 'method': 'cash'
    })
    assert paid.status_code == 200, paid.text
    assert paid.json()['payment_status'] == 'posted'
    assert paid.json()['balance_due'] == 600.0
    receipt = client.get(f'/api/v1/billing/invoices/{own_invoice_id}/receipt', headers=headers)
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()['paid'] == 300.0


def test_pending_external_payment_requires_confirm_and_rejects_invalid_report_range(client, admin_headers, create_patient):
    from decimal import Decimal
    from app.models import Clinic, Invoice, Payment
    patient = create_patient(mrn='MRN-PENDING-PAY-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        invoice = Invoice(patient_id=patient['id'], invoice_number='INV-PENDING-VERIFY-001',
                          subtotal=Decimal('500.00'), tax=Decimal('0'), discount=Decimal('0'),
                          total=Decimal('500.00'), status='unpaid', clinic_id=clinic.id)
        db.add(invoice); db.commit(); invoice_id = invoice.id
    pending = client.post(f'/api/v1/billing/invoices/{invoice_id}/payments', headers=admin_headers, json={
        'amount': 500, 'method': 'mobile_wallet', 'reference': 'WALLET-REF-001'
    })
    assert pending.status_code == 200, pending.text
    assert pending.json()['payment_status'] == 'pending'
    assert pending.json()['invoice_status'] == 'unpaid'
    payment_id = pending.json()['payment_id']
    confirmed = client.post(f'/api/v1/billing/payments/{payment_id}/confirm', headers=admin_headers)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()['payment_status'] == 'posted'
    conflict = client.post(f'/api/v1/billing/payments/{payment_id}/confirm', headers=admin_headers)
    assert conflict.status_code == 409
    invalid_range = client.get('/api/v1/billing/revenue-report?from_date=2026-12-13&to_date=2024-01-01', headers=admin_headers)
    assert invalid_range.status_code == 422
    with SyncSessionLocal() as db:
        assert db.query(Payment).filter_by(id=payment_id).one().status == 'posted'


def test_checked_in_appointment_opens_encounter_and_records_clinical_actions(client, admin_headers, create_patient):
    from decimal import Decimal
    from app.models import (Clinic, Medication, LabTestCatalog, Appointment, AppointmentType,
                            Encounter, VitalSign, ClinicalNote, Prescription, PrescriptionItem,
                            LabOrder, LabOrderItem)
    patient = create_patient(mrn='MRN-ENCOUNTER-FLOW-001')
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        department = db.query(Department).filter_by(name='General Medicine').one()
        doctor_user = User(username='encounter_flow_doctor', email='encounter-flow-doctor@example.com',
                           hashed_password=hash_password('EncounterFlow!2026'),
                           full_name='Encounter Flow Doctor', is_active=True, clinic_id=clinic.id)
        db.add(doctor_user); db.flush()
        doctor = Doctor(user_id=doctor_user.id, department_id=department.id,
                        license_number='LIC-ENCOUNTER-FLOW-001', consultation_fee=1200,
                        years_experience=6, is_accepting_patients=True, clinic_id=clinic.id)
        db.add(doctor); db.flush()
        appointment_type = db.query(AppointmentType).filter_by(name='General Consultation').one()
        appointment = Appointment(patient_id=patient['id'], doctor_id=doctor.id,
                                  appointment_type_id=appointment_type.id, starts_at=datetime.utcnow(),
                                  ends_at=datetime.utcnow()+timedelta(minutes=30), status='checked_in',
                                  reason='Clinical workflow test', clinic_id=clinic.id)
        medication = Medication(department_id=department.id, generic_name='Test Paracetamol',
                                brand_name='ClinicOS Test', strength='500 mg', dosage_form='tablet',
                                unit_price=Decimal('12.50'), is_active=True, clinic_id=clinic.id)
        lab = LabTestCatalog(department_id=department.id, name='Encounter Flow CBC',
                             code='ENCFLOW-CBC-001', unit='g/dL', reference_range='12-16',
                             price=Decimal('450'), clinic_id=clinic.id)
        db.add_all([appointment, medication, lab]); db.commit()
        appointment_id, medication_id, lab_id = appointment.id, medication.id, lab.id

    opened = client.post(f'/api/v1/encounters/from-appointment/{appointment_id}', headers=admin_headers)
    assert opened.status_code == 201, opened.text
    encounter_id = opened.json()['id']
    repeated = client.post(f'/api/v1/encounters/from-appointment/{appointment_id}', headers=admin_headers)
    assert repeated.status_code == 201 and repeated.json()['already_open'] is True
    assert client.get('/api/v1/encounters/mine', headers=admin_headers).status_code == 200

    vitals = client.post(f'/api/v1/encounters/{encounter_id}/vitals', headers=admin_headers, json={
        'temperature_c': 36.8, 'heart_rate_bpm': 74, 'systolic_bp': 118,
        'diastolic_bp': 78, 'spo2_pct': 98, 'weight_kg': 72.5
    })
    assert vitals.status_code == 201, vitals.text
    note = client.post(f'/api/v1/encounters/{encounter_id}/notes', headers=admin_headers, json={
        'note_type': 'assessment', 'content': 'Synthetic clinical assessment saved for workflow verification.', 'sign': True
    })
    assert note.status_code == 201, note.text
    prescription = client.post(f'/api/v1/encounters/{encounter_id}/prescriptions', headers=admin_headers, json={
        'notes': 'Short course for demo only', 'items': [{
            'medication_id': medication_id, 'dose': '1 tablet', 'route': 'oral',
            'frequency': 'twice daily', 'duration_days': 3, 'quantity': 6, 'instructions': 'After meals'
        }]
    })
    assert prescription.status_code == 201, prescription.text
    lab_order = client.post(f'/api/v1/encounters/{encounter_id}/lab-orders', headers=admin_headers, json={
        'priority': 'routine', 'test_ids': [lab_id], 'notes': 'Synthetic CBC request'
    })
    assert lab_order.status_code == 201, lab_order.text
    timeline = client.get(f'/api/v1/encounters/{encounter_id}/timeline', headers=admin_headers)
    assert timeline.status_code == 200, timeline.text
    assert len(timeline.json()['vitals']) == 1
    assert len(timeline.json()['notes']) == 1
    assert len(timeline.json()['prescriptions']) == 1
    assert len(timeline.json()['lab_orders']) == 1
    closed = client.post(f'/api/v1/encounters/{encounter_id}/complete', headers=admin_headers, json={
        'summary': 'Stable after review. Discharge with follow-up.',
        'follow_up_instructions': 'Review in seven days.'
    })
    assert closed.status_code == 200, closed.text
    cannot_add_vitals = client.post(f'/api/v1/encounters/{encounter_id}/vitals', headers=admin_headers, json={'heart_rate_bpm': 75})
    assert cannot_add_vitals.status_code == 409
    with SyncSessionLocal() as db:
        assert db.query(VitalSign).filter_by(encounter_id=encounter_id).count() == 1
        assert db.query(ClinicalNote).filter_by(encounter_id=encounter_id).count() == 1
        assert db.query(Prescription).filter_by(encounter_id=encounter_id).count() == 1
        assert db.query(PrescriptionItem).count() >= 1
        assert db.query(LabOrder).filter_by(encounter_id=encounter_id).count() == 1
        assert db.query(LabOrderItem).count() >= 1


def test_admin_generic_user_update_is_safe_with_async_audit_snapshot(client, admin_headers):
    """Updating users must not lazy-load expired SQLAlchemy columns from sync audit code."""
    created = client.post('/api/v1/auth/register', json={
        'username': 'audit_async_target', 'email': 'audit-async-target@example.com',
        'password': 'AuditAsync!2026', 'full_name': 'Audit Before',
    })
    assert created.status_code == 201, created.text
    user_id = created.json()['id']
    updated = client.patch(f'/api/v1/admin/users/{user_id}', headers=admin_headers,
                           json={'full_name': 'Audit After'})
    assert updated.status_code == 200, updated.text
    assert updated.json()['full_name'] == 'Audit After'
    with SyncSessionLocal() as db:
        entry = db.query(AuditLog).filter_by(table_name='users', record_id=str(user_id), action='update').order_by(AuditLog.id.desc()).first()
        assert entry is not None
        assert entry.after_json['full_name'] == 'Audit After'
        assert 'hashed_password' not in entry.after_json


def test_doctor_can_read_shared_doctor_and_appointment_type_catalogs(client):
    from app.models import Clinic, Role, User, UserRole
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        role = db.query(Role).filter_by(name='Doctor').one()
        doctor_user = User(username='doctor_catalog_reader', email='doctor-catalog-reader@example.com',
                           hashed_password=hash_password('DoctorCatalog!2026'), full_name='Doctor Catalog Reader',
                           is_active=True, clinic_id=clinic.id)
        db.add(doctor_user)
        db.flush()
        db.add(UserRole(user_id=doctor_user.id, role_id=role.id, clinic_id=clinic.id))
        db.commit()
    login = client.post('/api/v1/auth/token', data={
        'username': 'doctor_catalog_reader', 'password': 'DoctorCatalog!2026'
    })
    assert login.status_code == 200, login.text
    headers = {'Authorization': f"Bearer {login.json()['access_token']}"}
    doctors = client.get('/api/v1/facility/doctors?limit=100', headers=headers)
    appointment_types = client.get('/api/v1/facility/appointment_types?limit=100', headers=headers)
    assert doctors.status_code == 200, doctors.text
    assert appointment_types.status_code == 200, appointment_types.text


def test_audit_snapshot_skips_expired_columns_without_implicit_io(client):
    from app.models import User
    from app.services.audit import row_snapshot
    with SyncSessionLocal() as db:
        user = db.query(User).filter(User.username == 'superadmin').one()
        db.expire(user, ['updated_at'])
        snapshot = row_snapshot(user)
        assert 'updated_at' not in snapshot
        assert 'id' in snapshot and 'username' in snapshot
        assert 'hashed_password' not in snapshot


def test_extended_workflow_endpoints_profile_history_labs_billing(client, admin_headers, create_patient):
    from decimal import Decimal
    from app.models import (
        Clinic, Department, Doctor, AppointmentType, Appointment,
        DiagnosisICD10, LabTestCatalog, Invoice,
    )
    patient = create_patient(mrn='MRN-EXT-FLOW-001')

    # Patient profile + emergency contact + medical history
    contact_res = client.post(
        f"/api/v1/patients/{patient['id']}/emergency-contacts",
        headers=admin_headers,
        json={
            'name': 'Demo Relative',
            'relationship_label': 'Spouse',
            'phone': '+923001112233',
            'is_primary': True,
        },
    )
    assert contact_res.status_code == 201, contact_res.text

    history_res = client.post(
        f"/api/v1/patients/{patient['id']}/medical-history",
        headers=admin_headers,
        json={
            'category': 'Chronic condition',
            'description': 'Mild seasonal rhinitis',
            'is_current': True,
        },
    )
    assert history_res.status_code == 201, history_res.text

    profile_res = client.get(f"/api/v1/patients/{patient['id']}/profile", headers=admin_headers)
    assert profile_res.status_code == 200, profile_res.text
    prof = profile_res.json()
    assert len(prof['emergency_contacts']) == 1
    assert len(prof['medical_history']) == 1

    # Seed supporting clinic records for scheduling, diagnosis, labs, and billing
    with SyncSessionLocal() as db:
        clinic = db.query(Clinic).filter_by(slug='demo-clinic').one()
        dept = db.query(Department).filter_by(name='General Medicine').one()
        doc_user = User(
            username='ext_flow_doc', email='ext-flow-doc@example.com',
            hashed_password=hash_password('ExtFlow!2026'),
            full_name='Dr. Extended Flow', is_active=True, clinic_id=clinic.id,
        )
        db.add(doc_user); db.flush()
        doc = Doctor(
            user_id=doc_user.id, department_id=dept.id,
            license_number='LIC-EXT-FLOW-001', consultation_fee=1500,
            years_experience=5, is_accepting_patients=True, clinic_id=clinic.id,
        )
        db.add(doc); db.flush()
        appt_type = db.query(AppointmentType).filter_by(name='General Consultation').one()
        appt = Appointment(
            patient_id=patient['id'], doctor_id=doc.id,
            appointment_type_id=appt_type.id,
            starts_at=datetime.utcnow(),
            ends_at=datetime.utcnow() + timedelta(minutes=30),
            status='checked_in', reason='Extended workflow test', clinic_id=clinic.id,
        )
        icd = DiagnosisICD10(
            department_id=dept.id, code='Z00.0',
            description='General medical examination', is_billable=True, clinic_id=clinic.id,
        )
        lab_test = LabTestCatalog(
            department_id=dept.id, name='Ext Flow Glucose', code='EXTFLOW-GLU',
            unit='mg/dL', reference_range='70-110', price=Decimal('300'), clinic_id=clinic.id,
        )
        inv = Invoice(
            patient_id=patient['id'], invoice_number='INV-EXT-FLOW-001',
            subtotal=Decimal('1500.00'), tax=Decimal('0'), discount=Decimal('0'),
            total=Decimal('1500.00'), status='unpaid', clinic_id=clinic.id,
        )
        db.add_all([appt, icd, lab_test, inv]); db.commit()
        appt_id, icd_id, lab_test_id, inv_id = appt.id, icd.id, lab_test.id, inv.id

    # Scheduling doctors & appointment history
    docs_res = client.get('/api/v1/appointments/doctors', headers=admin_headers)
    assert docs_res.status_code == 200, docs_res.text
    assert any(d['license_number'] == 'LIC-EXT-FLOW-001' for d in docs_res.json())
    hist_res = client.get(f'/api/v1/appointments/{appt_id}/history', headers=admin_headers)
    assert hist_res.status_code == 200, hist_res.text

    # Encounter diagnosis catalog + attach diagnosis
    enc_res = client.post(f'/api/v1/encounters/from-appointment/{appt_id}', headers=admin_headers)
    assert enc_res.status_code == 201, enc_res.text
    enc_id = enc_res.json()['id']

    diag_cat = client.get('/api/v1/encounters/diagnoses/catalog', headers=admin_headers)
    assert diag_cat.status_code == 200, diag_cat.text
    assert any(d['code'] == 'Z00.0' for d in diag_cat.json())

    add_diag = client.post(
        f'/api/v1/encounters/{enc_id}/diagnoses',
        headers=admin_headers,
        json={'diagnosis_id': icd_id, 'is_primary': True, 'notes': 'Routine check'},
    )
    assert add_diag.status_code == 201, add_diag.text

    # Lab order + specimen status + results list + printable report
    order_res = client.post(
        f'/api/v1/encounters/{enc_id}/lab-orders',
        headers=admin_headers,
        json={'priority': 'routine', 'test_ids': [lab_test_id]},
    )
    assert order_res.status_code == 201, order_res.text

    list_res = client.get('/api/v1/diagnostics/lab-results-list', headers=admin_headers)
    assert list_res.status_code == 200, list_res.text
    matching = [item for item in list_res.json() if item['code'] == 'EXTFLOW-GLU']
    assert len(matching) == 1
    item_id = matching[0]['item_id']

    status_res = client.patch(
        f'/api/v1/diagnostics/lab-order-items/{item_id}/status',
        headers=admin_headers,
        json={'status': 'sample_collected'},
    )
    assert status_res.status_code == 200, status_res.text
    assert status_res.json()['item_status'] == 'sample_collected'

    report_res = client.get(f'/api/v1/diagnostics/lab-order-items/{item_id}/report', headers=admin_headers)
    assert report_res.status_code == 200, report_res.text
    assert report_res.json()['test_code'] == 'EXTFLOW-GLU'

    # Billing payment history + summary report
    pay_res = client.post(
        f'/api/v1/billing/invoices/{inv_id}/payments',
        headers=admin_headers,
        json={'amount': 500, 'method': 'cash'},
    )
    assert pay_res.status_code == 200, pay_res.text

    pay_hist = client.get('/api/v1/billing/payment-history', headers=admin_headers)
    assert pay_hist.status_code == 200, pay_hist.text
    assert any(p['invoice_number'] == 'INV-EXT-FLOW-001' for p in pay_hist.json())

    summary_res = client.get('/api/v1/billing/reports/summary', headers=admin_headers)
    assert summary_res.status_code == 200, summary_res.text
    assert 'today_revenue' in summary_res.json()
    assert 'outstanding_balance' in summary_res.json()


def test_admin_rbac_tables_include_human_readable_labels(client, admin_headers):
    perms = client.get('/api/v1/admin/permissions?limit=5', headers=admin_headers)
    assert perms.status_code == 200, perms.text
    p_items = perms.json()['items']
    assert p_items and 'friendly_name' in p_items[0] and 'action_label' in p_items[0]

    role_perms = client.get('/api/v1/admin/role_permissions?limit=5', headers=admin_headers)
    assert role_perms.status_code == 200, role_perms.text
    rp_items = role_perms.json()['items']
    assert rp_items and 'role_name' in rp_items[0] and 'permission_label' in rp_items[0]

    user_roles_res = client.get('/api/v1/admin/user_roles?limit=5', headers=admin_headers)
    assert user_roles_res.status_code == 200, user_roles_res.text
    ur_items = user_roles_res.json()['items']
    assert ur_items and 'user_label' in ur_items[0] and 'role_name' in ur_items[0]

    single = client.get(f"/api/v1/admin/role_permissions/{rp_items[0]['id']}", headers=admin_headers)
    assert single.status_code == 200, single.text
    assert 'role_name' in single.json() and 'permission_label' in single.json()


def test_pharmacy_prescriptions_route_returns_enriched_queue(client, admin_headers):
    res = client.get('/api/v1/pharmacy/prescriptions', headers=admin_headers)
    assert res.status_code == 200, res.text
    rows = res.json()
    assert isinstance(rows, list)
    for row in rows:
        assert 'patient_name' in row
        assert 'items' in row and isinstance(row['items'], list)
