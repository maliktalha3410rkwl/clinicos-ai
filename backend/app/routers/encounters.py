from __future__ import annotations
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.database import get_db
from app.core.dependencies import require_roles, get_current_user, user_roles
from app.models import (
    Encounter, Appointment, Patient, Doctor, VitalSign, ClinicalNote,
    Prescription, PrescriptionItem, Medication, LabOrder, LabOrderItem,
    LabTestCatalog, EncounterDiagnosis, DiagnosisICD10, DischargeSummary, Nurse,
)
from app.routers.resource_factory import build_resource_router
from app.services.audit import row_snapshot, write_audit

router = build_resource_router('/encounters', 'Clinical Encounters', [
    'encounters', 'vital_signs', 'triage_assessments', 'discharge_summaries', 'clinical_notes',
    'procedures', 'referrals', 'admissions', 'encounter_diagnoses', 'medical_history',
    'vaccinations', 'consent_records'
])


class ClinicalNotePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    note_type: Literal['progress', 'assessment', 'plan', 'discharge', 'general'] = 'progress'
    content: str = Field(min_length=3, max_length=12000)
    sign: bool = False


class VitalPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    temperature_c: float | None = Field(default=None, ge=25, le=45)
    heart_rate_bpm: int | None = Field(default=None, ge=20, le=250)
    respiratory_rate: int | None = Field(default=None, ge=4, le=80)
    systolic_bp: int | None = Field(default=None, ge=40, le=300)
    diastolic_bp: int | None = Field(default=None, ge=20, le=200)
    spo2_pct: float | None = Field(default=None, ge=0, le=100)
    weight_kg: float | None = Field(default=None, gt=0, le=500)
    height_cm: float | None = Field(default=None, gt=0, le=270)


class PrescriptionLinePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    medication_id: int = Field(gt=0)
    dose: str = Field(min_length=1, max_length=80)
    route: str | None = Field(default=None, max_length=40)
    frequency: str = Field(min_length=1, max_length=80)
    duration_days: int | None = Field(default=None, gt=0, le=365)
    quantity: float = Field(gt=0, le=10000)
    instructions: str | None = Field(default=None, max_length=1000)


class PrescriptionPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    notes: str | None = Field(default=None, max_length=2000)
    items: list[PrescriptionLinePayload] = Field(min_length=1, max_length=50)


class LabOrderPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    priority: Literal['routine', 'urgent', 'stat'] = 'routine'
    test_ids: list[int] = Field(min_length=1, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)


async def _get_encounter(encounter_id: int, user, db, allow_patient: bool = False):
    encounter = await db.get(Encounter, encounter_id)
    if not encounter or encounter.deleted_at is not None:
        raise HTTPException(404, 'Encounter not found')
    if not user.is_superuser and encounter.clinic_id != user.clinic_id:
        raise HTTPException(404, 'Encounter not found')
    roles = await user_roles(db, user.id)
    patient = await db.get(Patient, encounter.patient_id)
    if roles == {'Patient'} and (not allow_patient or not patient or patient.portal_user_id != user.id):
        raise HTTPException(404, 'Encounter not found')
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        if not doctor or doctor.id != encounter.doctor_id:
            raise HTTPException(404, 'Encounter not found')
    if 'Nurse' in roles and not roles.intersection({'Admin', 'Super Admin', 'Doctor'}) and not user.is_superuser:
        nurse = await db.scalar(select(Nurse).where(Nurse.user_id == user.id))
        doctor = await db.get(Doctor, encounter.doctor_id)
        if not nurse or not doctor or nurse.department_id != doctor.department_id:
            raise HTTPException(404, 'Encounter not found')
    return encounter


