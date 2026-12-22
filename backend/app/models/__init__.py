"""ClinicOS AI relational model registry.

Models are declared from explicit metadata to keep the admin console and schema
introspection aligned. Every mapped table has at least one FK and relationship.
"""
from __future__ import annotations
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from sqlalchemy import (Boolean, CheckConstraint, Column, Date, DateTime, Float,
    ForeignKey, Index, Integer, JSON, Numeric, String, Text, Time, UniqueConstraint,
    func)
from sqlalchemy.orm import DeclarativeBase, relationship, backref
from sqlalchemy.types import TypeDecorator
from cryptography.fernet import Fernet

class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    """Store UTC timestamps consistently across SQLite and PostgreSQL asyncpg."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if dialect.name == 'postgresql':
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if dialect.name == 'postgresql' and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value


class EncryptedString(TypeDecorator):
    """Fernet-encrypted-at-rest string field; dev key is replaceable by env secret."""
    impl = String
    cache_ok = True
    def __init__(self, length=255):
        super().__init__(length=length)
    @staticmethod
    def _cipher():
        import os
        key=os.getenv('FIELD_ENCRYPTION_KEY','')
        if not key:
            if os.getenv('ENVIRONMENT','development')=='production':
                raise RuntimeError('FIELD_ENCRYPTION_KEY is required in production')
            key='bG-KOsBRVfW1hLOLUEMe8sFkcmd2WCfRli1IiXBsZck='
        return Fernet(key.encode() if isinstance(key,str) else key)
    def process_bind_param(self,value,dialect):
        if value is None: return None
        raw=str(value).encode()
        return 'enc:'+self._cipher().encrypt(raw).decode()
    def process_result_value(self,value,dialect):
        if value is None: return None
        if not str(value).startswith('enc:'): return value
        return self._cipher().decrypt(str(value)[4:].encode()).decode()

MODEL_REGISTRY: dict[str, type] = {}

# Field specs: (SQL type, nullable, default, unique, indexed)
S = String
T = Text
I = Integer
F = Float
B = Boolean
D = Date
DT = UTCDateTime()
TM = Time
N = Numeric(12, 2)
J = JSON


def _field(sql_type, nullable=True, default=None, unique=False, index=False, server_default=None):
    return (sql_type, nullable, default, unique, index, server_default)


def _model(key: str, table: str, fields: dict[str, tuple], fks: list[tuple[str, str]],
           uniques: tuple[tuple[str, ...], ...] = (), checks: tuple[str, ...] = (),
           indexes: tuple[tuple[str, ...], ...] = ()) -> type:
    attrs: dict[str, Any] = {
        '__tablename__': table,
        '__table_args__': tuple([UniqueConstraint(*u) for u in uniques] +
                                [CheckConstraint(c) for c in checks] +
                                [Index(f'ix_{table}_' + '_'.join(ix), *ix) for ix in indexes]),
        'id': Column(Integer, primary_key=True),
        'created_at': Column(DT, nullable=False, server_default=func.now()),
        'updated_at': Column(DT, nullable=False, server_default=func.now(), onupdate=func.now()),
        'deleted_at': Column(DT, nullable=True, index=True),
    }
    fk_lookup = {field_name: target_key for field_name, target_key in fks}
    for name, spec in fields.items():
        sql_type, nullable, default, unique, index, server_default = spec
        kwargs = {'nullable': nullable, 'unique': unique, 'index': index}
        if default is not None:
            kwargs['default'] = default
        if server_default is not None:
            kwargs['server_default'] = server_default
        if name in fk_lookup:
            target_key = fk_lookup[name]
            target_table = table if target_key == key else MODEL_REGISTRY[target_key].__tablename__
            attrs[name] = Column(sql_type, ForeignKey(f'{target_table}.id'), **kwargs)
        else:
            attrs[name] = Column(sql_type, **kwargs)
    cls = type(key, (Base,), attrs)
    MODEL_REGISTRY[key] = cls
    for field_name, target_key in fks:
        target = cls if target_key == key else MODEL_REGISTRY[target_key]
        # Keep FK columns explicit in field definitions; this block adds the ORM relationship.
        rel_name = field_name[:-3] if field_name.endswith('_id') else field_name + '_ref'
        relationship_kwargs = {
            'foreign_keys': [getattr(cls, field_name)],
            'backref': backref(f'{key}_{rel_name}_rows', lazy='select'),
            'lazy': 'select',
        }
        if target_key == key:
            relationship_kwargs['remote_side'] = [cls.id]
        setattr(cls, rel_name, relationship(target, **relationship_kwargs))
    return cls

# --- Core 42 tables (all include an FK and an ORM relationship) ---
User = _model('User', 'users', {
    'username': _field(S(80), False, unique=True, index=True),
    'email': _field(S(254), False, unique=True, index=True),
    'hashed_password': _field(S(255), False),
    'full_name': _field(S(160), False), 'phone': _field(S(24)),
    'is_active': _field(B, False, True), 'is_superuser': _field(B, False, False),
    'failed_login_attempts': _field(I, False, 0), 'locked_until': _field(DT),
    'last_login_at': _field(DT), 'must_change_password': _field(B, False, False),
    'created_by_id': _field(I),
}, [('created_by_id', 'User')], uniques=(), checks=('failed_login_attempts >= 0',))
Role = _model('Role', 'roles', {
    'name': _field(S(60), False, unique=True), 'description': _field(S(255)),
    'is_system': _field(B, False, False), 'created_by_id': _field(I),
}, [('created_by_id', 'User')])
UserRole = _model('UserRole', 'user_roles', {
    'user_id': _field(I, False, index=True), 'role_id': _field(I, False, index=True),
}, [('user_id', 'User'), ('role_id', 'Role')], uniques=(('user_id','role_id'),))
RefreshToken = _model('RefreshToken', 'refresh_tokens', {
    'user_id': _field(I, False, index=True), 'token_hash': _field(S(255), False, unique=True),
    'expires_at': _field(DT, False), 'revoked_at': _field(DT), 'ip_address': _field(S(64)),
}, [('user_id','User')])
AuditLog = _model('AuditLog', 'audit_logs', {
    'user_id': _field(I), 'action': _field(S(40), False), 'table_name': _field(S(100), False, index=True),
    'record_id': _field(S(80), False), 'ip_address': _field(S(64)), 'user_agent': _field(S(255)),
    'before_json': _field(J), 'after_json': _field(J), 'request_id': _field(S(64)),
}, [('user_id','User')])
Patient = _model('Patient', 'patients', {
    'mrn': _field(S(24), False, unique=True, index=True), 'first_name': _field(S(80), False),
    'last_name': _field(S(80), False), 'date_of_birth': _field(D), 'sex': _field(S(20)),
    'phone': _field(EncryptedString(160)), 'email': _field(EncryptedString(320), index=True), 'blood_type': _field(S(3)),
    'preferred_language': _field(S(40), False, 'English'), 'notes': _field(EncryptedString(6000)),
    'is_active': _field(B, False, True), 'created_by_id': _field(I), 'portal_user_id': _field(I, unique=True, index=True),
}, [('created_by_id','User'), ('portal_user_id','User')], checks=("blood_type IS NULL OR blood_type IN ('A+','A-','B+','B-','AB+','AB-','O+','O-')",))
PatientAddress = _model('PatientAddress', 'patient_addresses', {
    'patient_id': _field(I, False, index=True), 'label': _field(S(40), False, 'Home'),
    'line1': _field(S(180), False), 'line2': _field(S(180)), 'city': _field(S(80), False),
    'province': _field(S(80)), 'postal_code': _field(S(20)), 'country': _field(S(80), False, 'Pakistan'),
    'latitude': _field(F), 'longitude': _field(F),
}, [('patient_id','Patient')])
EmergencyContact = _model('EmergencyContact', 'emergency_contacts', {
    'patient_id': _field(I, False, index=True), 'name': _field(S(140), False), 'relationship_label': _field(S(50), False),
    'phone': _field(S(24), False), 'email': _field(S(254)), 'is_primary': _field(B, False, False),
}, [('patient_id','Patient')])
AllergyCatalog = _model('AllergyCatalog', 'allergies_catalog', {
    'name': _field(S(120), False, unique=True), 'code': _field(S(40), unique=True), 'category': _field(S(50)),
    'created_by_id': _field(I),
}, [('created_by_id','User')])
PatientAllergy = _model('PatientAllergy', 'patient_allergies', {
    'patient_id': _field(I, False, index=True), 'allergy_id': _field(I, False, index=True),
    'severity': _field(S(20), False, 'unknown'), 'reaction': _field(S(255)), 'verified_at': _field(DT),
}, [('patient_id','Patient'), ('allergy_id','AllergyCatalog')], uniques=(('patient_id','allergy_id'),))
InsurancePolicy = _model('InsurancePolicy', 'insurance_policies', {
    'patient_id': _field(I, False, index=True), 'insurer_name': _field(S(120), False),
    'policy_number': _field(S(80), False), 'group_number': _field(S(80)), 'valid_from': _field(D),
    'valid_to': _field(D), 'coverage_percent': _field(N), 'is_primary': _field(B, False, True),
}, [('patient_id','Patient')], uniques=(('insurer_name','policy_number'),), checks=('coverage_percent IS NULL OR (coverage_percent >= 0 AND coverage_percent <= 100)',))
Department = _model('Department', 'departments', {
    'name': _field(S(100), False, unique=True), 'code': _field(S(20), unique=True), 'description': _field(T),
    'created_by_id': _field(I),
}, [('created_by_id','User')])
Specialization = _model('Specialization', 'specializations', {
    'department_id': _field(I, False, index=True), 'name': _field(S(100), False), 'code': _field(S(30), unique=True),
}, [('department_id','Department')], uniques=(('department_id','name'),))
Doctor = _model('Doctor', 'doctors', {
    'user_id': _field(I, False, unique=True), 'department_id': _field(I, False, index=True),
    'license_number': _field(S(60), False, unique=True), 'consultation_fee': _field(N, False, Decimal('0')),
    'years_experience': _field(I, False, 0), 'is_accepting_patients': _field(B, False, True),
}, [('user_id','User'), ('department_id','Department')], checks=('years_experience >= 0', 'consultation_fee >= 0'))
DoctorSpecialization = _model('DoctorSpecialization', 'doctor_specializations', {
    'doctor_id': _field(I, False, index=True), 'specialization_id': _field(I, False, index=True),
}, [('doctor_id','Doctor'), ('specialization_id','Specialization')], uniques=(('doctor_id','specialization_id'),))
Nurse = _model('Nurse', 'nurses', {
    'user_id': _field(I, False, unique=True), 'department_id': _field(I, False, index=True),
    'license_number': _field(S(60), False, unique=True), 'shift': _field(S(30)),
}, [('user_id','User'), ('department_id','Department')])
RoomWard = _model('RoomWard', 'rooms_wards', {
    'department_id': _field(I, False, index=True), 'name': _field(S(60), False),
    'room_type': _field(S(40), False, 'consultation'), 'capacity': _field(I, False, 1),
    'is_available': _field(B, False, True),
}, [('department_id','Department')], uniques=(('department_id','name'),), checks=('capacity > 0',))
AppointmentType = _model('AppointmentType', 'appointment_types', {
    'department_id': _field(I, False, index=True), 'name': _field(S(80), False),
    'duration_minutes': _field(I, False, 30), 'default_fee': _field(N, False, Decimal('0')),
    'description': _field(S(255)), 'is_active': _field(B, False, True),
}, [('department_id','Department')], uniques=(('department_id','name'),), checks=('duration_minutes BETWEEN 5 AND 480', 'default_fee >= 0'))
Appointment = _model('Appointment', 'appointments', {
    'patient_id': _field(I, False, index=True), 'doctor_id': _field(I, False, index=True),
    'appointment_type_id': _field(I, False, index=True), 'room_id': _field(I),
    'starts_at': _field(DT, False, index=True), 'ends_at': _field(DT, False),
    'status': _field(S(20), False, 'scheduled', index=True), 'reason': _field(S(500)),
    'source': _field(S(30), False, 'reception'), 'reminder_sent': _field(B, False, False),
    'checked_in_at': _field(DT), 'cancelled_at': _field(DT), 'no_show': _field(B, False, False),
    'created_by_id': _field(I),
}, [('patient_id','Patient'), ('doctor_id','Doctor'), ('appointment_type_id','AppointmentType'), ('room_id','RoomWard'), ('created_by_id','User')],
   checks=('ends_at > starts_at', "status IN ('scheduled','confirmed','checked_in','completed','cancelled','no_show')"),
   indexes=(('doctor_id','starts_at','ends_at'), ('patient_id','starts_at')))
Encounter = _model('Encounter', 'encounters', {
    'patient_id': _field(I, False, index=True), 'doctor_id': _field(I, False, index=True),
    'appointment_id': _field(I, unique=True), 'started_at': _field(DT, False), 'ended_at': _field(DT),
    'status': _field(S(20), False, 'open'), 'chief_complaint': _field(T), 'clinical_summary': _field(T),
}, [('patient_id','Patient'), ('doctor_id','Doctor'), ('appointment_id','Appointment')], checks=("status IN ('open','in_progress','completed','cancelled')",))
VitalSign = _model('VitalSign', 'vital_signs', {
    'encounter_id': _field(I, False, index=True), 'recorded_by_id': _field(I, False), 'recorded_at': _field(DT, False),
    'temperature_c': _field(F), 'heart_rate_bpm': _field(I), 'respiratory_rate': _field(I),
    'systolic_bp': _field(I), 'diastolic_bp': _field(I), 'spo2_pct': _field(F), 'weight_kg': _field(F), 'height_cm': _field(F),
}, [('encounter_id','Encounter'), ('recorded_by_id','User')], checks=(
    'temperature_c IS NULL OR temperature_c BETWEEN 25 AND 45', 'heart_rate_bpm IS NULL OR heart_rate_bpm BETWEEN 20 AND 250',
    'spo2_pct IS NULL OR spo2_pct BETWEEN 0 AND 100', 'systolic_bp IS NULL OR systolic_bp BETWEEN 40 AND 300',
    'diastolic_bp IS NULL OR diastolic_bp BETWEEN 20 AND 200'))
TriageAssessment = _model('TriageAssessment', 'triage_assessments', {
    'encounter_id': _field(I, False, unique=True), 'nurse_id': _field(I, False), 'acuity': _field(S(20), False),
    'symptoms': _field(T), 'pain_score': _field(I), 'notes': _field(T), 'assessed_at': _field(DT, False),
}, [('encounter_id','Encounter'), ('nurse_id','Nurse')], checks=('pain_score IS NULL OR pain_score BETWEEN 0 AND 10',))
DischargeSummary = _model('DischargeSummary', 'discharge_summaries', {
    'encounter_id': _field(I, False, unique=True), 'prepared_by_id': _field(I, False), 'summary': _field(T, False),
    'follow_up_instructions': _field(T), 'discharged_at': _field(DT, False),
}, [('encounter_id','Encounter'), ('prepared_by_id','User')])
LabTestCatalog = _model('LabTestCatalog', 'lab_test_catalog', {
    'department_id': _field(I, False), 'name': _field(S(120), False, unique=True), 'code': _field(S(40), False, unique=True),
    'unit': _field(S(30)), 'reference_range': _field(S(80)), 'price': _field(N, False, Decimal('0')),
}, [('department_id','Department')], checks=('price >= 0',))
LabOrder = _model('LabOrder', 'lab_orders', {
    'encounter_id': _field(I, False, index=True), 'ordered_by_id': _field(I, False),
    'priority': _field(S(20), False, 'routine'), 'status': _field(S(20), False, 'ordered'), 'notes': _field(T),
}, [('encounter_id','Encounter'), ('ordered_by_id','User')])
LabOrderItem = _model('LabOrderItem', 'lab_order_items', {
    'lab_order_id': _field(I, False, index=True), 'test_id': _field(I, False), 'status': _field(S(20), False, 'pending'),
}, [('lab_order_id','LabOrder'), ('test_id','LabTestCatalog')], uniques=(('lab_order_id','test_id'),))
LabResult = _model('LabResult', 'lab_results', {
    'lab_order_item_id': _field(I, False, unique=True), 'result_value': _field(S(255)), 'numeric_value': _field(F),
    'unit': _field(S(30)), 'reference_range': _field(S(80)), 'flag': _field(S(20)), 'verified_by_id': _field(I),
    'resulted_at': _field(DT), 'comments': _field(T),
}, [('lab_order_item_id','LabOrderItem'), ('verified_by_id','User')])
ImagingOrder = _model('ImagingOrder', 'imaging_orders', {
    'encounter_id': _field(I, False), 'ordered_by_id': _field(I, False), 'modality': _field(S(30), False),
    'body_part': _field(S(80), False), 'status': _field(S(20), False, 'ordered'), 'report': _field(T),
    'scheduled_at': _field(DT),
}, [('encounter_id','Encounter'), ('ordered_by_id','User')])
DiagnosisICD10 = _model('DiagnosisICD10', 'diagnoses_icd10', {
    'department_id': _field(I, False), 'code': _field(S(12), False, unique=True, index=True),
    'description': _field(S(255), False), 'is_billable': _field(B, False, True),
}, [('department_id','Department')], checks=("length(code) >= 3",))
Medication = _model('Medication', 'medications', {
    'department_id': _field(I, False), 'generic_name': _field(S(140), False), 'brand_name': _field(S(140)),
    'strength': _field(S(50)), 'dosage_form': _field(S(40)), 'unit_price': _field(N, False, Decimal('0')),
    'is_active': _field(B, False, True),
}, [('department_id','Department')], uniques=(('generic_name','strength','dosage_form'),), checks=('unit_price >= 0',))
Prescription = _model('Prescription', 'prescriptions', {
    'encounter_id': _field(I, False, index=True), 'patient_id': _field(I, False), 'doctor_id': _field(I, False),
    'status': _field(S(20), False, 'active'), 'issued_at': _field(DT, False), 'notes': _field(T),
}, [('encounter_id','Encounter'), ('patient_id','Patient'), ('doctor_id','Doctor')])
PrescriptionItem = _model('PrescriptionItem', 'prescription_items', {
    'prescription_id': _field(I, False, index=True), 'medication_id': _field(I, False),
    'dose': _field(S(80), False), 'route': _field(S(40)), 'frequency': _field(S(80), False),
    'duration_days': _field(I), 'quantity': _field(F, False), 'instructions': _field(T),
}, [('prescription_id','Prescription'), ('medication_id','Medication')], checks=('quantity > 0', 'duration_days IS NULL OR duration_days > 0'))
Invoice = _model('Invoice', 'invoices', {
    'patient_id': _field(I, False, index=True), 'encounter_id': _field(I), 'invoice_number': _field(S(40), False, unique=True),
    'subtotal': _field(N, False, Decimal('0')), 'tax': _field(N, False, Decimal('0')), 'discount': _field(N, False, Decimal('0')),
    'total': _field(N, False, Decimal('0')), 'status': _field(S(20), False, 'draft'), 'due_at': _field(DT),
}, [('patient_id','Patient'), ('encounter_id','Encounter')], checks=('subtotal >= 0','tax >= 0','discount >= 0','total >= 0'))
InvoiceItem = _model('InvoiceItem', 'invoice_items', {
    'invoice_id': _field(I, False, index=True), 'description': _field(S(255), False), 'quantity': _field(F, False, 1),
    'unit_price': _field(N, False, Decimal('0')), 'line_total': _field(N, False, Decimal('0')),
}, [('invoice_id','Invoice')], checks=('quantity > 0','unit_price >= 0','line_total >= 0'))
Payment = _model('Payment', 'payments', {
    'invoice_id': _field(I, False, index=True), 'amount': _field(N, False), 'method': _field(S(30), False),
    'reference': _field(S(100)), 'status': _field(S(20), False, 'posted'), 'paid_at': _field(DT, False),
}, [('invoice_id','Invoice')], checks=('amount > 0',))
InsuranceClaim = _model('InsuranceClaim', 'insurance_claims', {
    'invoice_id': _field(I, False, index=True), 'insurance_policy_id': _field(I, False), 'claim_number': _field(S(60), unique=True),
    'claimed_amount': _field(N, False), 'approved_amount': _field(N), 'status': _field(S(30), False, 'submitted'),
    'submitted_at': _field(DT), 'resolved_at': _field(DT),
}, [('invoice_id','Invoice'), ('insurance_policy_id','InsurancePolicy')], checks=('claimed_amount >= 0', 'approved_amount IS NULL OR approved_amount >= 0'))
MLModel = _model('MLModel', 'ml_models', {
    'name': _field(S(100), False, unique=True), 'task': _field(S(40), False), 'description': _field(T),
    'is_active': _field(B, False, True), 'created_by_id': _field(I),
}, [('created_by_id','User')])
MLModelVersion = _model('MLModelVersion', 'ml_model_versions', {
    'model_id': _field(I, False, index=True), 'version': _field(S(30), False), 'artifact_path': _field(S(255), False),
    'metrics_json': _field(J), 'feature_names': _field(J), 'is_production': _field(B, False, False),
    'trained_at': _field(DT, False),
}, [('model_id','MLModel')], uniques=(('model_id','version'),))
MLPredictionRequest = _model('MLPredictionRequest', 'ml_prediction_requests', {
    'model_version_id': _field(I, False), 'patient_id': _field(I, False, index=True), 'requested_by_id': _field(I),
    'prediction_type': _field(S(40), False), 'source_record_id': _field(I), 'requested_at': _field(DT, False),
}, [('model_version_id','MLModelVersion'), ('patient_id','Patient'), ('requested_by_id','User')])
MLPredictionResult = _model('MLPredictionResult', 'ml_prediction_results', {
    'request_id': _field(I, False, unique=True), 'risk_probability': _field(F, False), 'risk_tier': _field(S(12), False),
    'predicted_flag': _field(B, False), 'explanation_json': _field(J), 'disclaimer': _field(S(255), False),
}, [('request_id','MLPredictionRequest')], checks=('risk_probability >= 0 AND risk_probability <= 1', "risk_tier IN ('low','medium','high')"))
FeatureSnapshot = _model('FeatureSnapshot', 'feature_snapshots', {
    'request_id': _field(I, False, unique=True), 'features_json': _field(J, False), 'feature_schema_version': _field(S(30), False),
}, [('request_id','MLPredictionRequest')])
RiskAlert = _model('RiskAlert', 'risk_alerts', {
    'patient_id': _field(I, False, index=True), 'prediction_result_id': _field(I, False, unique=True),
    'severity': _field(S(12), False), 'message': _field(S(255), False), 'acknowledged_at': _field(DT), 'acknowledged_by_id': _field(I),
}, [('patient_id','Patient'), ('prediction_result_id','MLPredictionResult'), ('acknowledged_by_id','User')])

CORE_TABLES = [
 'users','roles','user_roles','refresh_tokens','audit_logs','patients','patient_addresses','emergency_contacts',
 'allergies_catalog','patient_allergies','insurance_policies','departments','specializations','doctors','doctor_specializations',
 'nurses','rooms_wards','appointment_types','appointments','encounters','vital_signs','triage_assessments','discharge_summaries',
 'lab_test_catalog','lab_orders','lab_order_items','lab_results','imaging_orders','diagnoses_icd10','medications','prescriptions',
 'prescription_items','invoices','invoice_items','payments','insurance_claims','ml_models','ml_model_versions',
 'ml_prediction_requests','ml_prediction_results','feature_snapshots','risk_alerts'
]

# --- Extensions: permissions, tenancy, clinic operations, clinical workflow and ML tracking ---
# Tenant root is declared before tenant-scoped role grants.
Clinic = _model('Clinic','clinics', {'name':_field(S(160),False,unique=True),'slug':_field(S(100),False,unique=True),'owner_user_id':_field(I,False),'timezone':_field(S(60),False,'Asia/Karachi'),'currency':_field(S(3),False,'PKR'),'is_active':_field(B,False,True),'branding_json':_field(J)}, [('owner_user_id','User')])
# Permissions are created below with a real creator FK field.
Permission = _model('Permission','permissions', {'resource':_field(S(80),False),'action':_field(S(40),False),'description':_field(S(255)),'created_by_id':_field(I)}, [('created_by_id','User')], uniques=(('resource','action'),))
RolePermission = _model('RolePermission','role_permissions', {'role_id':_field(I,False),'permission_id':_field(I,False),'clinic_id':_field(I)}, [('role_id','Role'),('permission_id','Permission'),('clinic_id','Clinic')], uniques=(('role_id','permission_id','clinic_id'),))
PasswordResetToken = _model('PasswordResetToken','password_reset_tokens', {'user_id':_field(I,False),'token_hash':_field(S(255),False,unique=True),'expires_at':_field(DT,False),'used_at':_field(DT)}, [('user_id','User')])
LoginHistory = _model('LoginHistory','login_history', {'user_id':_field(I,False),'success':_field(B,False),'ip_address':_field(S(64)),'user_agent':_field(S(255)),'occurred_at':_field(DT,False)}, [('user_id','User')])
ImpersonationSession = _model('ImpersonationSession','impersonation_sessions', {'admin_user_id':_field(I,False),'target_user_id':_field(I,False),'started_at':_field(DT,False),'ended_at':_field(DT),'reason':_field(S(255),False),'ip_address':_field(S(64))}, [('admin_user_id','User'),('target_user_id','User')])
Branch = _model('Branch','branches', {'clinic_id':_field(I,False),'name':_field(S(120),False),'address':_field(S(255)),'phone':_field(S(24)),'is_active':_field(B,False,True)}, [('clinic_id','Clinic')], uniques=(('clinic_id','name'),))
SubscriptionPlan = _model('SubscriptionPlan','subscription_plans', {'name':_field(S(60),False,unique=True),'price_monthly':_field(N,False,Decimal('0')),'max_users':_field(I,False,5),'max_patients':_field(I,False,500),'features_json':_field(J,False),'created_by_id':_field(I)}, [('created_by_id','User')])
ClinicSubscription = _model('ClinicSubscription','clinic_subscriptions', {'clinic_id':_field(I,False),'plan_id':_field(I,False),'starts_at':_field(DT,False),'ends_at':_field(DT),'status':_field(S(20),False,'trial'),'external_reference':_field(S(120))}, [('clinic_id','Clinic'),('plan_id','SubscriptionPlan')])
WorkingHour = _model('WorkingHour','working_hours', {'clinic_id':_field(I,False),'branch_id':_field(I),'weekday':_field(I,False),'opens_at':_field(TM,False),'closes_at':_field(TM,False),'slot_minutes':_field(I,False,30),'is_closed':_field(B,False,False)}, [('clinic_id','Clinic'),('branch_id','Branch')], checks=('weekday BETWEEN 0 AND 6','slot_minutes BETWEEN 5 AND 240','closes_at > opens_at'))
Holiday = _model('Holiday','holidays', {'clinic_id':_field(I,False),'branch_id':_field(I),'holiday_date':_field(D,False),'name':_field(S(120),False),'is_full_day':_field(B,False,True)}, [('clinic_id','Clinic'),('branch_id','Branch')])
SystemSetting = _model('SystemSetting','system_settings', {'clinic_id':_field(I,False),'key':_field(S(100),False),'value_json':_field(J,False),'updated_by_id':_field(I)}, [('clinic_id','Clinic'),('updated_by_id','User')], uniques=(('clinic_id','key'),))
FeeSchedule = _model('FeeSchedule','fee_schedules', {'clinic_id':_field(I,False),'appointment_type_id':_field(I,False),'amount':_field(N,False),'effective_from':_field(D,False),'effective_to':_field(D),'is_active':_field(B,False,True)}, [('clinic_id','Clinic'),('appointment_type_id','AppointmentType')], checks=('amount >= 0',))
StaffProfile = _model('StaffProfile','staff_profiles', {'user_id':_field(I,False,unique=True),'clinic_id':_field(I,False),'branch_id':_field(I),'employee_code':_field(S(40),unique=True),'employment_type':_field(S(30)),'joined_on':_field(D)}, [('user_id','User'),('clinic_id','Clinic'),('branch_id','Branch')])
DoctorSchedule = _model('DoctorSchedule','doctor_schedules', {'doctor_id':_field(I,False),'branch_id':_field(I,False),'weekday':_field(I,False),'starts_at':_field(TM,False),'ends_at':_field(TM,False),'slot_minutes':_field(I,False,30),'valid_from':_field(D),'valid_to':_field(D)}, [('doctor_id','Doctor'),('branch_id','Branch')], checks=('weekday BETWEEN 0 AND 6','ends_at > starts_at','slot_minutes BETWEEN 5 AND 240'))
DoctorLeave = _model('DoctorLeave','doctor_leaves', {'doctor_id':_field(I,False),'starts_at':_field(DT,False),'ends_at':_field(DT,False),'reason':_field(S(255)),'approved_by_id':_field(I)}, [('doctor_id','Doctor'),('approved_by_id','User')], checks=('ends_at > starts_at',))
InsuranceProvider = _model('InsuranceProvider','insurance_providers', {'clinic_id':_field(I,False),'name':_field(S(120),False),'phone':_field(S(24)),'claims_email':_field(S(254)),'is_active':_field(B,False,True)}, [('clinic_id','Clinic')], uniques=(('clinic_id','name'),))
MedicalHistory = _model('MedicalHistory','medical_history', {'patient_id':_field(I,False),'recorded_by_id':_field(I,False),'category':_field(S(60),False),'description':_field(EncryptedString(6000),False),'recorded_on':_field(D,False),'is_current':_field(B,False,True)}, [('patient_id','Patient'),('recorded_by_id','User')])
Vaccination = _model('Vaccination','vaccinations', {'patient_id':_field(I,False),'vaccine_name':_field(S(120),False),'dose_number':_field(I,False,1),'administered_on':_field(D,False),'next_due_on':_field(D),'administered_by_id':_field(I)}, [('patient_id','Patient'),('administered_by_id','User')], checks=('dose_number > 0',))
ConsentRecord = _model('ConsentRecord','consent_records', {'patient_id':_field(I,False),'consent_type':_field(S(60),False),'version':_field(S(30),False),'granted':_field(B,False),'signed_at':_field(DT),'revoked_at':_field(DT),'document_path':_field(S(255))}, [('patient_id','Patient')])
AppointmentStatusHistory = _model('AppointmentStatusHistory','appointment_status_history', {'appointment_id':_field(I,False),'changed_by_id':_field(I),'from_status':_field(S(20)),'to_status':_field(S(20),False),'note':_field(S(255)),'changed_at':_field(DT,False)}, [('appointment_id','Appointment'),('changed_by_id','User')])
Waitlist = _model('Waitlist','waitlist', {'patient_id':_field(I,False),'doctor_id':_field(I),'appointment_type_id':_field(I,False),'preferred_date':_field(D),'priority':_field(I,False,0),'status':_field(S(20),False,'waiting'),'notes':_field(S(255))}, [('patient_id','Patient'),('doctor_id','Doctor'),('appointment_type_id','AppointmentType')])
AppointmentReminder = _model('AppointmentReminder','appointment_reminders', {'appointment_id':_field(I,False),'channel':_field(S(20),False),'scheduled_at':_field(DT,False),'sent_at':_field(DT),'status':_field(S(20),False,'queued'),'provider_reference':_field(S(120))}, [('appointment_id','Appointment')])
ClinicalNote = _model('ClinicalNote','clinical_notes', {'encounter_id':_field(I,False),'author_user_id':_field(I,False),'note_type':_field(S(40),False),'content':_field(EncryptedString(12000),False),'is_signed':_field(B,False,False),'signed_at':_field(DT)}, [('encounter_id','Encounter'),('author_user_id','User')])
Procedure = _model('Procedure','procedures', {'encounter_id':_field(I,False),'code':_field(S(40)),'name':_field(S(140),False),'performed_by_id':_field(I,False),'performed_at':_field(DT),'notes':_field(T),'fee':_field(N,False,Decimal('0'))}, [('encounter_id','Encounter'),('performed_by_id','User')], checks=('fee >= 0',))
Referral = _model('Referral','referrals', {'encounter_id':_field(I,False),'referred_by_id':_field(I,False),'specialization_id':_field(I),'provider_name':_field(S(140)),'reason':_field(T,False),'status':_field(S(20),False,'pending')}, [('encounter_id','Encounter'),('referred_by_id','User'),('specialization_id','Specialization')])
Admission = _model('Admission','admissions', {'patient_id':_field(I,False),'encounter_id':_field(I),'room_id':_field(I),'admitted_at':_field(DT,False),'discharged_at':_field(DT),'admission_type':_field(S(40),False),'status':_field(S(20),False,'admitted'),'prior_admissions_at_admit':_field(I,False,0)}, [('patient_id','Patient'),('encounter_id','Encounter'),('room_id','RoomWard')], checks=('prior_admissions_at_admit >= 0',))
EncounterDiagnosis = _model('EncounterDiagnosis','encounter_diagnoses', {'encounter_id':_field(I,False),'diagnosis_id':_field(I,False),'is_primary':_field(B,False,False),'notes':_field(S(255))}, [('encounter_id','Encounter'),('diagnosis_id','DiagnosisICD10')], uniques=(('encounter_id','diagnosis_id'),))
Supplier = _model('Supplier','suppliers', {'clinic_id':_field(I,False),'name':_field(S(140),False),'contact_name':_field(S(120)),'phone':_field(S(24)),'email':_field(S(254)),'address':_field(S(255)),'is_active':_field(B,False,True)}, [('clinic_id','Clinic')])
InventoryItem = _model('InventoryItem','inventory_items', {'clinic_id':_field(I,False),'medication_id':_field(I),'supplier_id':_field(I),'sku':_field(S(60),False,unique=True),'name':_field(S(140),False),'quantity_on_hand':_field(F,False,0),'reorder_level':_field(F,False,0),'unit_cost':_field(N,False,Decimal('0')),'expiry_date':_field(D)}, [('clinic_id','Clinic'),('medication_id','Medication'),('supplier_id','Supplier')], checks=('quantity_on_hand >= 0','reorder_level >= 0','unit_cost >= 0'))
StockMovement = _model('StockMovement','stock_movements', {'inventory_item_id':_field(I,False),'user_id':_field(I,False),'movement_type':_field(S(20),False),'quantity':_field(F,False),'reference':_field(S(100)),'notes':_field(S(255)),'moved_at':_field(DT,False)}, [('inventory_item_id','InventoryItem'),('user_id','User')], checks=('quantity > 0',))
# A pharmacy sale is a first-class operational record. Invoices remain the
# financial ledger, while sales/sale_items preserve the point-of-sale detail.
Sale = _model('Sale','sales', {
    'invoice_id': _field(I, False, unique=True, index=True),
    'patient_id': _field(I, False, index=True),
    'cashier_user_id': _field(I, False, index=True),
    'sale_number': _field(S(40), False, unique=True, index=True),
    'subtotal': _field(N, False, Decimal('0')),
    'tax': _field(N, False, Decimal('0')),
    'discount': _field(N, False, Decimal('0')),
    'total': _field(N, False, Decimal('0')),
    'change_due': _field(N, False, Decimal('0')),
    'payment_status': _field(S(20), False, 'unpaid'),
}, [('invoice_id','Invoice'), ('patient_id','Patient'), ('cashier_user_id','User')],
   checks=('subtotal >= 0', 'tax >= 0', 'discount >= 0', 'total >= 0', 'change_due >= 0'))
SaleItem = _model('SaleItem','sale_items', {
    'sale_id': _field(I, False, index=True),
    'inventory_item_id': _field(I, False, index=True),
    'medication_id': _field(I),
    'description': _field(S(255), False),
    'quantity': _field(F, False),
    'unit_price': _field(N, False, Decimal('0')),
    'discount': _field(N, False, Decimal('0')),
    'tax': _field(N, False, Decimal('0')),
    'line_total': _field(N, False, Decimal('0')),
}, [('sale_id','Sale'), ('inventory_item_id','InventoryItem'), ('medication_id','Medication')],
   checks=('quantity > 0', 'unit_price >= 0', 'discount >= 0', 'tax >= 0', 'line_total >= 0'))
NotificationTemplate = _model('NotificationTemplate','notification_templates', {'clinic_id':_field(I,False),'key':_field(S(80),False),'channel':_field(S(20),False),'subject_template':_field(S(200)),'body_template':_field(T,False),'is_active':_field(B,False,True)}, [('clinic_id','Clinic')], uniques=(('clinic_id','key','channel'),))
Notification = _model('Notification','notifications', {'clinic_id':_field(I,False),'user_id':_field(I),'patient_id':_field(I),'channel':_field(S(20),False),'subject':_field(S(200)),'body':_field(T,False),'status':_field(S(20),False,'queued'),'sent_at':_field(DT),'read_at':_field(DT)}, [('clinic_id','Clinic'),('user_id','User'),('patient_id','Patient')])
Message = _model('Message','messages', {'clinic_id':_field(I,False),'sender_user_id':_field(I),'recipient_user_id':_field(I),'patient_id':_field(I),'subject':_field(S(200)),'body':_field(EncryptedString(12000),False),'sent_at':_field(DT,False),'read_at':_field(DT)}, [('clinic_id','Clinic'),('sender_user_id','User'),('recipient_user_id','User'),('patient_id','Patient')])
NoShowPrediction = _model('NoShowPrediction','no_show_predictions', {'appointment_id':_field(I,False),'prediction_result_id':_field(I,False),'triggered_reminder':_field(B,False,False),'created_at_utc':_field(DT,False)}, [('appointment_id','Appointment'),('prediction_result_id','MLPredictionResult')], uniques=(('appointment_id','prediction_result_id'),))
ReadmissionPrediction = _model('ReadmissionPrediction','readmission_predictions', {'admission_id':_field(I,False),'prediction_result_id':_field(I,False),'horizon_days':_field(I,False,30),'created_at_utc':_field(DT,False)}, [('admission_id','Admission'),('prediction_result_id','MLPredictionResult')], uniques=(('admission_id','prediction_result_id'),))

EXTENSION_TABLES = [t for t in Base.metadata.tables if t not in CORE_TABLES]

# Tenant scoping column on operational tables. The FK is nullable for migration compatibility;
# tenant-aware writes set it and tenant-aware queries filter it.
for _key, _cls in list(MODEL_REGISTRY.items()):
    if _cls.__tablename__ != 'clinics' and 'clinic_id' not in _cls.__table__.c:
        setattr(_cls, 'clinic_id', Column(Integer, ForeignKey('clinics.id'), nullable=True, index=True))
        setattr(_cls, 'clinic', relationship(Clinic, foreign_keys=[_cls.clinic_id], lazy='select'))

# Export all mapped classes using their registry key.
globals().update(MODEL_REGISTRY)
