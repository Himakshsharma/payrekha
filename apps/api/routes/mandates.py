"""Mandates, as seen by the user who owns them."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from apps.api import views
from apps.api.deps import AppState, SignedIn, parse_id
from apps.api.schemas import DraftBody, Json, LimitsBody, MandateBody
from core import mandates
from core.drafting import draft
from core.errors import AppError, not_found
from core.mandates import Limits
from core.models import Agent, Mandate, Merchant

router = APIRouter(prefix="/v1", tags=["mandates"])


def checked_limits(body: LimitsBody) -> Limits:
    try:
        limits = body.limits()
    except ValueError as exc:
        raise AppError(422, "INVALID_WINDOW", str(exc)) from None
    if limits.expires_at <= datetime.now(UTC):
        raise AppError(422, "INVALID_WINDOW", "The end time is already in the past.")
    return limits


@router.get("/merchants")
async def merchants(_: SignedIn, state: AppState) -> list[Json]:
    async with state.db.sessions() as session:
        rows = await session.scalars(select(Merchant).where(
            Merchant.is_lab.is_(False), Merchant.status == "ACTIVE").order_by(Merchant.name))
        return [{"id": m.id, "name": m.name, "payee": m.payee, "categories": m.categories}
                for m in rows]


@router.get("/agents")
async def agents(user: SignedIn, state: AppState) -> list[Json]:
    async with state.db.sessions() as session:
        rows = await session.scalars(select(Agent).where(Agent.user_id == user.id))
        return [{"id": str(a.id), "name": a.name,
                 "active_mandate_id": str(a.active_mandate_id) if a.active_mandate_id else None}
                for a in rows]


@router.post("/mandates/draft")
async def draft_mandate(body: DraftBody, _: SignedIn, state: AppState) -> Json:
    async with state.db.sessions() as session:
        known = (await session.execute(
            select(Merchant.id, Merchant.name).where(Merchant.is_lab.is_(False)))).all()
    return draft(body.text, [(row.id, row.name) for row in known], datetime.now(UTC))


@router.post("/mandates", status_code=201)
async def create_mandate(body: MandateBody, user: SignedIn, state: AppState) -> Json:
    agent_id = parse_id(body.agent_id)
    limits = LimitsBody(**body.model_dump(exclude={"agent_id"}))
    row = await state.db.tx(
        lambda session: mandates.create(session, user.id, agent_id, checked_limits(limits)))
    await state.events.publish(user.id, "mandate", {"id": str(row.id)})
    return views.mandate(row)


@router.get("/mandates")
async def list_mandates(user: SignedIn, state: AppState) -> list[Json]:
    async with state.db.sessions() as session:
        rows = await session.scalars(select(Mandate).where(Mandate.user_id == user.id)
                                     .order_by(Mandate.created_at.desc()).limit(20))
        return [views.mandate(row) for row in rows]


@router.get("/mandates/{mandate_id}")
async def get_mandate(mandate_id: str, user: SignedIn, state: AppState) -> Json:
    async with state.db.sessions() as session:
        row = await session.scalar(select(Mandate).where(
            Mandate.id == parse_id(mandate_id), Mandate.user_id == user.id))
    if row is None:
        raise not_found("Mandate")
    return views.mandate(row)


@router.post("/mandates/{mandate_id}/versions")
async def change_limits(
    mandate_id: str, body: LimitsBody, user: SignedIn, state: AppState
) -> Json:
    row = await state.db.tx(lambda session: mandates.new_version(
        session, user.id, parse_id(mandate_id), checked_limits(body)))
    await state.events.publish(user.id, "mandate", {"id": str(row.id)})
    return views.mandate(row)


@router.post("/mandates/{mandate_id}/{action}")
async def change_status(
    mandate_id: str, action: Literal["pause", "resume", "revoke"], user: SignedIn, state: AppState
) -> Json:
    row = await state.db.tx(lambda session: mandates.change_status(
        session, user.id, parse_id(mandate_id), action))
    await state.events.publish(user.id, "mandate", {"id": str(row.id)})
    return views.mandate(row)
