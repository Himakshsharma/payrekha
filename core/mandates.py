"""Mandates: creating, versioning, pausing and revoking."""

import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.audit import chain
from core.errors import AppError, not_found
from core.models import Agent, Mandate, MandateVersion, Merchant
from core.policy.engine import MandateFacts


@dataclass(frozen=True)
class Limits:
    purpose: str
    total_limit_paise: int
    per_payment_limit_paise: int
    approval_threshold_paise: int
    allowed_merchants: list[str]
    allowed_categories: list[str]
    max_payments_per_hour: int
    valid_from: datetime
    expires_at: datetime
    shopping_list: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["valid_from"] = self.valid_from.isoformat()
        data["expires_at"] = self.expires_at.isoformat()
        return data


def facts(mandate: Mandate) -> MandateFacts:
    return MandateFacts(
        status=mandate.status,
        valid_from=mandate.valid_from,
        expires_at=mandate.expires_at,
        total_limit=mandate.total_limit_paise,
        per_payment_limit=mandate.per_payment_limit_paise,
        approval_threshold=mandate.approval_threshold_paise,
        allowed_merchants=frozenset(mandate.allowed_merchants),
        allowed_categories=frozenset(mandate.allowed_categories),
        max_payments_per_hour=mandate.max_payments_per_hour,
        reserved=mandate.reserved_paise,
        captured=mandate.captured_paise,
        shopping_list=tuple(mandate.shopping_list),
    )


async def lock(
    session: AsyncSession, mandate_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> Mandate:
    query = select(Mandate).where(Mandate.id == mandate_id)
    if user_id is not None:
        query = query.where(Mandate.user_id == user_id)
    mandate = await session.scalar(
        query.with_for_update().execution_options(populate_existing=True)
    )
    if mandate is None:
        raise not_found("Mandate")
    return mandate


async def _check_limits(session: AsyncSession, limits: Limits) -> None:
    if limits.expires_at <= limits.valid_from:
        raise AppError(422, "INVALID_WINDOW", "The mandate must end after it starts.")
    if limits.per_payment_limit_paise > limits.total_limit_paise:
        raise AppError(
            422, "INVALID_LIMITS", "The single-payment limit cannot be above the total limit."
        )
    known = set(
        await session.scalars(
            select(Merchant.id).where(
                Merchant.id.in_(limits.allowed_merchants), Merchant.status == "ACTIVE"
            )
        )
    )
    unknown = sorted(set(limits.allowed_merchants) - known)
    if unknown:
        raise AppError(
            422, "UNKNOWN_MERCHANT", f"Not in the merchant registry: {', '.join(unknown)}."
        )


async def create(
    session: AsyncSession, user_id: uuid.UUID, agent_id: uuid.UUID, limits: Limits
) -> Mandate:
    """Create a mandate and make it the agent's only live one."""
    await _check_limits(session, limits)
    agent = await session.scalar(
        select(Agent).where(Agent.id == agent_id, Agent.user_id == user_id)
    )
    if agent is None:
        raise not_found("Agent")
    if agent.active_mandate_id:
        old = await lock(session, agent.active_mandate_id)
        if old.status != "REVOKED":
            old.status = "REVOKED"
            await chain.append(session, old.id, "MANDATE_REPLACED", {})
    mandate = Mandate(
        id=uuid.uuid4(), user_id=user_id, agent_id=agent_id, version=1, status="ACTIVE",
        reserved_paise=0, captured_paise=0, **asdict(limits),
    )
    session.add(mandate)
    await session.flush()
    agent.active_mandate_id = mandate.id
    await _record_version(session, mandate, limits, "MANDATE_CREATED")
    return mandate


async def new_version(
    session: AsyncSession, user_id: uuid.UUID, mandate_id: uuid.UUID, limits: Limits
) -> Mandate:
    """Limits are never edited in place. Money already used still counts."""
    await _check_limits(session, limits)
    mandate = await lock(session, mandate_id, user_id)
    if mandate.status == "REVOKED":
        raise AppError(409, "INVALID_STATE", "A revoked mandate cannot be changed.")
    used = mandate.reserved_paise + mandate.captured_paise
    if limits.total_limit_paise < used:
        raise AppError(
            422, "LIMIT_BELOW_USED", "The new limit is below what has already been used."
        )
    for name, value in asdict(limits).items():
        setattr(mandate, name, value)
    mandate.version += 1
    await _record_version(session, mandate, limits, "MANDATE_CHANGED")
    return mandate


async def _record_version(
    session: AsyncSession, mandate: Mandate, limits: Limits, event: str
) -> None:
    await session.flush()
    data = limits.as_json()
    await session.execute(
        insert(MandateVersion).values(
            mandate_id=mandate.id, version=mandate.version, limits=data
        )
    )
    await chain.append(session, mandate.id, event, {"version": mandate.version, "limits": data})


STATUS_CHANGES = {
    "pause": ({"ACTIVE"}, "PAUSED", "MANDATE_PAUSED"),
    "resume": ({"PAUSED"}, "ACTIVE", "MANDATE_RESUMED"),
    "revoke": ({"ACTIVE", "PAUSED"}, "REVOKED", "MANDATE_REVOKED"),
}


async def change_status(
    session: AsyncSession, user_id: uuid.UUID, mandate_id: uuid.UUID, action: str
) -> Mandate:
    allowed_from, target, event = STATUS_CHANGES[action]
    mandate = await lock(session, mandate_id, user_id)
    if mandate.status == target:
        return mandate
    if mandate.status not in allowed_from:
        raise AppError(
            409, "INVALID_STATE", f"Cannot {action} a mandate that is {mandate.status}."
        )
    mandate.status = target
    mandate.paused_by = "OWNER" if action == "pause" else None
    if action == "resume":  # the owner looked at it, so earlier attempts no longer count
        mandate.watched_since = datetime.now(UTC)
    await chain.append(session, mandate.id, event, {})
    return mandate


async def pause_by_guard(session: AsyncSession, mandate: Mandate, attempts: int) -> None:
    """Stop an agent that keeps trying what an honest one never does. The caller has the lock."""
    mandate.status, mandate.paused_by = "PAUSED", "GUARD"
    await chain.append(session, mandate.id, "AGENT_PAUSED_BY_GUARD", {"attempts": attempts})
