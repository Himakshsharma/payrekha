"""Payments, approvals and refunds, as seen by the user."""

from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query
from sqlalchemy import select

from apps.api import views
from apps.api.deps import AppState, SignedIn, parse_id
from apps.api.schemas import Json, RefundBody
from core.errors import not_found
from core.models import Approval, AuditEvent, JournalEntry, Merchant, Payment

router = APIRouter(prefix="/v1", tags=["payments"])


@router.get("/payments")
async def list_payments(
    user: SignedIn, state: AppState, limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> list[Json]:
    async with state.db.sessions() as session:
        rows = await session.execute(
            select(Payment, Merchant).outerjoin(Merchant, Merchant.id == Payment.merchant_id)
            .where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(limit))
        return [views.payment(payment, merchant) for payment, merchant in rows]


@router.get("/payments/{payment_id}")
async def get_payment(payment_id: str, user: SignedIn, state: AppState) -> Json:
    async with state.db.sessions() as session:
        found = (await session.execute(
            select(Payment, Merchant).outerjoin(Merchant, Merchant.id == Payment.merchant_id)
            .where(Payment.id == parse_id(payment_id), Payment.user_id == user.id))).first()
        if found is None:
            raise not_found("Payment")
        payment, merchant = found
        events = await session.scalars(
            select(AuditEvent).where(AuditEvent.mandate_id == payment.mandate_id,
                                     AuditEvent.payload["payment_id"].astext == str(payment.id))
            .order_by(AuditEvent.seq))
        entries = await session.scalars(select(JournalEntry.kind).where(
            JournalEntry.payment_id == payment.id).order_by(JournalEntry.id))
        return views.payment(payment, merchant) | {
            "timeline": [{"seq": e.seq, "type": e.type, "at": e.occurred_at} for e in events],
            "ledger_entries": list(entries),
        }


@router.get("/approvals")
async def approvals(user: SignedIn, state: AppState) -> list[Json]:
    async with state.db.sessions() as session:
        rows = await session.execute(
            select(Approval, Payment, Merchant)
            .join(Payment, Payment.id == Approval.payment_id)
            .outerjoin(Merchant, Merchant.id == Payment.merchant_id)
            .where(Approval.user_id == user.id, Approval.status == "PENDING")
            .order_by(Approval.expires_at))
        return [views.approval(*row) for row in rows]


@router.post("/approvals/{approval_id}/{answer}")
async def decide(
    approval_id: str, answer: Literal["approve", "reject"], user: SignedIn, state: AppState
) -> Json:
    action = state.payments.approve if answer == "approve" else state.payments.reject
    payment = await action(user.id, parse_id(approval_id))
    await state.events.payment(payment)
    return {"payment_id": str(payment.id), "status": payment.status}


@router.post("/payments/{payment_id}/refunds", status_code=202)
async def refund(
    payment_id: str, body: RefundBody, user: SignedIn, state: AppState,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
) -> Json:
    row = await state.payments.request_refund(
        user.id, parse_id(payment_id), body.amount_paise, idempotency_key)
    return {"id": str(row.id), "status": row.status, "amount_paise": row.amount_paise}
