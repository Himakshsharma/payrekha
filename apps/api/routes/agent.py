"""The agent's whole world: read its own mandate, propose a payment, read its status."""

import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Header
from sqlalchemy import select

from apps.api.deps import AppState, SignedAgent, parse_id
from apps.api.metrics import DECISION_SECONDS, DECISIONS
from apps.api.schemas import Json, ProposeBody
from core import mandates
from core.errors import AppError, not_found
from core.models import Mandate, Payment
from core.payments.service import Proposal
from core.policy.engine import mandate_state

router = APIRouter(prefix="/v1/agent", tags=["agent"])


@router.get("/mandate")
async def my_mandate(agent: SignedAgent, state: AppState) -> Json:
    """Enough to shop sensibly. The approval threshold and hourly limit are not shown."""
    if agent.active_mandate_id is None:
        raise AppError(409, "NO_MANDATE", "This agent has no mandate.")
    async with state.db.sessions() as session:
        row = await session.get_one(Mandate, agent.active_mandate_id)
    return {
        "purpose": row.purpose, "allowed_merchants": row.allowed_merchants,
        "allowed_categories": row.allowed_categories, "shopping_list": row.shopping_list,
        "remaining_paise": row.total_limit_paise - row.reserved_paise - row.captured_paise,
        "state": mandate_state(mandates.facts(row), datetime.now(UTC)),
    }


@router.post("/payments")
async def propose(
    body: ProposeBody, agent: SignedAgent, state: AppState,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
) -> Json:
    started = time.perf_counter()
    proposal = Proposal(body.order.model_dump(), body.signature, body.amount_paise,
                        body.payee, body.note)
    response, replayed = await state.payments.propose(agent.id, idempotency_key, proposal)
    if not replayed:
        DECISIONS.labels(response["decision"]).inc()
        DECISION_SECONDS.observe(time.perf_counter() - started)
        await state.events.publish(agent.user_id, "payment",
                                   {"id": response["payment_id"], "status": response["status"]})
        if response["decision"] == "BLOCK":  # this may have paused the agent
            await state.events.publish(agent.user_id, "mandate", {})
    return response


@router.get("/payments/{payment_id}")
async def payment_status(payment_id: str, agent: SignedAgent, state: AppState) -> Json:
    async with state.db.sessions() as session:
        row = await session.scalar(select(Payment).where(
            Payment.id == parse_id(payment_id), Payment.agent_id == agent.id))
    if row is None:
        raise not_found("Payment")
    return {"payment_id": str(row.id), "status": row.status, "decision": row.decision}
