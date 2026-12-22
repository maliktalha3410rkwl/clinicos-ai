from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from uuid import UUID

from fastapi import Request
from sqlalchemy import inspect
from sqlalchemy.orm.attributes import NO_VALUE

from app.models import AuditLog
from app.core.security import decode_token

SENSITIVE = {
    'hashed_password', 'token_hash', 'phone', 'email', 'notes',
    'policy_number', 'content', 'body',
}


def _json_safe(value):
    """Convert scalar/container values into JSON-safe audit values."""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return _json_safe(value.value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def loaded_value(row, key: str, default=None):
    """Read an already-loaded ORM scalar without triggering implicit database I/O.

    Async SQLAlchemy sessions cannot transparently lazy-load an expired attribute
    from a normal synchronous property access. `InstanceState.dict` contains only
    attributes already loaded into memory, so this helper is safe in async routes.
    """
    if row is None:
        return default
    state = inspect(row)
    value = state.dict.get(key, NO_VALUE)
    if value is NO_VALUE:
        return default
    return _json_safe(value)


def row_snapshot(row) -> dict:
    """Snapshot loaded database columns without causing async lazy-loads.

    Callers that require server-generated values should `await db.refresh(row)`
    before taking the after-snapshot. Unloaded/expired columns are omitted rather
    than causing MissingGreenlet or unexpectedly performing blocking I/O.
    """
    if row is None:
        return {}
    state = inspect(row)
    data = {}
    for prop in state.mapper.column_attrs:
        key = prop.key
        if key in SENSITIVE:
            continue
        value = state.dict.get(key, NO_VALUE)
        if value is NO_VALUE:
            continue
        data[key] = _json_safe(value)
    return data


def write_audit(db, user_id: int | None, action: str, table_name: str, record_id: str,
                before: dict | None = None, after: dict | None = None, request: Request | None = None,
                clinic_id: int | None = None):
    actor_id = user_id
    audit_after = after
    if request:
        auth = request.headers.get('authorization', '')
        if auth.lower().startswith('bearer '):
            try:
                claims = decode_token(auth.split(' ', 1)[1])
                if claims.get('impersonator_id'):
                    actor_id = int(claims['impersonator_id'])
                    audit_after = {
                        **(after or {}),
                        '_impersonation_session_id': claims.get('impersonation_session_id'),
                        '_acting_as_user_id': user_id,
                    }
            except Exception:
                pass
    db.add(AuditLog(
        user_id=actor_id,
        action=action,
        table_name=table_name,
        record_id=str(record_id),
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get('user-agent') if request else None,
        before_json=before,
        after_json=audit_after,
        clinic_id=clinic_id,
    ))
