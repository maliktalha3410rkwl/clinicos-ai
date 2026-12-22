from __future__ import annotations
from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, or_
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_permission, user_roles
from app.models import (
    AllergyCatalog, Appointment, EmergencyContact, InsurancePolicy, MedicalHistory,
    Patient, PatientAllergy,
)
from app.schemas import PatientCreate, PatientUpdate, PatientResponse
from app.services.audit import row_snapshot, write_audit

router = APIRouter(prefix='/patients', tags=['Patients'])

@router.get('', response_model=list[PatientResponse], summary='Search and paginate patients')
async def list_patients(search: str | None = Query(None, max_length=100), skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                        user=Depends(require_permission('patients', 'read')), db=Depends(get_db)):
    stmt = select(Patient).where(Patient.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Patient.clinic_id == user.clinic_id) if user.clinic_id else stmt.where(Patient.id == -1)
    roles = await user_roles(db, user.id)
    if 'Patient' in roles and len(roles) == 1:
        stmt = stmt.where(Patient.portal_user_id == user.id)
    if search:
        like = f'%{search}%'
        stmt = stmt.where(or_(Patient.mrn.ilike(like), Patient.first_name.ilike(like), Patient.last_name.ilike(like)))
    rows = await db.execute(stmt.order_by(Patient.last_name, Patient.first_name).offset(skip).limit(limit))
    return rows.scalars().all()

@router.post('', response_model=PatientResponse, status_code=201, summary='Create a patient')
async def create_patient(payload: PatientCreate, request: Request, user=Depends(require_permission('patients', 'create')), db=Depends(get_db)):
    existing = await db.scalar(select(Patient.id).where(Patient.mrn == payload.mrn))
    if existing: raise HTTPException(409, 'MRN already exists')
    patient = Patient(**payload.model_dump(), created_by_id=user.id, clinic_id=user.clinic_id)
    db.add(patient); await db.flush()
    write_audit(db, user.id, 'create', 'patients', patient.id, after=row_snapshot(patient), request=request, clinic_id=user.clinic_id)
    await db.commit(); await db.refresh(patient)
    return patient

@router.get('/{patient_id}', response_model=PatientResponse, summary='Get a patient by ID')
async def get_patient(patient_id: int = Path(..., gt=0), user=Depends(require_permission('patients', 'read')), db=Depends(get_db)):
    patient = await db.get(Patient, patient_id)
    if not patient or patient.deleted_at: raise HTTPException(404, 'Patient not found')
    if not user.is_superuser and patient.clinic_id != user.clinic_id: raise HTTPException(404, 'Patient not found')
    roles = await user_roles(db, user.id)
    if 'Patient' in roles and len(roles) == 1 and patient.portal_user_id != user.id: raise HTTPException(404, 'Patient not found')
    return patient

@router.patch('/{patient_id}', response_model=PatientResponse, summary='Update patient demographics')
async def update_patient(payload: PatientUpdate, request: Request, patient_id: int = Path(..., gt=0), user=Depends(require_permission('patients', 'update')), db=Depends(get_db)):
    patient = await db.get(Patient, patient_id)
    if not patient or patient.deleted_at: raise HTTPException(404, 'Patient not found')
    if not user.is_superuser and patient.clinic_id != user.clinic_id: raise HTTPException(404, 'Patient not found')
    before = row_snapshot(patient)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(patient, key, value)
    write_audit(db, user.id, 'update', 'patients', patient.id, before, row_snapshot(patient), request, user.clinic_id)
    await db.commit(); await db.refresh(patient)
    return patient

@router.delete('/{patient_id}', status_code=204, summary='Soft-delete a patient')
async def delete_patient(request: Request, patient_id: int = Path(..., gt=0), user=Depends(require_permission('patients', 'delete')), db=Depends(get_db)):
    patient = await db.get(Patient, patient_id)
    if not patient or patient.deleted_at: raise HTTPException(404, 'Patient not found')
    if not user.is_superuser and patient.clinic_id != user.clinic_id: raise HTTPException(404, 'Patient not found')
    before = row_snapshot(patient); from datetime import datetime
    patient.deleted_at = datetime.utcnow()
    write_audit(db, user.id, 'soft_delete', 'patients', patient.id, before, row_snapshot(patient), request, user.clinic_id)
    await db.commit()

@router.get('/portal/me', response_model=PatientResponse, summary='Get the signed-in patient portal profile')
async def my_patient_profile(user=Depends(get_current_user), db=Depends(get_db)):
    patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
    if not patient: raise HTTPException(404, 'Patient portal profile is not linked')
    return patient

@router.get('/portal/me/appointments', summary='List the signed-in patient appointments')
async def my_patient_appointments(user=Depends(get_current_user), db=Depends(get_db)):
    patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
    if not patient: raise HTTPException(404, 'Patient portal profile is not linked')
    rows = await db.execute(select(__import__('app.models',fromlist=['Appointment']).Appointment).where(
        __import__('app.models',fromlist=['Appointment']).Appointment.patient_id == patient.id,
        __import__('app.models',fromlist=['Appointment']).Appointment.deleted_at.is_(None)).order_by(
        __import__('app.models',fromlist=['Appointment']).Appointment.starts_at.desc()).limit(100))
    return rows.scalars().all()


class EmergencyContactPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=2, max_length=140)
    relationship_label: str = Field(min_length=2, max_length=50)
    phone: str = Field(min_length=4, max_length=24)
    email: str | None = Field(default=None, max_length=254)
    is_primary: bool = False


class MedicalHistoryPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    category: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=2, max_length=4000)
    recorded_on: date | None = None
    is_current: bool = True


