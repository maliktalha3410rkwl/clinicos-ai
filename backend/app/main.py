from __future__ import annotations
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import os
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from app.core.config import settings
from app.core.database import create_schema, SyncSessionLocal, get_db
from app.core.security import hash_password
from app.models import (Base, User, Role, UserRole, Permission, RolePermission, Clinic,
                        SubscriptionPlan, ClinicSubscription, Department, Specialization, AppointmentType, LabTestCatalog, MLModel)
from app.routers import auth, patients, appointments, facility, encounters, diagnostics, pharmacy, billing, admin, ml, impersonation, portal

TAG_DESCRIPTIONS = [
 {'name':'Authentication','description':'Registration, token issuance, refresh rotation and session revocation.'},
 {'name':'Patients','description':'Patient demographics and patient directory operations.'},
 {'name':'Scheduling','description':'Appointments, scheduling rules and appointment state transitions.'},
 {'name':'Facility & Staff','description':'Departments, staff, doctors, rooms and working schedules.'},
 {'name':'Clinical Encounters','description':'Encounters, vitals, clinical notes, admissions and discharge.'},
 {'name':'Diagnostics','description':'Lab orders, results, imaging and ICD-10 catalogue.'},
 {'name':'Pharmacy & Inventory','description':'Medications, prescriptions, stock and suppliers.'},
 {'name':'Billing & Insurance','description':'Invoices, line items, payments and insurance claims.'},
 {'name':'Machine Learning & Risk','description':'No-show/readmission risk prediction. Decision support only, not diagnosis.'},
 {'name':'Administration','description':'Metadata-driven data console, RBAC matrix, audit trail and tenant settings.'},
]

