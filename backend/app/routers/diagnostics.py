from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, func

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.models import (
    Clinic, LabOrder, LabOrderItem, LabTestCatalog, LabResult, Encounter,
    Patient, Doctor, Role, User, UserRole,
)
from app.routers.resource_factory import build_resource_router
from app.services.audit import row_snapshot, write_audit

router = build_resource_router('/diagnostics', 'Diagnostics', [
    'lab_test_catalog', 'lab_orders', 'lab_order_items', 'lab_results', 'imaging_orders', 'diagnoses_icd10'
])

# Dedicated laboratory workflow endpoints supplement generic resource CRUD.
workflow = APIRouter(prefix='/diagnostics', tags=['Diagnostics workflow'])


class LabResultPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    result_value: str | None = Field(default=None, max_length=255)
    numeric_value: float | None = None
    unit: str | None = Field(default=None, max_length=30)
    reference_range: str | None = Field(default=None, max_length=80)
    flag: Literal['normal', 'low', 'high', 'abnormal', 'critical', 'unknown'] = 'unknown'
    comments: str | None = Field(default=None, max_length=3000)
    verify: bool = False

    @model_validator(mode='after')
    def require_result(self):
        if self.result_value is None and self.numeric_value is None:
            raise ValueError('Provide a text or numeric result')
        return self


@workflow.get('/lab-queue', summary='List laboratory work items for the current clinic')
async def laboratory_queue(
    user=Depends(require_roles('Super Admin', 'Admin', 'Lab Technician', 'Doctor', 'Nurse')),
    db=Depends(get_db),
):
    stmt = select(LabOrderItem, LabOrder, LabTestCatalog, Encounter, Patient).join(
        LabOrder, LabOrder.id == LabOrderItem.lab_order_id
    ).join(LabTestCatalog, LabTestCatalog.id == LabOrderItem.test_id).join(
        Encounter, Encounter.id == LabOrder.encounter_id
    ).join(Patient, Patient.id == Encounter.patient_id).where(
        LabOrderItem.status.notin_(['completed', 'cancelled']), LabOrder.deleted_at.is_(None)
    )
    if not user.is_superuser:
        stmt = stmt.where(LabOrder.clinic_id == user.clinic_id)
    roles = set((await db.execute(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id))).scalars().all())
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}):
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        stmt = stmt.where(Encounter.doctor_id == doctor.id) if doctor else stmt.where(Encounter.id == -1)
    rows = (await db.execute(stmt.order_by(LabOrder.id.desc(), LabOrderItem.id))).all()
    output = []
    for item, order, test, encounter, patient in rows:
        output.append({
            'item_id': item.id, 'order_id': order.id, 'encounter_id': encounter.id,
            'patient_id': patient.id, 'patient_name': f'{patient.first_name} {patient.last_name}',
            'mrn': patient.mrn, 'test_id': test.id, 'test': test.name, 'code': test.code,
            'priority': order.priority, 'order_status': order.status,
            'item_status': item.status, 'unit': test.unit, 'reference_range': test.reference_range,
        })
    return output


@workflow.post('/lab-order-items/{item_id}/result', status_code=201, summary='Enter or update a laboratory result')
async def enter_lab_result(
    item_id: int = Path(..., gt=0), payload: LabResultPayload = ...,
    request: Request = ..., user=Depends(require_roles('Super Admin', 'Admin', 'Lab Technician')),
    db=Depends(get_db),
):
    stmt = select(LabOrderItem, LabOrder, LabTestCatalog).join(
        LabOrder, LabOrder.id == LabOrderItem.lab_order_id
    ).join(LabTestCatalog, LabTestCatalog.id == LabOrderItem.test_id).where(LabOrderItem.id == item_id)
    if not user.is_superuser:
        stmt = stmt.where(LabOrder.clinic_id == user.clinic_id)
    result = (await db.execute(stmt)).first()
    if not result:
        raise HTTPException(404, 'Laboratory order item not found')
    item, order, test = result
    existing = await db.scalar(select(LabResult).where(LabResult.lab_order_item_id == item.id))
    before = row_snapshot(existing) if existing else None
    values = payload.model_dump(exclude={'verify'})
    lab_result = existing or LabResult(lab_order_item_id=item.id, clinic_id=user.clinic_id)
    for key, value in values.items():
        setattr(lab_result, key, value)
    lab_result.unit = payload.unit or test.unit
    lab_result.reference_range = payload.reference_range or test.reference_range
    lab_result.resulted_at = datetime.utcnow()
    if payload.verify:
        lab_result.verified_by_id = user.id
        item.status = 'completed'
    else:
        item.status = 'resulted'
    if not existing:
        db.add(lab_result)
    await db.flush()
    remaining = await db.scalar(select(func.count(LabOrderItem.id)).where(
        LabOrderItem.lab_order_id == order.id, LabOrderItem.status.notin_(['completed', 'cancelled'])
    ))
    order.status = 'completed' if remaining == 0 else 'in_progress'
    write_audit(db, user.id, 'enter_lab_result', 'lab_results', lab_result.id, before,
                row_snapshot(lab_result), request, user.clinic_id)
    await db.commit()
    await db.refresh(lab_result)
    return {'id': lab_result.id, 'item_id': item.id, 'order_id': order.id,
            'status': item.status, 'verified': bool(lab_result.verified_by_id),
            'resulted_at': lab_result.resulted_at.isoformat()}


