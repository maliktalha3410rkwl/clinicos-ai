from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func

from app.core.database import get_db
from app.core.dependencies import require_roles, require_permission, user_roles
from app.models import (
    InventoryItem, Medication, Patient, Prescription, PrescriptionItem,
    Invoice, InvoiceItem, Payment, StockMovement, Clinic, User, Sale, SaleItem,
)
from app.routers.resource_factory import build_resource_router
from app.services.audit import row_snapshot, write_audit
from app.services.payments import payment_service

router = build_resource_router('/pharmacy', 'Pharmacy & Inventory', [
    'medications', 'prescriptions', 'prescription_items', 'inventory_items', 'stock_movements', 'suppliers', 'sales', 'sale_items'
])
# Remove the generic list_prescriptions route so the enriched active-prescriptions
# queue handler below serves GET /api/v1/pharmacy/prescriptions with patient_name and items.
router.routes[:] = [
    r for r in router.routes
    if not (getattr(r, 'path', None) == '/pharmacy/prescriptions' and 'GET' in (getattr(r, 'methods', None) or set()))
]

MONEY = Decimal('0.01')


class CheckoutLine(BaseModel):
    model_config = ConfigDict(extra='forbid')
    inventory_item_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, le=10000)


class CheckoutPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    patient_id: int = Field(gt=0)
    items: list[CheckoutLine] = Field(min_length=1, max_length=100)
    payment_method: Literal['cash', 'card', 'bank_transfer', 'mobile_wallet', 'insurance'] = 'cash'
    amount_paid: Decimal | None = Field(default=None, ge=0)
    tax: Decimal = Field(default=Decimal('0'), ge=0)
    discount: Decimal = Field(default=Decimal('0'), ge=0)
    reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)


class StockReceivePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    inventory_item_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, le=100000)
    reference: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=255)


class DispensePayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    payment_method: Literal['cash', 'card', 'bank_transfer', 'mobile_wallet', 'insurance'] = 'cash'
    amount_paid: Decimal | None = Field(default=None, ge=0)


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(MONEY, rounding=ROUND_HALF_UP)


def _tenant_filter(user, model):
    if not user.is_superuser:
        return model.clinic_id == user.clinic_id
    return None