def seed_minimal() -> None:
    """Idempotent development bootstrap: system roles, permissions, clinic and admin."""
    db=SyncSessionLocal()
    try:
        roles_data={
          'Super Admin':'Global platform owner','Admin':'Clinic administrator','Doctor':'Clinical doctor','Nurse':'Clinical nursing staff',
          'Receptionist':'Front desk and scheduling','Pharmacist':'Medication dispensing','Lab Technician':'Laboratory operations',
          'Accountant':'Billing and finance','Patient':'Patient portal user'}
        roles={}
        for name,description in roles_data.items():
            role=db.query(Role).filter(Role.name==name).one_or_none()
            if not role: role=Role(name=name,description=description,is_system=True); db.add(role); db.flush()
            roles[name]=role
        admin=db.query(User).filter(User.email==settings.admin_email).one_or_none()
        if not admin:
            admin=User(username='superadmin',email=settings.admin_email,hashed_password=hash_password(settings.admin_password),
                       full_name='ClinicOS Platform Admin',is_active=True,is_superuser=True)
            db.add(admin); db.flush()
        if not db.query(UserRole).filter(UserRole.user_id==admin.id,UserRole.role_id==roles['Super Admin'].id).first():
            db.add(UserRole(user_id=admin.id,role_id=roles['Super Admin'].id))
        clinic=db.query(Clinic).filter(Clinic.slug=='demo-clinic').one_or_none()
        if not clinic:
            clinic=Clinic(name='ClinicOS Demo Clinic',slug='demo-clinic',owner_user_id=admin.id,timezone='Asia/Karachi',currency='PKR',is_active=True)
            db.add(clinic); db.flush()
        admin.clinic_id=clinic.id
        # A data-backed matrix. Admin receives every resource-level permission; platform-only operations remain protected by Super Admin route dependencies.
        actions=['read','create','update','delete','export']
        permissions={}
        for model in Base.registry.mappers:
            table=model.local_table.name
            for action in actions:
                permission=db.query(Permission).filter(Permission.resource==table,Permission.action==action).one_or_none()
                if not permission:
                    permission=Permission(resource=table,action=action,description=f'{action.title()} {table}')
                    db.add(permission); db.flush()
                permissions[(table,action)]=permission
        all_ids=[p.id for p in permissions.values()]
        grants={
          'Super Admin':all_ids,
          'Admin':all_ids,
          'Doctor':([p.id for (table,action),p in permissions.items() if table in {'patients','appointments','doctor_schedules','encounters','vital_signs','triage_assessments','discharge_summaries','lab_orders','lab_order_items','lab_results','imaging_orders','lab_test_catalog','diagnoses_icd10','prescriptions','prescription_items','medical_history','vaccinations','consent_records','clinical_notes','procedures','referrals','admissions','encounter_diagnoses','ml_prediction_requests','ml_prediction_results','risk_alerts'} and action in {'read','create','update'}] + [p.id for (table,action),p in permissions.items() if table in {'doctors','appointment_types'} and action == 'read'] + [p.id for (table,action),p in permissions.items() if table == 'doctor_schedules' and action == 'delete']),
          'Nurse':[p.id for (table,action),p in permissions.items() if table in {'patients','appointments','encounters','vital_signs','triage_assessments','discharge_summaries','clinical_notes','lab_test_catalog','medical_history','vaccinations','consent_records'} and action in {'read','create','update'}],
          'Receptionist':[p.id for (table,action),p in permissions.items() if table in {'patients','patient_addresses','emergency_contacts','appointments','appointment_types','doctors','rooms_wards','appointment_reminders','waitlist','invoices','invoice_items','payments'} and action in {'read','create','update'}],
          'Pharmacist':[p.id for (table,action),p in permissions.items() if table in {'patients','medications','prescriptions','prescription_items','inventory_items','stock_movements','suppliers'} and action in {'read','create','update'}],
          'Lab Technician':[p.id for (table,action),p in permissions.items() if table in {'patients','lab_test_catalog','lab_orders','lab_order_items','lab_results','imaging_orders'} and action in {'read','create','update'}],
          'Accountant':[p.id for (table,action),p in permissions.items() if table in {'patients','invoices','invoice_items','payments','insurance_claims','insurance_policies','insurance_providers','fee_schedules'} and action in {'read','create','update','export'}],
          'Patient':[p.id for (table,action),p in permissions.items() if (table in {'patients','appointments','invoices','payments','prescriptions','lab_results','notifications','messages','doctors','appointment_types'} and action=='read') or (table=='appointments' and action=='create')],
        }
        for role_name, ids in grants.items():
            role=roles[role_name]
            existing={x.permission_id for x in db.query(RolePermission).filter(RolePermission.role_id==role.id).all()}
            for permission_id in ids:
                if permission_id not in existing: db.add(RolePermission(role_id=role.id,permission_id=permission_id,clinic_id=clinic.id))
        plan=db.query(SubscriptionPlan).filter(SubscriptionPlan.name=='Pro').one_or_none()
        if not plan:
            plan=SubscriptionPlan(name='Pro',price_monthly=19900,max_users=50,max_patients=10000,
                                  features_json={'ml_predictions':True,'multi_branch':True,'audit_export':True,'admin_console':True})
            db.add(plan); db.flush()
        if not db.query(ClinicSubscription).filter(ClinicSubscription.clinic_id==clinic.id,ClinicSubscription.status.in_(['active','trial'])).first():
            db.add(ClinicSubscription(clinic_id=clinic.id,plan_id=plan.id,starts_at=__import__('datetime').datetime.utcnow(),status='trial'))
        if not db.query(Department).filter(Department.name=='General Medicine').first():
            dept=Department(name='General Medicine',code='GEN'); db.add(dept); db.flush()
            for name,code in [('Family Medicine','FM'),('Internal Medicine','IM'),('Cardiology','CARD'),('Pediatrics','PED')]:
                db.add(Department(name=name,code=code))
            db.flush()
            db.add(Specialization(department_id=dept.id,name='General Physician',code='GP'))
            db.add(AppointmentType(department_id=dept.id,name='General Consultation',duration_minutes=30,default_fee=1500))
            db.add(LabTestCatalog(department_id=dept.id,name='Complete Blood Count',code='CBC',unit='panel',reference_range='Lab specific',price=1200))
        for task in ('no_show','readmission'):
            if not db.query(MLModel).filter(MLModel.task==task).first():
                db.add(MLModel(name=f'{task.title()} Risk Model',task=task,description='Trained on synthetic non-patient data',created_by_id=admin.id))
        db.commit()
    except Exception:
        db.rollback(); raise
    finally: db.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    if settings.environment == 'production':
        if len(settings.secret_key) < 32 or 'CHANGE-ME' in settings.secret_key or settings.secret_key.startswith('replace-with'):
            raise RuntimeError('Set a strong SECRET_KEY before production startup')
        if settings.admin_password == 'ClinicOS!ChangeMe2026' or len(settings.admin_password) < 16:
            raise RuntimeError('Set a unique BOOTSTRAP_ADMIN_PASSWORD of at least 16 characters before production startup')
        from app.core.security import _pwd
        if _pwd is None:
            raise RuntimeError('passlib[bcrypt] must be installed in production; password hashing fallback is test-only')
        if not settings.field_encryption_key:
            raise RuntimeError('Set FIELD_ENCRYPTION_KEY before production startup')
        try:
            from cryptography.fernet import Fernet
            Fernet(settings.field_encryption_key.encode())
        except (TypeError, ValueError) as exc:
            raise RuntimeError('FIELD_ENCRYPTION_KEY must be a valid Fernet key') from exc
    if settings.create_tables_on_start:
        await create_schema()
    seed_minimal()
    if settings.seed_demo_on_start:
        try:
            from scripts.seed import seed_demo_data
            seed_demo_data(reset_demo=False)
        except Exception as exc:
            app.state.seed_demo_error = str(exc)
    try:
        from app.ml.predictor import load_models
        load_models()
    except Exception as exc:
        # API health and non-ML workflows still start; ML endpoints return a controlled error if artifacts fail.
        app.state.ml_load_error=str(exc)
    yield

