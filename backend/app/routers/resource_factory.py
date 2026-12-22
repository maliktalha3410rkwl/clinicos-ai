from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request
from sqlalchemy import select, or_
from app.core.database import get_db
from app.core.dependencies import require_permission
from app.models import MODEL_REGISTRY
from app.schemas import SCHEMA_REGISTRY
from app.services.audit import row_snapshot, write_audit

def _handlers(model, table_name: str):
    resource_name = table_name
    schema = SCHEMA_REGISTRY[table_name]

    async def list_rows(search: str | None = Query(None, max_length=100), skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                        user=Depends(require_permission(resource_name, 'read')), db=Depends(get_db)):
        stmt = select(model).where(model.deleted_at.is_(None))
        if not user.is_superuser:
            if 'clinic_id' in model.__table__.c:
                stmt = stmt.where(model.clinic_id == user.clinic_id) if user.clinic_id else stmt.where(model.id == -1)
        if search:
            candidates = [c for c in model.__table__.columns if str(c.type).upper().startswith(('VARCHAR','TEXT'))]
            if candidates: stmt = stmt.where(or_(*[c.ilike(f'%{search}%') for c in candidates[:5]]))
        result = await db.execute(stmt.order_by(model.id.desc()).offset(skip).limit(limit))
        return [row_snapshot(x) for x in result.scalars().all()]

    async def create_row(payload: dict, request: Request, user=Depends(require_permission(resource_name, 'create')), db=Depends(get_db)):
        try: validated = schema['create'].model_validate(payload)
        except Exception as exc: raise HTTPException(422, str(exc))
        values = validated.model_dump(exclude_unset=True)
        if 'clinic_id' in model.__table__.c and not user.is_superuser: values['clinic_id'] = user.clinic_id
        elif 'clinic_id' in model.__table__.c and 'clinic_id' not in values: values['clinic_id'] = user.clinic_id
        if 'created_by_id' in model.__table__.c and values.get('created_by_id') is None: values['created_by_id'] = user.id
        if table_name == 'users':
            from app.core.security import hash_password
            import secrets
            values['hashed_password'] = hash_password(secrets.token_urlsafe(32))
            values['must_change_password'] = True
        row = model(**values); db.add(row); await db.flush()
        await db.refresh(row)
        write_audit(db, user.id, 'create', table_name, row.id, after=row_snapshot(row), request=request, clinic_id=user.clinic_id)
        await db.commit(); await db.refresh(row); return row_snapshot(row)

    async def get_row(record_id: int = Path(..., gt=0), user=Depends(require_permission(resource_name, 'read')), db=Depends(get_db)):
        row = await db.get(model, record_id)
        if not row or row.deleted_at: raise HTTPException(404, 'Record not found')
        if not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id: raise HTTPException(404, 'Record not found')
        return row_snapshot(row)

    async def update_row(request: Request, record_id: int = Path(..., gt=0), payload: dict = Body(...),
                         user=Depends(require_permission(resource_name, 'update')), db=Depends(get_db)):
        row = await db.get(model, record_id)
        if not row or row.deleted_at: raise HTTPException(404, 'Record not found')
        if not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id: raise HTTPException(404, 'Record not found')
        try: validated = schema['update'].model_validate(payload or {})
        except Exception as exc: raise HTTPException(422, str(exc))
        before = row_snapshot(row)
        for key, value in validated.model_dump(exclude_unset=True).items():
            if key in model.__table__.c and key not in {'clinic_id', 'id', 'created_at', 'updated_at', 'deleted_at'}:
                setattr(row, key, value)
        try: await db.flush()
        except Exception as exc:
            await db.rollback(); raise HTTPException(409, f'Resource update conflicts with a database constraint: {exc.__class__.__name__}')
        await db.refresh(row)
        write_audit(db, user.id, 'update', table_name, row.id, before, row_snapshot(row), request, user.clinic_id)
        await db.commit(); await db.refresh(row); return row_snapshot(row)

    async def delete_row(request: Request, record_id: int = Path(..., gt=0),
                         user=Depends(require_permission(resource_name, 'delete')), db=Depends(get_db)):
        row = await db.get(model, record_id)
        if not row or row.deleted_at: raise HTTPException(404, 'Record not found')
        if not user.is_superuser and 'clinic_id' in model.__table__.c and row.clinic_id != user.clinic_id: raise HTTPException(404, 'Record not found')
        if 'deleted_at' not in model.__table__.c: raise HTTPException(409, 'This resource does not support soft deletion')
        before = row_snapshot(row); row.deleted_at = datetime.utcnow()
        write_audit(db, user.id, 'soft_delete', table_name, row.id, before, row_snapshot(row), request, user.clinic_id)
        await db.commit()

    return list_rows, create_row, get_row, update_row, delete_row

def build_resource_router(prefix: str, tag: str, resources: list[str]) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    for table_name in resources:
        model = next((m for m in MODEL_REGISTRY.values() if m.__tablename__ == table_name), None)
        if model is None: continue
        list_rows, create_row, get_row, update_row, delete_row = _handlers(model, table_name)
        router.add_api_route(f'/{table_name}', list_rows, methods=['GET'], name=f'list_{table_name}', summary=f'List {table_name}')
        router.add_api_route(f'/{table_name}', create_row, methods=['POST'], status_code=201, name=f'create_{table_name}', summary=f'Create {table_name}')
        router.add_api_route(f'/{table_name}/{{record_id}}', get_row, methods=['GET'], name=f'get_{table_name}', summary=f'Get {table_name} record')
        router.add_api_route(f'/{table_name}/{{record_id}}', update_row, methods=['PATCH'], name=f'update_{table_name}', summary=f'Update {table_name} record')
        router.add_api_route(f'/{table_name}/{{record_id}}', delete_row, methods=['DELETE'], status_code=204, name=f'delete_{table_name}', summary=f'Soft-delete {table_name} record')
    return router
