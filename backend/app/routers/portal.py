from __future__ import annotations
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from app.core.database import get_db
from app.core.dependencies import get_current_user, user_roles
from app.models import (
    User, Patient, Doctor, Appointment, AppointmentType, Prescription, PrescriptionItem,
    Invoice, Payment, InventoryItem, Medication, LabOrder, LabOrderItem, LabTestCatalog,
    Encounter, ClinicalNote, VitalSign, Department, Nurse, DoctorSchedule,
    PatientAllergy, AllergyCatalog, MedicalHistory, Vaccination, DischargeSummary,
    LabResult, EncounterDiagnosis, DiagnosisICD10,
)

router = APIRouter(prefix='/portal', tags=['Role Portals'])


def _tenant(stmt, model, user):
    if not user.is_superuser:
        return stmt.where(model.clinic_id == user.clinic_id)
    return stmt


@router.get('/dashboard', summary='Get data scoped to the authenticated role and user')
async def portal_dashboard(user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    today = date.today()
    start = datetime.combine(today, time.min)
    end = start + timedelta(days=1)
    base = {'user': {'id': user.id, 'name': user.full_name, 'roles': sorted(roles)}, 'as_of': datetime.utcnow().isoformat()}

    if roles == {'Patient'}:
        patient = await db.scalar(select(Patient).where(
            Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
        if not patient:
            return {**base, 'portal': 'patient', 'profile': None, 'appointments': [],
                    'prescriptions': [], 'invoices': [], 'message': 'Your patient record is not linked yet.'}
        appointments = (await db.execute(select(Appointment).where(
            Appointment.patient_id == patient.id, Appointment.deleted_at.is_(None)
        ).order_by(Appointment.starts_at.desc()).limit(50))).scalars().all()
        prescriptions = (await db.execute(select(Prescription).where(
            Prescription.patient_id == patient.id, Prescription.deleted_at.is_(None)
        ).order_by(Prescription.issued_at.desc()).limit(30))).scalars().all()
        invoices = (await db.execute(select(Invoice).where(
            Invoice.patient_id == patient.id, Invoice.deleted_at.is_(None)
        ).order_by(Invoice.created_at.desc()).limit(30))).scalars().all()
        pending = []
        for invoice in invoices:
            payments = (await db.execute(select(Payment).where(
                Payment.invoice_id == invoice.id, Payment.status == 'posted'))).scalars().all()
            paid = sum((Decimal(str(payment.amount)) for payment in payments), Decimal('0'))
            pending.append({'id': invoice.id, 'invoice_number': invoice.invoice_number,
                            'total': float(invoice.total), 'paid': float(paid),
                            'balance_due': float(max(Decimal('0'), Decimal(str(invoice.total)) - paid)),
                            'status': invoice.status})
        return {**base, 'portal': 'patient',
                'profile': {'id': patient.id, 'mrn': patient.mrn,
                            'name': f'{patient.first_name} {patient.last_name}',
                            'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else None,
                            'sex': patient.sex, 'blood_type': patient.blood_type},
                'stats': {'appointments': len(appointments),
                          'upcoming_appointments': sum(
                              1 for a in appointments
                              if (a.starts_at.replace(tzinfo=None) if a.starts_at.tzinfo else a.starts_at) >= datetime.utcnow()
                              and a.status in {'scheduled', 'confirmed'}
                          ),
                          'active_prescriptions': sum(1 for p in prescriptions if p.status == 'active'),
                          'outstanding_balance': sum(x['balance_due'] for x in pending)},
                'appointments': [{'id': a.id, 'starts_at': a.starts_at.isoformat(), 'ends_at': a.ends_at.isoformat(),
                                  'doctor_id': a.doctor_id, 'status': a.status, 'reason': a.reason}
                                 for a in appointments[:12]],
                'prescriptions': [{'id': p.id, 'issued_at': p.issued_at.isoformat() if p.issued_at else None,
                                   'status': p.status, 'doctor_id': p.doctor_id} for p in prescriptions[:10]],
                'invoices': pending[:10]}

    if 'Doctor' in roles and not roles.intersection({'Admin', 'Super Admin'}) and not user.is_superuser:
        doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)))
        if doctor:
            appointments = (await db.execute(select(Appointment, Patient).join(
                Patient, Patient.id == Appointment.patient_id).where(
                Appointment.doctor_id == doctor.id, Appointment.starts_at >= start,
                Appointment.starts_at < end, Appointment.deleted_at.is_(None)
            ).order_by(Appointment.starts_at))).all()
            encounters = (await db.execute(select(Encounter).where(
                Encounter.doctor_id == doctor.id, Encounter.status.in_(['open','in_progress']),
                Encounter.deleted_at.is_(None)).order_by(Encounter.started_at.desc()).limit(20))).scalars().all()
            schedules = (await db.execute(select(DoctorSchedule).where(
                DoctorSchedule.doctor_id == doctor.id, DoctorSchedule.deleted_at.is_(None)
            ).order_by(DoctorSchedule.weekday, DoctorSchedule.starts_at))).scalars().all()
            weekday_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
            return {**base, 'portal': 'doctor', 'doctor_id': doctor.id,
                    'stats': {'today_appointments': len(appointments),
                              'checked_in': sum(1 for a, _ in appointments if a.status == 'checked_in'),
                              'open_encounters': len(encounters)},
                    'weekly_schedule': [{'weekday': weekday_names[s.weekday],
                                         'starts_at': s.starts_at.strftime('%H:%M'),
                                         'ends_at': s.ends_at.strftime('%H:%M'),
                                         'slot_minutes': s.slot_minutes} for s in schedules],
                    'appointments': [{'id': a.id, 'patient_id': p.id, 'patient_name': f'{p.first_name} {p.last_name}',
                                      'mrn': p.mrn, 'starts_at': a.starts_at.isoformat(), 'status': a.status,
                                      'reason': a.reason} for a, p in appointments],
                    'open_encounters': [{'id': e.id, 'patient_id': e.patient_id,
                                         'started_at': e.started_at.isoformat(), 'status': e.status}
                                        for e in encounters]}

    if 'Receptionist' in roles or 'Nurse' in roles or roles.intersection({'Admin','Super Admin'}) or user.is_superuser:
        stmt = select(Appointment, Patient, User).join(Patient, Patient.id == Appointment.patient_id).join(
            Doctor, Doctor.id == Appointment.doctor_id).join(User, User.id == Doctor.user_id).where(
            Appointment.starts_at >= start, Appointment.starts_at < end,
            Appointment.deleted_at.is_(None))
        stmt = _tenant(stmt, Appointment, user)
        if 'Nurse' in roles and not roles.intersection({'Admin','Super Admin','Receptionist'}) and not user.is_superuser:
            nurse = await db.scalar(select(Nurse).where(Nurse.user_id == user.id, Nurse.deleted_at.is_(None)))
            if nurse:
                stmt = stmt.where(Doctor.department_id == nurse.department_id)
            else:
                stmt = stmt.where(Appointment.id == -1)
            stmt = stmt.where(Appointment.status.in_(['confirmed','checked_in']))
        rows = (await db.execute(stmt.order_by(Appointment.starts_at).limit(300))).all()
        return {**base, 'portal': 'admin' if (user.is_superuser or roles.intersection({'Admin','Super Admin'})) else 'reception' if 'Receptionist' in roles else 'nurse',
                'stats': {'today_appointments': len(rows),
                          'checked_in': sum(1 for a, _, _ in rows if a.status == 'checked_in'),
                          'waiting': sum(1 for a, _, _ in rows if a.status == 'confirmed'),
                          'completed': sum(1 for a, _, _ in rows if a.status == 'completed')},
                'appointments': [{'id': a.id, 'patient_id': p.id, 'patient_name': f'{p.first_name} {p.last_name}',
                                  'mrn': p.mrn, 'doctor_name': d.full_name, 'starts_at': a.starts_at.isoformat(),
                                  'status': a.status, 'reason': a.reason} for a, p, d in rows]}

    if 'Pharmacist' in roles:
        stmt = select(InventoryItem, Medication).outerjoin(Medication, Medication.id == InventoryItem.medication_id).where(
            InventoryItem.deleted_at.is_(None))
        stmt = _tenant(stmt, InventoryItem, user)
        stock = (await db.execute(stmt.order_by(InventoryItem.name))).all()
        low = [{'id': i.id, 'name': m.generic_name if m else i.name,
                'quantity': float(i.quantity_on_hand), 'reorder_level': float(i.reorder_level)}
               for i, m in stock if float(i.quantity_on_hand) <= float(i.reorder_level)]
        prescriptions = (await db.execute(select(Prescription).where(
            Prescription.status == 'active', Prescription.deleted_at.is_(None)
        ).order_by(Prescription.issued_at.asc()).limit(30))).scalars().all()
        if not user.is_superuser:
            prescriptions = [p for p in prescriptions if p.clinic_id == user.clinic_id]
        return {**base, 'portal': 'pharmacy', 'stats': {'inventory_items': len(stock), 'low_stock_items': len(low),
                                                        'active_prescriptions': len(prescriptions)},
                'low_stock': low[:20], 'active_prescriptions': [{'id': p.id, 'patient_id': p.patient_id,
                                                                  'issued_at': p.issued_at.isoformat()} for p in prescriptions]}

    if 'Lab Technician' in roles:
        stmt = select(LabOrder, LabOrderItem, LabTestCatalog).join(
            LabOrderItem, LabOrderItem.lab_order_id == LabOrder.id).join(
            LabTestCatalog, LabTestCatalog.id == LabOrderItem.test_id).where(
            LabOrderItem.status.in_(['pending','ordered']), LabOrder.deleted_at.is_(None))
        stmt = _tenant(stmt, LabOrder, user)
        rows = (await db.execute(stmt.order_by(LabOrder.id.desc()).limit(100))).all()
        return {**base, 'portal': 'lab', 'stats': {'pending_tests': len(rows)},
                'pending_tests': [{'lab_order_id': o.id, 'item_id': i.id, 'test': t.name,
                                   'priority': o.priority, 'status': i.status} for o, i, t in rows]}

    if 'Accountant' in roles:
        stmt = select(Invoice).where(Invoice.status.in_(['draft','unpaid','partial']), Invoice.deleted_at.is_(None))
        stmt = _tenant(stmt, Invoice, user)
        invoices = (await db.execute(stmt.order_by(Invoice.created_at.desc()).limit(100))).scalars().all()
        return {**base, 'portal': 'accounting',
                'stats': {'open_invoices': len(invoices), 'outstanding_amount': sum(float(x.total) for x in invoices)},
                'open_invoices': [{'id': x.id, 'invoice_number': x.invoice_number, 'patient_id': x.patient_id,
                                   'total': float(x.total), 'status': x.status} for x in invoices]}

    return {**base, 'portal': 'staff', 'stats': {}, 'message': 'No additional portal widgets are configured for this role yet.'}


