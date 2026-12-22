from __future__ import annotations
import csv, io, secrets
from datetime import datetime, timedelta
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, func
from app.core.database import get_db
from app.core.dependencies import require_roles
from app.core.security import hash_password, create_access_token
from app.models import (MODEL_REGISTRY, User, Role, UserRole, Permission, RolePermission, RefreshToken,
                        ImpersonationSession, AuditLog, Clinic, SystemSetting, Patient, Doctor,
                        Appointment, Invoice, Payment, InventoryItem)
from app.schemas import SCHEMA_REGISTRY
from app.services.audit import row_snapshot, write_audit, loaded_value

router = APIRouter(prefix='/admin', tags=['Administration'], dependencies=[Depends(require_roles('Super Admin','Admin'))])

class ResetPasswordPayload(BaseModel):
    new_password: str = Field(min_length=10, max_length=128)

class PermissionMatrixPayload(BaseModel):
    role_id: int = Field(gt=0)
    permission_ids: list[int]

class UserRoleAssignmentPayload(BaseModel):
    role_ids: list[int] = Field(min_length=1, max_length=10)

class UserActivationPayload(BaseModel):
    is_active: bool

class ImpersonatePayload(BaseModel):
    reason: str = Field(min_length=8, max_length=255)

@router.get('/models', summary='List every database resource and its editable metadata')
async def model_catalog(db=Depends(get_db)):
    result = []
    for table, model in sorted(((m.__tablename__,m) for m in MODEL_REGISTRY.values())):
        columns = []
        for c in model.__table__.columns:
            columns.append({'name':c.name,'type':str(c.type),'nullable':c.nullable,'primary_key':c.primary_key,
                            'unique':c.unique,'foreign_keys':[fk.target_fullname for fk in c.foreign_keys],
                            'read_only':c.name in {'id','created_at','updated_at','deleted_at','hashed_password','token_hash'}})
        result.append({'resource':table,'label':table.replace('_',' ').title(),'columns':columns,
                       'supports_soft_delete': 'deleted_at' in model.__table__.c})
    return {'count':len(result),'resources':result}


@router.get('/overview', summary='Get clinic operational KPIs, seven-day trends and recent audit activity')
async def admin_overview(user=Depends(require_roles('Super Admin', 'Admin')), db=Depends(get_db)):
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today_start + timedelta(days=1)
    trend_start = today_start - timedelta(days=6)

    def scoped(stmt, model):
        return _scope(stmt, model, user)

    patients_count = await db.scalar(scoped(select(func.count(Patient.id)).where(
        Patient.deleted_at.is_(None), Patient.is_active.is_(True)), Patient)) or 0
    doctors_count = await db.scalar(scoped(select(func.count(Doctor.id)).where(
        Doctor.deleted_at.is_(None), Doctor.is_accepting_patients.is_(True)), Doctor)) or 0
    appointments_today = await db.scalar(scoped(select(func.count(Appointment.id)).where(
        Appointment.deleted_at.is_(None), Appointment.starts_at >= today_start,
        Appointment.starts_at < tomorrow), Appointment)) or 0
    revenue_today = await db.scalar(scoped(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.deleted_at.is_(None), Payment.status == 'posted', Payment.paid_at >= today_start,
        Payment.paid_at < tomorrow), Payment)) or 0
    low_stock_count = await db.scalar(scoped(select(func.count(InventoryItem.id)).where(
        InventoryItem.deleted_at.is_(None), InventoryItem.quantity_on_hand <= InventoryItem.reorder_level),
        InventoryItem)) or 0

    paid_by_invoice = select(Payment.invoice_id.label('invoice_id'),
                             func.coalesce(func.sum(Payment.amount), 0).label('paid_total')).where(
        Payment.deleted_at.is_(None), Payment.status == 'posted').group_by(Payment.invoice_id).subquery()
    pending_stmt = select(func.count(Invoice.id)).outerjoin(
        paid_by_invoice, paid_by_invoice.c.invoice_id == Invoice.id).where(
        Invoice.deleted_at.is_(None),
        (Invoice.total - func.coalesce(paid_by_invoice.c.paid_total, 0)) > 0)
    pending_stmt = scoped(pending_stmt, Invoice)
    pending_payments = await db.scalar(pending_stmt) or 0

    revenue_rows_stmt = select(func.date(Payment.paid_at).label('day'),
                               func.coalesce(func.sum(Payment.amount), 0).label('amount')).where(
        Payment.deleted_at.is_(None), Payment.status == 'posted',
        Payment.paid_at >= trend_start, Payment.paid_at < tomorrow).group_by(func.date(Payment.paid_at))
    revenue_rows = (await db.execute(scoped(revenue_rows_stmt, Payment))).all()
    appointment_rows_stmt = select(func.date(Appointment.starts_at).label('day'),
                                    func.count(Appointment.id).label('count')).where(
        Appointment.deleted_at.is_(None), Appointment.starts_at >= trend_start,
        Appointment.starts_at < tomorrow).group_by(func.date(Appointment.starts_at))
    appointment_rows = (await db.execute(scoped(appointment_rows_stmt, Appointment))).all()
    revenue_map = {str(day): float(amount or 0) for day, amount in revenue_rows}
    appointment_map = {str(day): int(count or 0) for day, count in appointment_rows}
    day_labels = [(trend_start + timedelta(days=offset)).date().isoformat() for offset in range(7)]

    audit_stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id).where(
        AuditLog.deleted_at.is_(None)).order_by(AuditLog.created_at.desc()).limit(8)
    audit_rows = (await db.execute(scoped(audit_stmt, AuditLog))).all()
    return {
        'stats': {
            'patients': int(patients_count), 'doctors': int(doctors_count),
            'appointments_today': int(appointments_today), 'revenue_today': float(revenue_today or 0),
            'low_stock_medicines': int(low_stock_count), 'pending_payments': int(pending_payments),
        },
        'trends': {
            'revenue': [{'date': day, 'amount': revenue_map.get(day, 0)} for day in day_labels],
            'appointments': [{'date': day, 'count': appointment_map.get(day, 0)} for day in day_labels],
        },
        'recent_activity': [
            {'id': audit.id, 'action': audit.action, 'resource': audit.table_name,
             'record_id': audit.record_id, 'actor': actor_name or 'System',
             'created_at': audit.created_at.isoformat() if audit.created_at else None}
            for audit, actor_name in audit_rows
        ],
        'as_of': now.isoformat(),
    }

