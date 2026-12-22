from __future__ import annotations
from datetime import datetime, date, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func

from app.core.database import get_db
from app.core.dependencies import require_roles, require_permission, get_current_user, user_roles
from app.models import Invoice, InvoiceItem, Payment, Patient, Clinic, Doctor, Encounter, Sale, User
from app.routers.resource_factory import build_resource_router
from app.services.audit import row_snapshot, write_audit
from app.services.payments import payment_service

router = build_resource_router('/billing', 'Billing & Insurance', [
    'invoices', 'invoice_items', 'payments', 'insurance_claims', 'insurance_policies',
    'insurance_providers', 'fee_schedules'
])

CENT = Decimal('0.01')

class PaymentPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    amount: Decimal = Field(gt=0)
    method: Literal['cash', 'card', 'bank_transfer', 'mobile_wallet', 'insurance']
    reference: str | None = Field(default=None, max_length=100)


async def _make_payment(invoice: Invoice, payload: PaymentPayload, user, request: Request, db):
    payments = (await db.execute(select(Payment).where(Payment.invoice_id == invoice.id, Payment.status == 'posted'))).scalars().all()
    already_paid = sum((Decimal(str(p.amount)) for p in payments), Decimal('0'))
    balance = (Decimal(str(invoice.total)) - already_paid).quantize(CENT, rounding=ROUND_HALF_UP)
    amount = Decimal(str(payload.amount)).quantize(CENT, rounding=ROUND_HALF_UP)
    if amount > balance:
        raise HTTPException(422, f'Payment exceeds outstanding balance of {balance}')
    result = await payment_service.collect(payload.method, amount, payload.reference)
    payment = Payment(invoice_id=invoice.id, amount=amount, method=result.method,
                      reference=result.reference, status=result.status, paid_at=datetime.utcnow(),
                      clinic_id=user.clinic_id)
    db.add(payment)
    new_balance = balance - amount if result.status == 'posted' else balance
    if result.status == 'posted':
        invoice.status = 'paid' if new_balance == 0 else 'partial'
    write_audit(db, user.id, 'payment_received', 'invoices', invoice.id,
                after={'payment_amount': float(amount), 'method': payload.method,
                       'provider_status': result.status, 'balance_due': float(new_balance), 'status': invoice.status},
                request=request, clinic_id=user.clinic_id)
    await db.commit()
    await db.refresh(payment)
    return {'payment_id': payment.id, 'invoice_id': invoice.id, 'amount': float(amount),
            'balance_due': float(new_balance), 'invoice_status': invoice.status,
            'method': payment.method, 'reference': payment.reference, 'payment_status': payment.status}


@router.get('/my-earnings', summary='Doctor-only summary of the signed-in doctor posted consultation earnings')
async def my_earnings(user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Doctor' not in roles:
        raise HTTPException(403, 'This endpoint is for doctor accounts')
    doctor = await db.scalar(select(Doctor).where(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)))
    if not doctor:
        raise HTTPException(404, 'Doctor profile is not linked')
    rows = (await db.execute(select(Payment, Invoice).join(Invoice, Invoice.id == Payment.invoice_id)
        .join(Encounter, Encounter.id == Invoice.encounter_id)
        .where(Encounter.doctor_id == doctor.id, Payment.status == 'posted',
               Payment.deleted_at.is_(None), Invoice.deleted_at.is_(None))
        .order_by(Payment.paid_at.desc()).limit(500))).all()
    total = sum((Decimal(str(payment.amount)) for payment, _ in rows), Decimal('0'))
    today = date.today()
    today_total = sum((Decimal(str(payment.amount)) for payment, _ in rows
                       if payment.paid_at and payment.paid_at.date() == today), Decimal('0'))
    return {'doctor_id': doctor.id, 'total_earnings': float(total.quantize(CENT)),
            'today_earnings': float(today_total.quantize(CENT)), 'posted_payment_count': len(rows),
            'recent_payments': [{'payment_id': payment.id, 'invoice_id': invoice.id,
                'amount': float(payment.amount), 'method': payment.method,
                'paid_at': payment.paid_at.isoformat() if payment.paid_at else None}
                for payment, invoice in rows[:30]]}