@router.get('/patient-records', summary='Return only the signed-in patient’s own medical record')
async def patient_records(user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Patient' not in roles or roles.intersection({'Admin', 'Super Admin', 'Doctor', 'Nurse', 'Receptionist'}):
        from fastapi import HTTPException
        raise HTTPException(403, 'This endpoint is for patient portal accounts')
    patient = await db.scalar(select(Patient).where(
        Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
    if not patient:
        from fastapi import HTTPException
        raise HTTPException(404, 'Patient profile is not linked')

    allergy_rows = (await db.execute(select(PatientAllergy, AllergyCatalog).join(
        AllergyCatalog, AllergyCatalog.id == PatientAllergy.allergy_id).where(
        PatientAllergy.patient_id == patient.id))).all()
    history = (await db.execute(select(MedicalHistory).where(
        MedicalHistory.patient_id == patient.id, MedicalHistory.deleted_at.is_(None)
    ).order_by(MedicalHistory.recorded_on.desc()))).scalars().all()
    vaccinations = (await db.execute(select(Vaccination).where(
        Vaccination.patient_id == patient.id, Vaccination.deleted_at.is_(None)
    ).order_by(Vaccination.administered_on.desc()))).scalars().all()
    encounters = (await db.execute(select(Encounter).where(
        Encounter.patient_id == patient.id, Encounter.deleted_at.is_(None)
    ).order_by(Encounter.started_at.desc()).limit(50))).scalars().all()

    encounter_items = []
    for encounter in encounters:
        doctor = await db.scalar(select(Doctor).where(Doctor.id == encounter.doctor_id))
        doctor_user = await db.get(User, doctor.user_id) if doctor else None
        diagnosis_rows = (await db.execute(select(EncounterDiagnosis, DiagnosisICD10).join(
            DiagnosisICD10, DiagnosisICD10.id == EncounterDiagnosis.diagnosis_id).where(
            EncounterDiagnosis.encounter_id == encounter.id))).all()
        notes = (await db.execute(select(ClinicalNote).where(
            ClinicalNote.encounter_id == encounter.id, ClinicalNote.is_signed.is_(True),
            ClinicalNote.deleted_at.is_(None)).order_by(ClinicalNote.created_at.desc()))).scalars().all()
        discharge = await db.scalar(select(DischargeSummary).where(DischargeSummary.encounter_id == encounter.id))
        encounter_items.append({
            'id': encounter.id, 'date': encounter.started_at.isoformat(), 'status': encounter.status,
            'doctor_name': doctor_user.full_name if doctor_user else 'Clinic doctor',
            'chief_complaint': encounter.chief_complaint,
            'summary': encounter.clinical_summary or (discharge.summary if discharge else None),
            'follow_up_instructions': discharge.follow_up_instructions if discharge else None,
            'diagnoses': [{'code': d.code, 'description': d.description, 'is_primary': link.is_primary}
                          for link, d in diagnosis_rows],
            'signed_notes': [{'type': n.note_type, 'content': n.content, 'created_at': n.created_at.isoformat()}
                             for n in notes],
        })

    vitals = []
    if encounters:
        encounter_ids = [e.id for e in encounters]
        vital_rows = (await db.execute(select(VitalSign).where(
            VitalSign.encounter_id.in_(encounter_ids), VitalSign.deleted_at.is_(None)
        ).order_by(VitalSign.recorded_at.desc()).limit(50))).scalars().all()
        vitals = [{'encounter_id': v.encounter_id, 'recorded_at': v.recorded_at.isoformat(),
                   'temperature_c': v.temperature_c, 'heart_rate_bpm': v.heart_rate_bpm,
                   'respiratory_rate': v.respiratory_rate, 'systolic_bp': v.systolic_bp,
                   'diastolic_bp': v.diastolic_bp, 'spo2_pct': v.spo2_pct,
                   'weight_kg': v.weight_kg, 'height_cm': v.height_cm} for v in vital_rows]

    prescriptions = (await db.execute(select(Prescription).where(
        Prescription.patient_id == patient.id, Prescription.deleted_at.is_(None)
    ).order_by(Prescription.issued_at.desc()).limit(50))).scalars().all()
    prescription_items = []
    for prescription in prescriptions:
        lines = (await db.execute(select(PrescriptionItem).where(
            PrescriptionItem.prescription_id == prescription.id))).scalars().all()
        medicine_lines = []
        for line in lines:
            med = await db.get(Medication, line.medication_id)
            medicine_lines.append({'medicine': med.generic_name if med else 'Medication',
                                   'strength': med.strength if med else None, 'dose': line.dose,
                                   'frequency': line.frequency, 'duration_days': line.duration_days,
                                   'quantity': line.quantity, 'instructions': line.instructions})
        prescription_items.append({'id': prescription.id, 'issued_at': prescription.issued_at.isoformat(),
                                   'status': prescription.status, 'medicines': medicine_lines})

    lab_rows = (await db.execute(select(LabResult, LabOrderItem, LabTestCatalog, LabOrder).join(
        LabOrderItem, LabOrderItem.id == LabResult.lab_order_item_id).join(
        LabTestCatalog, LabTestCatalog.id == LabOrderItem.test_id).join(
        LabOrder, LabOrder.id == LabOrderItem.lab_order_id).join(
        Encounter, Encounter.id == LabOrder.encounter_id).where(
        Encounter.patient_id == patient.id, LabResult.verified_by_id.is_not(None),
        LabResult.deleted_at.is_(None)).order_by(LabResult.resulted_at.desc()).limit(100))).all()

    return {
        'patient': {'id': patient.id, 'mrn': patient.mrn, 'name': f'{patient.first_name} {patient.last_name}',
                    'date_of_birth': patient.date_of_birth.isoformat() if patient.date_of_birth else None,
                    'sex': patient.sex, 'blood_type': patient.blood_type},
        'allergies': [{'name': a.name, 'severity': link.severity, 'reaction': link.reaction}
                      for link, a in allergy_rows],
        'medical_history': [{'category': h.category, 'description': h.description,
                             'recorded_on': h.recorded_on.isoformat(), 'is_current': h.is_current}
                            for h in history],
        'vaccinations': [{'vaccine': v.vaccine_name, 'dose_number': v.dose_number,
                          'administered_on': v.administered_on.isoformat(),
                          'next_due_on': v.next_due_on.isoformat() if v.next_due_on else None}
                         for v in vaccinations],
        'encounters': encounter_items, 'vitals': vitals, 'prescriptions': prescription_items,
        'verified_lab_results': [{'test': test.name, 'result_value': result.result_value,
                                  'numeric_value': result.numeric_value, 'unit': result.unit,
                                  'reference_range': result.reference_range, 'flag': result.flag,
                                  'resulted_at': result.resulted_at.isoformat() if result.resulted_at else None}
                                 for result, item, test, order in lab_rows],
    }
