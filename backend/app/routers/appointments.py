from __future__ import annotations
from datetime import date, datetime, timedelta, time
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field, ConfigDict, model_validator
from sqlalchemy import select
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_permission, user_roles
from app.models import Appointment, Patient, Doctor, AppointmentType, Waitlist, MLPredictionRequest, MLPredictionResult, DoctorSchedule, DoctorLeave, Holiday, User, Department, Nurse, Branch
from app.schemas import AppointmentCreate, AppointmentUpdate, AppointmentStatusUpdate, AppointmentResponse
from app.services.appointments import validate_slot, change_status
from app.services.audit import row_snapshot, write_audit

router = APIRouter(prefix='/appointments', tags=['Scheduling'])

class DoctorAvailabilityPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    weekday: int = Field(ge=0, le=6)
    starts_at: time
    ends_at: time
    slot_minutes: int = Field(default=30, ge=5, le=240)
    branch_id: int | None = Field(default=None, gt=0)
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode='after')
    def validate_window(self):
        if self.ends_at <= self.starts_at:
            raise ValueError('Availability end time must be after start time')
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError('valid_to cannot be earlier than valid_from')
        return self


@router.get('/my-availability', summary='List the signed-in doctor weekly availability')
async def my_availability(user=Depends(require_permission('doctor_schedules', 'read')), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Doctor' not in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        raise HTTPException(403, 'Doctor availability is only available to doctors and administrators')
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)))
    if not doctor:
        raise HTTPException(404, 'Doctor profile is not linked to this account')
    rows = (await db.execute(select(DoctorSchedule).where(
        DoctorSchedule.doctor_id == doctor.id, DoctorSchedule.deleted_at.is_(None),
        DoctorSchedule.clinic_id == user.clinic_id).order_by(DoctorSchedule.weekday, DoctorSchedule.starts_at))).scalars().all()
    return [{'id': row.id, 'weekday': row.weekday, 'starts_at': row.starts_at.isoformat(),
             'ends_at': row.ends_at.isoformat(), 'slot_minutes': row.slot_minutes,
             'branch_id': row.branch_id, 'valid_from': row.valid_from.isoformat() if row.valid_from else None,
             'valid_to': row.valid_to.isoformat() if row.valid_to else None} for row in rows]


@router.post('/my-availability', status_code=201, summary='Add a weekly availability window for the signed-in doctor')
async def create_my_availability(payload: DoctorAvailabilityPayload, request: Request,
                                  user=Depends(require_permission('doctor_schedules', 'create')), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Doctor' not in roles:
        raise HTTPException(403, 'Only a doctor can manage personal availability')
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)))
    if not doctor:
        raise HTTPException(404, 'Doctor profile is not linked to this account')
    branch = None
    if payload.branch_id:
        branch = await db.scalar(select(Branch).where(Branch.id == payload.branch_id,
            Branch.clinic_id == user.clinic_id, Branch.deleted_at.is_(None), Branch.is_active.is_(True)))
    else:
        branch = await db.scalar(select(Branch).where(Branch.clinic_id == user.clinic_id,
            Branch.deleted_at.is_(None), Branch.is_active.is_(True)).order_by(Branch.id))
    if not branch:
        raise HTTPException(409, 'Create or activate a clinic branch before setting doctor availability')
    existing = (await db.execute(select(DoctorSchedule).where(
        DoctorSchedule.doctor_id == doctor.id, DoctorSchedule.weekday == payload.weekday,
        DoctorSchedule.deleted_at.is_(None), DoctorSchedule.clinic_id == user.clinic_id))).scalars().all()
    for row in existing:
        if payload.starts_at < row.ends_at and payload.ends_at > row.starts_at:
            raise HTTPException(409, 'This availability window overlaps an existing weekly schedule')
    row = DoctorSchedule(doctor_id=doctor.id, branch_id=branch.id, weekday=payload.weekday,
        starts_at=payload.starts_at, ends_at=payload.ends_at, slot_minutes=payload.slot_minutes,
        valid_from=payload.valid_from, valid_to=payload.valid_to, clinic_id=user.clinic_id)
    db.add(row)
    await db.flush()
    write_audit(db, user.id, 'doctor_availability_created', 'doctor_schedules', row.id,
        after={'weekday': row.weekday, 'starts_at': row.starts_at.isoformat(),
               'ends_at': row.ends_at.isoformat(), 'slot_minutes': row.slot_minutes},
        request=request, clinic_id=user.clinic_id)
    await db.commit()
    return {'id': row.id, 'weekday': row.weekday, 'starts_at': row.starts_at.isoformat(),
            'ends_at': row.ends_at.isoformat(), 'slot_minutes': row.slot_minutes, 'branch_id': row.branch_id}


