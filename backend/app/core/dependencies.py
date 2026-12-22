from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import decode_token
from app.models import User, UserRole, Role, RolePermission, Permission, AuditLog, ImpersonationSession

oauth2_scheme = OAuth2PasswordBearer(tokenUrl='/api/v1/auth/token')

@dataclass(frozen=True)
class PaginationParams:
    skip: int = 0
    limit: int = 50

def get_pagination(skip: int = 0, limit: int = 50) -> PaginationParams:
    return PaginationParams(skip=max(0, skip), limit=min(max(1, limit), 200))

async def get_current_user(token: str = Depends(oauth2_scheme), db=Depends(get_db)) -> User:
    credentials_error = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid or expired credentials', headers={'WWW-Authenticate':'Bearer'})
    try:
        payload = decode_token(token)
        if payload.get('type') != 'access' or not payload.get('sub'): raise credentials_error
        user = await db.get(User, int(payload['sub']))
        if not user:
            raise credentials_error
        if payload.get('impersonator_id'):
            session = await db.get(ImpersonationSession, int(payload.get('impersonation_session_id', 0)))
            if (not session or session.ended_at is not None or session.admin_user_id != int(payload['impersonator_id'])
                    or session.target_user_id != user.id):
                raise credentials_error
    except Exception:
        raise credentials_error
    if not user or not user.is_active or user.deleted_at is not None:
        raise credentials_error
    return user

async def user_roles(db, user_id: int) -> set[str]:
    rows = await db.execute(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(
        UserRole.user_id == user_id, UserRole.deleted_at.is_(None), Role.deleted_at.is_(None)))
    return set(rows.scalars().all())

def require_roles(*allowed: str) -> Callable:
    async def dependency(user: User = Depends(get_current_user), db=Depends(get_db)) -> User:
        roles = await user_roles(db, user.id)
        if user.is_superuser or roles.intersection(allowed): return user
        raise HTTPException(status_code=403, detail='Insufficient role')
    return dependency

def require_permission(resource: str, action: str) -> Callable:
    async def dependency(user: User = Depends(get_current_user), db=Depends(get_db)) -> User:
        if user.is_superuser: return user
        stmt = select(Permission.id).join(RolePermission, RolePermission.permission_id == Permission.id).join(UserRole, UserRole.role_id == RolePermission.role_id).where(
            UserRole.user_id == user.id, Permission.resource == resource, Permission.action == action,
            UserRole.deleted_at.is_(None), Permission.deleted_at.is_(None), RolePermission.deleted_at.is_(None),
            or_(RolePermission.clinic_id == user.clinic_id, RolePermission.clinic_id.is_(None)))
        if not (await db.scalar(stmt)):
            raise HTTPException(status_code=403, detail=f'Missing permission: {resource}:{action}')
        return user
    return dependency

async def audit_event(db, user_id: int | None, action: str, table_name: str, record_id: str,
                      before: dict | None = None, after: dict | None = None, request: Request | None = None) -> None:
    ip = request.client.host if request and request.client else None
    db.add(AuditLog(user_id=user_id, action=action, table_name=table_name, record_id=str(record_id),
                    ip_address=ip, before_json=before, after_json=after))

async def audit_context(request: Request):
    return {'ip': request.client.host if request.client else None, 'user_agent': request.headers.get('user-agent','')}
