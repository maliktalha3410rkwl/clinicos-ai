from __future__ import annotations
import os
import json
from dataclasses import dataclass
from pathlib import Path

# Load the repository-level .env for local development. Container deployments
# inject the same variables through Docker Compose's env_file/environment.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[3] / ".env", override=False)
except ImportError:  # pragma: no cover - production requirements install python-dotenv
    pass

def _parse_origins(raw: str) -> tuple[str, ...]:
    value = raw.strip()
    if not value:
        return ()
    if value.startswith('['):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return tuple(str(item).strip() for item in parsed if str(item).strip())
        except (json.JSONDecodeError, TypeError):
            pass
    return tuple(item.strip() for item in value.split(',') if item.strip())


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv('APP_NAME', 'ClinicOS AI')
    app_version: str = os.getenv('APP_VERSION', '1.0.0')
    environment: str = os.getenv('ENVIRONMENT', os.getenv('APP_ENV', 'development'))
    secret_key: str = os.getenv('SECRET_KEY', 'CHANGE-ME-IN-PRODUCTION-USE-A-LONG-RANDOM-SECRET')
    algorithm: str = 'HS256'
    access_token_minutes: int = int(os.getenv('ACCESS_TOKEN_MINUTES', '20'))
    refresh_token_days: int = int(os.getenv('REFRESH_TOKEN_DAYS', '14'))
    async_database_url: str = os.getenv('DATABASE_URL', 'sqlite+aiosqlite:///./clinicos.db')
    sync_database_url: str = os.getenv('SYNC_DATABASE_URL', 'sqlite:///./clinicos.db')
    allowed_origins: tuple[str, ...] = _parse_origins(os.getenv('ALLOWED_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173'))
    lockout_attempts: int = int(os.getenv('LOCKOUT_ATTEMPTS', '5'))
    lockout_minutes: int = int(os.getenv('LOCKOUT_MINUTES', '15'))
    ml_threshold_medium: float = float(os.getenv('ML_THRESHOLD_MEDIUM', '0.35'))
    ml_threshold_high: float = float(os.getenv('ML_THRESHOLD_HIGH', '0.70'))
    field_encryption_key: str = os.getenv('FIELD_ENCRYPTION_KEY', '')
    create_tables_on_start: bool = os.getenv('CREATE_TABLES_ON_START', 'true').lower() == 'true'
    admin_email: str = os.getenv('BOOTSTRAP_ADMIN_EMAIL', 'admin@clinicos.example.com')
    admin_password: str = os.getenv('BOOTSTRAP_ADMIN_PASSWORD', 'ClinicOS!ChangeMe2026')

settings = Settings()
