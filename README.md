# ClinicOS AI

**Smart Clinic Management & Patient No-Show / Readmission Predictor**

ClinicOS AI is a multi-tenant clinic-operations SaaS foundation built around FastAPI, SQLAlchemy 2.0, Pydantic v2, PostgreSQL/SQLite, a React + Vite frontend, metadata-driven administration, audit records, and scikit-learn risk models. Demo data and trained development models are synthetic. Clinical risk outputs are **decision support only, not a diagnosis**.

> **Delivery status:** The backend phases have been implemented and tested in this environment. The React application and deployment assets are included. Frontend source smoke tests pass, but a full Vite production build and a Docker deployment could not be executed here because the sandbox package registry/network is unavailable. This repository is a substantial, test-backed MVP foundation; it is not a claim of HIPAA/GDPR certification or a substitute for a clinical safety, privacy, penetration, load, and operational readiness review.

## Highlights

- **80 connected application tables:** all 42 required core tables plus tenancy, permissions, scheduling, clinical, inventory, messaging, consent, prediction, and pharmacy sales extensions. A clean database has 81 tables including Alembic’s version-tracking table. Every mapped table has an FK and SQLAlchemy relationship mapping; the schema test checks the relationship rule.
- **Authentication and access:** OAuth2 password flow, signed JWT access and refresh tokens, refresh rotation/revocation, bcrypt through `passlib[bcrypt]`, login throttling, account lockout, clinic-scoped role grants, and audited admin impersonation.
- **Clinic workflow:** patient directory and self-scoped patient portal, doctor availability/leave-aware appointment booking, appointment state history, check-in, clinical encounters, vital signs, clinical notes, prescriptions, laboratory orders/results/verification, discharge summaries, pharmacy dispensing and point-of-sale checkout, inventory stock movements, invoices, payment ledger, and printable receipts.
- **Admin console:** operational overview with clinic KPIs and recent activity; Data management resource workbench with a searchable category library, live page counters, row-click and eye-click record drawer, keyboard/backdrop/Escape close, grouped record details, validated CRUD, soft delete/restore, confirmed permanent delete, bulk actions and CSV export; Access control with role profile cards, account/permission counts, category-grouped permission accordions, group-level enable/clear actions, high-impact delete styling, searchable expandable user-role assignments and audited deactivate/reactivate; before/after audit viewer, password reset, force logout and audited impersonation. Sidebar navigation scrolls independently on short screens; icons have fixed widths so labels cannot collide. Sign out is visible in the top bar and sidebar.
- **ML risk services:** no-show and readmission models, training metrics, single/batch inference, feature snapshots, prediction persistence, risk alerts, feature-importance explanations, and queued high-risk reminder records.
- **Frontend:** React/TypeScript, Vite, Tailwind, React Router, TanStack Query, Recharts, React Hook Form, Zod, responsive navigation, light/dark mode, role-gated routes, role-aware dashboards, patient/appointment/clinical/diagnostics/pharmacy/billing workspaces, printable visit summaries and receipts, and an admin console.
- **Operations:** Alembic baseline migration, deterministic synthetic seed script, environment template, backup script, Docker Compose, Makefile, GitHub Actions CI, health endpoint, and Postman collection.

## Architecture

```mermaid
flowchart TB
  Browser[React + Vite + TypeScript] -->|HTTPS / Bearer JWT| API[FastAPI /api/v1]
  API --> Auth[Auth + RBAC + Tenant Scope]
  API --> Services[Scheduling / Audit / Billing / Notifications]
  API --> ML[scikit-learn Prediction Service]
  Auth --> DB[(PostgreSQL / SQLite)]
  Services --> DB
  ML --> Artifacts[(joblib model artifacts)]
  ML --> DB
  API --> Providers[Optional Email / SMS HTTP Adapters]
  Admin[Metadata-driven Admin Console] --> API
```

## Project tree

```text
backend/
  app/
    core/       config, database, security, dependency injection
    models/     80 related SQLAlchemy models and registry
    schemas/    hand-authored domain schemas + generated resource schemas
    routers/    auth, patients, scheduling, facility, clinical, diagnostics,
                pharmacy, billing, ML, administration, impersonation
    services/   audit, appointments, billing, notifications, privacy
    ml/         training and sync inference
  alembic/      migration environment + initial schema revision
  scripts/      synthetic demo seed and backup
  tests/        FastAPI TestClient suite
frontend/
  src/          React application, role-gated routes, pages and components
postman/        ClinicOS_AI.postman_collection.json
.github/        GitHub Actions workflow
```

