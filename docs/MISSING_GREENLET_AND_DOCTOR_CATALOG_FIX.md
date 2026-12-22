# ClinicOS AI: MissingGreenlet and Doctor catalog permission fix

## What the server log showed

Two admin-console PATCH requests failed with HTTP 500:

- `PATCH /api/v1/admin/users/19`
- `PATCH /api/v1/admin/user_roles/29`

Both failed in `app/services/audit.py::row_snapshot`. The function used `getattr(row, key)` for every mapped column. After an async SQLAlchemy flush, a server-generated column such as `updated_at` can be expired. Reading it through ordinary Python attribute access attempts implicit database I/O, which raises `sqlalchemy.exc.MissingGreenlet` in an AsyncSession.

The log also showed a Doctor login receiving HTTP 403 from:

- `GET /api/v1/facility/doctors`
- `GET /api/v1/facility/appointment_types`

The Doctor role did not have read grants for the two shared reference catalogs requested by the appointments screen.

## Fixes in this update

1. `row_snapshot` reads `inspect(row).dict` and only serializes attributes already loaded in memory. It never triggers lazy I/O.
2. Snapshot values are normalized to JSON-safe values (dates, decimals, enums, UUIDs and containers).
3. Admin and metadata-resource create/update paths explicitly `await db.refresh(row)` after flush before taking the after-snapshot. The admin-only private-field view also uses the no-I/O helper.
4. The Doctor role receives read-only grants for `doctors` and `appointment_types`. Existing grants are not removed; startup seeding adds only missing grants.
5. Regression tests cover updating a user through generic Admin CRUD, auditing the updated value without exposing password hashes, skipping expired snapshot attributes, and Doctor access to both catalog endpoints.

## Apply to an existing Windows installation

1. Stop FastAPI with `CTRL+C`.
2. Copy the updated `backend/app/services/audit.py`, `backend/app/routers/admin.py`, `backend/app/routers/resource_factory.py`, and `backend/app/main.py` into the same relative locations in your project.
3. Replace `backend/tests/test_api.py` if you also want the new regression tests.
4. Restart FastAPI. The normal `seed_minimal()` startup adds the two missing Doctor read permissions to the existing database; no Alembic migration or demo reset is needed.
5. Retest Admin → Data Management by editing a user or user-role record. Then log in as `doctor01` and open Appointments.

## Run backend tests

From the `backend` folder:

```powershell
..\.venv\Scripts\python.exe -m pytest -q
```

The local package bundle was tested with 38 passing tests. This execution environment did not have `aiosqlite` available, so its test run used the project's sync compatibility fallback; the code path in the user's installed environment uses the same no-implicit-I/O snapshot helper with AsyncSession.