@router.delete('/my-availability/{schedule_id}', status_code=204, summary='Remove the signed-in doctor availability window')
async def delete_my_availability(schedule_id: int = Path(..., gt=0), request: Request = ...,
                                 user=Depends(require_permission('doctor_schedules', 'delete')), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Doctor' not in roles:
        raise HTTPException(403, 'Only a doctor can remove personal availability')
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)))
    row = await db.scalar(select(DoctorSchedule).where(DoctorSchedule.id == schedule_id,
        DoctorSchedule.doctor_id == (doctor.id if doctor else -1), DoctorSchedule.clinic_id == user.clinic_id,
        DoctorSchedule.deleted_at.is_(None)))
    if not row:
        raise HTTPException(404, 'Availability window not found')
    before = {'weekday': row.weekday, 'starts_at': row.starts_at.isoformat(), 'ends_at': row.ends_at.isoformat()}
    row.deleted_at = datetime.utcnow()
    write_audit(db, user.id, 'doctor_availability_deleted', 'doctor_schedules', row.id,
        before=before, after={'deleted': True}, request=request, clinic_id=user.clinic_id)
    await db.commit()


@router.get('', response_model=list[AppointmentResponse], summary='List appointments with filters')
async def list_appointments(status_filter: str | None = Query(None, alias='status'), doctor_id: int | None = Query(None, gt=0),
                            patient_id: int | None = Query(None, gt=0), from_date: datetime | None = None, to_date: datetime | None = None,
                            skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), user=Depends(require_permission('appointments', 'read')), db=Depends(get_db)):
    stmt = select(Appointment).where(Appointment.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Appointment.clinic_id == user.clinic_id) if user.clinic_id else stmt.where(Appointment.id == -1)
    roles = await user_roles(db, user.id)
    if 'Patient' in roles and len(roles) == 1:
        stmt = stmt.join(Patient, Patient.id == Appointment.patient_id).where(Patient.portal_user_id == user.id)
    elif 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)))
        stmt = stmt.where(Appointment.doctor_id == doctor.id) if doctor else stmt.where(Appointment.id == -1)
    if status_filter: stmt = stmt.where(Appointment.status == status_filter)
    if doctor_id: stmt = stmt.where(Appointment.doctor_id == doctor_id)
    if patient_id: stmt = stmt.where(Appointment.patient_id == patient_id)
    if from_date: stmt = stmt.where(Appointment.starts_at >= from_date)
    if to_date: stmt = stmt.where(Appointment.starts_at <= to_date)
    return (await db.execute(stmt.order_by(Appointment.starts_at).offset(skip).limit(limit))).scalars().all()