## Database schema overview (80 application tables)

The 42 required core tables are present, with related tables added for permissions, clinics, subscription plans, branches, schedules, clinical notes, inventory, consent, notifications, and prediction history.

| Domain | Tables |
|---|---|
| Identity & access | `users`, `roles`, `user_roles`, `refresh_tokens`, `audit_logs`, `permissions`, `role_permissions`, `password_reset_tokens`, `login_history`, `impersonation_sessions` |
| Tenancy & setup | `clinics`, `branches`, `subscription_plans`, `clinic_subscriptions`, `working_hours`, `holidays`, `system_settings`, `fee_schedules` |
| Patients | `patients`, `patient_addresses`, `emergency_contacts`, `allergies_catalog`, `patient_allergies`, `insurance_policies`, `insurance_providers`, `medical_history`, `vaccinations`, `consent_records` |
| Staff & facility | `departments`, `specializations`, `doctors`, `doctor_specializations`, `nurses`, `rooms_wards`, `staff_profiles`, `doctor_schedules`, `doctor_leaves` |
| Scheduling & encounters | `appointment_types`, `appointments`, `appointment_status_history`, `appointment_reminders`, `encounters`, `vital_signs`, `triage_assessments`, `discharge_summaries`, `waitlist`, `clinical_notes`, `procedures`, `referrals`, `admissions`, `encounter_diagnoses` |
| Diagnostics | `lab_test_catalog`, `lab_orders`, `lab_order_items`, `lab_results`, `imaging_orders`, `diagnoses_icd10` |
| Pharmacy & billing | `medications`, `prescriptions`, `prescription_items`, `invoices`, `invoice_items`, `payments`, `insurance_claims`, `inventory_items`, `stock_movements`, `suppliers`, `sales`, `sale_items` |
| Communications | `notifications`, `notification_templates`, `messages` |
| ML & risk | `ml_models`, `ml_model_versions`, `ml_prediction_requests`, `ml_prediction_results`, `feature_snapshots`, `risk_alerts`, `no_show_predictions`, `readmission_predictions` |

All records are assigned a `clinic_id` column (the root `clinics` table is the tenant root) and a soft-delete timestamp. Domain relationships use foreign keys and SQLAlchemy `relationship()` mappings. Unique, check and lookup indexes are defined alongside model declarations. The initial Alembic revision creates the baseline from `Base.metadata`; follow-up schema changes should be normal, explicit Alembic revisions.

## Local development setup

Requirements: Python 3.12+, Node.js 20+, npm 10+, and optionally Docker Desktop.

### 1. Configure the environment

From the repository root:

```bash
cp .env.example .env
```

The template defaults to a production-safe configuration and intentionally leaves database/encryption secrets blank. For local development, change `ENVIRONMENT=development` and keep the SQLite URLs. Generate an application secret and a Fernet key before starting the API:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set `SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, and a unique `BOOTSTRAP_ADMIN_PASSWORD` in `.env`. Set `ENVIRONMENT=development` only for local work; keep it at `production` for Docker deployment. Never commit `.env` or production secrets.

### 2. Install dependencies

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
cd frontend
npm install
cd ..
```

The backend requirements are pinned. Frontend direct dependencies are exact-pinned in `frontend/package.json`.

### 3. Migrate, train and seed

```bash
cd backend
alembic upgrade head
python -m app.ml.train_model
python scripts/seed.py
```

The compact synthetic demo seed creates **exactly 2 demo doctors and 2 demo patient records**, each patient linked to a separate patient-portal account. It also creates one account for each operational staff portal (Admin, Nurse, Receptionist, Pharmacist, Lab Technician, Accountant), six connected appointments (two today, two upcoming and two completed), four encounters, prescriptions for both patients, one verified and one pending lab result, low-stock pharmacy inventory, consultation invoices/payments, a paid pharmacy sale, notifications and audit activity. All demo medical data is synthetic and must not be used for real care.

For an existing database that still contains the previous 20-doctor/500-patient synthetic seed, make a backup of `backend/clinicos.db` first, then run the one-time compact reset from the project root:

```powershell
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
cd backend
..\.venv\Scripts\python.exe scripts\seed.py --reset-demo
cd ..
```