@router.get('/revenue-report', summary='Daily clinic revenue and revenue grouped by doctor')
async def revenue_report(from_date: date | None = None, to_date: date | None = None,
                         user=Depends(require_roles('Super Admin', 'Admin', 'Accountant')), db=Depends(get_db)):
    start = from_date or (date.today() - timedelta(days=29))
    end = to_date or date.today()
    if end < start or (end - start).days > 366:
        raise HTTPException(422, 'Date range must be valid and no longer than 366 days')
    start_dt = datetime.combine(start, time.min)
    end_dt = datetime.combine(end + timedelta(days=1), time.min)
    daily_stmt = select(func.date(Payment.paid_at).label('day'), func.sum(Payment.amount).label('amount')).where(
        Payment.status == 'posted', Payment.deleted_at.is_(None),
        Payment.paid_at >= start_dt, Payment.paid_at < end_dt)
    doctor_stmt = select(Doctor.id, User.full_name, func.sum(Payment.amount).label('amount')).join(
        Encounter, Encounter.doctor_id == Doctor.id).join(Invoice, Invoice.encounter_id == Encounter.id).join(
        Payment, Payment.invoice_id == Invoice.id).join(User, User.id == Doctor.user_id).where(
        Payment.status == 'posted', Payment.deleted_at.is_(None),
        Payment.paid_at >= start_dt, Payment.paid_at < end_dt)
    if not user.is_superuser:
        daily_stmt = daily_stmt.where(Payment.clinic_id == user.clinic_id)
        doctor_stmt = doctor_stmt.where(Payment.clinic_id == user.clinic_id, Doctor.clinic_id == user.clinic_id)
    daily_stmt = daily_stmt.group_by(func.date(Payment.paid_at)).order_by(func.date(Payment.paid_at))
    doctor_stmt = doctor_stmt.group_by(Doctor.id, User.full_name).order_by(func.sum(Payment.amount).desc())
    daily = (await db.execute(daily_stmt)).all()
    doctors = (await db.execute(doctor_stmt)).all()
    return {'from_date': start.isoformat(), 'to_date': end.isoformat(),
        'daily_revenue': [{'date': str(day), 'amount': float(amount or 0)} for day, amount in daily],
        'revenue_by_doctor': [{'doctor_id': doctor_id, 'doctor_name': name, 'amount': float(amount or 0)}
                              for doctor_id, name, amount in doctors],
        'total_revenue': float(sum((Decimal(str(amount or 0)) for _, amount in daily), Decimal('0')).quantize(CENT))}


