from __future__ import annotations
from datetime import datetime, time
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Appointment, DoctorSchedule, DoctorLeave, WorkingHour, Holiday, Branch, AppointmentStatusHistory

VALID_TRANSITIONS = {
    'scheduled': {'confirmed','cancelled','no_show'},
    'confirmed': {'checked_in','cancelled','no_show'},
    'checked_in': {'completed'},
    'completed': set(), 'cancelled': set(), 'no_show': set(),
}

def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None) if dt.tzinfo else dt

async def validate_slot(db, doctor_id: int, starts_at: datetime, ends_at: datetime, exclude_id: int | None = None, patient_id: int | None = None, room_id: int | None = None, clinic_id: int | None = None):
    start, end = _naive(starts_at), _naive(ends_at)
    if end <= start: raise HTTPException(422, 'ends_at must be later than starts_at')
    overlap = select(Appointment.id).where(
        Appointment.doctor_id == doctor_id,
        Appointment.status.notin_(['cancelled','no_show']),
        Appointment.starts_at < end, Appointment.ends_at > start,
        Appointment.deleted_at.is_(None))
    if exclude_id: overlap = overlap.where(Appointment.id != exclude_id)
    if await db.scalar(overlap): raise HTTPException(409, 'Doctor already has an appointment in this time slot')
    if patient_id:
        patient_overlap = select(Appointment.id).where(Appointment.patient_id == patient_id,
            Appointment.status.notin_(['cancelled','no_show']),Appointment.starts_at < end,Appointment.ends_at > start,
            Appointment.deleted_at.is_(None))
        if exclude_id: patient_overlap = patient_overlap.where(Appointment.id != exclude_id)
        if await db.scalar(patient_overlap): raise HTTPException(409, 'Patient already has an appointment in this time slot')
    if room_id:
        room_overlap = select(Appointment.id).where(Appointment.room_id == room_id,
            Appointment.status.notin_(['cancelled','no_show']),Appointment.starts_at < end,Appointment.ends_at > start,
            Appointment.deleted_at.is_(None))
        if exclude_id: room_overlap = room_overlap.where(Appointment.id != exclude_id)
        if await db.scalar(room_overlap): raise HTTPException(409, 'Room already has an appointment in this time slot')
    leaves = await db.execute(select(DoctorLeave).where(DoctorLeave.doctor_id == doctor_id,
        DoctorLeave.starts_at < end, DoctorLeave.ends_at > start, DoctorLeave.deleted_at.is_(None)))
    if leaves.scalars().first(): raise HTTPException(409, 'Doctor is on approved leave during this time')
    schedules = (await db.execute(select(DoctorSchedule).where(DoctorSchedule.doctor_id == doctor_id,
        DoctorSchedule.deleted_at.is_(None)))).scalars().all()
    if schedules:
        weekday = start.weekday()
        matching = [s for s in schedules if s.weekday == weekday]
        within = False
        for schedule in matching:
            s0 = datetime.combine(start.date(), schedule.starts_at)
            s1 = datetime.combine(start.date(), schedule.ends_at)
            if start >= s0 and end <= s1:
                minutes = start.hour * 60 + start.minute
                base = schedule.starts_at.hour * 60 + schedule.starts_at.minute
                if (minutes - base) % schedule.slot_minutes == 0 and (end-start).total_seconds() <= schedule.slot_minutes*60:
                    within = True
        if not within: raise HTTPException(422, 'Appointment is outside the doctor working schedule')
    elif clinic_id:
        clinic_hours=(await db.execute(select(WorkingHour).where(WorkingHour.clinic_id==clinic_id,
            WorkingHour.weekday==start.weekday(),WorkingHour.deleted_at.is_(None)))).scalars().all()
        if clinic_hours:
            allowed=False
            for hours in clinic_hours:
                if not hours.is_closed and start.time() >= hours.opens_at and end.time() <= hours.closes_at:
                    allowed=True
            if not allowed: raise HTTPException(422,'Appointment is outside clinic working hours')
    if clinic_id:
        holiday=await db.scalar(select(Holiday.id).where(Holiday.clinic_id==clinic_id,Holiday.holiday_date==start.date(),Holiday.deleted_at.is_(None)))
        if holiday: raise HTTPException(409,'Clinic is closed on the selected date')

async def change_status(db, appointment: Appointment, new_status: str, user_id: int | None, note: str | None = None):
    allowed = VALID_TRANSITIONS.get(appointment.status, set())
    if new_status not in allowed:
        raise HTTPException(409, f'Invalid appointment transition: {appointment.status} -> {new_status}')
    old = appointment.status
    appointment.status = new_status
    if new_status == 'checked_in': appointment.checked_in_at = datetime.utcnow()
    if new_status == 'cancelled': appointment.cancelled_at = datetime.utcnow()
    if new_status == 'no_show': appointment.no_show = True
    db.add(AppointmentStatusHistory(appointment_id=appointment.id, changed_by_id=user_id,
        from_status=old, to_status=new_status, note=note, changed_at=datetime.utcnow(), clinic_id=appointment.clinic_id))