`--reset-demo` removes only recognizable synthetic rows (patient MRNs beginning `CL-` or `DEMO-`, demo doctor license numbers beginning `PMDC-DEMO-`, and their linked demo appointments/clinical/billing rows). Other patient MRNs and non-demo clinic records are preserved. It disables old excess demo doctor/patient logins instead of deleting user rows needed by audit history. Running `python scripts/seed.py` without `--reset-demo` is idempotent and does not reset workflow statuses, inventory quantities or existing user passwords.

### 4. Start the API and web app

Terminal 1:

```bash
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminal 2:

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173`. API docs are at `http://127.0.0.1:8000/docs`, ReDoc at `/redoc`, and liveness/readiness at `/health`.

**Windows one-click start:** after one-time setup, double-click `START_CLINICOS_FAST.bat` from the repository root. It starts the already-installed backend and frontend without reinstalling packages, running migrations, or reseeding. Use `START_CLINICOS.bat` for the fuller setup/repair launcher; its first run requires internet access to install missing dependencies. Keep `.env` in the repository root (next to `backend` and `frontend`), replace the example `SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, and bootstrap password, and keep both service terminal windows open while using the app.

**Demo data shortcuts:** for a fresh database, double-click `SEED_DEMO_DATA.bat` or run `python scripts/seed.py` from `backend/`. For an existing development database that still has the previous 20-doctor/500-patient synthetic dataset, stop both servers, back up the database, and run `RESET_DEMO_DATA.bat` once. It makes a timestamped copy of the default `backend\clinicos.db`, applies migrations and runs `seed.py --reset-demo`. Review `docs/DEMO_PRESENTATION_GUIDE.md` before presenting.

### Demo credentials

- **Platform administrator:** the value in `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` in the repository-root `.env` file.
- **Clinic Admin:** `clinicadmin`, password `ClinicDemo!2026`.
- **Doctor 1:** `doctor01`, password `DoctorDemo!2026`.
- **Doctor 2:** `doctor02`, password `DoctorDemo!2026`.
- **Nurse:** `nurse01`, password `ClinicDemo!2026`.
- **Receptionist:** `receptionist01`, password `ClinicDemo!2026`.
- **Pharmacist:** `pharmacist01`, password `ClinicDemo!2026`.
- **Lab Technician:** `labtech01`, password `ClinicDemo!2026`.
- **Accountant:** `accountant01`, password `ClinicDemo!2026`.
- **Patient 1:** `patient01`, password `PatientDemo!2026` (Ayesha Khan, `DEMO-0001`).
- **Patient 2:** `patient02`, password `PatientDemo!2026` (Hassan Iqbal, `DEMO-0002`).

Change bootstrap/demo passwords immediately. These shared demo passwords are for local testing only and must never be used in production. The app seeds the system roles: Super Admin, Admin, Doctor, Nurse, Receptionist, Pharmacist, Lab Technician, Accountant, and Patient. The Admin role receives all registered resource permissions during startup; platform-only routes such as impersonation still have a separate Super Admin role check.

## Giving a project demo

See [`docs/DEMO_PRESENTATION_GUIDE.md`](docs/DEMO_PRESENTATION_GUIDE.md) for the suggested 8–10 minute role-by-role walkthrough and the exact sequence of pages to open.

## Role-based hospital workflows

- **Super Admin / Admin:** clinic administration, user and role management, permission matrix, resource CRUD, audit trail, system settings and operational oversight.
- **Receptionist:** clinic patient directory, appointment booking/rescheduling, doctor availability lookup, arrival/check-in workflow and daily appointment queue.
- **Doctor:** own appointment list and weekly schedule, open assigned visits, record vitals and clinical notes, create prescriptions and lab orders, complete encounters, save discharge/follow-up instructions and print visit summaries.
- **Nurse:** department-scoped waiting/checked-in queue and encounter support such as recording vital signs and notes; does not receive doctor-only prescribing or visit-completion controls.
- **Lab Technician:** lab work queue, result entry and result verification workflow.
- **Pharmacist:** medication catalogue, prescription dispensing queue, stock receiving, inventory decrement/ledger, checkout, invoice/payment ledger creation and printable medicine receipt.
- **Accountant:** invoice/payment ledger review and payment recording.
- **Patient:** only the patient record linked to the authenticated account, including own appointments, verified lab results, prescriptions, visit summaries, follow-up instructions, bills and payment history.

### Pharmacy sales and payment scope

Pharmacy checkout validates stock, inactive/expired products, patient and clinic scope, quantities, tax/discount and amount received. It creates invoice lines and payment ledger entries, decrements stock and writes stock movements/audit records in one database transaction. Prescription dispensing uses the same checkout transaction and changes the prescription to dispensed only when the sale succeeds. The receipt can be printed from the browser. Cash/card/bank-transfer/mobile-wallet/insurance are **ledger method labels** in this build: no money is captured by an external gateway. Live card or wallet processing requires a payment provider account, server-side credentials, webhook verification and reconciliation configuration.

### Verification and current limits

Run the backend test suite from `backend/` using `python -m pytest tests -q`. Run the frontend source smoke suite from `frontend/` using `npm run test:smoke`. The backend suite also validates the compact seed, the two-doctor/two-patient limit and each role's populated portal. Run `npm run build` after installing frontend dependencies to execute the full TypeScript and Vite production build. The frontend reads `VITE_API_URL` from the repository-root `.env` through `frontend/vite.config.ts`; only `VITE_`-prefixed values are exposed to browser code.

This is a development-ready, test-backed clinic workflow foundation, not a certified hospital information system. Synthetic model metrics are not clinical validation. External payment, SMS/email delivery, insurance clearinghouse, device integration, e-prescribing networks, imaging/PACS, and jurisdiction-specific clinical/legal workflows require provider credentials, integration work and local validation. Do not use synthetic/demo accounts or ML predictions for actual patient care.

## Docker deployment

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD, SECRET_KEY, FIELD_ENCRYPTION_KEY,
# BOOTSTRAP_ADMIN_PASSWORD, ALLOWED_ORIGINS and VITE_API_URL in .env.
# Keep ENVIRONMENT=production and CREATE_TABLES_ON_START=false.
docker compose up --build -d
```