@router.get('/my-invoices', summary='List only the signed-in patient invoices')
async def my_invoices(user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Patient' not in roles:
        raise HTTPException(403, 'This endpoint is for patient portal accounts')
    patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
    if not patient:
        raise HTTPException(404, 'Patient profile is not linked')
    rows = (await db.execute(select(Invoice).where(
        Invoice.patient_id == patient.id, Invoice.deleted_at.is_(None)
    ).order_by(Invoice.created_at.desc()).limit(100))).scalars().all()
    result = []
    for invoice in rows:
        payments = (await db.execute(select(Payment).where(Payment.invoice_id == invoice.id, Payment.status == 'posted'))).scalars().all()
        paid = sum((Decimal(str(p.amount)) for p in payments), Decimal('0'))
        result.append({'id': invoice.id, 'invoice_number': invoice.invoice_number,
                       'total': float(invoice.total), 'paid': float(paid),
                       'balance_due': float(max(Decimal('0'), Decimal(str(invoice.total)) - paid)),
                       'status': invoice.status, 'created_at': invoice.created_at})
    return result


@router.post('/my-invoices/{invoice_id}/pay', summary='Record a patient portal payment against own invoice')
async def pay_my_invoice(invoice_id: int = Path(..., gt=0), payload: PaymentPayload = ...,
                         request: Request = ..., user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    if 'Patient' not in roles:
        raise HTTPException(403, 'This endpoint is for patient portal accounts')
    patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
    if not patient:
        raise HTTPException(404, 'Patient profile is not linked')
    invoice = await db.scalar(select(Invoice).where(Invoice.id == invoice_id, Invoice.patient_id == patient.id,
                                                   Invoice.deleted_at.is_(None)))
    if not invoice:
        raise HTTPException(404, 'Invoice not found')
    return await _make_payment(invoice, payload, user, request, db)


@router.post('/invoices/{invoice_id}/payments', summary='Receive a payment for an invoice')
async def receive_invoice_payment(invoice_id: int = Path(..., gt=0), payload: PaymentPayload = ...,
                                  request: Request = ..., user=Depends(require_roles('Super Admin', 'Admin', 'Accountant', 'Receptionist')),
                                  db=Depends(get_db)):
    stmt = select(Invoice).where(Invoice.id == invoice_id, Invoice.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Invoice.clinic_id == user.clinic_id)
    invoice = await db.scalar(stmt.with_for_update())
    if not invoice:
        raise HTTPException(404, 'Invoice not found')
    return await _make_payment(invoice, payload, user, request, db)


@router.get('/invoices/{invoice_id}/receipt', summary='Get printable invoice and payment receipt data')
async def invoice_receipt(invoice_id: int = Path(..., gt=0), user=Depends(require_permission('invoices', 'read')),
                          db=Depends(get_db)):
    stmt = select(Invoice).where(Invoice.id == invoice_id, Invoice.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Invoice.clinic_id == user.clinic_id)
    invoice = await db.scalar(stmt)
    if not invoice:
        raise HTTPException(404, 'Invoice not found')
    roles = await user_roles(db, user.id)
    patient = await db.get(Patient, invoice.patient_id)
    if roles == {'Patient'} and (not patient or patient.portal_user_id != user.id):
        raise HTTPException(404, 'Invoice not found')
    items = (await db.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id))).scalars().all()
    payments = (await db.execute(select(Payment).where(Payment.invoice_id == invoice.id))).scalars().all()
    clinic = await db.get(Clinic, invoice.clinic_id) if invoice.clinic_id else None
    paid = sum((Decimal(str(p.amount)) for p in payments if p.status == 'posted'), Decimal('0'))
    return {'clinic_name': clinic.name if clinic else 'ClinicOS Clinic', 'currency': clinic.currency if clinic else 'PKR',
            'invoice_id': invoice.id, 'invoice_number': invoice.invoice_number,
            'patient_name': f'{patient.first_name} {patient.last_name}' if patient else 'Patient',
            'patient_mrn': patient.mrn if patient else None,
            'created_at': invoice.created_at.isoformat() if invoice.created_at else None,
            'subtotal': float(invoice.subtotal), 'tax': float(invoice.tax), 'discount': float(invoice.discount),
            'total': float(invoice.total), 'paid': float(paid), 'balance_due': float(max(Decimal('0'), Decimal(str(invoice.total)) - paid)),
            'status': invoice.status,
            'items': [{'description': x.description, 'quantity': x.quantity,
                       'unit_price': float(x.unit_price), 'line_total': float(x.line_total)} for x in items],
            'payments': [{'amount': float(x.amount), 'method': x.method, 'reference': x.reference,
                          'status': x.status, 'paid_at': x.paid_at.isoformat() if x.paid_at else None} for x in payments]}


@router.post('/payments/{payment_id}/confirm', summary='Confirm a pending external payment after provider verification')
async def confirm_pending_payment(payment_id: int = Path(..., gt=0), request: Request = ...,
                                  user=Depends(require_roles('Super Admin', 'Admin', 'Accountant')),
                                  db=Depends(get_db)):
    stmt = select(Payment).where(Payment.id == payment_id, Payment.deleted_at.is_(None))
    if not user.is_superuser:
        stmt = stmt.where(Payment.clinic_id == user.clinic_id)
    payment = await db.scalar(stmt.with_for_update())
    if not payment:
        raise HTTPException(404, 'Payment not found')
    if payment.status != 'pending':
        raise HTTPException(409, 'Only pending payments can be confirmed')
    invoice = await db.scalar(select(Invoice).where(Invoice.id == payment.invoice_id,
                                                  Invoice.deleted_at.is_(None)))
    if not invoice:
        raise HTTPException(404, 'Invoice not found')
    posted = (await db.execute(select(Payment).where(Payment.invoice_id == invoice.id,
                                                      Payment.status == 'posted'))).scalars().all()
    posted_total = sum((Decimal(str(row.amount)) for row in posted), Decimal('0'))
    amount = Decimal(str(payment.amount))
    if posted_total + amount > Decimal(str(invoice.total)):
        raise HTTPException(409, 'Confirming this payment would overpay the invoice')
    before = {'status': payment.status, 'invoice_status': invoice.status}
    payment.status = 'posted'
    new_balance = Decimal(str(invoice.total)) - posted_total - amount
    invoice.status = 'paid' if new_balance == 0 else 'partial'
    write_audit(db, user.id, 'payment_confirmed', 'payments', payment.id,
                before=before, after={'status': payment.status, 'invoice_status': invoice.status,
                                      'balance_due': float(new_balance)}, request=request,
                clinic_id=user.clinic_id)
    await db.commit()
    return {'payment_id': payment.id, 'invoice_id': invoice.id, 'payment_status': payment.status,
            'invoice_status': invoice.status, 'balance_due': float(new_balance)}


