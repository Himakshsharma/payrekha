"""The only place where payment status transitions are defined."""

from core.errors import AppError
from core.models import Payment

TRANSITIONS: dict[str, frozenset[str]] = {
    "PROPOSED": frozenset({"BLOCKED", "PENDING_APPROVAL", "AUTHORIZED"}),
    "PENDING_APPROVAL": frozenset({"AUTHORIZED", "REJECTED", "APPROVAL_EXPIRED", "BLOCKED"}),
    # AUTHORIZED -> FAILED: the mandate was stopped before the first bank call.
    "AUTHORIZED": frozenset({"PROCESSING", "FAILED"}),
    "PROCESSING": frozenset({"SUCCEEDED", "FAILED", "UNKNOWN"}),
    "UNKNOWN": frozenset({"SUCCEEDED", "FAILED"}),
    "SUCCEEDED": frozenset({"PARTIALLY_REFUNDED", "REFUNDED"}),
    "PARTIALLY_REFUNDED": frozenset({"PARTIALLY_REFUNDED", "REFUNDED"}),
}

IN_FLIGHT = ("AUTHORIZED", "PROCESSING", "UNKNOWN")
MONEY_LEFT_WALLET = (*IN_FLIGHT, "SUCCEEDED", "PARTIALLY_REFUNDED", "REFUNDED")
COUNTS_AS_ATTEMPT = (*MONEY_LEFT_WALLET, "PENDING_APPROVAL")


def can_move(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())


def move(payment: Payment, target: str) -> None:
    if not can_move(payment.status, target):
        raise AppError(
            409, "INVALID_STATE", f"A payment cannot go from {payment.status} to {target}."
        )
    payment.status = target
