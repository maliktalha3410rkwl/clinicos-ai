# ClinicOS AI Backend

The API is a FastAPI service using SQLAlchemy 2.x, Pydantic v2, Alembic and a dual async/sync SQLAlchemy session setup. The full development, deployment, API and security guide is in the repository-root `README.md`.

## Run

```bash
# create and activate a venv first, then:
pip install -r requirements.txt
cp ../.env.example ../.env
alembic upgrade head
python -m app.ml.train_model
# One-time conversion if your DB still has the legacy 20-doctor/500-patient seed:
python scripts/seed.py --reset-demo
# Normal idempotent seed on a fresh DB or to add missing demo rows:
python scripts/seed.py
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `/docs`, `/redoc`, or `/health`.

## Test

```bash
PYTHONPATH=. pytest --cov=app.routers --cov-report=term-missing --cov-fail-under=80 -q
```

The offline test harness can fall back to a sync-backed session wrapper if `aiosqlite` is missing. Normal installs should use the pinned `aiosqlite` dependency and the real `AsyncSession` engine. Production requires the pinned `passlib[bcrypt]` package; the local PBKDF2 fallback is not accepted by the production startup guard.

See the root README for Async vs Sync decisions, schema table catalogue, API routes, security controls, Postman collection, synthetic metrics, and phase self-audit.

## Compact role-complete demo dataset

The seed creates 2 demo doctors (`doctor01`, `doctor02`) and 2 linked patient accounts (`patient01`, `patient02`), plus Clinic Admin, Nurse, Receptionist, Pharmacist, Lab Technician and Accountant accounts. It creates appointment queues, doctor schedules, clinical encounters, vitals, histories, prescriptions, lab results, stock, a low-stock alert condition, consultation invoices, cash payments, pharmacy sale and notifications. Use `python scripts/seed.py --reset-demo` only after backing up the local development database if converting the previous 20-doctor/500-patient dataset. See `../docs/DEMO_PRESENTATION_GUIDE.md` for the presentation sequence and credentials.