app=FastAPI(title=settings.app_name,version=settings.app_version,
    description='Multi-tenant clinic operations SaaS with role-based access, audited clinical workflows and ML decision support. Predictions are not diagnoses.',
    openapi_tags=TAG_DESCRIPTIONS,lifespan=lifespan,docs_url='/docs',redoc_url='/redoc')
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.allowed_origins),
    allow_origin_regex=settings.allowed_origin_regex or None,
    allow_credentials=True,
    allow_methods=['GET','POST','PUT','PATCH','DELETE','OPTIONS'],
    allow_headers=['Authorization','Content-Type','Accept','X-Request-ID'],
)

@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    return __import__('fastapi').responses.JSONResponse(status_code=exc.status_code,
       content={'error':{'code':exc.status_code,'message':exc.detail,'path':request.url.path}},headers=exc.headers)

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return __import__('fastapi').responses.JSONResponse(status_code=422,content={'error':{'code':422,'message':'Request validation failed','details':exc.errors(),'path':request.url.path}})

@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    return __import__('fastapi').responses.JSONResponse(status_code=409,content={'error':{'code':409,'message':'Database constraint conflict','path':request.url.path}})

@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    import logging
    logging.getLogger('clinicos').exception('Unhandled application error',exc_info=exc)
    return __import__('fastapi').responses.JSONResponse(status_code=500,content={'error':{'code':500,'message':'Internal server error','path':request.url.path}})

API_PREFIX='/api/v1'
for api_router in [auth.router,patients.router,appointments.router,facility.router,encounters.router,diagnostics.router,diagnostics.workflow,pharmacy.router,billing.router,ml.router,admin.router,impersonation.router,portal.router]:
    app.include_router(api_router,prefix=API_PREFIX)

@app.get('/health',tags=['System'],summary='Health and readiness check')
async def health(db=__import__('fastapi').Depends(get_db)):
    await db.execute(text('SELECT 1'))
    return {'status':'ok','service':'clinicos-api','version':settings.app_version,'database':'connected'}

_STATIC_DIR = Path(os.getenv('STATIC_DIR', '')).resolve() if os.getenv('STATIC_DIR') else None
_SPA_INDEX = (_STATIC_DIR / 'index.html') if _STATIC_DIR and (_STATIC_DIR / 'index.html').is_file() else None
if _SPA_INDEX and _STATIC_DIR is not None:
    _ASSETS_DIR = _STATIC_DIR / 'assets'
    if _ASSETS_DIR.is_dir():
        app.mount('/assets', StaticFiles(directory=str(_ASSETS_DIR)), name='assets')

    @app.get('/', include_in_schema=False)
    async def root():
        return FileResponse(_SPA_INDEX)

    @app.get('/{full_path:path}', include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path == 'api' or full_path.startswith(('api/', 'docs/', 'redoc/')) or full_path in {'docs', 'redoc', 'openapi.json', 'health'}:
            raise HTTPException(status_code=404, detail='Not found')
        candidate = (_STATIC_DIR / full_path).resolve()
        if candidate.is_relative_to(_STATIC_DIR) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_SPA_INDEX)
else:
    @app.get('/',include_in_schema=False)
    async def root(): return {'name':settings.app_name,'version':settings.app_version,'docs':'/docs','health':'/health'}