@router.get('/availability', summary='Find doctor appointment slots for a date')
async def appointment_availability(date_value: date = Query(..., alias='date'),
                                   appointment_type_id: int = Query(..., gt=0),
                                   doctor_id: int | None = Query(None, gt=0),
                                   user=Depends(require_permission('appointments', 'read')), db=Depends(get_db)):
    appointment_type = await db.get(AppointmentType, appointment_type_id)
    if not appointment_type or appointment_type.deleted_at is not None:
        raise HTTPException(404, 'Appointment type not found')
    if not user.is_superuser and appointment_type.clinic_id != user.clinic_id:
        raise HTTPException(404, 'Appointment type not found')
    if date_value < date.today():
        raise HTTPException(422, 'Availability cannot be requested for a past date')
    holiday = await db.scalar(select(Holiday).where(
        Holiday.clinic_id == user.clinic_id, Holiday.holiday_date == date_value,
        Holiday.deleted_at.is_(None))) if user.clinic_id else None
    if holiday:
        return {'date': date_value.isoformat(), 'closed': True, 'reason': holiday.name, 'doctors': []}

    doctor_stmt = select(Doctor, User, Department).join(User, User.id == Doctor.user_id).join(
        Department, Department.id == Doctor.department_id).where(
        Doctor.is_accepting_patients.is_(True), Doctor.deleted_at.is_(None), User.is_active.is_(True))
    if doctor_id:
        doctor_stmt = doctor_stmt.where(Doctor.id == doctor_id)
    if not user.is_superuser:
        doctor_stmt = doctor_stmt.where(Doctor.clinic_id == user.clinic_id)
    doctor_rows = (await db.execute(doctor_stmt.order_by(User.full_name))).all()

    duration = int(appointment_type.duration_minutes)
    now = datetime.now()
    doctor_results = []
    for doctor, doctor_user, department in doctor_rows:
        schedules = (await db.execute(select(DoctorSchedule).where(
            DoctorSchedule.doctor_id == doctor.id,
            DoctorSchedule.weekday == date_value.weekday(),
            DoctorSchedule.deleted_at.is_(None),
            (DoctorSchedule.valid_from.is_(None) | (DoctorSchedule.valid_from <= date_value)),
            (DoctorSchedule.valid_to.is_(None) | (DoctorSchedule.valid_to >= date_value)),
        ))).scalars().all()
        leaves = (await db.execute(select(DoctorLeave).where(
            DoctorLeave.doctor_id == doctor.id,
            DoctorLeave.starts_at < datetime.combine(date_value + timedelta(days=1), datetime.min.time()),
            DoctorLeave.ends_at > datetime.combine(date_value, datetime.min.time()),
            DoctorLeave.deleted_at.is_(None),
        ))).scalars().all()
        booked = (await db.execute(select(Appointment).where(
            Appointment.doctor_id == doctor.id,
            Appointment.starts_at < datetime.combine(date_value + timedelta(days=1), datetime.min.time()),
            Appointment.ends_at > datetime.combine(date_value, datetime.min.time()),
            Appointment.status.notin_(['cancelled', 'no_show']),
            Appointment.deleted_at.is_(None),
        ))).scalars().all()
        slots = []
        for schedule in schedules:
            slot_size = int(schedule.slot_minutes)
            if duration > slot_size:
                continue
            cursor = datetime.combine(date_value, schedule.starts_at)
            finish = datetime.combine(date_value, schedule.ends_at)
            while cursor + timedelta(minutes=duration) <= finish:
                slot_end = cursor + timedelta(minutes=duration)
                if date_value == date.today() and cursor <= now:
                    cursor += timedelta(minutes=slot_size)
                    continue
                on_leave = any(
                    leave.starts_at.replace(tzinfo=None) < slot_end and
                    leave.ends_at.replace(tzinfo=None) > cursor for leave in leaves
                )
                busy = any(
                    appt.starts_at.replace(tzinfo=None) < slot_end and
                    appt.ends_at.replace(tzinfo=None) > cursor for appt in booked
                )
                slots.append({'starts_at': cursor.isoformat(), 'ends_at': slot_end.isoformat(),
                              'available': not on_leave and not busy})
                cursor += timedelta(minutes=slot_size)
        doctor_results.append({
            'doctor_id': doctor.id, 'user_id': doctor.user_id,
            'doctor_name': doctor_user.full_name, 'department': department.name,
            'license_number': doctor.license_number, 'consultation_fee': float(doctor.consultation_fee),
            'slots': slots,
        })
    return {'date': date_value.isoformat(), 'closed': False,
            'appointment_type_id': appointment_type.id, 'duration_minutes': duration,
            'doctors': doctor_results}


