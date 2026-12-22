#!/usr/bin/env sh
set -eu
if [ "${MIGRATE_ON_START:-true}" = "true" ]; then
  alembic upgrade head
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
