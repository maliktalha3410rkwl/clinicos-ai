from __future__ import annotations
from decimal import Decimal
from sqlalchemy import select
from app.models import Invoice, InvoiceItem

async def recalculate_invoice(db, invoice: Invoice) -> Invoice:
    items=(await db.execute(select(InvoiceItem).where(InvoiceItem.invoice_id==invoice.id,InvoiceItem.deleted_at.is_(None)))).scalars().all()
    subtotal=sum((Decimal(str(item.quantity))*Decimal(str(item.unit_price)) for item in items),Decimal('0'))
    invoice.subtotal=subtotal.quantize(Decimal('0.01'))
    invoice.total=(invoice.subtotal+Decimal(str(invoice.tax or 0))-Decimal(str(invoice.discount or 0))).quantize(Decimal('0.01'))
    if invoice.total < 0: raise ValueError('Invoice total cannot be negative')
    await db.flush()
    return invoice
