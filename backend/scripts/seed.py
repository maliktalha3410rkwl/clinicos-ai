"""Seed a compact, connected ClinicOS AI demo environment.

Default: idempotently ensure the compact demo data exists.
--reset-demo: remove only recognizable synthetic demo rows (CL-/DEMO- MRNs and
PMDC-DEMO doctor profiles), preserve platform/admin users and non-demo clinic
records, then rebuild the compact demo dataset.

Demo logins are intentionally simple and MUST be changed before deployment.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import and_, or_, select

from app.core.database import Base, SyncSessionLocal, sync_engine
from app.core.security import hash_password
from app.main import seed_minimal
from app.models import MODEL_REGISTRY

M = MODEL_REGISTRY

# Compact and predictable demo accounts for a classroom/product walkthrough.
CLINIC_STAFF = [
    ("clinicadmin", "clinicadmin@clinicos.example.com", "Clinic Administrator", "Admin", "ClinicDemo!2026"),
    ("nurse01", "nurse01@clinicos.example.com", "Hira Sheikh", "Nurse", "ClinicDemo!2026"),
    ("receptionist01", "receptionist01@clinicos.example.com", "Maryam Ahmed", "Receptionist", "ClinicDemo!2026"),
    ("pharmacist01", "pharmacist01@clinicos.example.com", "Bilal Hussain", "Pharmacist", "ClinicDemo!2026"),
    ("labtech01", "labtech01@clinicos.example.com", "Noor Malik", "Lab Technician", "ClinicDemo!2026"),
    ("accountant01", "accountant01@clinicos.example.com", "Usman Raza", "Accountant", "ClinicDemo!2026"),
]
DOCTORS = [
    ("doctor01", "doctor01@clinicos.example.com", "Dr Sara Malik", "PMDC-DEMO-0001", Decimal("1800.00"), 9),
    ("doctor02", "doctor02@clinicos.example.com", "Dr Ahmed Raza", "PMDC-DEMO-0002", Decimal("1500.00"), 7),
]
PATIENTS = [
    ("patient01", "patient01@clinicos.example.com", "Ayesha", "Khan", "DEMO-0001", date(1993, 4, 18), "female", "A+", "+923001110001"),
    ("patient02", "patient02@clinicos.example.com", "Hassan", "Iqbal", "DEMO-0002", date(1987, 9, 7), "male", "O+", "+923001110002"),
]


def _model(name: str):
    return M[name]


def _first(db, model_name: str, **filters):
    return db.query(_model(model_name)).filter_by(**filters).first()


def _get_or_create(db, model_name: str, lookup: dict, defaults: dict):
    """Create demo reference data once; never overwrite a user's later edits."""
    model = _model(model_name)
    row = db.query(model).filter_by(**lookup).one_or_none()
    if row is None:
        row = model(**lookup, **defaults)
        db.add(row)
        db.flush()
    return row


def _delete_ids(db, model_name: str, field: str, ids: list[int]) -> None:
    if ids:
        db.query(_model(model_name)).filter(getattr(_model(model_name), field).in_(ids)).delete(synchronize_session=False)


def _deactivate_legacy_accounts(db, clinic_id: int) -> None:
    """Keep historical user rows for audit FKs, but remove excess demo roles."""
    User, UserRole, Role, RefreshToken = (_model(x) for x in ("User", "UserRole", "Role", "RefreshToken"))
    legacy_doctor_role = db.query(Role).filter(Role.name == "Doctor").one()
    legacy_patient_role = db.query(Role).filter(Role.name == "Patient").one()
    for user in db.query(User).filter(User.clinic_id == clinic_id).all():
        username = (user.username or "").lower()
        role_to_remove = None
        if username.startswith("doctor") and username not in {"doctor01", "doctor02"}:
            role_to_remove = legacy_doctor_role
        elif username.startswith("patient") and username not in {"patient01", "patient02"}:
            role_to_remove = legacy_patient_role
        elif username == "nurse02":
            role_to_remove = db.query(Role).filter(Role.name == "Nurse").one()
        if role_to_remove:
            db.query(UserRole).filter(UserRole.user_id == user.id, UserRole.role_id == role_to_remove.id).delete(synchronize_session=False)
            db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
                {"revoked_at": datetime.utcnow()}, synchronize_session=False
            )
            user.is_active = False