Services: PostgreSQL 16 (`db`), FastAPI (`api`, port 8000), and Nginx-hosted Vite build (`frontend`, port 8080). Alembic runs on API container start when `MIGRATE_ON_START=true`. Production startup rejects the sample application secret, sample bootstrap password, absent encryption key, and missing passlib/bcrypt password hashing implementation.

### Deployment targets

The included Compose configuration is the reference deployment. For **AWS**, run the API/frontend as ECS services, PostgreSQL on RDS, and store secrets in Secrets Manager; put a TLS-terminating ALB in front. For **Render/Railway**, deploy the API and frontend containers separately, attach a managed PostgreSQL database, set the internal database URL and `ALLOWED_ORIGINS`, and persist/backup the database. The frontend requires `VITE_API_URL` at build time. Do not expose the database port publicly.

## API map

Base prefix: `/api/v1`.

| Router | Main resources |
|---|---|
| `/auth` | `register`, `token`, `refresh`, `logout`, `me`, `forgot-password` |
| `/patients` | Patient search/detail/create/update/delete and `/portal/me` endpoints |
| `/appointments` | Booking, filtering, rescheduling, state transitions, waitlist backfill suggestions and doctor self-availability |
| `/facility` | Department, specialization, doctor, nurse, room, appointment type, schedule, leave, hours and branch metadata CRUD |
| `/encounters` | Encounter, vitals, triage, discharge, clinical notes, procedures, referrals, admission and encounter diagnosis CRUD |
| `/diagnostics` | Lab catalogue/orders/items/results, imaging and ICD catalogue CRUD |
| `/pharmacy` | Medication, prescription and inventory resource CRUD |
| `/billing` | Invoice, invoice items, payment ledger, staff collection, patient self-pay, receipts and revenue reports |
| `/ml` | Single/batch prediction, appointment no-show, admission readmission, patient history, admin retraining |
| `/admin` | Model catalogue, metadata CRUD, CSV, permissions, settings, audit diffs, clinic user role assignment/deactivation, account controls and impersonation |

### Example requests

Login uses OAuth2 password form fields (`username`, `password`):

```bash
curl -X POST http://localhost:8000/api/v1/auth/token \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  -d 'username=admin@clinicos.example.com&password=YOUR_BOOTSTRAP_PASSWORD'
```

Create a synthetic patient:

```bash
curl -X POST http://localhost:8000/api/v1/patients \
  -H 'Authorization: Bearer YOUR_ACCESS_TOKEN' \
  -H 'Content-Type: application/json' \
  -d '{"mrn":"CURL-DEMO-001","first_name":"Demo","last_name":"Patient","blood_type":"O+"}'
```

Run a validated no-show prediction:

```bash
curl -X POST http://localhost:8000/api/v1/ml/predict-risk \
  -H 'Authorization: Bearer YOUR_ACCESS_TOKEN' \
  -H 'Content-Type: application/json' \
  -d '{"patient_id":1,"prediction_type":"no_show","features":{"lead_time_days":14,"prior_no_show_rate":0.2,"age_years":36,"day_of_week":2,"reminder_sent":0,"distance_km":8,"has_insurance":1,"appointment_type_code":1}}'
```

Import `postman/ClinicOS_AI.postman_collection.json` into Postman for the request suite.

For the redesigned Admin Console workflow, including grouped resources, role permissions, record actions and visible sign out, see [`docs/ADMIN_CONSOLE_GUIDE.md`](docs/ADMIN_CONSOLE_GUIDE.md).

## Async vs Sync decisions

- **Async (`async def`, `AsyncSession`)** is used for HTTP I/O, database-backed CRUD, auth flows, notifications, reminder actions and other request handlers. Production SQLite uses `aiosqlite`; PostgreSQL uses `asyncpg`.
- **Synchronous (`def`, SQLAlchemy `Session`)** is used for ML inference and training endpoints. FastAPI runs ordinary `def` path operations in its worker thread pool. Model inference is CPU-bound and should not block the async event loop.
- `get_db()` and `get_sync_db()` own session lifecycle; routers obtain them through dependency injection. There is a sync-backed compatibility wrapper in `database.py` only for test execution in offline environments without `aiosqlite`; the pinned production/dev requirements install the true async driver.
- Outbound email/SMS calls use `httpx.AsyncClient` with a finite timeout. When a provider is not configured, messages remain queued and the API does not report a successful delivery.

## ML model governance

`backend/app/ml/train_model.py` generates synthetic classification data, fits tree-based classifiers, calculates ROC-AUC, precision, recall and confusion matrices, and writes joblib artifacts plus `training_metrics.json`. `predictor.py` loads these artifacts and creates feature-importance explanations; it attempts SHAP explanations when the package is available. Each prediction persists the request, input feature snapshot and result. High-risk outputs create a risk alert and enqueue a reminder for staff review.

Observed metrics from this synthetic training run (not evidence of clinical performance):

| Model | ROC-AUC | Precision | Recall |
|---|---:|---:|---:|
| No-show | 0.759 | 0.652 | 0.662 |
| Readmission | 0.766 | 0.624 | 0.609 |

**Do not use these models to determine treatment, discharge, insurance decisions, or access to care.** Before any clinical deployment, retrain and externally validate on appropriately consented/local data, assess subgroup performance/calibration, establish human oversight and monitoring, and obtain clinical governance approval.

## Security and privacy notes

- Patient contact details and message body fields use Fernet encryption at rest. `FIELD_ENCRYPTION_KEY` must be securely generated, backed up, rotated under a managed key procedure, and never lost; rotation/decryption migration tooling is not included.
- `SECRET_KEY` signs JWTs. Use a managed secret store, separate keys per environment, strong passwords, TLS, least-privilege DB accounts, network policies and encrypted backups.
- Audit events capture actor, action, record, IP, before/after snapshot and impersonation metadata. Credential hashes and token hashes are never exposed. The authenticated Admin Console can display contact and clinical fields needed for administration; generic audit snapshots continue to redact those sensitive values.
- Generic admin routes and staff CRUD use clinic scoping. Super Admin has platform-wide visibility; admin permission grants are scoped to a clinic. Clinical access needs a formal policy review before live patient use.
- The login throttler is in-process memory. For multiple production workers, replace it with a shared Redis-backed limiter and central lockout state. Configure email/SMS providers before enabling real notifications.
- A privacy/consent data model is included; a legal privacy policy, data-subject request workflow, automated retention/deletion orchestration, immutable off-site audit sink, and formal DPIA/BAA are operational/legal work items, not certified by this codebase.
- HIPAA/GDPR-minded engineering practices are not equivalent to HIPAA/GDPR compliance or certification.

## Testing and CI

Backend tests:

```bash
cd backend
PYTHONPATH=. pytest --cov=app.routers --cov-report=term-missing --cov-fail-under=80 -q
```

