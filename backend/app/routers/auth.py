from __future__ import annotations
from datetime import datetime, timezone
from collections import defaultdict, deque
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, user_roles
from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token, decode_token, token_digest
from app.models import User, Role, UserRole, RefreshToken, LoginHistory, Clinic, Patient
from app.schemas import RegisterRequest, TokenResponse, UserResponse, RefreshRequest
from app.services.audit import row_snapshot, write_audit

router = APIRouter(prefix='/auth', tags=['Authentication'])
_attempts: dict[str, deque[float]] = defaultdict(deque)

@router.post('/register', response_model=UserResponse, status_code=201, summary='Register a patient portal account')
async def register(payload: RegisterRequest, request: Request, db=Depends(get_db)):
    exists = await db.scalar(select(User.id).where((User.username == payload.username) | (User.email == str(payload.email))))
    if exists: raise HTTPException(409, 'Username or email is already registered')
    clinic = await db.scalar(select(Clinic).where(Clinic.is_active.is_(True), Clinic.deleted_at.is_(None)).order_by(Clinic.id))
    if not clinic: raise HTTPException(503, 'Clinic onboarding is not complete')
    patient_role = await db.scalar(select(Role).where(Role.name == 'Patient'))
    user = User(username=payload.username, email=str(payload.email), hashed_password=hash_password(payload.password),
                full_name=payload.full_name, phone=payload.phone, is_active=True, clinic_id=clinic.id)
    db.add(user); await db.flush()
    db.add(UserRole(user_id=user.id, role_id=patient_role.id, clinic_id=clinic.id))
    names=payload.full_name.strip().split(maxsplit=1)
    patient=Patient(mrn=f'PAT-{user.id:06d}',first_name=names[0][:80],last_name=(names[1] if len(names)>1 else names[0])[:80],
                    phone=payload.phone,email=str(payload.email),portal_user_id=user.id,created_by_id=user.id,clinic_id=clinic.id)
    db.add(patient); await db.flush()
    write_audit(db, user.id, 'self_register', 'users', user.id, after={'id':user.id,'username':user.username,'clinic_id':clinic.id}, request=request, clinic_id=clinic.id)
    write_audit(db, user.id, 'create', 'patients', patient.id, after=row_snapshot(patient), request=request, clinic_id=clinic.id)
    await db.commit(); await db.refresh(user)
    response=UserResponse.model_validate(user).model_dump(); response['roles']=['Patient']
    return response

@router.post('/token', response_model=TokenResponse, summary='Authenticate and issue access/refresh tokens')
async def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    client = request.client.host if request.client else 'unknown'
    now = datetime.now(timezone.utc).timestamp()
    queue = _attempts[client]
    while queue and now - queue[0] > 60: queue.popleft()
    if len(queue) >= 12: raise HTTPException(429, 'Too many login attempts. Try again shortly.')
    user = await db.scalar(select(User).where((User.username == form.username) | (User.email == form.username), User.deleted_at.is_(None)))
    if not user or not verify_password(form.password, user.hashed_password):
        queue.append(now)
        if user:
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.lockout_attempts:
                user.locked_until = datetime.now(timezone.utc).replace(tzinfo=None) + __import__('datetime').timedelta(minutes=settings.lockout_minutes)
            db.add(LoginHistory(user_id=user.id, success=False, ip_address=client, user_agent=request.headers.get('user-agent'), occurred_at=datetime.utcnow(), clinic_id=user.clinic_id))
            await db.commit()
        raise HTTPException(401, 'Incorrect username or password', headers={'WWW-Authenticate':'Bearer'})
    if not user.is_active: raise HTTPException(403, 'Account is deactivated')
    if user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc):
        raise HTTPException(423, 'Account temporarily locked after repeated failed logins')
    user.failed_login_attempts = 0; user.locked_until = None; user.last_login_at = datetime.utcnow()
    access = create_access_token(str(user.id))
    refresh, expires = create_refresh_token(str(user.id))
    db.add(RefreshToken(user_id=user.id, token_hash=token_digest(refresh), expires_at=expires.replace(tzinfo=None), ip_address=client, clinic_id=user.clinic_id))
    db.add(LoginHistory(user_id=user.id, success=True, ip_address=client, user_agent=request.headers.get('user-agent'), occurred_at=datetime.utcnow(), clinic_id=user.clinic_id))
    await db.commit()
    return TokenResponse(access_token=access, refresh_token=refresh, expires_in=settings.access_token_minutes*60)

@router.post('/refresh', response_model=TokenResponse, summary='Rotate a refresh token')
async def refresh(payload: RefreshRequest, db=Depends(get_db)):
    try:
        claims = decode_token(payload.refresh_token)
        if claims.get('type') != 'refresh': raise ValueError('wrong token type')
        user_id = int(claims['sub'])
    except Exception: raise HTTPException(401, 'Invalid refresh token')
    record = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_digest(payload.refresh_token), RefreshToken.revoked_at.is_(None)))
    user = await db.get(User, user_id)
    expires_at = record.expires_at.replace(tzinfo=None) if record and record.expires_at else None
    if not record or not user or not user.is_active or not expires_at or expires_at < datetime.utcnow():
        raise HTTPException(401, 'Refresh token expired or revoked')
    record.revoked_at = datetime.utcnow()
    access = create_access_token(str(user.id)); new_refresh, expires = create_refresh_token(str(user.id))
    db.add(RefreshToken(user_id=user.id, token_hash=token_digest(new_refresh), expires_at=expires.replace(tzinfo=None), clinic_id=user.clinic_id))
    await db.commit()
    return TokenResponse(access_token=access, refresh_token=new_refresh, expires_in=settings.access_token_minutes*60)

@router.post('/logout', status_code=204, summary='Revoke the supplied refresh token')
async def logout(payload: RefreshRequest, user: User = Depends(get_current_user), db=Depends(get_db)):
    record = await db.scalar(select(RefreshToken).where(RefreshToken.user_id == user.id, RefreshToken.token_hash == token_digest(payload.refresh_token), RefreshToken.revoked_at.is_(None)))
    if record: record.revoked_at = datetime.utcnow(); await db.commit()

@router.get('/me', response_model=UserResponse, summary='Return the authenticated user')
async def me(request: Request, user: User = Depends(get_current_user), db=Depends(get_db)):
    response=UserResponse.model_validate(user).model_dump()
    response['roles']=sorted(await user_roles(db,user.id))
    authorization=request.headers.get('authorization','')
    if authorization.lower().startswith('bearer '):
        try:
            claims=decode_token(authorization.split(' ',1)[1])
            if claims.get('impersonator_id'):
                original=await db.get(User,int(claims['impersonator_id']))
                response['is_impersonating']=True
                response['impersonated_by']=original.full_name if original else 'Platform administrator'
                response['impersonation_session_id']=int(claims.get('impersonation_session_id',0))
        except Exception: pass
    return response

@router.post('/forgot-password', status_code=202, summary='Request a password reset')
async def forgot_password():
    # Do not disclose whether an account exists. Delivery adapters are configured by the clinic.
    return {'message':'If the account exists, a password reset instruction will be sent.'}
