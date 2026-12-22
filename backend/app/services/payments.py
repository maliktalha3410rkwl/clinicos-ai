"""Pluggable payment collection adapters.

Only the cash adapter settles funds locally. Non-cash methods are recorded as
pending references until a real provider and verified webhook are configured.
No card number, CVV, wallet PIN, or other payment credential is accepted here.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol
from uuid import uuid4


@dataclass(frozen=True)
class PaymentResult:
    method: str
    status: str
    reference: str | None


class PaymentProvider(Protocol):
    method: str

    async def collect(self, amount: Decimal, reference: str | None = None) -> PaymentResult: ...


class CashPaymentProvider:
    method = 'cash'

    async def collect(self, amount: Decimal, reference: str | None = None) -> PaymentResult:
        safe_reference = reference or f"CASH-{uuid4().hex[:12].upper()}"
        return PaymentResult(method=self.method, status='posted', reference=safe_reference)


class PendingReferenceProvider:
    """Safe placeholder adapter for external gateways until credentials/webhooks exist."""
    def __init__(self, method: str):
        self.method = method

    async def collect(self, amount: Decimal, reference: str | None = None) -> PaymentResult:
        safe_reference = reference or f"PENDING-{self.method.upper()}-{uuid4().hex[:10].upper()}"
        return PaymentResult(method=self.method, status='pending', reference=safe_reference)


class PaymentService:
    def __init__(self, providers: dict[str, PaymentProvider] | None = None):
        self.providers = providers or {
            'cash': CashPaymentProvider(),
            'card': PendingReferenceProvider('card'),
            'bank_transfer': PendingReferenceProvider('bank_transfer'),
            'mobile_wallet': PendingReferenceProvider('mobile_wallet'),
            'insurance': PendingReferenceProvider('insurance'),
        }

    async def collect(self, method: str, amount: Decimal, reference: str | None = None) -> PaymentResult:
        if amount <= 0:
            raise ValueError('Payment amount must be greater than zero')
        provider = self.providers.get(method)
        if provider is None:
            raise ValueError(f'Unsupported payment method: {method}')
        return await provider.collect(amount, reference)


payment_service = PaymentService()
