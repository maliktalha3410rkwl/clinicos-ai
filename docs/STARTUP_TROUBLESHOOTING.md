# Windows One-Click Startup

Keep `START_CLINICOS.bat`, `RUN_BACKEND.bat`, `RUN_FRONTEND.bat`, `.env`, `backend/`, and `frontend/` in the same `clinicos_ai` root folder.

## Start

Double-click `START_CLINICOS.bat`. It will:

1. Validate the project files and root `.env`.
2. Reuse `.venv` or create it with Python 3.12.
3. Check/install backend dependencies.
4. Install frontend dependencies if Vite is missing.
5. Apply Alembic migrations and run the idempotent demo seed.
6. Check that `app.main` imports successfully.
7. Start FastAPI in a separate visible window and wait for `/health` to return `status: ok`.
8. Start Vite only after the API is healthy.

## Run backend alone

Double-click `RUN_BACKEND.bat`. It uses `.venv\Scripts\python.exe`, changes to `backend/`, and leaves the error output visible if startup fails.

## Diagnostics

Double-click `CHECK_CLINICOS.bat`. It checks the project paths, Python environment, core imports, FastAPI import, frontend Vite installation, and API health.

## Important paths

- `.env`: project root, beside `backend/` and `frontend/`.
- Virtual environment: `.venv/` in project root.
- SQLite database: `backend/clinicos.db` when using the default relative SQLite URL and running from the backend directory.
- API: `http://127.0.0.1:8000`
- API health: `http://127.0.0.1:8000/health`
- Frontend: `http://localhost:5173`

Do not delete `.env`, `.venv`, or `backend/clinicos.db` when updating source files.
