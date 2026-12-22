# ClinicOS AI — Demo Presentation Guide

This guide is for a classroom or project-evaluation walkthrough. All records created by the demo seed are synthetic and must not be used for real clinical care.

## Before the presentation

1. Start the application with `START_CLINICOS_FAST.bat` (after completing the one-time setup).
2. Open `http://localhost:5173` and confirm the dashboard loads.
3. Keep the backend and frontend terminal windows open.
4. Use the accounts below. Sign out between roles; each role has a different portal and permissions.
5. For a clean demonstration, use the demo reset script only on a development database after making a backup.

## Demo accounts

| Portal / role | Username | Password | What to show |
|---|---|---|---|
| Clinic Admin | `clinicadmin` | `ClinicDemo!2026` | Overview, staff access, audit activity, clinic records |
| Doctor 1 | `doctor01` | `DoctorDemo!2026` | Dr Sara Malik's schedule, today's patients, clinical workspace |
| Doctor 2 | `doctor02` | `DoctorDemo!2026` | Dr Ahmed Raza's schedule and own appointment list |
| Receptionist | `receptionist01` | `ClinicDemo!2026` | Patient directory, doctor availability, booking and check-in queue |
| Nurse | `nurse01` | `ClinicDemo!2026` | Department queue, triage and vital-sign workflow |
| Lab Technician | `labtech01` | `ClinicDemo!2026` | Pending Blood Glucose order, result entry and verification |
| Pharmacist | `pharmacist01` | `ClinicDemo!2026` | Prescriptions, medicine inventory, low-stock alert, checkout and receipt |
| Accountant | `accountant01` | `ClinicDemo!2026` | Open consultation invoices, payment ledger and revenue reports |
| Patient 1 | `patient01` | `PatientDemo!2026` | Ayesha Khan's own appointments, records, prescription, lab report and bills |
| Patient 2 | `patient02` | `PatientDemo!2026` | Hassan Iqbal's own records and separate patient portal |

The platform Super Admin account is configured by `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in the root `.env`. It is separate from the clinic-level `clinicadmin` account.

## Recommended 8–10 minute walkthrough

### 1. Admin overview (1 minute)

Sign in as `clinicadmin`. Show the admin overview, the patient and doctor totals, today's appointment counts, low-stock alert, outstanding invoices, recent activity and the Data Management / Access Control sections. Explain that the compact seed intentionally contains exactly two demo doctor profiles and two demo patient records.

### 2. Reception and appointment booking (1 minute)

Sign out and sign in as `receptionist01`. Open Patients and Appointments. Show the two patient profiles and the two doctors. Open doctor availability and explain how a receptionist can choose a doctor and an available slot. Show today's appointment queue and the check-in workflow. The seeded data includes one checked-in visit and one confirmed visit for demonstration.

### 3. Nursing handoff (45 seconds)

Sign in as `nurse01`. Show the department queue and the patient waiting for clinical review. Open the assigned visit and demonstrate the nurse's vitals / triage workflow. Explain that nursing permissions do not include doctor-only prescribing or visit completion.

### 4. Doctor consultation (1–1.5 minutes)

Sign in as `doctor01`. Show Dr Sara Malik's own availability and appointment list. Open Ayesha Khan's checked-in encounter. Show the saved vital signs, clinical note, diagnosis and prescription. Explain that `doctor02` sees Dr Ahmed Raza's schedule and assigned patients instead of Dr Sara Malik's private worklist.

### 5. Laboratory (45 seconds)

Sign in as `labtech01`. Show the pending Blood Glucose order. Demonstrate entering a result and the result verification step. Ayesha's CBC result is already verified in the seeded data and can be shown from her patient record.

### 6. Pharmacy and checkout (1–1.5 minutes)

Sign in as `pharmacist01`. Show the active prescription queue, medicine catalogue and Paracetamol low-stock warning. Show the existing demo sale and printable receipt. For a live checkout demonstration, add an in-stock medicine, choose a quantity, review subtotal/discount/tax/total, select Cash, enter the amount received, and show the change due and receipt. Avoid dispensing the same seeded prescription twice.

### 7. Accounts and payments (45 seconds)

Sign in as `accountant01`. Show the partially paid consultation invoices, payment history and daily / doctor revenue reports. Explain the difference between an invoice balance and a posted payment.

### 8. Patient self-service (1 minute)

Sign in as `patient01`. Show Ayesha Khan's personal appointment list, encounter history, prescription, verified CBC result, invoice and payment history. Sign out and repeat with `patient02` to demonstrate that Hassan Iqbal sees a separate account and record. The patient API scopes records to the authenticated patient's linked record; the frontend hiding a menu item is not the security boundary.

### 9. Close with security and ML (30–45 seconds)

Return to `clinicadmin`. Show role-based access, audit history and the risk prediction interface. State clearly that ML output is decision support only, trained on synthetic data here, and is not a diagnosis or independently validated clinical advice.

## What to say about payments

The current demo supports a cash payment implementation and records other methods as payment-ledger entries / pending references. It does not charge a real card, JazzCash or Easypaisa wallet. Do not describe a ledger entry as a real external payment capture.

## Resetting demo data

For an existing development database that still contains the previous 20-doctor / 500-patient sample set:

1. Stop both servers.
2. Back up `backend\clinicos.db` (or whichever SQLite file is configured in `.env`).
3. Double-click `RESET_DEMO_DATA.bat`, or run from the project root:

   ```powershell
   cd backend
   ..\.venv\Scripts\python.exe -m alembic upgrade head
   ..\.venv\Scripts\python.exe scripts\seed.py --reset-demo
   ```

4. The script removes recognized synthetic demo rows (legacy `CL-` / `DEMO-` MRNs, `PMDC-DEMO-` doctor profiles and linked seeded records) and deactivates excess demo doctor/patient accounts rather than deleting account rows referenced by audit history. Review the backup and the script before using it on any database containing non-demo data.
5. Start the app again with `START_CLINICOS_FAST.bat`.

For a first-time fresh database, run `python scripts\seed.py` without `--reset-demo`. Ordinary seeding is intended to be idempotent and does not reset workflow statuses, stock quantities or existing passwords.

## Presentation tips

- Use a desktop browser at 100% zoom and a window at least 1366 px wide.
- Keep the demo sequence above; do not waste time switching between every admin resource.
- Have each role's username/password available in a private note.
- Use the synthetic Ayesha / Hassan profiles only. Avoid entering real patient names or health data.
- Change all demo passwords and rotate secrets before any deployment beyond a local demo.