def _get_model(resource: str):
    for model in MODEL_REGISTRY.values():
        if model.__tablename__ == resource: return model
    raise HTTPException(404, f'Unknown resource: {resource}')

def _scope(stmt, model, user):
    if not user.is_superuser:
        if 'clinic_id' in model.__table__.c:
            return stmt.where(model.clinic_id == user.clinic_id) if user.clinic_id else stmt.where(model.id == -1)
    return stmt


_ADMIN_VISIBLE_PRIVATE_FIELDS = {'email', 'phone', 'notes', 'policy_number', 'content', 'body'}


def _admin_snapshot(row, resource: str) -> dict:
    # Admin-only record view. Credential hashes and session token hashes are never returned.
    data = row_snapshot(row)
    if row is not None:
        for field in _ADMIN_VISIBLE_PRIVATE_FIELDS:
            if field in row.__table__.c:
                data[field] = loaded_value(row, field)
    data.pop('hashed_password', None)
    data.pop('token_hash', None)
    return data

@router.get('/audit-logs', summary='Review immutable audit events with before/after diffs')
async def audit_logs(table_name: str | None = None, record_id: str | None = None, skip: int = 0, limit: int = Query(100,ge=1,le=500),
                     user=Depends(require_roles('Super Admin','Admin')),db=Depends(get_db)):
    stmt=select(AuditLog).where(AuditLog.deleted_at.is_(None))
    if table_name: stmt=stmt.where(AuditLog.table_name==table_name)
    if record_id: stmt=stmt.where(AuditLog.record_id==record_id)
    stmt=_scope(stmt,AuditLog,user)
    rows=(await db.execute(stmt.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit))).scalars().all()
    return [row_snapshot(x) for x in rows]