@workflow.post('/lab-results/{result_id}/verify', summary='Verify a laboratory result')
async def verify_lab_result(
    result_id: int = Path(..., gt=0), request: Request = ...,
    user=Depends(require_roles('Super Admin', 'Admin', 'Lab Technician')), db=Depends(get_db),
):
    stmt = select(LabResult).where(LabResult.id == result_id, LabResult.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(LabResult.clinic_id == user.clinic_id)
    result = await db.scalar(stmt)
    if not result:
        raise HTTPException(404, 'Laboratory result not found')
    before = row_snapshot(result)
    result.verified_by_id = user.id
    item = await db.get(LabOrderItem, result.lab_order_item_id)
    if item:
        item.status = 'completed'
        order = await db.get(LabOrder, item.lab_order_id)
        if order:
            remaining = await db.scalar(select(func.count(LabOrderItem.id)).where(
                LabOrderItem.lab_order_id == order.id,
                LabOrderItem.status.notin_(['completed', 'cancelled']),
            ))
            order.status = 'completed' if remaining == 0 else 'in_progress'
    write_audit(db, user.id, 'verify_lab_result', 'lab_results', result.id, before,
                row_snapshot(result), request, user.clinic_id)
    await db.commit()
    return {'id': result.id, 'verified': True, 'verified_by_id': user.id}


class LabItemStatusPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Literal['pending', 'sample_collected', 'in_progress', 'resulted', 'completed', 'cancelled']


@workflow.patch('/lab-order-items/{item_id}/status', summary='Update specimen or laboratory item processing status')
async def update_lab_item_status(
    item_id: int = Path(..., gt=0), payload: LabItemStatusPayload = ...,
    request: Request = ..., user=Depends(require_roles('Super Admin', 'Admin', 'Lab Technician', 'Nurse')),
    db=Depends(get_db),
):
    stmt = select(LabOrderItem, LabOrder).join(LabOrder, LabOrder.id == LabOrderItem.lab_order_id).where(
        LabOrderItem.id == item_id, LabOrder.deleted_at.is_(None)
    )
    if not user.is_superuser:
        stmt = stmt.where(LabOrder.clinic_id == user.clinic_id)
    row = (await db.execute(stmt)).first()
    if not row:
        raise HTTPException(404, 'Laboratory order item not found')
    item, order = row
    before = {'item_status': item.status, 'order_status': order.status}
    item.status = payload.status
    remaining = await db.scalar(select(func.count(LabOrderItem.id)).where(
        LabOrderItem.lab_order_id == order.id, LabOrderItem.status.notin_(['completed', 'cancelled'])
    ))
    all_cancelled = (await db.scalar(select(func.count(LabOrderItem.id)).where(
        LabOrderItem.lab_order_id == order.id, LabOrderItem.status != 'cancelled'
    ))) == 0
    order.status = 'cancelled' if all_cancelled else ('completed' if remaining == 0 else 'in_progress')
    write_audit(db, user.id, 'lab_item_status', 'lab_order_items', item.id, before,
                {'item_status': item.status, 'order_status': order.status}, request, user.clinic_id)
    await db.commit()
    return {'item_id': item.id, 'order_id': order.id, 'item_status': item.status, 'order_status': order.status}


@workflow.get('/lab-results-list', summary='List laboratory order items and their recorded or verified results')
async def list_lab_results(
    user=Depends(require_roles('Super Admin', 'Admin', 'Lab Technician', 'Doctor', 'Nurse')),
    db=Depends(get_db),
):
    stmt = (
        select(LabOrderItem, LabOrder, LabTestCatalog, Encounter, Patient, LabResult, User)
        .join(LabOrder, LabOrder.id == LabOrderItem.lab_order_id)
        .join(LabTestCatalog, LabTestCatalog.id == LabOrderItem.test_id)
        .join(Encounter, Encounter.id == LabOrder.encounter_id)
        .join(Patient, Patient.id == Encounter.patient_id)
        .outerjoin(LabResult, LabResult.lab_order_item_id == LabOrderItem.id)
        .outerjoin(User, User.id == LabResult.verified_by_id)
        .where(LabOrder.deleted_at.is_(None))
    )
    if not user.is_superuser:
        stmt = stmt.where(LabOrder.clinic_id == user.clinic_id)
    roles = set((await db.execute(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id))).scalars().all())
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}):
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        stmt = stmt.where(Encounter.doctor_id == doctor.id) if doctor else stmt.where(Encounter.id == -1)
    rows = (await db.execute(stmt.order_by(LabOrder.id.desc(), LabOrderItem.id).limit(200))).all()
    output = []
    for item, order, test, encounter, patient, res, verifier in rows:
        output.append({
            'item_id': item.id, 'order_id': order.id, 'encounter_id': encounter.id,
            'patient_id': patient.id, 'patient_name': f'{patient.first_name} {patient.last_name}',
            'mrn': patient.mrn, 'test_id': test.id, 'test': test.name, 'code': test.code,
            'priority': order.priority, 'order_status': order.status, 'item_status': item.status,
            'unit': (res.unit if res and res.unit else test.unit),
            'reference_range': (res.reference_range if res and res.reference_range else test.reference_range),
            'result_id': res.id if res else None,
            'result_value': res.result_value if res else None,
            'numeric_value': res.numeric_value if res else None,
            'flag': res.flag if res else None,
            'comments': res.comments if res else None,
            'verified': bool(res and res.verified_by_id),
            'verified_by': verifier.full_name if verifier else None,
            'resulted_at': res.resulted_at.isoformat() if res and res.resulted_at else None,
        })
    return output