async def _process_checkout(payload: CheckoutPayload, request: Request, user, db, encounter_id: int | None = None, prescription=None):
    patient = await db.get(Patient, payload.patient_id)
    if not patient or patient.deleted_at is not None:
        raise HTTPException(404, 'Patient not found')
    if not user.is_superuser and patient.clinic_id != user.clinic_id:
        raise HTTPException(404, 'Patient not found')

    roles = await user_roles(db, user.id)
    if roles == {'Patient'} and patient.portal_user_id != user.id:
        raise HTTPException(403, 'Patients can only pay for their own records')

    combined: dict[int, Decimal] = {}
    for line in payload.items:
        combined[line.inventory_item_id] = combined.get(line.inventory_item_id, Decimal('0')) + line.quantity

    subtotal = Decimal('0.00')
    resolved_lines = []
    for inventory_id, quantity in combined.items():
        stmt = select(InventoryItem).where(InventoryItem.id == inventory_id, InventoryItem.deleted_at.is_(None)).with_for_update()
        if not user.is_superuser:
            stmt = stmt.where(InventoryItem.clinic_id == user.clinic_id)
        inventory = await db.scalar(stmt)
        if not inventory:
            raise HTTPException(404, f'Inventory item {inventory_id} was not found')
        if inventory.expiry_date and inventory.expiry_date < date.today():
            raise HTTPException(409, f'{inventory.name} is expired and cannot be sold')
        if Decimal(str(inventory.quantity_on_hand)) < quantity:
            raise HTTPException(409, f'Insufficient stock for {inventory.name}. Available: {inventory.quantity_on_hand}')
        medication = await db.get(Medication, inventory.medication_id) if inventory.medication_id else None
        if medication and (not medication.is_active or medication.deleted_at is not None):
            raise HTTPException(409, f'{inventory.name} is inactive')
        unit_price = _money(medication.unit_price if medication else inventory.unit_cost)
        line_total = (unit_price * quantity).quantize(MONEY, rounding=ROUND_HALF_UP)
        subtotal += line_total
        resolved_lines.append((inventory, medication, quantity, unit_price, line_total))

    tax = _money(payload.tax)
    discount = _money(payload.discount)
    if discount > subtotal + tax:
        raise HTTPException(422, 'Discount cannot exceed subtotal plus tax')
    total = (subtotal + tax - discount).quantize(MONEY, rounding=ROUND_HALF_UP)
    amount_received = total if payload.amount_paid is None else _money(payload.amount_paid)
    if payload.payment_method != 'cash' and amount_received > total:
        raise HTTPException(422, 'Non-cash payment cannot exceed invoice total')
    if amount_received < 0:
        raise HTTPException(422, 'Amount received cannot be negative')

    # Cash is settled immediately. External methods remain pending until a
    # provider integration/webhook verifies them; they are never marked paid
    # merely because an operator typed an amount into the checkout form.
    payment_result = None
    amount_paid = Decimal('0.00')
    change_due = Decimal('0.00')
    if amount_received > 0:
        if payload.payment_method == 'cash':
            amount_paid = min(amount_received, total)
            change_due = max(Decimal('0.00'), amount_received - total).quantize(MONEY)
            payment_result = await payment_service.collect('cash', amount_paid, payload.reference)
        else:
            payment_result = await payment_service.collect(payload.payment_method, amount_received, payload.reference)
    status_value = 'paid' if amount_paid == total else 'partial' if amount_paid > 0 else 'unpaid'

    invoice_number = f'CL-{datetime.utcnow():%Y%m%d}-{uuid4().hex[:8].upper()}'
    invoice = Invoice(
        patient_id=patient.id, encounter_id=encounter_id, invoice_number=invoice_number,
        subtotal=subtotal, tax=tax, discount=discount, total=total,
        status=status_value, clinic_id=user.clinic_id,
    )
    db.add(invoice)
    await db.flush()

    sale = Sale(
        invoice_id=invoice.id, patient_id=patient.id, cashier_user_id=user.id,
        sale_number=invoice_number, subtotal=subtotal, tax=tax, discount=discount,
        total=total, change_due=change_due, payment_status=status_value,
        clinic_id=user.clinic_id,
    )
    db.add(sale)
    await db.flush()

    receipt_lines = []
    for inventory, medication, quantity, unit_price, line_total in resolved_lines:
        description = inventory.name
        if medication:
            description = ' '.join(filter(None, [medication.brand_name, medication.generic_name, medication.strength, medication.dosage_form]))
        db.add(InvoiceItem(
            invoice_id=invoice.id, description=description[:255], quantity=float(quantity),
            unit_price=unit_price, line_total=line_total, clinic_id=user.clinic_id,
        ))
        db.add(SaleItem(
            sale_id=sale.id, inventory_item_id=inventory.id,
            medication_id=medication.id if medication else None,
            description=description[:255], quantity=float(quantity), unit_price=unit_price,
            discount=Decimal('0.00'), tax=Decimal('0.00'), line_total=line_total,
            clinic_id=user.clinic_id,
        ))
        inventory.quantity_on_hand = float(Decimal(str(inventory.quantity_on_hand)) - quantity)
        db.add(StockMovement(
            inventory_item_id=inventory.id, user_id=user.id, movement_type='sale',
            quantity=float(quantity), reference=invoice_number, notes='Pharmacy point-of-sale checkout',
            moved_at=datetime.utcnow(), clinic_id=user.clinic_id,
        ))
        receipt_lines.append({
            'inventory_item_id': inventory.id, 'name': description,
            'quantity': float(quantity), 'unit_price': float(unit_price), 'line_total': float(line_total),
            'remaining_stock': float(inventory.quantity_on_hand),
        })

    if payment_result is not None and amount_received > 0:
        db.add(Payment(
            invoice_id=invoice.id,
            amount=amount_paid if payment_result.status == 'posted' else amount_received,
            method=payment_result.method, reference=payment_result.reference,
            status=payment_result.status, paid_at=datetime.utcnow(), clinic_id=user.clinic_id,
        ))

    if prescription is not None:
        prescription.status = 'dispensed'
        write_audit(db, user.id, 'dispense_prescription', 'prescriptions', prescription.id,
                    before={'status': 'active'}, after={'status': 'dispensed', 'invoice_number': invoice_number},
                    request=request, clinic_id=user.clinic_id)
    write_audit(db, user.id, 'pharmacy_checkout', 'invoices', invoice.id,
                after={'invoice_number': invoice_number, 'patient_id': patient.id,
                       'sale_id': sale.id, 'total': float(total), 'amount_paid': float(amount_paid),
                       'amount_received': float(amount_received), 'change_due': float(change_due),
                       'payment_status': payment_result.status if payment_result else 'unpaid',
                       'items': receipt_lines}, request=request, clinic_id=user.clinic_id)
    await db.commit()
    await db.refresh(invoice)
    return {
        'invoice_id': invoice.id, 'invoice_number': invoice.invoice_number,
        'patient_id': patient.id, 'patient_name': f'{patient.first_name} {patient.last_name}',
        'subtotal': float(subtotal), 'tax': float(tax), 'discount': float(discount),
        'sale_id': sale.id, 'sale_number': sale.sale_number,
        'total': float(total), 'amount_paid': float(amount_paid),
        'amount_received': float(amount_received), 'change_due': float(change_due),
        'balance_due': float(total - amount_paid), 'status': status_value,
        'payment_status': payment_result.status if payment_result else 'unpaid',
        'payment_method': payload.payment_method if amount_paid else None,
        'created_at': invoice.created_at.isoformat() if invoice.created_at else datetime.utcnow().isoformat(),
        'items': receipt_lines, 'notes': payload.notes,
    }