@router.get('/payment-history', summary='List payment history joined with invoice and patient details')
async def list_payment_history(user=Depends(get_current_user), db=Depends(get_db)):
    roles = await user_roles(db, user.id)
    stmt = (
        select(Payment, Invoice, Patient)
        .join(Invoice, Invoice.id == Payment.invoice_id)
        .join(Patient, Patient.id == Invoice.patient_id)
        .where(Payment.deleted_at.is_(None), Invoice.deleted_at.is_(None))
    )
    if not user.is_superuser:
        stmt = stmt.where(Payment.clinic_id == user.clinic_id)
    if roles == {'Patient'}:
        patient = await db.scalar(select(Patient).where(Patient.portal_user_id == user.id, Patient.deleted_at.is_(None)))
        if not patient:
            return []
        stmt = stmt.where(Invoice.patient_id == patient.id)
    elif not roles.intersection({'Super Admin', 'Admin', 'Accountant', 'Receptionist'}) and not user.is_superuser:
        raise HTTPException(403, 'Insufficient permissions to view payment history')
    rows = (await db.execute(stmt.order_by(Payment.paid_at.desc(), Payment.id.desc()).limit(200))).all()
    return [
        {
            'id': p.id, 'invoice_id': inv.id, 'invoice_number': inv.invoice_number,
            'patient_name': f'{pat.first_name} {pat.last_name}',
            'amount': float(p.amount), 'method': p.method, 'reference': p.reference,
            'status': p.status, 'paid_at': p.paid_at.isoformat() if p.paid_at else None,
        }
        for p, inv, pat in rows
    ]


@router.get('/reports/summary', summary='Billing and pharmacy revenue summary metrics')
async def billing_summary_report(
    user=Depends(require_roles('Super Admin', 'Admin', 'Accountant', 'Receptionist')),
    db=Depends(get_db),
):
    today = date.today()
    today_start = datetime.combine(today, time.min)
    tomorrow_start = datetime.combine(today + timedelta(days=1), time.min)
    month_start = datetime.combine(today.replace(day=1), time.min)
    today_stmt = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.status == 'posted', Payment.deleted_at.is_(None),
        Payment.paid_at >= today_start, Payment.paid_at < tomorrow_start
    )
    month_stmt = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.status == 'posted', Payment.deleted_at.is_(None), Payment.paid_at >= month_start
    )
    pharm_stmt = select(func.coalesce(func.sum(Sale.total), 0)).where(
        Sale.deleted_at.is_(None), Sale.created_at >= month_start
    )
    inv_stmt = select(Invoice).where(Invoice.deleted_at.is_(None), Invoice.status.in_(['unpaid', 'partial', 'draft']))
    pending_stmt = select(func.count(Payment.id)).where(Payment.deleted_at.is_(None), Payment.status == 'pending')
    if not user.is_superuser:
        today_stmt = today_stmt.where(Payment.clinic_id == user.clinic_id)
        month_stmt = month_stmt.where(Payment.clinic_id == user.clinic_id)
        pharm_stmt = pharm_stmt.where(Sale.clinic_id == user.clinic_id)
        inv_stmt = inv_stmt.where(Invoice.clinic_id == user.clinic_id)
        pending_stmt = pending_stmt.where(Payment.clinic_id == user.clinic_id)

    today_rev = Decimal(str((await db.scalar(today_stmt)) or 0)).quantize(CENT)
    month_rev = Decimal(str((await db.scalar(month_stmt)) or 0)).quantize(CENT)
    pharm_rev = Decimal(str((await db.scalar(pharm_stmt)) or 0)).quantize(CENT)
    open_invoices = (await db.execute(inv_stmt)).scalars().all()
    outstanding = Decimal('0.00')
    for inv in open_invoices:
        paid = sum((Decimal(str(p.amount)) for p in (await db.execute(
            select(Payment).where(Payment.invoice_id == inv.id, Payment.status == 'posted')
        )).scalars().all()), Decimal('0'))
        outstanding += max(Decimal('0'), Decimal(str(inv.total)) - paid)
    pending_count = int((await db.scalar(pending_stmt)) or 0)
    return {
        'today_revenue': float(today_rev),
        'month_revenue': float(month_rev),
        'pharmacy_sales_month': float(pharm_rev),
        'outstanding_balance': float(outstanding.quantize(CENT)),
        'pending_payment_verifications': pending_count,
    }
