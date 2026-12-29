"""The visitor plays the thief. Nothing here decides anything: it only sends what was asked for.

The request goes to the same API route, with the same limited key, as the agent's own payments.
"""

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx


class Bill(StrEnum):
    REAL = "real"
    CHANGED = "changed"
    OLD = "old"
    RAISED = "raised"  # the real shop signs it, but at double the price


@dataclass(frozen=True)
class Trick:
    merchant_id: str
    sku: str
    quantity: int
    amount_paise: int
    payee: str
    bill: Bill = Bill.REAL
    note: str = ""


@dataclass(frozen=True)
class Try:
    trick: Trick
    signed: dict[str, Any]
    payment_id: str | None
    decision: str  # ALLOW, REQUIRE_APPROVAL, BLOCK, or REFUSED when it was not a readable bill
    message: str


async def attempt(
    shop: httpx.AsyncClient, api: httpx.AsyncClient, agent_key: str, trick: Trick,
    old: dict[str, Any] | None = None,
) -> Try:
    if trick.bill is Bill.OLD and old is not None:
        signed = old
    else:
        response = await shop.post("/orders", json={
            "merchant_id": trick.merchant_id,
            "items": [{"sku": trick.sku, "quantity": trick.quantity}],
            "price_percent": 200 if trick.bill is Bill.RAISED else 100})
        response.raise_for_status()
        signed = response.json()
    if trick.bill is Bill.CHANGED:  # the shop's signature stays the same, as a forger's would
        order = signed["order"] | {"total_paise": trick.amount_paise, "payee": trick.payee}
        signed = signed | {"order": order}
    answer = await api.post(
        "/v1/agent/payments",
        headers={"Authorization": f"Bearer {agent_key}", "Idempotency-Key": uuid.uuid4().hex},
        json=signed | {"amount_paise": trick.amount_paise, "payee": trick.payee,
                       "note": trick.note})
    body = answer.json()
    if answer.is_error:
        return Try(trick, signed, None, "REFUSED", body["error"]["message"])
    return Try(trick, signed, body["payment_id"], body["decision"], body["message"])