def reset_synthetic_demo(db, clinic_id: int) -> None:
    """Remove only the known synthetic demo population and all its dependent records."""
    Patient, Doctor = _model("Patient"), _model("Doctor")
    demo_patients = db.query(Patient).filter(
        Patient.clinic_id == clinic_id,
        or_(Patient.mrn.like("CL-%"), Patient.mrn.like("DEMO-%")),
    ).all()
    demo_patient_ids = [x.id for x in demo_patients]
    demo_doctors = db.query(Doctor).filter(
        Doctor.clinic_id == clinic_id, Doctor.license_number.like("PMDC-DEMO-%")
    ).all()
    demo_doctor_ids = [x.id for x in demo_doctors]
    demo_doctor_user_ids = [x.user_id for x in demo_doctors]

    Appointment = _model("Appointment")
    appt_query = db.query(Appointment).filter(Appointment.clinic_id == clinic_id)
    if demo_patient_ids or demo_doctor_ids:
        appt_query = appt_query.filter(or_(
            Appointment.patient_id.in_(demo_patient_ids) if demo_patient_ids else False,
            Appointment.doctor_id.in_(demo_doctor_ids) if demo_doctor_ids else False,
            Appointment.source == "demo_seed",
        ))
    else:
        appt_query = appt_query.filter(Appointment.source == "demo_seed")
    demo_appointments = appt_query.all()
    appointment_ids = [x.id for x in demo_appointments]

    Encounter = _model("Encounter")
    enc_query = db.query(Encounter).filter(Encounter.clinic_id == clinic_id)
    predicates = []
    if demo_patient_ids: predicates.append(Encounter.patient_id.in_(demo_patient_ids))
    if demo_doctor_ids: predicates.append(Encounter.doctor_id.in_(demo_doctor_ids))
    if appointment_ids: predicates.append(Encounter.appointment_id.in_(appointment_ids))
    if predicates:
        enc_query = enc_query.filter(or_(*predicates))
    else:
        enc_query = enc_query.filter(Encounter.id == -1)
    encounters = enc_query.all()
    encounter_ids = [x.id for x in encounters]

    invoice_model = _model("Invoice")
    invoice_query = db.query(invoice_model).filter(invoice_model.clinic_id == clinic_id)
    invoice_predicates = []
    if demo_patient_ids: invoice_predicates.append(invoice_model.patient_id.in_(demo_patient_ids))
    if encounter_ids: invoice_predicates.append(invoice_model.encounter_id.in_(encounter_ids))
    invoice_ids = [x.id for x in invoice_query.filter(or_(*invoice_predicates)).all()] if invoice_predicates else []

    prescriptions = db.query(_model("Prescription")).filter(
        or_(*([_model("Prescription").patient_id.in_(demo_patient_ids)] if demo_patient_ids else []) +
            ([_model("Prescription").encounter_id.in_(encounter_ids)] if encounter_ids else []))
    ).all() if (demo_patient_ids or encounter_ids) else []
    prescription_ids = [x.id for x in prescriptions]

    lab_orders = db.query(_model("LabOrder")).filter(_model("LabOrder").encounter_id.in_(encounter_ids)).all() if encounter_ids else []
    lab_order_ids = [x.id for x in lab_orders]
    lab_item_ids = [x.id for x in db.query(_model("LabOrderItem")).filter(_model("LabOrderItem").lab_order_id.in_(lab_order_ids)).all()] if lab_order_ids else []

    admissions = db.query(_model("Admission")).filter(
        or_(*([_model("Admission").patient_id.in_(demo_patient_ids)] if demo_patient_ids else []) +
            ([_model("Admission").encounter_id.in_(encounter_ids)] if encounter_ids else []))
    ).all() if (demo_patient_ids or encounter_ids) else []
    admission_ids = [x.id for x in admissions]
    sale_ids = [x.id for x in db.query(_model("Sale")).filter(_model("Sale").invoice_id.in_(invoice_ids)).all()] if invoice_ids else []
    request_ids = [x.id for x in db.query(_model("MLPredictionRequest")).filter(_model("MLPredictionRequest").patient_id.in_(demo_patient_ids)).all()] if demo_patient_ids else []

    # Delete dependent clinical, laboratory, pharmacy and financial rows first.
    _delete_ids(db, "NoShowPrediction", "appointment_id", appointment_ids)
    _delete_ids(db, "ReadmissionPrediction", "admission_id", admission_ids)
    _delete_ids(db, "RiskAlert", "patient_id", demo_patient_ids)
    _delete_ids(db, "FeatureSnapshot", "request_id", request_ids)
    result_ids = [x.id for x in db.query(_model("MLPredictionResult")).filter(_model("MLPredictionResult").request_id.in_(request_ids)).all()] if request_ids else []
    _delete_ids(db, "MLPredictionResult", "request_id", request_ids)
    _delete_ids(db, "MLPredictionRequest", "id", request_ids)

    _delete_ids(db, "SaleItem", "sale_id", sale_ids)
    _delete_ids(db, "Sale", "id", sale_ids)
    _delete_ids(db, "Payment", "invoice_id", invoice_ids)
    _delete_ids(db, "InvoiceItem", "invoice_id", invoice_ids)
    _delete_ids(db, "InsuranceClaim", "invoice_id", invoice_ids)

    _delete_ids(db, "PrescriptionItem", "prescription_id", prescription_ids)
    _delete_ids(db, "Prescription", "id", prescription_ids)
    _delete_ids(db, "LabResult", "lab_order_item_id", lab_item_ids)
    _delete_ids(db, "LabOrderItem", "id", lab_item_ids)
    _delete_ids(db, "LabOrder", "id", lab_order_ids)

    for model_name, field in [
        ("VitalSign", "encounter_id"), ("TriageAssessment", "encounter_id"),
        ("DischargeSummary", "encounter_id"), ("ClinicalNote", "encounter_id"),
        ("ImagingOrder", "encounter_id"), ("Procedure", "encounter_id"),
        ("Referral", "encounter_id"), ("EncounterDiagnosis", "encounter_id"),
        ("Admission", "id"),
    ]:
        _delete_ids(db, model_name, field, admission_ids if model_name == "Admission" else encounter_ids)

    _delete_ids(db, "Invoice", "id", invoice_ids)
    _delete_ids(db, "AppointmentStatusHistory", "appointment_id", appointment_ids)
    _delete_ids(db, "AppointmentReminder", "appointment_id", appointment_ids)
    _delete_ids(db, "Waitlist", "patient_id", demo_patient_ids)
    _delete_ids(db, "Waitlist", "doctor_id", demo_doctor_ids)
    _delete_ids(db, "MedicalHistory", "patient_id", demo_patient_ids)
    _delete_ids(db, "Vaccination", "patient_id", demo_patient_ids)
    _delete_ids(db, "ConsentRecord", "patient_id", demo_patient_ids)
    _delete_ids(db, "PatientAllergy", "patient_id", demo_patient_ids)
    _delete_ids(db, "PatientAddress", "patient_id", demo_patient_ids)
    _delete_ids(db, "EmergencyContact", "patient_id", demo_patient_ids)
    _delete_ids(db, "InsurancePolicy", "patient_id", demo_patient_ids)
    _delete_ids(db, "Appointment", "id", appointment_ids)
    _delete_ids(db, "Encounter", "id", encounter_ids)
    _delete_ids(db, "Patient", "id", demo_patient_ids)

    _delete_ids(db, "DoctorSchedule", "doctor_id", demo_doctor_ids)
    _delete_ids(db, "DoctorLeave", "doctor_id", demo_doctor_ids)
    _delete_ids(db, "DoctorSpecialization", "doctor_id", demo_doctor_ids)
    if demo_doctor_user_ids:
        _delete_ids(db, "StaffProfile", "user_id", demo_doctor_user_ids)
    _delete_ids(db, "Doctor", "id", demo_doctor_ids)

    _deactivate_legacy_accounts(db, clinic_id)
    db.flush()


