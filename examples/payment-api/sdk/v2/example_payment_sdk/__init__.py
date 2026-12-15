"""example-payment-sdk 2.0.0 (synthetic). Written against the candidate contract.

Differences from 1.0.0, on purpose, so the example has something to find:
- payment_id accepts integers and converts them to strings (contract now allows both);
- status is a plain string, so new enum values do not break decoding;
- strings are whitespace-stripped (a behavioural change nobody wrote down).
"""
import json
import urllib.request
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, field_validator

__version__ = "2.0.0"


class APIError(Exception):
    def __init__(self, status, body):
        super().__init__(f"API returned {status}")
        self.status, self.body = status, body


class Payment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    payment_id: str
    amount: int
    currency: str = "usd"
    status: str
    description: Optional[str] = None

    @field_validator("payment_id", mode="before")
    @classmethod
    def _id_to_str(cls, v: Union[str, int]):
        if isinstance(v, int) and not isinstance(v, bool):
            return str(v)
        return v


def _urllib_transport(method, url, headers, body=None):
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, dict(resp.headers), resp.read()


class _Payments:
    def __init__(self, client):
        self._client = client

    def retrieve(self, payment_id: str) -> Payment:
        status, _headers, body = self._client._request("GET", f"/payments/{payment_id}")
        data = json.loads(body)
        if status >= 400:
            raise APIError(status, data)
        return Payment.model_validate(data)


class PaymentsClient:
    def __init__(self, api_key, base_url="https://api.example-payments.invalid/v1", transport=None):
        self._api_key, self._base_url = api_key, base_url
        self._transport = transport or _urllib_transport
        self.payments = _Payments(self)

    def _request(self, method, path, body=None):
        headers = {"Authorization": f"Bearer {self._api_key}", "Accept": "application/json"}
        return self._transport(method, self._base_url + path, headers, body)