@router.post('/from-appointment/{appointment_id}', status_code=201, summary='Open a clinical encounter for a checked-in appointment')
async def open_encounter(appointment_id: int = Path(..., gt=0), request: Request = ...,
                         user=Depends(require_roles('Super Admin', 'Admin', 'Doctor', 'Nurse')), db=Depends(get_db)):
    stmt = select(Appointment).where(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Appointment.clinic_id == user.clinic_id)
    appointment = await db.scalar(stmt)
    if not appointment:
        raise HTTPException(404, 'Appointment not found')
    if appointment.status != 'checked_in':
        raise HTTPException(409, 'The appointment must be checked in before opening an encounter')
    existing = await db.scalar(select(Encounter).where(Encounter.appointment_id == appointment.id))
    if existing:
        return {'id': existing.id, 'patient_id': existing.patient_id, 'doctor_id': existing.doctor_id,
                'appointment_id': existing.appointment_id, 'status': existing.status, 'already_open': True}
    roles = await user_roles(db, user.id)
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        if not doctor or doctor.id != appointment.doctor_id:
            raise HTTPException(403, 'Doctors may only open encounters for their own appointments')
    if 'Nurse' in roles and not roles.intersection({'Admin', 'Super Admin', 'Doctor'}) and not user.is_superuser:
        nurse = await db.scalar(select(Nurse).where(Nurse.user_id == user.id))
        doctor = await db.get(Doctor, appointment.doctor_id)
        if not nurse or not doctor or nurse.department_id != doctor.department_id:
            raise HTTPException(403, 'Nurses may only open encounters in their assigned department')
    encounter = Encounter(patient_id=appointment.patient_id, doctor_id=appointment.doctor_id,
                          appointment_id=appointment.id, started_at=datetime.utcnow(), status='open',
                          chief_complaint=appointment.reason, clinic_id=user.clinic_id)
    db.add(encounter)
    appointment.status = 'checked_in'
    await db.flush()
    write_audit(db, user.id, 'open_encounter', 'encounters', encounter.id,
                after=row_snapshot(encounter), request=request, clinic_id=user.clinic_id)
    await db.commit()
    await db.refresh(encounter)
    return {'id': encounter.id, 'patient_id': encounter.patient_id, 'doctor_id': encounter.doctor_id,
            'appointment_id': encounter.appointment_id, 'status': encounter.status, 'already_open': False}