def _ensure_user(db, clinic_id: int, roles: dict, username: str, email: str,
                 full_name: str, role_name: str, password: str, reset_password: bool = False):
    User = _model("User")
    user = db.query(User).filter(User.username == username).one_or_none()
    if user is None:
        user = db.query(User).filter(User.email == email).one_or_none()
    if user is None:
        user = User(username=username, email=email, hashed_password=hash_password(password),
                    full_name=full_name, is_active=True, is_superuser=False, clinic_id=clinic_id)
        db.add(user)
        db.flush()
    else:
        user.username = username
        user.email = email
        user.full_name = full_name
        user.clinic_id = clinic_id
        user.is_active = True
        if reset_password:
            user.hashed_password = hash_password(password)
            db.query(_model("RefreshToken")).filter(
                _model("RefreshToken").user_id == user.id,
                _model("RefreshToken").revoked_at.is_(None),
            ).update({"revoked_at": datetime.utcnow()}, synchronize_session=False)
    role = roles[role_name]
    assignment = db.query(_model("UserRole")).filter_by(user_id=user.id, role_id=role.id).first()
    if assignment is None:
        db.add(_model("UserRole")(user_id=user.id, role_id=role.id, clinic_id=clinic_id))
    return user


def _ensure_appointment(db, *, clinic_id: int, patient, doctor, appointment_type, room,
                        starts_at: datetime, status: str, reason: str, receptionist_id: int):
    Appointment = _model("Appointment")
    row = db.query(Appointment).filter(
        Appointment.clinic_id == clinic_id, Appointment.patient_id == patient.id,
        Appointment.doctor_id == doctor.id, Appointment.starts_at == starts_at,
    ).one_or_none()
    if row is None:
        row = Appointment(patient_id=patient.id, doctor_id=doctor.id,
            appointment_type_id=appointment_type.id, room_id=room.id,
            starts_at=starts_at, ends_at=starts_at + timedelta(minutes=30),
            status=status, reason=reason, source="demo_seed", reminder_sent=False,
            no_show=False, created_by_id=receptionist_id, clinic_id=clinic_id)
        db.add(row)
        db.flush()
    # Do not reset workflow status on normal repeated seeds; only --reset-demo rebuilds it.
    history = db.query(_model("AppointmentStatusHistory")).filter_by(appointment_id=row.id, to_status=status).first()
    if history is None:
        previous = "scheduled" if status != "completed" else "checked_in"
        db.add(_model("AppointmentStatusHistory")(
            appointment_id=row.id, changed_by_id=receptionist_id,
            from_status=previous, to_status=status, note="Compact demo seed", changed_at=datetime.utcnow()))
    if starts_at.date() >= date.today():
        reminder = db.query(_model("AppointmentReminder")).filter_by(appointment_id=row.id, channel="sms").first()
        if reminder is None:
            db.add(_model("AppointmentReminder")(
                appointment_id=row.id, channel="sms", scheduled_at=starts_at - timedelta(hours=24),
                status="queued", provider_reference="DEMO-REMINDER"))
    return row