@router.post('', response_model=AppointmentResponse, status_code=201, summary='Book an appointment')
async def create_appointment(payload: AppointmentCreate, request: Request, user=Depends(require_permission('appointments', 'create')), db=Depends(get_db)):
    patient = await db.get(Patient, payload.patient_id); doctor = await db.get(Doctor, payload.doctor_id)
    if not patient or patient.deleted_at: raise HTTPException(404, 'Patient not found')
    roles = await user_roles(db, user.id)
    if 'Patient' in roles and len(roles) == 1 and patient.portal_user_id != user.id:
        raise HTTPException(403, 'Patients may only book appointments for their own profile')
    if not doctor or not doctor.is_accepting_patients or doctor.deleted_at: raise HTTPException(404, 'Doctor unavailable')
    if payload.room_id:
        from app.models import RoomWard
        room = await db.get(RoomWard, payload.room_id)
        if not room or room.deleted_at or not room.is_available or (not user.is_superuser and room.clinic_id != user.clinic_id):
            raise HTTPException(404, 'Room unavailable')
    if not user.is_superuser and (patient.clinic_id != user.clinic_id or doctor.clinic_id != user.clinic_id): raise HTTPException(404, 'Resource not found')
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        own_doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        if not own_doctor or own_doctor.id != doctor.id:
            raise HTTPException(403, 'Doctors may only book visits on their own schedule')
    if 'Nurse' in roles and not roles.intersection({'Admin', 'Super Admin', 'Receptionist', 'Doctor'}) and not user.is_superuser:
        nurse = await db.scalar(select(Nurse).where(Nurse.user_id == user.id))
        if not nurse or nurse.department_id != doctor.department_id:
            raise HTTPException(403, 'Nurses may only book visits within their assigned department')
    await validate_slot(db, payload.doctor_id, payload.starts_at, payload.ends_at, patient_id=payload.patient_id, room_id=payload.room_id, clinic_id=user.clinic_id)
    appointment_type = await db.get(AppointmentType, payload.appointment_type_id)
    if not appointment_type or appointment_type.deleted_at or (not user.is_superuser and appointment_type.clinic_id != user.clinic_id):
        raise HTTPException(404, 'Appointment type not found')
    if appointment_type and (payload.ends_at-payload.starts_at).total_seconds() != appointment_type.duration_minutes*60:
        raise HTTPException(422, f'Appointment duration must be {appointment_type.duration_minutes} minutes')
    item = Appointment(**payload.model_dump(), created_by_id=user.id, clinic_id=user.clinic_id)
    db.add(item); await db.flush()
    from app.models import AppointmentStatusHistory
    db.add(AppointmentStatusHistory(appointment_id=item.id, changed_by_id=user.id, from_status=None, to_status='scheduled', changed_at=datetime.utcnow(), clinic_id=user.clinic_id))
    write_audit(db, user.id, 'create', 'appointments', item.id, after=row_snapshot(item), request=request, clinic_id=user.clinic_id)
    await db.commit(); await db.refresh(item)
    return item

@router.patch('/{appointment_id}', response_model=AppointmentResponse, summary='Reschedule an appointment')
async def update_appointment(payload: AppointmentUpdate, request: Request, appointment_id: int = Path(..., gt=0), user=Depends(require_permission('appointments', 'update')), db=Depends(get_db)):
    item = await db.get(Appointment, appointment_id)
    if not item or item.deleted_at: raise HTTPException(404, 'Appointment not found')
    if not user.is_superuser and item.clinic_id != user.clinic_id: raise HTTPException(404, 'Appointment not found')
    roles = await user_roles(db, user.id)
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        if not doctor or doctor.id != item.doctor_id:
            raise HTTPException(404, 'Appointment not found')
    before = row_snapshot(item); values = payload.model_dump(exclude_unset=True)
    start = values.get('starts_at', item.starts_at); end = values.get('ends_at', item.ends_at)
    await validate_slot(db, item.doctor_id, start, end, exclude_id=item.id, patient_id=item.patient_id, room_id=values.get('room_id',item.room_id), clinic_id=user.clinic_id)
    for k,v in values.items(): setattr(item,k,v)
    if 'starts_at' in values or 'ends_at' in values:
        item.status = 'scheduled'
    write_audit(db, user.id, 'update', 'appointments', item.id, before, row_snapshot(item), request, user.clinic_id)
    await db.commit(); await db.refresh(item); return item

@router.patch('/{appointment_id}/status', response_model=AppointmentResponse, summary='Advance appointment state')
async def update_status(payload: AppointmentStatusUpdate, request: Request, appointment_id: int = Path(..., gt=0), user=Depends(require_permission('appointments', 'update')), db=Depends(get_db)):
    item = await db.get(Appointment, appointment_id)
    if not item or item.deleted_at: raise HTTPException(404, 'Appointment not found')
    if not user.is_superuser and item.clinic_id != user.clinic_id: raise HTTPException(404, 'Appointment not found')
    roles = await user_roles(db, user.id)
    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        if not doctor or doctor.id != item.doctor_id:
            raise HTTPException(404, 'Appointment not found')
    if 'Nurse' in roles and not roles.intersection({'Admin', 'Super Admin', 'Receptionist', 'Doctor'}) and not user.is_superuser:
        nurse = await db.scalar(select(Nurse).where(Nurse.user_id == user.id))
        doctor = await db.get(Doctor, item.doctor_id)
        if not nurse or not doctor or nurse.department_id != doctor.department_id:
            raise HTTPException(404, 'Appointment not found')
    before = row_snapshot(item)
    await change_status(db, item, payload.status, user.id, payload.note)
    write_audit(db, user.id, 'status_change', 'appointments', item.id, before, row_snapshot(item), request, user.clinic_id)
    await db.commit(); await db.refresh(item); return item

