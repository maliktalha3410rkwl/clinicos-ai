from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Path
from sqlalchemy import select
from app.core.database import get_db
from app.core.dependencies import get_current_user, user_roles
from app.core.security import decode_token, create_access_token
from app.models import User, ImpersonationSession
from app.services.audit import write_audit

router = APIRouter(prefix='/admin/impersonation', tags=['Administration'])

@router.post('/{session_id}/end', summary='End an impersonation session and restore the original administrator identity')
async def end_impersonation(request: Request, session_id: int = Path(..., gt=0),
                            user: User = Depends(get_current_user), db=Depends(get_db)):
    authorization = request.headers.get('authorization', '') if request else ''
    claims = {}
    if authorization.lower().startswith('bearer '):
        try:
            claims = decode_token(authorization.split(' ', 1)[1])
        except Exception:
            raise HTTPException(401, 'Invalid impersonation token')

    session = await db.get(ImpersonationSession, session_id)
    if not session or session.ended_at is not None:
        raise HTTPException(404, 'Active impersonation session not found')

    impersonator_id = claims.get('impersonator_id')
    if impersonator_id is not None:
        if int(impersonator_id) != session.admin_user_id or session.target_user_id != user.id or int(claims.get('impersonation_session_id', 0)) != session.id:
            raise HTTPException(403, 'This token is not authorized to end the requested session')
        admin = await db.get(User, session.admin_user_id)
        if not admin or not admin.is_active or not admin.is_superuser:
            raise HTTPException(403, 'Original administrator account is no longer authorized')
    else:
        roles = await user_roles(db, user.id)
        if not user.is_superuser or user.id != session.admin_user_id or 'Super Admin' not in roles:
            raise HTTPException(403, 'Only the originating Super Admin can end this session')
        admin = user

    session.ended_at = datetime.utcnow()
    write_audit(db, admin.id, 'impersonation_end', 'impersonation_sessions', session.id,
                before={'ended_at': None, 'target_user_id': session.target_user_id},
                after={'ended_at': session.ended_at.isoformat(), 'target_user_id': session.target_user_id},
                request=request, clinic_id=admin.clinic_id)
    await db.commit()
    return {'access_token': create_access_token(str(admin.id)), 'token_type': 'bearer',
            'impersonating': False, 'restored_user_id': admin.id, 'session_id': session.id}
