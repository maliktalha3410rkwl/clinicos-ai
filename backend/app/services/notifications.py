from __future__ import annotations
from dataclasses import dataclass
from abc import ABC, abstractmethod
import os
import httpx

@dataclass
class DeliveryResult:
    accepted: bool
    provider_reference: str | None = None
    message: str = ''

class NotificationAdapter(ABC):
    @abstractmethod
    async def send(self, recipient: str, subject: str, body: str) -> DeliveryResult:
        """Deliver one message through a configured provider."""

class HttpJsonAdapter(NotificationAdapter):
    """Generic async provider adapter; clinic-specific vendors implement this HTTP contract."""
    def __init__(self, endpoint: str, token: str):
        self.endpoint, self.token = endpoint, token

    async def send(self, recipient: str, subject: str, body: str) -> DeliveryResult:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
            response = await client.post(self.endpoint, json={'to':recipient,'subject':subject,'body':body},
                headers={'Authorization':f'Bearer {self.token}'})
            response.raise_for_status()
            data=response.json() if response.content else {}
            return DeliveryResult(True,data.get('id'),'accepted')

class NotificationGateway:
    def __init__(self):
        self.email = self._adapter('EMAIL_PROVIDER_URL','EMAIL_PROVIDER_TOKEN')
        self.sms = self._adapter('SMS_PROVIDER_URL','SMS_PROVIDER_TOKEN')

    @staticmethod
    def _adapter(url_key: str, token_key: str):
        url, token = os.getenv(url_key,''), os.getenv(token_key,'')
        return HttpJsonAdapter(url,token) if url and token else None

    async def send(self, channel: str, recipient: str, subject: str, body: str) -> DeliveryResult:
        adapter=self.sms if channel=='sms' else self.email if channel=='email' else None
        if adapter is None:
            # Persist as queued in the caller; missing provider is not reported as a successful send.
            return DeliveryResult(False,None,'provider_not_configured')
        return await adapter.send(recipient,subject,body)