Frontend source smoke tests (no browser driver required):

```bash
cd frontend
npm run test:smoke
npm run lint
npm run build
```

The smoke tests verify app bootstrapping, protected routes, bearer-token handling, admin CRUD/audit/export hooks, role navigation, slide-over behavior, pharmacy checkout, billing collection, clinical completion and patient portal contracts. They are source-contract checks, not end-to-end browser automation. The current suite has **36 checks**. GitHub Actions installs dependencies, trains the local synthetic models, runs backend tests/coverage, then frontend lint/build/smoke checks.

The backend suite currently has **35 passing tests** with **84.27% router coverage** (`--cov-fail-under=80`). Tests cover schema connectivity, health/OpenAPI, auth and patient tenant isolation, patient CRUD/422/409 behavior, appointment conflicts/state transitions and doctor availability, ML persistence/risk alerts, generic admin operations/restore/audit/export/settings, role assignment/deactivation and access restrictions, force logout, refresh rotation, impersonation, clinical encounter actions, pharmacy checkout/dispensing/stock reports, receptionist invoice collection, patient invoice isolation, pending payment confirmation, and readmission prediction/model retraining.

## Backup

```bash
# from repository root
bash backend/scripts/backup.sh
```

The script supports SQLite copies and PostgreSQL `pg_dump` based on the configured sync URL. Store generated backups outside the application host, encrypt them, restrict access, and test restoration regularly.

## Role guide

- **Super Admin:** platform-level control, tenant records, global permission matrix, audited user impersonation and model retraining.
- **Admin:** manage clinic records/settings, clinic permission grants, account resets/force logout and audit review.
- **Doctor:** review assigned-clinic patient/appointment data, use encounter/diagnostics/medication workflows and request risk scores.
- **Nurse:** work with patient and encounter observations, triage/vitals, appointment flow and clinical records according to granted permissions.
- **Receptionist:** patient registration, appointment booking and schedule workflow.
- **Pharmacist:** medication catalogue, prescriptions and stock records.
- **Lab Technician:** lab orders, items, result entry and diagnostics catalogue.
- **Accountant:** invoices, payments, insurance claims and fee schedules.
- **Patient:** own patient profile/appointments and permitted portal resources.

## Phase status and rubric self-audit

| Phase | Scope | Result | Evidence |
|---|---|---|---|
| 1 | Core 42 tables, extensions, migration, synthetic seed | **PASS** | `backend/app/models/__init__.py`; `backend/alembic/versions/0001_initial_schema.py`; `backend/scripts/seed.py`; `backend/tests/test_api.py::test_schema_has_78_related_tables` |
| 2 | Auth/JWT, roles, permissions, audit, impersonation | **PASS** | `backend/app/routers/auth.py`; `backend/app/core/dependencies.py`; `backend/app/routers/admin.py`; `backend/app/routers/impersonation.py` |
| 3 | CRUD routers, validation, errors, OpenAPI, async/sync | **PASS** | `backend/app/schemas/__init__.py`; `backend/app/routers/`; `backend/app/main.py`; `backend/app/core/database.py`; `backend/README.md` Async vs Sync section |
| 4 | Model training, prediction serving, persistence, explanation | **PASS** | `backend/app/ml/train_model.py`; `backend/app/ml/predictor.py`; `backend/app/routers/ml.py`; `backend/model_artifacts/` |
| 5 | Backend tests and coverage threshold | **PASS** | `backend/tests/test_api.py`; latest run: **35 passed**, **84.27% router coverage** with `--cov-fail-under=80` |
| 6 | React workspace and role dashboards | **PARTIAL** | `frontend/src/App.tsx`; `frontend/src/pages/`; frontend smoke suite **34/34** and TS/TSX syntax transpilation passed; full Vite build/browser E2E unavailable in this environment; advanced drag/drop scheduling and actual generated PDF export remain unfinished |
| 7 | Generic admin console | **PASS (API/UI core)** | `frontend/src/pages/AdminConsole.tsx`; `backend/app/routers/admin.py`; KPI dashboard, categorized resource browser, slide-over record detail, permission matrix, audited user role/status controls, audit viewer, CSV, reset/force logout, restore and impersonation; visual browser testing remains pending |
| 8 | Tenant, subscription, Docker, CI and deployment | **PARTIAL** | `docker-compose.yml`; `.github/workflows/ci.yml`; `backend/scripts/backup.sh`; tenant columns/scoping and plan tables present; feature-entitlement enforcement and live provider/billing integration remain unfinished; Docker not executed here |