@router.get('/mine', summary='List encounters assigned to the signed-in clinical user or own patient profile')
async def my_encounters(user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    stmt = select(Encounter).where(Encounter.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Encounter.clinic_id == user.clinic_id)
    if roles == {'Patient'}:
        patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id))
        stmt = stmt.where(Encounter.patient_id == patient.id) if patient else stmt.where(Encounter.id == -1)
    elif 'Doctor' in roles and not roles.intersection({'Admin','Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        stmt = stmt.where(Encounter.doctor_id == doctor.id) if doctor else stmt.where(Encounter.id == -1)
    rows = (await db.execute(stmt.order_by(Encounter.started_at.desc()).limit(100))).scalars().all()
    return [{'id': e.id, 'patient_id': e.patient_id, 'doctor_id': e.doctor_id,
             'appointment_id': e.appointment_id, 'started_at': e.started_at.isoformat(),
             'ended_at': e.ended_at.isoformat() if e.ended_at else None,
             'status': e.status, 'chief_complaint': e.chief_complaint} for e in rows]


@router.get('/{encounter_id}/timeline', summary='Get the authorized clinical timeline for an encounter')
async def encounter_timeline(encounter_id: int = Path(..., gt=0), user=Depends(get_current_user), db=Depends(get_db)):
    encounter = await _get_encounter(encounter_id, user, db, allow_patient=True)
    vitals = (await db.execute(select(VitalSign).where(VitalSign.encounter_id == encounter.id).order_by(VitalSign.recorded_at.desc()))).scalars().all()
    notes = (await db.execute(select(ClinicalNote).where(ClinicalNote.encounter_id == encounter.id).order_by(ClinicalNote.created_at.desc()))).scalars().all()
    prescriptions = (await db.execute(select(Prescription).where(Prescription.encounter_id == encounter.id))).scalars().all()
    labs = (await db.execute(select(LabOrder).where(LabOrder.encounter_id == encounter.id))).scalars().all()
    patient = await db.get(Patient, encounter.patient_id)
    discharge_summary = await db.scalar(select(DischargeSummary).where(DischargeSummary.encounter_id == encounter.id))
    diagnoses = (await db.execute(select(EncounterDiagnosis, DiagnosisICD10).join(
        DiagnosisICD10, DiagnosisICD10.id == EncounterDiagnosis.diagnosis_id
    ).where(EncounterDiagnosis.encounter_id == encounter.id, EncounterDiagnosis.deleted_at.is_(None)))).all()
    return {'encounter': {'id': encounter.id, 'patient_id': encounter.patient_id,
                          'patient_name': f'{patient.first_name} {patient.last_name}' if patient else 'Patient',
                          'doctor_id': encounter.doctor_id, 'started_at': encounter.started_at.isoformat(),
                          'status': encounter.status, 'chief_complaint': encounter.chief_complaint,
                          'clinical_summary': encounter.clinical_summary,
                          'follow_up_instructions': discharge_summary.follow_up_instructions if discharge_summary else None},
            'vitals': [{'id': v.id, 'recorded_at': v.recorded_at.isoformat(), 'temperature_c': v.temperature_c,
                        'heart_rate_bpm': v.heart_rate_bpm, 'respiratory_rate': v.respiratory_rate,
                        'systolic_bp': v.systolic_bp, 'diastolic_bp': v.diastolic_bp,
                        'spo2_pct': v.spo2_pct, 'weight_kg': v.weight_kg, 'height_cm': v.height_cm} for v in vitals],
            'notes': [{'id': n.id, 'note_type': n.note_type, 'content': n.content,
                       'is_signed': n.is_signed, 'created_at': n.created_at.isoformat()} for n in notes],
            'diagnoses': [{'id': ed.id, 'code': icd.code, 'description': icd.description,
                           'is_primary': ed.is_primary, 'notes': ed.notes} for ed, icd in diagnoses],
            'prescriptions': [{'id': p.id, 'status': p.status, 'issued_at': p.issued_at.isoformat()} for p in prescriptions],
            'lab_orders': [{'id': x.id, 'priority': x.priority, 'status': x.status, 'notes': x.notes} for x in labs]}


@router.post('/{encounter_id}/vitals', status_code=201, summary='Record vital signs for an encounter')
async def add_vitals(encounter_id: int = Path(..., gt=0), payload: VitalPayload = ...,
                     request: Request = ..., user=Depends(require_roles('Super Admin','Admin','Doctor','Nurse')),
                     db=Depends(get_db)):
    encounter = await _get_encounter(encounter_id, user, db)
    if encounter.status not in {'open','in_progress'}:
        raise HTTPException(409, 'Vitals cannot be added to a closed encounter')
    values = payload.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, 'Provide at least one vital sign')
    vital = VitalSign(encounter_id=encounter.id, recorded_by_id=user.id, recorded_at=datetime.utcnow(),
                      clinic_id=user.clinic_id, **values)
    encounter.status = 'in_progress'
    db.add(vital)
    await db.flush()
    write_audit(db, user.id, 'record_vitals', 'vital_signs', vital.id,
                after=row_snapshot(vital), request=request, clinic_id=user.clinic_id)
    await db.commit()
    return row_snapshot(vital)


@router.post('/{encounter_id}/notes', status_code=201, summary='Save a clinical note')
async def add_clinical_note(encounter_id: int = Path(..., gt=0), payload: ClinicalNotePayload = ...,
                            request: Request = ..., user=Depends(require_roles('Super Admin','Admin','Doctor','Nurse')),
                            db=Depends(get_db)):
    encounter = await _get_encounter(encounter_id, user, db)
    if encounter.status not in {'open','in_progress'}:
        raise HTTPException(409, 'Cannot modify a closed encounter')
    note = ClinicalNote(encounter_id=encounter.id, author_user_id=user.id,
                        note_type=payload.note_type, content=payload.content,
                        is_signed=payload.sign, signed_at=datetime.utcnow() if payload.sign else None,
                        clinic_id=user.clinic_id)
    encounter.status = 'in_progress'
    db.add(note)
    await db.flush()
    write_audit(db, user.id, 'clinical_note', 'clinical_notes', note.id,
                after={'id': note.id, 'encounter_id': encounter.id, 'note_type': note.note_type,
                       'is_signed': note.is_signed}, request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': note.id, 'encounter_id': encounter.id, 'note_type': note.note_type,
            'is_signed': note.is_signed, 'created_at': note.created_at.isoformat() if note.created_at else None}


@router.post('/{encounter_id}/prescriptions', status_code=201, summary='Create a prescription from an active encounter')
async def create_prescription(encounter_id: int = Path(..., gt=0), payload: PrescriptionPayload = ...,
                              request: Request = ..., user=Depends(require_roles('Super Admin','Admin','Doctor')),
                              db=Depends(get_db)):
    encounter = await _get_encounter(encounter_id, user, db)
    if encounter.status not in {'open','in_progress'}:
        raise HTTPException(409, 'Cannot prescribe from a closed encounter')
    roles = await user_roles(db, user.id)
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id)) if 'Doctor' in roles else None
    if doctor and doctor.id != encounter.doctor_id:
        raise HTTPException(403, 'Doctors may only prescribe for their own encounters')
    for line in payload.items:
        medication = await db.get(Medication, line.medication_id)
        if not medication or medication.deleted_at or not medication.is_active:
            raise HTTPException(404, f'Medication {line.medication_id} is unavailable')
        if not user.is_superuser and medication.clinic_id != user.clinic_id:
            raise HTTPException(404, f'Medication {line.medication_id} is unavailable')
    prescription = Prescription(encounter_id=encounter.id, patient_id=encounter.patient_id,
                                doctor_id=encounter.doctor_id, status='active', issued_at=datetime.utcnow(),
                                notes=payload.notes, clinic_id=user.clinic_id)
    db.add(prescription)
    await db.flush()
    for line in payload.items:
        db.add(PrescriptionItem(prescription_id=prescription.id, clinic_id=user.clinic_id, **line.model_dump()))
    write_audit(db, user.id, 'create_prescription', 'prescriptions', prescription.id,
                after={'id': prescription.id, 'encounter_id': encounter.id, 'item_count': len(payload.items)},
                request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': prescription.id, 'patient_id': prescription.patient_id, 'doctor_id': prescription.doctor_id,
            'status': prescription.status, 'item_count': len(payload.items)}


class CompleteEncounterPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    summary: str = Field(min_length=3, max_length=8000)
    follow_up_instructions: str | None = Field(default=None, max_length=4000)


@router.post('/{encounter_id}/complete', summary='Complete encounter and create its discharge summary')
async def complete_encounter(encounter_id: int = Path(..., gt=0), payload: CompleteEncounterPayload = ...,
                             request: Request = ..., user=Depends(require_roles('Super Admin','Admin','Doctor')),
                             db=Depends(get_db)):
    encounter = await _get_encounter(encounter_id, user, db)
    if encounter.status not in {'open','in_progress'}:
        raise HTTPException(409, 'Encounter is already closed')
    encounter.status = 'completed'
    encounter.ended_at = datetime.utcnow()
    encounter.clinical_summary = payload.summary
    existing = await db.scalar(select(DischargeSummary).where(DischargeSummary.encounter_id == encounter.id))
    if existing:
        existing.summary = payload.summary
        existing.follow_up_instructions = payload.follow_up_instructions
        existing.prepared_by_id = user.id
        existing.discharged_at = datetime.utcnow()
        summary_id = existing.id
    else:
        summary = DischargeSummary(encounter_id=encounter.id, prepared_by_id=user.id,
                                  summary=payload.summary,
                                  follow_up_instructions=payload.follow_up_instructions,
                                  discharged_at=datetime.utcnow(), clinic_id=user.clinic_id)
        db.add(summary)
        await db.flush()
        summary_id = summary.id
    write_audit(db, user.id, 'complete_encounter', 'encounters', encounter.id,
                after={'status': encounter.status, 'summary_id': summary_id},
                request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'encounter_id': encounter.id, 'status': encounter.status, 'discharge_summary_id': summary_id,
            'ended_at': encounter.ended_at.isoformat()}


