"""The bank statement of one wallet: every payment, with the balance after it.

A stopped payment is listed too, because the owner wants to see it. It does not change the balance.
"""

from dataclasses import dataclass
from typing import Any

# What an entry of the ledger does to the wallet. Settling moves money that is already on hold.
EFFECT = {"FUNDS_ADDED": 1, "PAYMENT_AUTHORIZED": -1, "PAYMENT_REVERSED": 1, "REFUND_SETTLED": 1}
STATUS = {"PAYMENT_REVERSED": "REVERSED", "REFUND_SETTLED": "REFUNDED", "FUNDS_ADDED": "OPENING"}


@dataclass(frozen=True)
class Row:
    at: str
    title: str
    item: str
    amount: int
    status: str
    balance: int
    payment_id: str | None


def title(payment: dict[str, Any]) -> str:
    """Who asked for the money. For a stopped payment, that is not always the shop."""
    if payment["status"] == "BLOCKED" or payment["merchant"] is None:
        return str(payment["untrusted"]["claimed_payee"])
    return str(payment["merchant"]["name"])


def rows(payments: list[dict[str, Any]], ledger: dict[str, Any]) -> list[Row]:
    """Newest first. ``ledger`` is the answer of ``GET /v1/ledger/entries``."""
    by_id = {payment["id"]: payment for payment in payments}
    events: list[tuple[str, dict[str, Any] | None, dict[str, Any] | None]] = [
        (entry["created_at"], entry, by_id.get(entry["payment_id"]))
        for entry in ledger["entries"] if entry["kind"] in EFFECT]
    paid = {entry["payment_id"] for entry in ledger["entries"]
            if entry["kind"] == "PAYMENT_AUTHORIZED"}
    events += [(payment["created_at"], None, payment) for payment in payments
               if payment["id"] not in paid]
    balance, found = ledger["balances"]["USER_WALLET"], []
    for at, entry, payment in sorted(events, key=lambda event: event[0], reverse=True):
        kind = entry["kind"] if entry else ""
        amount = entry["lines"][0]["amount_paise"] if entry else payment["amount_paise"]  # type: ignore[index]
        item = ", ".join(f'{i["quantity"]} × {i["name"]}' for i in payment["items"]
                         ) if payment else ""
        name = title(payment) if payment else "Payment"
        if kind in STATUS:
            name = {"FUNDS_ADDED": "Pretend money added", "PAYMENT_REVERSED": f"Back from {name}",
                    "REFUND_SETTLED": f"Refund from {name}"}[kind]
        status = STATUS.get(kind) or (payment["status"] if payment else "SUCCEEDED")
        found.append(Row(at, name, item, amount, status, balance,
                         payment["id"] if payment else None))
        balance -= EFFECT.get(kind, 0) * amount
    return found