async def _load_authorized_patient(patient_id: int, user, db) -> Patient:
    patient = await db.get(Patient, patient_id)
    if not patient or patient.deleted_at:
        raise HTTPException(404, 'Patient not found')
    if not user.is_superuser and patient.clinic_id != user.clinic_id:
        raise HTTPException(404, 'Patient not found')
    roles = await user_roles(db, user.id)
    if 'Patient' in roles and len(roles) == 1 and patient.portal_user_id != user.id:
        raise HTTPException(404, 'Patient not found')
    return patient


@router.get('/{patient_id}/profile', summary='Get complete patient record details, contacts, allergies, history and insurance')
async def get_patient_profile(
    patient_id: int = Path(..., gt=0),
    user=Depends(require_permission('patients', 'read')),
    db=Depends(get_db),
):
    patient = await _load_authorized_patient(patient_id, user, db)
    contacts = (await db.execute(select(EmergencyContact).where(
        EmergencyContact.patient_id == patient.id, EmergencyContact.deleted_at.is_(None)
    ).order_by(EmergencyContact.is_primary.desc(), EmergencyContact.id))).scalars().all()
    allergies = (await db.execute(select(PatientAllergy, AllergyCatalog).join(
        AllergyCatalog, AllergyCatalog.id == PatientAllergy.allergy_id
    ).where(PatientAllergy.patient_id == patient.id, PatientAllergy.deleted_at.is_(None)))).all()
    history = (await db.execute(select(MedicalHistory).where(
        MedicalHistory.patient_id == patient.id, MedicalHistory.deleted_at.is_(None)
    ).order_by(MedicalHistory.recorded_on.desc(), MedicalHistory.id.desc()))).scalars().all()
    policies = (await db.execute(select(InsurancePolicy).where(
        InsurancePolicy.patient_id == patient.id, InsurancePolicy.deleted_at.is_(None)
    ).order_by(InsurancePolicy.is_primary.desc(), InsurancePolicy.id))).scalars().all()
    appts = (await db.execute(select(Appointment).where(
        Appointment.patient_id == patient.id, Appointment.deleted_at.is_(None)
    ).order_by(Appointment.starts_at.desc()).limit(10))).scalars().all()
    return {
        'patient': PatientResponse.model_validate(patient).model_dump(),
        'emergency_contacts': [
            {'id': c.id, 'name': c.name, 'relationship_label': c.relationship_label,
             'phone': c.phone, 'email': c.email, 'is_primary': c.is_primary}
            for c in contacts
        ],
        'allergies': [
            {'id': pa.id, 'name': cat.name, 'category': cat.category,
             'severity': pa.severity, 'reaction': pa.reaction}
            for pa, cat in allergies
        ],
        'medical_history': [
            {'id': h.id, 'category': h.category, 'description': h.description,
             'recorded_on': h.recorded_on.isoformat(), 'is_current': h.is_current}
            for h in history
        ],
        'insurance_policies': [
            {'id': p.id, 'insurer_name': p.insurer_name, 'policy_number': p.policy_number,
             'group_number': p.group_number, 'coverage_percent': float(p.coverage_percent) if p.coverage_percent is not None else None,
             'valid_to': p.valid_to.isoformat() if p.valid_to else None, 'is_primary': p.is_primary}
            for p in policies
        ],
        'recent_appointments': [
            {'id': a.id, 'starts_at': a.starts_at.isoformat(), 'status': a.status, 'reason': a.reason}
            for a in appts
        ],
    }


@router.post('/{patient_id}/emergency-contacts', status_code=201, summary='Add an emergency contact for a patient')
async def add_emergency_contact(
    patient_id: int = Path(..., gt=0),
    payload: EmergencyContactPayload = ...,
    request: Request = ...,
    user=Depends(require_permission('patients', 'update')),
    db=Depends(get_db),
):
    roles = await user_roles(db, user.id)
    if roles == {'Patient'}:
        raise HTTPException(403, 'Staff access required to modify clinic patient records')
    patient = await _load_authorized_patient(patient_id, user, db)
    contact = EmergencyContact(patient_id=patient.id, clinic_id=patient.clinic_id, **payload.model_dump())
    db.add(contact)
    await db.flush()
    write_audit(db, user.id, 'create', 'emergency_contacts', contact.id, after=row_snapshot(contact), request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': contact.id, 'name': contact.name, 'relationship_label': contact.relationship_label, 'phone': contact.phone, 'email': contact.email, 'is_primary': contact.is_primary}


@router.post('/{patient_id}/medical-history', status_code=201, summary='Record a medical history item for a patient')
async def add_medical_history(
    patient_id: int = Path(..., gt=0),
    payload: MedicalHistoryPayload = ...,
    request: Request = ...,
    user=Depends(require_permission('patients', 'update')),
    db=Depends(get_db),
):
    roles = await user_roles(db, user.id)
    if roles == {'Patient'}:
        raise HTTPException(403, 'Staff access required to modify medical history')
    patient = await _load_authorized_patient(patient_id, user, db)
    entry = MedicalHistory(
        patient_id=patient.id,
        recorded_by_id=user.id,
        category=payload.category,
        description=payload.description,
        recorded_on=payload.recorded_on or date.today(),
        is_current=payload.is_current,
        clinic_id=patient.clinic_id,
    )
    db.add(entry)
    await db.flush()
    write_audit(db, user.id, 'create', 'medical_history', entry.id, after={'id': entry.id, 'patient_id': patient.id, 'category': entry.category}, request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': entry.id, 'category': entry.category, 'description': entry.description, 'recorded_on': entry.recorded_on.isoformat(), 'is_current': entry.is_current}
