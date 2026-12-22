#!/usr/bin/env bash
set -euo pipefail
DB_PATH="${SQLITE_DB_PATH:-./clinicos.db}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
if [[ -f "$DB_PATH" ]]; then
  sqlite3 "$DB_PATH" ".backup '$BACKUP_DIR/clinicos-$STAMP.sqlite3'"
  echo "Backup created: $BACKUP_DIR/clinicos-$STAMP.sqlite3"
else
  echo "Database file not found: $DB_PATH" >&2; exit 1
fi