@router.get('/overbooking-suggestions', summary='Suggest waitlist backfill for predicted high no-show appointments')
async def overbooking_suggestions(user=Depends(require_permission('appointments','read')), db=Depends(get_db)):
    stmt=select(Appointment,MLPredictionResult,Waitlist).join(
        MLPredictionRequest,MLPredictionRequest.source_record_id==Appointment.id).join(
        MLPredictionResult,MLPredictionResult.request_id==MLPredictionRequest.id).join(
        Waitlist,Waitlist.appointment_type_id==Appointment.appointment_type_id).where(
        Appointment.status.in_(['scheduled','confirmed']),MLPredictionRequest.prediction_type=='no_show',
        MLPredictionResult.risk_tier=='high',Waitlist.status=='waiting',Appointment.deleted_at.is_(None))
    if not user.is_superuser: stmt=stmt.where(Appointment.clinic_id==user.clinic_id,Waitlist.clinic_id==user.clinic_id)
    rows=(await db.execute(stmt.order_by(Appointment.starts_at).limit(50))).all()
    return {'suggestions':[{'at_risk_appointment_id':a.id,'starts_at':a.starts_at,'risk_probability':r.risk_probability,
        'waitlist_entry_id':w.id,'patient_id':w.patient_id,'recommendation':'Contact waitlisted patient; do not auto-book over an active appointment.'} for a,r,w in rows]}


@router.get('/doctors', summary='List clinic doctors with names and departments for scheduling')
async def list_scheduling_doctors(user=Depends(require_permission('appointments', 'read')), db=Depends(get_db)):
    stmt = (
        select(Doctor, User, Department)
        .join(User, User.id == Doctor.user_id)
        .join(Department, Department.id == Doctor.department_id)
        .where(Doctor.deleted_at.is_(None), User.is_active.is_(True))
    )
    if not user.is_superuser:
        stmt = stmt.where(Doctor.clinic_id == user.clinic_id)
    rows = (await db.execute(stmt.order_by(User.full_name))).all()
    return [
        {
            'id': doc.id,
            'user_id': doc.user_id,
            'full_name': usr.full_name,
            'department_name': dept.name,
            'license_number': doc.license_number,
            'consultation_fee': float(doc.consultation_fee),
            'is_accepting_patients': doc.is_accepting_patients,
        }
        for doc, usr, dept in rows
    ]


@router.get('/{appointment_id}/history', summary='List status transition history for an appointment')
async def appointment_status_history(
    appointment_id: int = Path(..., gt=0),
    user=Depends(require_permission('appointments', 'read')),
    db=Depends(get_db),
):
    from app.models import AppointmentStatusHistory
    appt = await db.get(Appointment, appointment_id)
    if not appt or appt.deleted_at:
        raise HTTPException(404, 'Appointment not found')
    if not user.is_superuser and appt.clinic_id != user.clinic_id:
        raise HTTPException(404, 'Appointment not found')
    roles = await user_roles(db, user.id)
    if roles == {'Patient'}:
        patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id))
        if not patient or patient.id != appt.patient_id:
            raise HTTPException(404, 'Appointment not found')
    elif 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id))
        if not doctor or doctor.id != appt.doctor_id:
            raise HTTPException(404, 'Appointment not found')
    rows = (
        await db.execute(
            select(AppointmentStatusHistory, User)
            .outerjoin(User, User.id == AppointmentStatusHistory.changed_by_id)
            .where(AppointmentStatusHistory.appointment_id == appt.id)
            .order_by(AppointmentStatusHistory.changed_at.desc(), AppointmentStatusHistory.id.desc())
        )
    ).all()
    return [
        {
            'id': h.id,
            'from_status': h.from_status,
            'to_status': h.to_status,
            'note': h.note,
            'changed_at': h.changed_at.isoformat() if h.changed_at else None,
            'changed_by': actor.full_name if actor else 'System',
        }
        for h, actor in rows
    ]