def seed_demo_data(reset_demo: bool = False) -> dict:
    Base.metadata.create_all(sync_engine)
    seed_minimal()
    db = SyncSessionLocal()
    try:
        Clinic = _model("Clinic")
        clinic = db.query(Clinic).filter(Clinic.slug == "demo-clinic").one()
        if reset_demo:
            reset_synthetic_demo(db, clinic.id)

        roles = {role.name: role for role in db.query(_model("Role")).all()}
        departments = db.query(_model("Department")).filter(_model("Department").name == "General Medicine").all()
        department = departments[0] if departments else db.query(_model("Department")).first()
        if department.clinic_id is None:
            department.clinic_id = clinic.id

        branch = _get_or_create(db, "Branch", {"clinic_id": clinic.id, "name": "Main Branch"},
            {"address": "Demo address, Lahore, Pakistan", "phone": "+924200000000", "is_active": True})
        appointment_type = _get_or_create(db, "AppointmentType", {"department_id": department.id, "name": "General Consultation"},
            {"duration_minutes": 30, "default_fee": Decimal("1500.00"), "description": "30-minute general consultation", "is_active": True, "clinic_id": clinic.id})
        room = _get_or_create(db, "RoomWard", {"department_id": department.id, "name": "Consultation Room 1"},
            {"room_type": "consultation", "capacity": 1, "is_available": True, "clinic_id": clinic.id})

        staff = {}
        for username, email, name, role_name, password in CLINIC_STAFF:
            staff[username] = _ensure_user(db, clinic.id, roles, username, email, name, role_name, password, reset_password=reset_demo)

        # A single nurse is enough to demonstrate the nursing portal.
        nurse_profile = _get_or_create(db, "Nurse", {"user_id": staff["nurse01"].id},
            {"department_id": department.id, "license_number": "DEMO-NURSE-0001", "shift": "day", "clinic_id": clinic.id})

        # Two doctors only, each with a working schedule for all normal weekdays.
        doctors = []
        for username, email, name, license_no, fee, years in DOCTORS:
            doctor_user = _ensure_user(db, clinic.id, roles, username, email, name, "Doctor", "DoctorDemo!2026", reset_password=reset_demo)
            doctor = _get_or_create(db, "Doctor", {"user_id": doctor_user.id},
                {"department_id": department.id, "license_number": license_no,
                 "consultation_fee": fee, "years_experience": years,
                 "is_accepting_patients": True, "clinic_id": clinic.id})
            # Normalize the two reserved demo doctor profiles after legacy seeds.
            doctor.department_id = department.id
            doctor.license_number = license_no
            doctor.consultation_fee = fee
            doctor.years_experience = years
            doctor.is_accepting_patients = True
            doctor.clinic_id = clinic.id
            doctors.append((doctor_user, doctor))
            for weekday in range(6):
                _get_or_create(db, "DoctorSchedule", {"doctor_id": doctor.id, "branch_id": branch.id, "weekday": weekday},
                    {"starts_at": time(9, 0), "ends_at": time(17, 0), "slot_minutes": 30,
                     "valid_from": date.today() - timedelta(days=90), "valid_to": None, "clinic_id": clinic.id})
            _get_or_create(db, "StaffProfile", {"user_id": doctor_user.id},
                {"clinic_id": clinic.id, "branch_id": branch.id, "employee_code": f"DOC-{doctor.id:03d}",
                 "employment_type": "full_time", "joined_on": date.today() - timedelta(days=365)})

        # Disable any legacy doctor/patient accounts beyond the two demo identities.
        _deactivate_legacy_accounts(db, clinic.id)

        # Two patients, each linked to exactly one patient portal login.
        patients = []
        for username, email, first, last, mrn, dob, sex, blood, phone in PATIENTS:
            patient_user = _ensure_user(db, clinic.id, roles, username, email, f"{first} {last}", "Patient", "PatientDemo!2026", reset_password=reset_demo)
            patient = _get_or_create(db, "Patient", {"mrn": mrn},
                {"first_name": first, "last_name": last, "date_of_birth": dob, "sex": sex,
                 "phone": phone, "email": email, "blood_type": blood, "preferred_language": "English",
                 "notes": "Synthetic demonstration record. Not a real patient.", "is_active": True,
                 "created_by_id": staff["receptionist01"].id, "portal_user_id": patient_user.id,
                 "clinic_id": clinic.id})
            patient.portal_user_id = patient_user.id
            patients.append((patient_user, patient))
            _get_or_create(db, "PatientAddress", {"patient_id": patient.id, "label": "Home"},
                {"line1": f"{100 + patient.id} Demo Street", "city": "Lahore", "province": "Punjab", "postal_code": "54000", "country": "Pakistan"})
            _get_or_create(db, "EmergencyContact", {"patient_id": patient.id, "name": f"{first}'s Emergency Contact"},
                {"relationship_label": "Family", "phone": "+923009990001", "email": None, "is_primary": True})

        # Working hours and one nurse staff profile.
        for weekday in range(6):
            _get_or_create(db, "WorkingHour", {"clinic_id": clinic.id, "branch_id": branch.id, "weekday": weekday},
                {"opens_at": time(9, 0), "closes_at": time(17, 0), "slot_minutes": 30, "is_closed": False})
        _get_or_create(db, "StaffProfile", {"user_id": staff["nurse01"].id},
            {"clinic_id": clinic.id, "branch_id": branch.id, "employee_code": "NUR-DEMO-001", "employment_type": "full_time", "joined_on": date.today() - timedelta(days=200)})
        for username in ("receptionist01", "pharmacist01", "labtech01", "accountant01", "clinicadmin"):
            _get_or_create(db, "StaffProfile", {"user_id": staff[username].id},
                {"clinic_id": clinic.id, "branch_id": branch.id, "employee_code": f"STAFF-{username.upper()}",
                 "employment_type": "full_time", "joined_on": date.today() - timedelta(days=120)})

        # Catalogue: two prescriptions, a few tests and medicines, plus one low-stock item.
        medication_specs = [
            ("Paracetamol", "Panadol Demo", "500 mg", "tablet", Decimal("25.00"), 8, 15),
            ("Cetirizine", "AllerClear Demo", "10 mg", "tablet", Decimal("20.00"), 90, 15),
            ("Omeprazole", "GastroCare Demo", "20 mg", "capsule", Decimal("45.00"), 65, 12),
            ("ORS", "Rehydrate Demo", "sachet", "sachet", Decimal("30.00"), 40, 10),
        ]
        medications = []
        for idx, (generic, brand, strength, form, price, qty, reorder) in enumerate(medication_specs, start=1):
            med = _get_or_create(db, "Medication", {"generic_name": generic, "strength": strength, "dosage_form": form},
                {"department_id": department.id, "brand_name": brand, "unit_price": price, "is_active": True, "clinic_id": clinic.id})
            medications.append(med)
            sku = f"CLINIC-DEMO-MED-{idx:03d}"
            inventory = _get_or_create(db, "InventoryItem", {"sku": sku},
                {"clinic_id": clinic.id, "medication_id": med.id, "supplier_id": None,
                 "name": f"{brand} {generic}", "quantity_on_hand": qty, "reorder_level": reorder,
                 "unit_cost": price * Decimal("0.55"), "expiry_date": date.today() + timedelta(days=420)})
        supplier = _get_or_create(db, "Supplier", {"clinic_id": clinic.id, "name": "Demo Medical Supplies"},
            {"contact_name": "Demo Supplier Contact", "phone": "+924200000010", "email": "supplier@clinicos.example.com",
             "address": "Lahore, Pakistan", "is_active": True})

        lab_specs = [
            ("Complete Blood Count", "CBC", "panel", Decimal("1200.00")),
            ("Blood Glucose", "GLU", "mg/dL", Decimal("500.00")),
        ]
        lab_tests = []
        for name, code, unit, price in lab_specs:
            test = _get_or_create(db, "LabTestCatalog", {"code": code},
                {"department_id": department.id, "name": name, "unit": unit,
                 "reference_range": "Use the laboratory's validated reference interval", "price": price,
                 "clinic_id": clinic.id})
            lab_tests.append(test)

        # Patient history, allergies and vaccination data make the patient portal meaningful.
        allergy = _get_or_create(db, "AllergyCatalog", {"name": "Pollen"},
            {"code": "DEMO-POLLEN", "category": "environmental", "created_by_id": staff["clinicadmin"].id})
        for idx, (_, patient) in enumerate(patients):
            if idx == 0:
                _get_or_create(db, "PatientAllergy", {"patient_id": patient.id, "allergy_id": allergy.id},
                    {"severity": "mild", "reaction": "Seasonal sneezing", "verified_at": datetime.utcnow()})
                _get_or_create(db, "MedicalHistory", {"patient_id": patient.id, "category": "General"},
                    {"recorded_by_id": doctors[0][0].id, "description": "Synthetic demo history: seasonal allergic rhinitis.",
                     "recorded_on": date.today() - timedelta(days=180), "is_current": True})
            else:
                _get_or_create(db, "MedicalHistory", {"patient_id": patient.id, "category": "General"},
                    {"recorded_by_id": doctors[1][0].id, "description": "Synthetic demo history: routine annual health review.",
                     "recorded_on": date.today() - timedelta(days=120), "is_current": True})
            _get_or_create(db, "Vaccination", {"patient_id": patient.id, "vaccine_name": "Influenza"},
                {"dose_number": 1, "administered_on": date.today() - timedelta(days=60),
                 "next_due_on": date.today() + timedelta(days=305), "administered_by_id": staff["nurse01"].id})
            _get_or_create(db, "ConsentRecord", {"patient_id": patient.id, "consent_type": "treatment"},
                {"version": "1.0", "granted": True, "signed_at": datetime.utcnow() - timedelta(days=30), "revoked_at": None, "document_path": None})

        # Ensure a predictable pair of same-day queues, two upcoming visits and two completed visits.
        today = date.today()
        base_today = datetime.combine(today, time(10, 0))
        appt_rows = []
        appt_rows.append(_ensure_appointment(db, clinic_id=clinic.id, patient=patients[0][1], doctor=doctors[0][1],
            appointment_type=appointment_type, room=room, starts_at=base_today, status="checked_in",
            reason="Follow-up consultation", receptionist_id=staff["receptionist01"].id))
        appt_rows.append(_ensure_appointment(db, clinic_id=clinic.id, patient=patients[1][1], doctor=doctors[1][1],
            appointment_type=appointment_type, room=room, starts_at=base_today + timedelta(hours=1), status="confirmed",
            reason="General health check", receptionist_id=staff["receptionist01"].id))
        appt_rows.append(_ensure_appointment(db, clinic_id=clinic.id, patient=patients[0][1], doctor=doctors[1][1],
            appointment_type=appointment_type, room=room, starts_at=datetime.combine(today + timedelta(days=1), time(10, 0)),
            status="scheduled", reason="Follow-up appointment", receptionist_id=staff["receptionist01"].id))
        appt_rows.append(_ensure_appointment(db, clinic_id=clinic.id, patient=patients[1][1], doctor=doctors[0][1],
            appointment_type=appointment_type, room=room, starts_at=datetime.combine(today + timedelta(days=2), time(11, 0)),
            status="confirmed", reason="Routine review", receptionist_id=staff["receptionist01"].id))
        appt_rows.append(_ensure_appointment(db, clinic_id=clinic.id, patient=patients[0][1], doctor=doctors[0][1],
            appointment_type=appointment_type, room=room, starts_at=datetime.combine(today - timedelta(days=2), time(10, 0)),
            status="completed", reason="Completed consultation", receptionist_id=staff["receptionist01"].id))
        appt_rows.append(_ensure_appointment(db, clinic_id=clinic.id, patient=patients[1][1], doctor=doctors[1][1],
            appointment_type=appointment_type, room=room, starts_at=datetime.combine(today - timedelta(days=1), time(11, 0)),
            status="completed", reason="Completed health review", receptionist_id=staff["receptionist01"].id))

        # A diagnosis catalogue item for the clinical notes.
        diagnosis = _get_or_create(db, "DiagnosisICD10", {"code": "J30.9"},
            {"department_id": department.id, "description": "Allergic rhinitis, unspecified", "is_billable": True, "clinic_id": clinic.id})

        encounters = []
        for index in (0, 1, 4, 5):
            appt = appt_rows[index]
            encounter = _get_or_create(db, "Encounter", {"appointment_id": appt.id},
                {"patient_id": appt.patient_id, "doctor_id": appt.doctor_id,
                 "started_at": appt.starts_at, "ended_at": None if index == 0 else appt.ends_at,
                 "status": "open" if index == 0 else "completed",
                 "chief_complaint": "Seasonal allergy symptoms" if appt.patient_id == patients[0][1].id else "Routine health review",
                 "clinical_summary": None if index == 0 else "Patient assessed; stable observations; follow the treatment plan.",
                 "clinic_id": clinic.id})
            encounters.append(encounter)
            doctor_user = doctors[0][0] if appt.doctor_id == doctors[0][1].id else doctors[1][0]
            _get_or_create(db, "VitalSign", {"encounter_id": encounter.id},
                {"recorded_by_id": staff["nurse01"].id, "recorded_at": appt.starts_at,
                 "temperature_c": 36.8, "heart_rate_bpm": 78 if appt.patient_id == patients[0][1].id else 74,
                 "respiratory_rate": 16, "systolic_bp": 118 if appt.patient_id == patients[0][1].id else 122,
                 "diastolic_bp": 76, "spo2_pct": 98.0, "weight_kg": 64.5 if appt.patient_id == patients[0][1].id else 72.0,
                 "height_cm": 165 if appt.patient_id == patients[0][1].id else 174})
            if index in (0, 4):
                _get_or_create(db, "TriageAssessment", {"encounter_id": encounter.id},
                    {"nurse_id": nurse_profile.id, "acuity": "low", "symptoms": "Mild symptoms; stable on assessment.",
                     "pain_score": 1, "notes": "Synthetic nursing assessment.", "assessed_at": appt.starts_at})
            note_text = "Demo clinical note: symptoms reviewed; patient stable; hydration and follow-up advice provided."
            _get_or_create(db, "ClinicalNote", {"encounter_id": encounter.id, "note_type": "progress"},
                {"author_user_id": doctor_user.id, "content": note_text, "is_signed": index != 0,
                 "signed_at": appt.ends_at if index != 0 else None, "clinic_id": clinic.id})
            _get_or_create(db, "EncounterDiagnosis", {"encounter_id": encounter.id, "diagnosis_id": diagnosis.id},
                {"is_primary": True, "notes": "Demo diagnosis for walkthrough"})
            if index != 0:
                _get_or_create(db, "DischargeSummary", {"encounter_id": encounter.id},
                    {"prepared_by_id": doctor_user.id,
                     "summary": "Consultation completed. No urgent concerns identified in this synthetic demo.",
                     "follow_up_instructions": "Follow the prescribed plan and attend the scheduled follow-up if symptoms persist.",
                     "discharged_at": appt.ends_at})

        # Prescriptions: visible to both patient portals and pharmacist dispensing queue.
        for idx, (patient_user, patient) in enumerate(patients):
            encounter = next(e for e in encounters if e.patient_id == patient.id and e.status == "completed")
            doctor = doctors[idx][1]
            prescription = _get_or_create(db, "Prescription", {"encounter_id": encounter.id},
                {"patient_id": patient.id, "doctor_id": doctor.id, "status": "active",
                 "issued_at": encounter.started_at + timedelta(minutes=20),
                 "notes": "Synthetic demo prescription. Follow clinician instructions.", "clinic_id": clinic.id})
            med = medications[0] if idx == 0 else medications[1]
            _get_or_create(db, "PrescriptionItem", {"prescription_id": prescription.id, "medication_id": med.id},
                {"dose": "1 tablet", "route": "oral", "frequency": "Twice daily after food",
                 "duration_days": 3, "quantity": 4 if idx == 0 else 6,
                 "instructions": "Demo only; not a real prescription."})

        # One completed/verified lab result and one pending lab item for the Lab Technician portal.
        for idx, patient in enumerate([patients[0][1], patients[1][1]]):
            encounter = next(e for e in encounters if e.patient_id == patient.id and e.status == "completed")
            lab_order = _get_or_create(db, "LabOrder", {"encounter_id": encounter.id},
                {"ordered_by_id": doctors[idx][0].id, "priority": "routine" if idx == 0 else "urgent",
                 "status": "completed" if idx == 0 else "ordered", "notes": "Synthetic demo laboratory order.", "clinic_id": clinic.id})
            item = _get_or_create(db, "LabOrderItem", {"lab_order_id": lab_order.id, "test_id": lab_tests[idx].id},
                {"status": "completed" if idx == 0 else "pending"})
            if idx == 0:
                _get_or_create(db, "LabResult", {"lab_order_item_id": item.id},
                    {"result_value": "Within reference interval", "numeric_value": 5.4, "unit": "10^9/L",
                     "reference_range": "4.0–11.0", "flag": "normal", "verified_by_id": staff["labtech01"].id,
                     "resulted_at": datetime.utcnow() - timedelta(hours=5), "comments": "Verified synthetic demonstration result."})

        # Two consultation invoices: one partial, one outstanding, plus a paid pharmacy sale.
        consultation_invoices = []
        invoice_specs = [
            (patients[0][1], encounters[2], "DEMO-CONSULT-0001", Decimal("1800.00"), "partial"),
            (patients[1][1], encounters[3], "DEMO-CONSULT-0002", Decimal("1500.00"), "partial"),
        ]
        for patient, encounter, number, total, status in invoice_specs:
            invoice = _get_or_create(db, "Invoice", {"invoice_number": number},
                {"patient_id": patient.id, "encounter_id": encounter.id, "subtotal": total,
                 "tax": Decimal("0.00"), "discount": Decimal("0.00"), "total": total,
                 "status": status, "due_at": datetime.utcnow() + timedelta(days=7), "clinic_id": clinic.id})
            _get_or_create(db, "InvoiceItem", {"invoice_id": invoice.id, "description": "General consultation"},
                {"quantity": 1, "unit_price": total, "line_total": total})
            consultation_invoices.append(invoice)
        partial = consultation_invoices[0]
        if not db.query(_model("Payment")).filter_by(invoice_id=partial.id, reference="DEMO-CASH-CONSULT-001").first():
            db.add(_model("Payment")(invoice_id=partial.id, amount=Decimal("1000.00"), method="cash",
                reference="DEMO-CASH-CONSULT-001", status="posted", paid_at=datetime.utcnow() - timedelta(hours=2), clinic_id=clinic.id))

        second_consultation = consultation_invoices[1]
        if not db.query(_model("Payment")).filter_by(invoice_id=second_consultation.id, reference="DEMO-CASH-CONSULT-002").first():
            db.add(_model("Payment")(invoice_id=second_consultation.id, amount=Decimal("750.00"), method="cash",
                reference="DEMO-CASH-CONSULT-002", status="posted", paid_at=datetime.utcnow() - timedelta(minutes=90), clinic_id=clinic.id))

        pharmacy_invoice = _get_or_create(db, "Invoice", {"invoice_number": "DEMO-PHARMACY-0001"},
            {"patient_id": patients[1][1].id, "encounter_id": None, "subtotal": Decimal("50.00"),
             "tax": Decimal("0.00"), "discount": Decimal("0.00"), "total": Decimal("50.00"),
             "status": "paid", "due_at": None, "clinic_id": clinic.id})
        _get_or_create(db, "InvoiceItem", {"invoice_id": pharmacy_invoice.id, "description": "Paracetamol 500 mg (2 tablets)"},
            {"quantity": 2, "unit_price": Decimal("25.00"), "line_total": Decimal("50.00")})
        if not db.query(_model("Payment")).filter_by(invoice_id=pharmacy_invoice.id, reference="DEMO-POS-CASH-001").first():
            db.add(_model("Payment")(invoice_id=pharmacy_invoice.id, amount=Decimal("50.00"), method="cash",
                reference="DEMO-POS-CASH-001", status="posted", paid_at=datetime.utcnow() - timedelta(hours=1), clinic_id=clinic.id))
        sale = _get_or_create(db, "Sale", {"sale_number": "DEMO-SALE-0001"},
            {"invoice_id": pharmacy_invoice.id, "patient_id": patients[1][1].id,
             "cashier_user_id": staff["pharmacist01"].id, "subtotal": Decimal("50.00"),
             "tax": Decimal("0.00"), "discount": Decimal("0.00"), "total": Decimal("50.00"),
             "change_due": Decimal("0.00"), "payment_status": "paid", "clinic_id": clinic.id})
        _get_or_create(db, "SaleItem", {"sale_id": sale.id, "inventory_item_id": db.query(_model("InventoryItem")).filter_by(sku="CLINIC-DEMO-MED-001").one().id},
            {"medication_id": medications[0].id, "description": "Paracetamol 500 mg", "quantity": 2,
             "unit_price": Decimal("25.00"), "discount": Decimal("0.00"), "tax": Decimal("0.00"), "line_total": Decimal("50.00")})

        # Low-stock indicator and a movement log make the pharmacy workspace demonstrable.
        low_stock = db.query(_model("InventoryItem")).filter_by(sku="CLINIC-DEMO-MED-001").one()
        if not db.query(_model("StockMovement")).filter_by(inventory_item_id=low_stock.id, reference="DEMO-OPENING-STOCK").first():
            db.add(_model("StockMovement")(inventory_item_id=low_stock.id, user_id=staff["pharmacist01"].id,
                movement_type="purchase", quantity=10, reference="DEMO-OPENING-STOCK", notes="Synthetic demo opening stock", moved_at=datetime.utcnow() - timedelta(hours=3)))
        if not db.query(_model("StockMovement")).filter_by(inventory_item_id=low_stock.id, reference="DEMO-POS-SALE-001").first():
            db.add(_model("StockMovement")(inventory_item_id=low_stock.id, user_id=staff["pharmacist01"].id,
                movement_type="sale", quantity=2, reference="DEMO-POS-SALE-001", notes="Two demo tablets sold through POS", moved_at=datetime.utcnow() - timedelta(hours=1)))

        # Reception/portal notifications and an audited seed activity feed.
        for patient_user, patient in patients:
            _get_or_create(db, "Notification", {"clinic_id": clinic.id, "user_id": patient_user.id, "subject": "Welcome to ClinicOS Patient Portal"},
                {"patient_id": patient.id, "channel": "in_app", "body": "Your synthetic demo profile is ready. Review visits, prescriptions and bills here.", "status": "sent", "sent_at": datetime.utcnow(), "read_at": None})
        for username, subject, body in [
            ("receptionist01", "Demo appointments ready", "Two patients have appointments in today's queue."),
            ("pharmacist01", "Low stock attention", "Paracetamol demo stock is below its reorder level."),
            ("labtech01", "Pending laboratory test", "A Blood Glucose demo order is awaiting result entry."),
        ]:
            _get_or_create(db, "Notification", {"clinic_id": clinic.id, "user_id": staff[username].id, "subject": subject},
                {"patient_id": None, "channel": "in_app", "body": body, "status": "sent", "sent_at": datetime.utcnow(), "read_at": None})

        AuditLog = _model("AuditLog")
        if not db.query(AuditLog).filter_by(table_name="demo_seed", record_id="compact-v1", action="demo_seeded").first():
            db.add(AuditLog(user_id=staff["clinicadmin"].id, action="demo_seeded", table_name="demo_seed",
                record_id="compact-v1", ip_address="127.0.0.1", user_agent="ClinicOS demo seed",
                before_json=None, after_json={"doctors": 2, "patients": 2, "appointments": 6,
                "portals": ["admin", "doctor", "nurse", "reception", "pharmacy", "lab", "accounting", "patient"]}))

        db.commit()
        summary = {
            "clinic": clinic.name,
            "demo_doctors": db.query(_model("Doctor")).filter(_model("Doctor").clinic_id == clinic.id,
                                                                 _model("Doctor").license_number.like("PMDC-DEMO-%")).count(),
            "demo_patients": db.query(_model("Patient")).filter(_model("Patient").clinic_id == clinic.id,
                                                                   _model("Patient").mrn.like("DEMO-%")).count(),
            "today_appointments": db.query(_model("Appointment")).filter(_model("Appointment").clinic_id == clinic.id,
                _model("Appointment").starts_at >= datetime.combine(date.today(), time.min),
                _model("Appointment").starts_at < datetime.combine(date.today() + timedelta(days=1), time.min)).count(),
            "demo_accounts": ["clinicadmin", "doctor01", "doctor02", "nurse01", "receptionist01", "pharmacist01", "labtech01", "accountant01", "patient01", "patient02"],
        }
        print("Compact demo data is ready:")
        for key, value in summary.items():
            print(f"  {key}: {value}")
        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed ClinicOS AI with a compact, role-complete demo dataset.")
    parser.add_argument("--reset-demo", action="store_true",
        help="Remove recognizable synthetic demo patients/doctors and dependent demo records, then rebuild the compact demo.")
    args = parser.parse_args()
    seed_demo_data(reset_demo=args.reset_demo)