@router.post('/{encounter_id}/lab-orders', status_code=201, summary='Create a laboratory order from an encounter')
async def create_lab_order(encounter_id: int = Path(..., gt=0), payload: LabOrderPayload = ...,
                           request: Request = ..., user=Depends(require_roles('Super Admin','Admin','Doctor','Nurse')),
                           db=Depends(get_db)):
    encounter = await _get_encounter(encounter_id, user, db)
    if encounter.status not in {'open','in_progress'}:
        raise HTTPException(409, 'Cannot order diagnostics for a closed encounter')
    ids = list(dict.fromkeys(payload.test_ids))
    tests = (await db.execute(select(LabTestCatalog).where(LabTestCatalog.id.in_(ids), LabTestCatalog.deleted_at.is_(None)))).scalars().all()
    if len(tests) != len(ids):
        raise HTTPException(404, 'One or more laboratory tests were not found')
    order = LabOrder(encounter_id=encounter.id, ordered_by_id=user.id, priority=payload.priority,
                     status='ordered', notes=payload.notes, clinic_id=user.clinic_id)
    db.add(order)
    await db.flush()
    for test in tests:
        db.add(LabOrderItem(lab_order_id=order.id, test_id=test.id, status='pending', clinic_id=user.clinic_id))
    write_audit(db, user.id, 'create_lab_order', 'lab_orders', order.id,
                after={'id': order.id, 'encounter_id': encounter.id, 'test_ids': ids},
                request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': order.id, 'encounter_id': encounter.id, 'status': order.status, 'test_count': len(tests)}


class EncounterDiagnosisPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    diagnosis_id: int = Field(gt=0)
    is_primary: bool = False
    notes: str | None = Field(default=None, max_length=255)


@router.get('/diagnoses/catalog', summary='List available ICD-10 diagnosis codes for encounters')
async def diagnosis_catalog(user=Depends(require_roles('Super Admin', 'Admin', 'Doctor', 'Nurse')), db=Depends(get_db)):
    stmt = select(DiagnosisICD10).where(DiagnosisICD10.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(DiagnosisICD10.clinic_id == user.clinic_id)
    rows = (await db.execute(stmt.order_by(DiagnosisICD10.code).limit(200))).scalars().all()
    return [{'id': row.id, 'code': row.code, 'description': row.description} for row in rows]


@router.post('/{encounter_id}/diagnoses', status_code=201, summary='Attach an ICD-10 diagnosis to an active encounter')
async def add_encounter_diagnosis(
    encounter_id: int = Path(..., gt=0),
    payload: EncounterDiagnosisPayload = ...,
    request: Request = ...,
    user=Depends(require_roles('Super Admin', 'Admin', 'Doctor')),
    db=Depends(get_db),
):
    encounter = await _get_encounter(encounter_id, user, db)
    if encounter.status not in {'open', 'in_progress'}:
        raise HTTPException(409, 'Cannot add diagnosis to a closed encounter')
    icd = await db.get(DiagnosisICD10, payload.diagnosis_id)
    if not icd or icd.deleted_at or (not user.is_superuser and icd.clinic_id != user.clinic_id):
        raise HTTPException(404, 'Diagnosis code not found')
    existing = await db.scalar(select(EncounterDiagnosis).where(
        EncounterDiagnosis.encounter_id == encounter.id,
        EncounterDiagnosis.diagnosis_id == icd.id,
        EncounterDiagnosis.deleted_at.is_(None),
    ))
    if existing:
        raise HTTPException(409, 'This diagnosis is already recorded on the encounter')
    row = EncounterDiagnosis(
        encounter_id=encounter.id,
        diagnosis_id=icd.id,
        is_primary=payload.is_primary,
        notes=payload.notes,
        clinic_id=user.clinic_id,
    )
    db.add(row)
    encounter.status = 'in_progress'
    await db.flush()
    write_audit(db, user.id, 'add_diagnosis', 'encounter_diagnoses', row.id,
                after={'encounter_id': encounter.id, 'code': icd.code, 'is_primary': row.is_primary},
                request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': row.id, 'code': icd.code, 'description': icd.description, 'is_primary': row.is_primary, 'notes': row.notes}