@workflow.get('/lab-order-items/{item_id}/report', summary='Get printable laboratory report data for a test item')
async def lab_item_report(
    item_id: int = Path(..., gt=0),
    user=Depends(require_roles('Super Admin', 'Admin', 'Lab Technician', 'Doctor', 'Nurse', 'Patient')),
    db=Depends(get_db),
):
    stmt = (
        select(LabOrderItem, LabOrder, LabTestCatalog, Encounter, Patient, LabResult, User)
        .join(LabOrder, LabOrder.id == LabOrderItem.lab_order_id)
        .join(LabTestCatalog, LabTestCatalog.id == LabOrderItem.test_id)
        .join(Encounter, Encounter.id == LabOrder.encounter_id)
        .join(Patient, Patient.id == Encounter.patient_id)
        .outerjoin(LabResult, LabResult.lab_order_item_id == LabOrderItem.id)
        .outerjoin(User, User.id == LabResult.verified_by_id)
        .where(LabOrderItem.id == item_id, LabOrder.deleted_at.is_(None))
    )
    if not user.is_superuser:
        stmt = stmt.where(LabOrder.clinic_id == user.clinic_id)
    row = (await db.execute(stmt)).first()
    if not row:
        raise HTTPException(404, 'Laboratory order item not found')
    item, order, test, encounter, patient, res, verifier = row
    roles = set((await db.execute(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id))).scalars().all())
    if roles == {'Patient'} and patient.portal_user_id != user.id:
        raise HTTPException(404, 'Laboratory order item not found')
    clinic = await db.get(Clinic, order.clinic_id) if order.clinic_id else None
    return {
        'clinic_name': clinic.name if clinic else 'ClinicOS Clinic',
        'order_id': order.id, 'item_id': item.id, 'encounter_id': encounter.id,
        'patient_name': f'{patient.first_name} {patient.last_name}', 'patient_mrn': patient.mrn,
        'test_name': test.name, 'test_code': test.code, 'priority': order.priority,
        'status': item.status,
        'result_value': res.result_value if res else None,
        'numeric_value': res.numeric_value if res else None,
        'unit': (res.unit if res and res.unit else test.unit),
        'reference_range': (res.reference_range if res and res.reference_range else test.reference_range),
        'flag': res.flag if res else None,
        'comments': res.comments if res else None,
        'verified': bool(res and res.verified_by_id),
        'verified_by': verifier.full_name if verifier else None,
        'resulted_at': res.resulted_at.isoformat() if res and res.resulted_at else None,
    }