@router.get('/catalog', summary='List sellable pharmacy items with stock and price')
async def pharmacy_catalog(search: str | None = Query(None, max_length=100), include_out_of_stock: bool = False,
                           user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist', 'Accountant', 'Doctor')),
                           db=Depends(get_db)):
    stmt = select(InventoryItem, Medication).outerjoin(Medication, Medication.id == InventoryItem.medication_id).where(
        InventoryItem.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(InventoryItem.clinic_id == user.clinic_id)
    rows = (await db.execute(stmt.order_by(InventoryItem.name))).all()
    result = []
    for item, med in rows:
        if not include_out_of_stock and float(item.quantity_on_hand) <= 0:
            continue
        name = item.name
        if med:
            name = ' '.join(filter(None, [med.brand_name, med.generic_name, med.strength, med.dosage_form]))
        if search and search.casefold() not in name.casefold() and search.casefold() not in item.sku.casefold():
            continue
        result.append({
            'inventory_item_id': item.id, 'medication_id': med.id if med else None,
            'sku': item.sku, 'name': name, 'quantity_on_hand': float(item.quantity_on_hand),
            'reorder_level': float(item.reorder_level), 'unit_price': float(med.unit_price if med else item.unit_cost),
            'expiry_date': item.expiry_date.isoformat() if item.expiry_date else None,
            'is_low_stock': float(item.quantity_on_hand) <= float(item.reorder_level),
        })
    return result


@router.get('/stock-report', summary='Stock report with low-stock and expiry alerts')
async def stock_report(user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist', 'Accountant')), db=Depends(get_db)):
    stmt = select(InventoryItem).where(InventoryItem.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(InventoryItem.clinic_id == user.clinic_id)
    items = (await db.execute(stmt.order_by(InventoryItem.name))).scalars().all()
    today = date.today()
    rows = []
    for item in items:
        qty = Decimal(str(item.quantity_on_hand or 0))
        unit_cost = Decimal(str(item.unit_cost or 0))
        days_to_expiry = (item.expiry_date - today).days if item.expiry_date else None
        rows.append({
            'id': item.id, 'sku': item.sku, 'name': item.name,
            'quantity_on_hand': float(qty), 'reorder_level': float(item.reorder_level or 0),
            'unit_cost': float(unit_cost), 'stock_value': float((qty * unit_cost).quantize(MONEY)),
            'expiry_date': item.expiry_date.isoformat() if item.expiry_date else None,
            'days_to_expiry': days_to_expiry,
            'low_stock': qty <= Decimal(str(item.reorder_level or 0)),
            'expired': bool(days_to_expiry is not None and days_to_expiry < 0),
            'expiring_soon': bool(days_to_expiry is not None and 0 <= days_to_expiry <= 30),
        })
    return {'items': rows, 'item_count': len(rows),
            'low_stock_count': sum(1 for row in rows if row['low_stock']),
            'expired_count': sum(1 for row in rows if row['expired']),
            'expiring_soon_count': sum(1 for row in rows if row['expiring_soon']),
            'stock_value': round(sum(row['stock_value'] for row in rows), 2)}


@router.get('/sales-report', summary='Pharmacy sale history with invoice, cashier and payment status')
async def sales_report(from_date: date | None = None, to_date: date | None = None,
                       user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist', 'Accountant')), db=Depends(get_db)):
    stmt = select(Sale, Patient.first_name, Patient.last_name, User.full_name).join(
        Patient, Patient.id == Sale.patient_id).join(User, User.id == Sale.cashier_user_id).where(Sale.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Sale.clinic_id == user.clinic_id)
    if from_date:
        stmt = stmt.where(Sale.created_at >= datetime.combine(from_date, time.min))
    if to_date:
        stmt = stmt.where(Sale.created_at < datetime.combine(to_date + timedelta(days=1), time.min))
    result = (await db.execute(stmt.order_by(Sale.created_at.desc()).limit(500))).all()
    return {'items': [
        {'sale_id': sale.id, 'sale_number': sale.sale_number, 'invoice_id': sale.invoice_id,
         'patient_id': sale.patient_id, 'patient_name': f'{first} {last}', 'cashier': cashier,
         'subtotal': float(sale.subtotal), 'tax': float(sale.tax), 'discount': float(sale.discount),
         'total': float(sale.total), 'change_due': float(sale.change_due),
         'payment_status': sale.payment_status, 'created_at': sale.created_at.isoformat() if sale.created_at else None}
        for sale, first, last, cashier in result
    ], 'count': len(result)}


@router.post('/checkout', status_code=201, summary='Complete a pharmacy sale, payment and stock deduction atomically')
async def checkout(payload: CheckoutPayload, request: Request,
                    user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist', 'Accountant')),
                    db=Depends(get_db)):
    return await _process_checkout(payload, request, user, db)


@router.post('/stock/receive', status_code=201, summary='Receive stock into an inventory item')
async def receive_stock(payload: StockReceivePayload, request: Request,
                        user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist')),
                        db=Depends(get_db)):
    stmt = select(InventoryItem).where(InventoryItem.id == payload.inventory_item_id, InventoryItem.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(InventoryItem.clinic_id == user.clinic_id)
    item = await db.scalar(stmt.with_for_update())
    if not item:
        raise HTTPException(404, 'Inventory item not found')
    before = row_snapshot(item)
    item.quantity_on_hand = float(Decimal(str(item.quantity_on_hand)) + payload.quantity)
    movement = StockMovement(
        inventory_item_id=item.id, user_id=user.id, movement_type='purchase',
        quantity=float(payload.quantity), reference=payload.reference, notes=payload.notes,
        moved_at=datetime.utcnow(), clinic_id=user.clinic_id,
    )
    db.add(movement)
    write_audit(db, user.id, 'stock_receive', 'inventory_items', item.id, before,
                {**row_snapshot(item), 'quantity_received': float(payload.quantity)}, request, user.clinic_id)
    await db.commit()
    return {'inventory_item_id': item.id, 'quantity_on_hand': item.quantity_on_hand, 'received': float(payload.quantity)}


@router.get('/prescriptions', summary='List active prescriptions for pharmacy dispensing')
async def active_prescriptions(user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist')), db=Depends(get_db)):
    stmt = select(Prescription).where(Prescription.status == 'active', Prescription.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Prescription.clinic_id == user.clinic_id)
    prescriptions = (await db.execute(stmt.order_by(Prescription.issued_at.desc()).limit(200))).scalars().all()
    output = []
    for prescription in prescriptions:
        patient = await db.get(Patient, prescription.patient_id)
        items = (await db.execute(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id))).scalars().all()
        med_items = []
        for item in items:
            med = await db.get(Medication, item.medication_id)
            med_items.append({'id': item.id, 'medication_id': item.medication_id,
                              'medication': med.generic_name if med else 'Unknown medication',
                              'strength': med.strength if med else None, 'dose': item.dose,
                              'frequency': item.frequency, 'quantity': item.quantity,
                              'instructions': item.instructions})
        output.append({'id': prescription.id, 'patient_id': prescription.patient_id,
                       'patient_name': f'{patient.first_name} {patient.last_name}' if patient else 'Unknown',
                       'doctor_id': prescription.doctor_id, 'issued_at': prescription.issued_at,
                       'status': prescription.status, 'items': med_items})
    return output


@router.get('/receipts/{invoice_id}', summary='Get printable pharmacy receipt for an invoice')
async def receipt(invoice_id: int, user=Depends(require_permission('invoices', 'read')), db=Depends(get_db)):
    stmt = select(Invoice).where(Invoice.id == invoice_id, Invoice.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Invoice.clinic_id == user.clinic_id)
    invoice = await db.scalar(stmt)
    if not invoice:
        raise HTTPException(404, 'Receipt not found')
    roles = await user_roles(db, user.id)
    patient = await db.get(Patient, invoice.patient_id)
    if roles == {'Patient'} and (not patient or patient.portal_user_id != user.id):
        raise HTTPException(404, 'Receipt not found')
    items = (await db.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id))).scalars().all()
    payments = (await db.execute(select(Payment).where(Payment.invoice_id == invoice.id))).scalars().all()
    clinic = await db.get(Clinic, invoice.clinic_id) if invoice.clinic_id else None
    return {
        'clinic_name': clinic.name if clinic else 'ClinicOS Clinic', 'currency': clinic.currency if clinic else 'PKR',
        'invoice_id': invoice.id, 'invoice_number': invoice.invoice_number,
        'patient_name': f'{patient.first_name} {patient.last_name}' if patient else 'Patient',
        'patient_mrn': patient.mrn if patient else None,
        'created_at': invoice.created_at.isoformat() if invoice.created_at else None,
        'subtotal': float(invoice.subtotal), 'tax': float(invoice.tax), 'discount': float(invoice.discount),
        'total': float(invoice.total), 'status': invoice.status,
        'items': [{'description': i.description, 'quantity': i.quantity, 'unit_price': float(i.unit_price),
                   'line_total': float(i.line_total)} for i in items],
        'payments': [{'amount': float(p.amount), 'method': p.method, 'reference': p.reference,
                      'paid_at': p.paid_at.isoformat() if p.paid_at else None} for p in payments],
        'balance_due': max(0, float(invoice.total) - sum(float(p.amount) for p in payments if p.status == 'posted')),
    }


@router.post('/prescriptions/{prescription_id}/dispense', status_code=201,
             summary='Dispense an active prescription using available pharmacy stock')
async def dispense_prescription(prescription_id: int, payload: DispensePayload, request: Request,
                                user=Depends(require_roles('Super Admin', 'Admin', 'Pharmacist')),
                                db=Depends(get_db)):
    stmt = select(Prescription).where(Prescription.id == prescription_id, Prescription.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Prescription.clinic_id == user.clinic_id)
    prescription = await db.scalar(stmt.with_for_update())
    if not prescription:
        raise HTTPException(404, 'Prescription not found')
    if prescription.status != 'active':
        raise HTTPException(409, 'Only active prescriptions can be dispensed')
    lines = (await db.execute(select(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id))).scalars().all()
    checkout_lines = []
    for line in lines:
        inventory = await db.scalar(select(InventoryItem).where(
            InventoryItem.medication_id == line.medication_id,
            InventoryItem.clinic_id == user.clinic_id,
            InventoryItem.quantity_on_hand >= line.quantity,
            InventoryItem.deleted_at.is_(None),
        ).order_by(InventoryItem.expiry_date.asc().nulls_last(), InventoryItem.id.asc()).limit(1))
        if not inventory:
            raise HTTPException(409, f'Insufficient stock for prescription item {line.id}')
        checkout_lines.append(CheckoutLine(inventory_item_id=inventory.id, quantity=Decimal(str(line.quantity))))
    payload_for_checkout = CheckoutPayload(
        patient_id=prescription.patient_id, items=checkout_lines,
        payment_method=payload.payment_method, amount_paid=payload.amount_paid,
    )
    result = await _process_checkout(payload_for_checkout, request, user, db, encounter_id=prescription.encounter_id, prescription=prescription)
    result['prescription_id'] = prescription.id
    return result