### Rubric mapping

| Rubric criterion | Proof location | Status |
|---|---|---|
| Project setup (10) | `backend/requirements.txt`, `backend/app/`, `frontend/package.json` | PASS |
| Pydantic validation (20) | `backend/app/schemas/__init__.py`, `backend/app/routers/patients.py`, `appointments.py`, `admin.py` | PASS |
| REST routing/CRUD (15) | `backend/app/routers/` and `backend/app/routers/resource_factory.py` | PASS |
| Dependency injection (10) | `backend/app/core/dependencies.py`, `backend/app/core/database.py` | PASS |
| Async vs sync (10) | `backend/app/core/database.py`, `backend/app/routers/ml.py`, backend README | PASS |
| Error handling (10) | `backend/app/main.py` exception handlers and route 404/409/422 branches | PASS |
| API docs (10) | `backend/app/main.py` tags/metadata and route summaries; `/docs`, `/redoc` | PASS |
| Security (10) | `backend/app/core/security.py`, `dependencies.py`, `routers/auth.py`, `routers/admin.py` | PASS for implemented controls; production security assessment still required |
| Tests (5 + safety net) | `backend/tests/test_api.py`, measured router coverage 84.27% (35 tests passing) | PASS |

## Latest hospital workflow additions

The latest workflow revision adds Alembic revision `0003_pharmacy_sales`, which creates `sales` and `sale_items` linked to clinics, patients, users, invoices and medications. Apply it to an existing development database with `alembic upgrade head`; do not delete the SQLite database. The app startup permission bootstrap adds newly required receptionist invoice grants and doctor availability grants when the API restarts.

- **Admin users/access:** `PUT /api/v1/admin/users/{user_id}/roles` assigns clinic roles and `PATCH /api/v1/admin/users/{user_id}/status` activates/deactivates an account. Both actions are audited, and deactivation revokes refresh tokens. A clinic Admin cannot assign or modify the platform Super Admin role.
- **Doctor availability:** `GET/POST /api/v1/appointments/my-availability` and `DELETE /api/v1/appointments/my-availability/{schedule_id}` manage the authenticated doctor's own availability; overlapping schedules are rejected.
- **Pharmacy operations:** `POST /api/v1/pharmacy/checkout` writes sale lines, invoice lines, payment-ledger entries and stock movements in one transaction. `GET /api/v1/pharmacy/stock-report` and `/sales-report` provide inventory/sales summaries; `POST /api/v1/pharmacy/stock/receive` records replenishment.
- **Payment service:** `backend/app/services/payments.py` defines a `PaymentProvider` interface, a cash posting provider and pending-reference providers for non-cash methods. Cash payments are posted to the ledger; card/mobile-wallet/bank/insurance entries remain **pending references** until an authorized finance user confirms them. No full card number, CVV or wallet PIN is accepted or stored. Live Stripe/JazzCash/Easypaisa processing, provider credentials, signed webhooks and settlement reconciliation are not implemented.
- **Billing and reports:** Receptionists can read invoices and collect in-person payments. Patients can view/pay only their own invoices and payment history. Finance reports expose daily revenue and revenue by doctor. Browser print layouts are available for receipts/visit summaries; a server-generated PDF engine is not yet implemented.
- **Clinical records:** checked-in appointments can be opened into encounters, with vitals, notes, prescriptions, lab orders, completion and discharge summary paths covered by API tests.

## Known production-readiness gaps

This repository intentionally does not claim that all user-stated SaaS requirements are complete. Before charging clinics or processing real health information, finish and verify: frontend production build and browser E2E; drag-and-drop calendar and complete role-specific clinical UX; invoice PDF generation/payment-provider integration; end-to-end password reset email/SMS delivery; feature-flag/plan entitlement middleware and clinic onboarding; a Redis/shared limiter for multi-worker production; managed encryption-key rotation; formal permission/consent/retention policy review; security penetration testing; accessibility review; PostgreSQL integration/load/restore testing; and clinical model external validation and monitoring.


## Local frontend connection

For local Windows development, set this in the repository-root `.env` file (the same folder as `backend` and `frontend`):

