"""Turn database rows into JSON. Untrusted text is labelled as such."""

from datetime import UTC, datetime
from typing import Any

from core import mandates
from core.models import Approval, Mandate, Merchant, Payment
from core.policy.engine import mandate_state


def mandate(row: Mandate) -> dict[str, Any]:
    return {
        "id": str(row.id), "agent_id": str(row.agent_id), "version": row.version,
        "purpose": row.purpose, "state": mandate_state(mandates.facts(row), datetime.now(UTC)),
        "total_limit_paise": row.total_limit_paise,
        "per_payment_limit_paise": row.per_payment_limit_paise,
        "approval_threshold_paise": row.approval_threshold_paise,
        "allowed_merchants": row.allowed_merchants, "allowed_categories": row.allowed_categories,
        "max_payments_per_hour": row.max_payments_per_hour,
        "shopping_list": row.shopping_list, "paused_by": row.paused_by,
        "valid_from": row.valid_from.isoformat(), "expires_at": row.expires_at.isoformat(),
        "reserved_paise": row.reserved_paise, "captured_paise": row.captured_paise,
        "remaining_paise": row.total_limit_paise - row.reserved_paise - row.captured_paise,
        "created_at": row.created_at.isoformat(),
    }


def payment(row: Payment, merchant: Merchant | None) -> dict[str, Any]:
    return {
        "id": str(row.id), "mandate_id": str(row.mandate_id),
        "mandate_version": row.mandate_version, "order_id": row.order_id,
        "status": row.status, "decision": row.decision, "amount_paise": row.amount_paise,
        "merchant": {"id": merchant.id, "name": merchant.name, "payee": merchant.payee}
        if merchant else None,
        "items": row.order_body["items"], "signed_total_paise": row.order_body["total_paise"],
        "checks": row.checks, "risk_score": row.risk_score, "risk_reasons": row.risk_reasons,
        "failure_reason": row.failure_reason, "bank_reference": row.bank_reference,
        "refunded_paise": row.refunded_paise, "refund_pending_paise": row.refund_pending_paise,
        "untrusted": {"agent_note": row.agent_note, "claimed_payee": row.claimed_payee,
                      "claimed_merchant_id": row.claimed_merchant_id},
        "created_at": row.created_at.isoformat(),
    }


def approval(row: Approval, paid: Payment, merchant: Merchant | None) -> dict[str, Any]:
    return {"id": str(row.id), "status": row.status, "expires_at": row.expires_at.isoformat(),
            "payment": payment(paid, merchant)}
