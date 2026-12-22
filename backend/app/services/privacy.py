from __future__ import annotations
from datetime import datetime, timedelta
from sqlalchemy import select
from app.models import ConsentRecord

async def has_active_consent(db, patient_id: int, consent_type: str) -> bool:
    row=await db.scalar(select(ConsentRecord).where(ConsentRecord.patient_id==patient_id,
        ConsentRecord.consent_type==consent_type,ConsentRecord.granted.is_(True),
        ConsentRecord.revoked_at.is_(None),ConsentRecord.deleted_at.is_(None)).order_by(ConsentRecord.signed_at.desc()))
    return row is not None

def retention_cutoff(days: int) -> datetime:
    if days < 1: raise ValueError('Retention period must be at least one day')
    return datetime.utcnow()-timedelta(days=days)