```env
ENVIRONMENT=development
VITE_API_URL=http://127.0.0.1:8000/api/v1
ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

The frontend reads the root `.env` through `frontend/vite.config.ts`. Restart `npm run dev` after changing `VITE_API_URL`. The backend accepts `ALLOWED_ORIGINS` as either comma-separated values or a JSON array.

## Navigation and Admin Console controls

The left application navigation can be collapsed or expanded with the panel control in the top bar. Admin Console → Data management is a single records workspace: choose a **Data area**, then a **Table**, and manage that table in the same view. The former nested resource-library sidebar has been removed. Selecting a record by row click or eye action opens the right-side detail drawer. Page-level horizontal overflow is clipped; any necessary table overflow stays inside the table container.

## Admin Console visual refresh (December 2026)

Data management now uses one unified workspace with compact Data area and Table selectors, visible dataset metadata, search, sorting, status filtering, deleted-record filtering, bulk actions, CSV export, pagination and the record detail drawer. It no longer shows a second permanent resource navigation panel beside the records table. Access control continues to use role profile cards, grouped resource permissions, group-level enable/clear actions, high-impact delete styling, and the searchable user-access editor. See `docs/ADMIN_CONSOLE_GUIDE.md` for the workflow.

Latest source checks for this UI update: frontend smoke tests 36/36. Backend code is unchanged by this focused UI update. The full Vite production build still needs local verification with installed frontend dependencies.

## Windows startup troubleshooting

For the improved health-checked Windows launcher, see [docs/STARTUP_TROUBLESHOOTING.md](docs/STARTUP_TROUBLESHOOTING.md). Use `START_CLINICOS.bat` for one-click startup, `RUN_BACKEND.bat` to launch FastAPI alone, and `CHECK_CLINICOS.bat` to diagnose environment and import issues.

## Recent async admin audit and Doctor scheduling fixes

The admin audit snapshot reads only SQLAlchemy scalar attributes already loaded in the ORM instance state. This prevents synchronous attribute access from triggering implicit I/O on an AsyncSession (the `MissingGreenlet` error). Admin and generic-resource update paths explicitly refresh a row after flush before generating the after-snapshot, so server-generated values remain included. The Doctor role is also granted read-only access to the shared `doctors` and `appointment_types` catalogs needed by the appointments screen. These permission grants are added during normal API startup; restart FastAPI after updating.

Run regression tests from `backend` with `..\.venv\Scripts\python.exe -m pytest -q`.


For the admin audit `MissingGreenlet` and Doctor scheduling-catalog 403 fixes, see `docs/MISSING_GREENLET_AND_DOCTOR_CATALOG_FIX.md`. Restart FastAPI after updating so the Doctor catalog read grants are added to the current database. No migration or demo reset is required.

## Premium frontend visual refresh

The frontend now uses a consistent clinical-operations design system shared by every role portal. The visual direction uses a deep navy navigation rail, restrained teal primary actions, neutral content surfaces, compact readable tables, consistent form controls, and muted status colors. The shared `PageTitle`, `Panel`, `Badge`, `Loading`, `ErrorState`, and `EmptyState` primitives carry the same hierarchy across Admin, Doctor, Nurse, Receptionist, Pharmacist, Lab Technician, Accountant and Patient workspaces.

- `frontend/src/components/AppShell.tsx` — updated responsive role-aware sidebar, compact topbar, profile, theme control and visible sign-out.
- `frontend/src/components/Primitives.tsx` — shared page heading, panel, state and status components.
- `frontend/src/pages/Login.tsx` — less decorative, form-first sign-in screen while retaining the existing authentication hook and validation.
- `frontend/src/pages/Dashboard.tsx` — refined operational KPI and role workspace treatment; data hooks and permissions are preserved.
- `frontend/src/index.css` — shared design tokens, controls, status badges, tables, responsive layout, dark mode and reduced-motion rules.
- `frontend/docs/FRONTEND_DESIGN_SYSTEM.md` — design intent, reusable components and local verification steps.

### Frontend checks for this refresh

From `frontend/` run:

```powershell
npm.cmd run test:smoke
npm.cmd run build
```

Latest source-level smoke tests: **40/40 passed**. TypeScript/TSX syntax transpilation: **22 files, 0 syntax diagnostics**. CSS brace validation passed. A complete Vite production build and visual browser review were not run in this environment because frontend package installation timed out; run the commands above on the Windows development machine after `npm.cmd install`.