@router.get('/{resource}/export.csv', summary='Export matching resource data as CSV')
async def export_resource(resource: str, user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model=_get_model(resource); stmt=_scope(select(model).where(model.deleted_at.is_(None)),model,user)
    rows=(await db.execute(stmt.limit(10000))).scalars().all()
    safe_rows=[_admin_snapshot(r, resource) for r in rows]
    output=io.StringIO()
    if safe_rows:
        writer=csv.DictWriter(output,fieldnames=list(safe_rows[0].keys())); writer.writeheader(); writer.writerows(safe_rows)
    return StreamingResponse(iter([output.getvalue()]),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{resource}.csv"'})

@router.get('/permissions/matrix', summary='View role x resource x action permissions')
async def permission_matrix(user=Depends(require_roles('Super Admin','Admin')),db=Depends(get_db)):
    roles=(await db.execute(select(Role).where(Role.deleted_at.is_(None)).order_by(Role.name))).scalars().all()
    permissions=(await db.execute(select(Permission).where(Permission.deleted_at.is_(None)).order_by(Permission.resource,Permission.action))).scalars().all()
    link_stmt=select(RolePermission)
    if not user.is_superuser: link_stmt=link_stmt.where(or_(RolePermission.clinic_id==user.clinic_id,RolePermission.clinic_id.is_(None)))
    links=(await db.execute(link_stmt)).scalars().all()
    linked={(x.role_id,x.permission_id) for x in links if x.deleted_at is None}
    return {'roles':[{'id':r.id,'name':r.name} for r in roles], 'permissions':[{'id':p.id,'resource':p.resource,'action':p.action,'description':p.description} for p in permissions],
            'grants':[{'role_id':r.id,'permission_id':p.id,'enabled':(r.id,p.id) in linked} for r in roles for p in permissions]}

@router.get('/settings', summary='Read clinic system settings')
async def get_settings(user=Depends(require_roles('Super Admin','Admin')),db=Depends(get_db)):
    if not user.clinic_id: return []
    rows=(await db.execute(select(SystemSetting).where(SystemSetting.clinic_id==user.clinic_id,SystemSetting.deleted_at.is_(None)))).scalars().all()
    return [{'id':r.id,'key':r.key,'value':r.value_json,'updated_at':r.updated_at} for r in rows]

ACTION_LABELS = {
    'read': 'View',
    'create': 'Add',
    'update': 'Edit',
    'delete': 'Delete',
    'export': 'Export',
}


def _friendly_resource(name: str) -> str:
    return name.replace('_', ' ').title()


async def _enrich_admin_items(db, resource: str, rows: list[Any], items: list[dict[str, Any]]) -> None:
    if not rows or not items:
        return
    if resource == 'users':
        user_ids = [row.id for row in rows]
        role_rows = await db.execute(
            select(UserRole.user_id, Role.name)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id.in_(user_ids), UserRole.deleted_at.is_(None), Role.deleted_at.is_(None))
        )
        role_map: dict[int, set[str]] = {}
        for user_id, role_name in role_rows.all():
            role_map.setdefault(user_id, set()).add(role_name)
        for item in items:
            item['role_names'] = sorted(role_map.get(item['id'], set()))
    elif resource == 'user_roles':
        user_ids = {item.get('user_id') for item in items if item.get('user_id')}
        role_ids = {item.get('role_id') for item in items if item.get('role_id')}
        user_map = {}
        role_map_by_id = {}
        if user_ids:
            u_rows = (await db.execute(select(User.id, User.full_name, User.username).where(User.id.in_(user_ids)))).all()
            user_map = {uid: f'{full_name} (@{username})' if full_name else f'@{username}' for uid, full_name, username in u_rows}
        if role_ids:
            r_rows = (await db.execute(select(Role.id, Role.name).where(Role.id.in_(role_ids)))).all()
            role_map_by_id = {rid: name for rid, name in r_rows}
        for item in items:
            item['user_label'] = user_map.get(item.get('user_id'), f"User #{item.get('user_id')}")
            item['role_name'] = role_map_by_id.get(item.get('role_id'), f"Role #{item.get('role_id')}")
    elif resource == 'role_permissions':
        role_ids = {item.get('role_id') for item in items if item.get('role_id')}
        perm_ids = {item.get('permission_id') for item in items if item.get('permission_id')}
        role_map_by_id = {}
        perm_map = {}
        if role_ids:
            r_rows = (await db.execute(select(Role.id, Role.name).where(Role.id.in_(role_ids)))).all()
            role_map_by_id = {rid: name for rid, name in r_rows}
        if perm_ids:
            p_rows = (await db.execute(select(Permission.id, Permission.resource, Permission.action).where(Permission.id.in_(perm_ids)))).all()
            perm_map = {pid: (res, act) for pid, res, act in p_rows}
        for item in items:
            item['role_name'] = role_map_by_id.get(item.get('role_id'), f"Role #{item.get('role_id')}")
            res, act = perm_map.get(item.get('permission_id'), ('', ''))
            if res:
                verb = ACTION_LABELS.get(act, act.title())
                item['permission_label'] = f'{verb} {_friendly_resource(res)}'
                item['permission_action'] = verb
                item['permission_resource'] = _friendly_resource(res)
            else:
                item['permission_label'] = f"Permission #{item.get('permission_id')}"
                item['permission_action'] = '—'
                item['permission_resource'] = '—'
    elif resource == 'permissions':
        for item in items:
            act = str(item.get('action') or '')
            res = str(item.get('resource') or '')
            verb = ACTION_LABELS.get(act, act.title())
            item['action_label'] = verb
            item['friendly_name'] = f'{verb} {_friendly_resource(res)}' if res else verb


@router.get('/{resource}', summary='Search, filter, sort and paginate any resource')
async def list_resource(resource: str, search: str | None = Query(None, max_length=120), status_filter: str | None = Query(None, alias='status'), include_deleted: bool = Query(False),
                        sort_by: str = Query('id'), direction: str = Query('desc', pattern='^(asc|desc)$'),
                        skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                        user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model = _get_model(resource); stmt = select(model)
    if not include_deleted: stmt=stmt.where(model.deleted_at.is_(None))
    stmt = _scope(stmt,model,user)
    if status_filter and 'status' in model.__table__.c: stmt = stmt.where(getattr(model,'status') == status_filter)
    if search:
        text_columns = [c for c in model.__table__.columns if str(c.type).upper().startswith(('VARCHAR','TEXT'))]
        if text_columns: stmt = stmt.where(or_(*[c.ilike(f'%{search}%') for c in text_columns[:8]]))
    if sort_by not in model.__table__.c: raise HTTPException(422, 'Invalid sort_by column')
    column = model.__table__.c[sort_by]
    stmt = stmt.order_by(column.asc() if direction == 'asc' else column.desc()).offset(skip).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    items = [_admin_snapshot(row, resource) for row in rows]
    # Enrich user and RBAC link resources with human-readable labels so administrators
    # never have to interpret raw numeric user_id, role_id or permission_id values.
    await _enrich_admin_items(db, resource, rows, items)
    return {'items':items, 'skip':skip, 'limit':limit}

@router.post('/settings', summary='Create or update a clinic system setting')
async def set_setting(payload: dict[str,Any],request:Request,user=Depends(require_roles('Super Admin','Admin')),db=Depends(get_db)):
    key=payload.get('key'); value=payload.get('value')
    if not isinstance(key,str) or not 2<=len(key)<=100: raise HTTPException(422,'key must be between 2 and 100 characters')
    if not user.clinic_id: raise HTTPException(403,'User is not assigned to a clinic')
    row=await db.scalar(select(SystemSetting).where(SystemSetting.clinic_id==user.clinic_id,SystemSetting.key==key))
    before=row_snapshot(row) if row else None
    if row: row.value_json=value; row.updated_by_id=user.id
    else: row=SystemSetting(clinic_id=user.clinic_id,key=key,value_json=value,updated_by_id=user.id); db.add(row)
    await db.flush(); await db.refresh(row)
    write_audit(db,user.id,'system_setting_update','system_settings',row.id,before,row_snapshot(row),request,user.clinic_id)
    await db.commit(); return row_snapshot(row)


@router.post('/{resource}', status_code=201, summary='Create a resource record with generated Pydantic validation')
async def create_resource(resource: str, payload: dict[str, Any], request: Request, user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model = _get_model(resource); schemas = SCHEMA_REGISTRY[resource]
    try: validated = schemas['create'].model_validate(payload)
    except Exception as exc: raise HTTPException(422, detail=str(exc))
    values = validated.model_dump(exclude_unset=True)
    if 'clinic_id' in model.__table__.c and not user.is_superuser: values['clinic_id'] = user.clinic_id
    elif 'clinic_id' in model.__table__.c and values.get('clinic_id') is None: values['clinic_id'] = user.clinic_id
    if 'created_by_id' in model.__table__.c and values.get('created_by_id') is None: values['created_by_id'] = user.id
    if resource == 'users':
        values['hashed_password'] = hash_password(secrets.token_urlsafe(24))
        values['must_change_password'] = True
    row = model(**values); db.add(row)
    try:
        await db.flush()
    except Exception as exc:
        await db.rollback(); raise HTTPException(409, f'Could not create record due to a uniqueness or relationship conflict: {exc.__class__.__name__}')
    await db.refresh(row)
    write_audit(db,user.id,'create',resource,row.id,after=row_snapshot(row),request=request,clinic_id=user.clinic_id)
    await db.commit(); await db.refresh(row)
    return _admin_snapshot(row, resource)

@router.get('/{resource}/{record_id}', summary='Get one record')
async def get_resource(resource: str, record_id: int = Path(..., gt=0), user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model = _get_model(resource); row = await db.get(model,record_id)
    if not row or row.deleted_at: raise HTTPException(404,'Record not found')
    if not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id: raise HTTPException(404,'Record not found')
    item = _admin_snapshot(row, resource)
    await _enrich_admin_items(db, resource, [row], [item])
    return item

@router.patch('/{resource}/{record_id}', summary='Validate and update any record')
async def update_resource(resource: str, record_id: int, payload: dict[str, Any], request: Request,
                          user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model = _get_model(resource); row = await db.get(model,record_id)
    if not row or row.deleted_at: raise HTTPException(404,'Record not found')
    if not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id: raise HTTPException(404,'Record not found')
    try: validated = SCHEMA_REGISTRY[resource]['update'].model_validate(payload)
    except Exception as exc: raise HTTPException(422,detail=str(exc))
    before = row_snapshot(row)
    for key,value in validated.model_dump(exclude_unset=True).items():
        if key in model.__table__.c and key not in {'clinic_id'}: setattr(row,key,value)
    try: await db.flush()
    except Exception as exc:
        await db.rollback(); raise HTTPException(409,f'Update conflicts with a database constraint: {exc.__class__.__name__}')
    await db.refresh(row)
    write_audit(db,user.id,'update',resource,row.id,before,row_snapshot(row),request,user.clinic_id)
    await db.commit(); await db.refresh(row); return _admin_snapshot(row, resource)

@router.delete('/{resource}/{record_id}', status_code=204, summary='Soft-delete a record')
async def soft_delete_resource(resource: str, record_id: int, request: Request, user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model=_get_model(resource); row=await db.get(model,record_id)
    if not row or row.deleted_at: raise HTTPException(404,'Record not found')
    if not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id: raise HTTPException(404,'Record not found')
    before=row_snapshot(row); row.deleted_at=datetime.utcnow()
    write_audit(db,user.id,'soft_delete',resource,row.id,before,row_snapshot(row),request,user.clinic_id); await db.commit()

@router.post('/{resource}/{record_id}/restore', summary='Restore a soft-deleted record')
async def restore_resource(resource: str, record_id: int, request: Request, user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model=_get_model(resource); row=await db.get(model,record_id)
    if not row or not row.deleted_at: raise HTTPException(404,'Deleted record not found')
    before=row_snapshot(row); row.deleted_at=None
    write_audit(db,user.id,'restore',resource,row.id,before,row_snapshot(row),request,user.clinic_id); await db.commit()
    return row_snapshot(row)

@router.delete('/{resource}/{record_id}/permanent', status_code=204, summary='Permanently delete a record after explicit confirmation')
async def permanent_delete_resource(request: Request, resource: str, record_id: int, confirm: bool = Query(False),
                                    user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    if not confirm: raise HTTPException(400,'Pass confirm=true after reviewing the permanent deletion warning')
    model=_get_model(resource); row=await db.get(model,record_id)
    if not row or (not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id): raise HTTPException(404,'Record not found')
    before=row_snapshot(row)
    write_audit(db,user.id,'permanent_delete',resource,row.id,before,None,request,user.clinic_id)
    await db.delete(row)
    try: await db.commit()
    except Exception as exc: await db.rollback(); raise HTTPException(409,f'Record is still referenced by related data: {exc.__class__.__name__}')

@router.post('/{resource}/bulk', summary='Bulk soft-delete or restore records')
async def bulk_action(resource: str, payload: dict[str, Any], request: Request, user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    model=_get_model(resource); ids=payload.get('ids'); action=payload.get('action')
    if not isinstance(ids,list) or not ids or len(ids)>500 or not all(isinstance(x,int) and x>0 for x in ids): raise HTTPException(422,'ids must contain 1 to 500 positive integer IDs')
    if action not in {'soft_delete','restore'}: raise HTTPException(422,'action must be soft_delete or restore')
    stmt=select(model).where(model.id.in_(ids))
    stmt=_scope(stmt,model,user)
    result=await db.execute(stmt)
    rows=result.scalars().all(); now=datetime.utcnow()
    for row in rows:
        before=row_snapshot(row); row.deleted_at=now if action=='soft_delete' else None
        write_audit(db,user.id,action,resource,row.id,before,row_snapshot(row),request,user.clinic_id)
    await db.commit(); return {'updated':len(rows),'action':action}

@router.put('/permissions/matrix', summary='Replace a role permission set')
async def update_permission_matrix(payload: PermissionMatrixPayload, request: Request, user=Depends(require_roles('Super Admin','Admin')), db=Depends(get_db)):
    role=await db.get(Role,payload.role_id)
    if not role: raise HTTPException(404,'Role not found')
    if role.name == 'Super Admin' and not user.is_superuser:
        raise HTTPException(403, 'Only a Super Admin can change Super Admin permissions')
    if len(set(payload.permission_ids)) != len(payload.permission_ids): raise HTTPException(422,'Duplicate permission IDs are not allowed')
    delete_stmt=__import__('sqlalchemy').delete(RolePermission).where(RolePermission.role_id==role.id)
    if not user.is_superuser: delete_stmt=delete_stmt.where(RolePermission.clinic_id==user.clinic_id)
    await db.execute(delete_stmt)
    for permission_id in payload.permission_ids:
        permission=await db.get(Permission,permission_id)
        if not permission: raise HTTPException(422,f'Unknown permission id {permission_id}')
        db.add(RolePermission(role_id=role.id,permission_id=permission_id,clinic_id=None if user.is_superuser else user.clinic_id))
    write_audit(db,user.id,'permission_matrix_update','role_permissions',role.id,after={'permission_ids':payload.permission_ids},request=request,clinic_id=user.clinic_id)
    await db.commit(); return {'role_id':role.id,'permission_ids':payload.permission_ids}

@router.post('/users/{user_id}/reset-password', summary='Reset a user password and require change on next login')
async def reset_password(user_id: int, payload: ResetPasswordPayload, request: Request, user=Depends(require_roles('Super Admin','Admin')),db=Depends(get_db)):
    target=await db.get(User,user_id)
    if not target or (not user.is_superuser and target.clinic_id != user.clinic_id): raise HTTPException(404,'User not found')
    before={'id':target.id,'email':target.email}; target.hashed_password=hash_password(payload.new_password); target.must_change_password=True
    tokens=(await db.execute(select(RefreshToken).where(RefreshToken.user_id==target.id,RefreshToken.revoked_at.is_(None)))).scalars().all()
    for token in tokens: token.revoked_at=datetime.utcnow()
    write_audit(db,user.id,'password_reset','users',target.id,before,{'password_changed':True,'must_change_password':True},request,user.clinic_id)
    await db.commit(); return {'user_id':target.id,'sessions_revoked':len(tokens),'must_change_password':True}

@router.post('/users/{user_id}/force-logout', summary='Revoke all active refresh tokens for a user')
async def force_logout(user_id: int, request: Request, user=Depends(require_roles('Super Admin','Admin')),db=Depends(get_db)):
    target=await db.get(User,user_id)
    if not target or (not user.is_superuser and target.clinic_id != user.clinic_id): raise HTTPException(404,'User not found')
    tokens=(await db.execute(select(RefreshToken).where(RefreshToken.user_id==target.id,RefreshToken.revoked_at.is_(None)))).scalars().all()
    for token in tokens: token.revoked_at=datetime.utcnow()
    write_audit(db,user.id,'force_logout','users',target.id,after={'revoked_sessions':len(tokens)},request=request,clinic_id=user.clinic_id)
    await db.commit(); return {'user_id':target.id,'revoked_sessions':len(tokens)}

@router.put('/users/{user_id}/roles', summary='Assign clinic roles to a user and audit the change')
async def assign_user_roles(user_id: int = Path(..., gt=0), payload: UserRoleAssignmentPayload = ...,
                            request: Request = ..., user=Depends(require_roles('Super Admin', 'Admin')), db=Depends(get_db)):
    target = await db.get(User, user_id)
    if not target or (not user.is_superuser and target.clinic_id != user.clinic_id):
        raise HTTPException(404, 'User not found')
    if not user.is_superuser:
        target_has_platform_role = await db.scalar(select(UserRole.id).join(Role, Role.id == UserRole.role_id).where(
            UserRole.user_id == target.id, UserRole.deleted_at.is_(None), Role.name == 'Super Admin'))
        if target.is_superuser or target_has_platform_role:
            raise HTTPException(403, 'Only a Super Admin can manage a Super Admin account')
    if len(set(payload.role_ids)) != len(payload.role_ids):
        raise HTTPException(422, 'Duplicate role IDs are not allowed')
    roles = (await db.execute(select(Role).where(Role.id.in_(payload.role_ids), Role.deleted_at.is_(None)))).scalars().all()
    if len(roles) != len(payload.role_ids):
        raise HTTPException(422, 'One or more selected roles do not exist')
    if not user.is_superuser and any(role.name == 'Super Admin' for role in roles):
        raise HTTPException(403, 'Only a Super Admin can assign the Super Admin role')
    existing = (await db.execute(select(UserRole).where(UserRole.user_id == target.id))).scalars().all()
    before_ids = sorted(link.role_id for link in existing if link.deleted_at is None)
    requested = set(payload.role_ids)
    for link in existing:
        if link.role_id in requested:
            link.deleted_at = None
        elif link.deleted_at is None:
            link.deleted_at = datetime.utcnow()
    existing_ids = {link.role_id for link in existing}
    for role_id in requested - existing_ids:
        db.add(UserRole(user_id=target.id, role_id=role_id, clinic_id=target.clinic_id))
    after_ids = sorted(requested)
    write_audit(db, user.id, 'user_roles_assigned', 'user_roles', target.id,
                before={'role_ids': before_ids}, after={'role_ids': after_ids}, request=request,
                clinic_id=user.clinic_id)
    await db.commit()
    return {'user_id': target.id, 'role_ids': after_ids}


@router.patch('/users/{user_id}/status', summary='Activate or deactivate a clinic user and revoke sessions')
async def set_user_status(user_id: int = Path(..., gt=0), payload: UserActivationPayload = ...,
                          request: Request = ..., user=Depends(require_roles('Super Admin', 'Admin')), db=Depends(get_db)):
    target = await db.get(User, user_id)
    if not target or (not user.is_superuser and target.clinic_id != user.clinic_id):
        raise HTTPException(404, 'User not found')
    if target.id == user.id and not payload.is_active:
        raise HTTPException(409, 'You cannot deactivate your own account')
    if not user.is_superuser:
        target_has_platform_role = await db.scalar(select(UserRole.id).join(Role, Role.id == UserRole.role_id).where(
            UserRole.user_id == target.id, UserRole.deleted_at.is_(None), Role.name == 'Super Admin'))
        if target.is_superuser or target_has_platform_role:
            raise HTTPException(403, 'Only a Super Admin can deactivate a Super Admin account')
    before = {'is_active': target.is_active}
    target.is_active = payload.is_active
    revoked = 0
    if not payload.is_active:
        tokens = (await db.execute(select(RefreshToken).where(
            RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None)))).scalars().all()
        for token in tokens:
            token.revoked_at = datetime.utcnow()
        revoked = len(tokens)
    write_audit(db, user.id, 'user_status_changed', 'users', target.id, before,
                {'is_active': target.is_active, 'revoked_sessions': revoked}, request, user.clinic_id)
    await db.commit()
    return {'user_id': target.id, 'is_active': target.is_active, 'revoked_sessions': revoked}


@router.post('/users/{user_id}/impersonate', summary='Start a fully audited admin impersonation session')
async def impersonate(user_id: int,payload: ImpersonatePayload,request: Request,user=Depends(require_roles('Super Admin')),db=Depends(get_db)):
    target=await db.get(User,user_id)
    if not target or not target.is_active: raise HTTPException(404,'Active target user not found')
    session=ImpersonationSession(admin_user_id=user.id,target_user_id=target.id,started_at=datetime.utcnow(),reason=payload.reason,
                                ip_address=request.client.host if request.client else None,clinic_id=user.clinic_id)
    db.add(session); await db.flush()
    write_audit(db,user.id,'impersonation_start','impersonation_sessions',session.id,after={'target_user_id':target.id,'reason':payload.reason},request=request,clinic_id=user.clinic_id)
    await db.commit()
    token=create_access_token(str(target.id),{'impersonator_id':user.id,'impersonation_session_id':session.id})
    return {'access_token':token,'token_type':'bearer','impersonating':True,'banner':f'You are viewing as {target.full_name}','session_id':session.id,'original_admin_id':user.id}

