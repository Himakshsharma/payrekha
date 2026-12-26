"""Shared state, authentication and rate limits."""

import hmac
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select

from core.config import Settings
from core.crypto import hash_token
from core.db import Database
from core.errors import AppError
from core.events import Events
from core.models import Agent, User, UserSession
from core.payments.service import PaymentService

log = logging.getLogger("api")
SESSION_COOKIE = "payrekha_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class State:
    settings: Settings
    db: Database
    redis: Redis
    events: Events
    payments: PaymentService


def get_state(request: Request) -> State:
    return request.app.state.payrekha


AppState = Annotated[State, Depends(get_state)]


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    email: str
    is_operator: bool
    csrf_token: str


async def current_user(
    request: Request, state: AppState, x_csrf_token: Annotated[str, Header()] = ""
) -> CurrentUser:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AppError(401, "NOT_SIGNED_IN", "Sign in to continue.")
    async with state.db.sessions() as session:
        row = (
            await session.execute(
                select(UserSession, User)
                .join(User, User.id == UserSession.user_id)
                .where(UserSession.token_hash == hash_token(token),
                       UserSession.expires_at > datetime.now(UTC))
            )
        ).first()
    if row is None:
        raise AppError(401, "NOT_SIGNED_IN", "Your session has ended. Sign in again.")
    saved, user = row
    if request.method not in SAFE_METHODS and not hmac.compare_digest(
        x_csrf_token.encode(), saved.csrf_token.encode()
    ):
        raise AppError(403, "CSRF", "The request could not be verified. Reload the page.")
    return CurrentUser(user.id, user.email, user.is_operator, saved.csrf_token)


SignedIn = Annotated[CurrentUser, Depends(current_user)]


async def current_operator(user: SignedIn) -> CurrentUser:
    if not user.is_operator:
        raise AppError(403, "OPERATOR_ONLY", "Only an operator can do this.")
    return user


Operator = Annotated[CurrentUser, Depends(current_operator)]


async def current_agent(
    state: AppState, authorization: Annotated[str, Header()] = ""
) -> Agent:
    scheme, _, key = authorization.partition(" ")
    if scheme.lower() != "bearer" or not key:
        raise AppError(401, "BAD_AGENT_KEY", "A valid agent key is required.")
    async with state.db.sessions() as session:
        agent = await session.scalar(select(Agent).where(Agent.key_hash == hash_token(key)))
    if agent is None:
        raise AppError(401, "BAD_AGENT_KEY", "A valid agent key is required.")
    await rate_limit(state, f"agent:{agent.id}", state.settings.agent_rate_limit_per_minute)
    return agent


SignedAgent = Annotated[Agent, Depends(current_agent)]


async def rate_limit(state: State, name: str, per_minute: int) -> None:
    """Fixed one-minute window. If Redis is down requests pass: the limits that protect
    money (budget, hourly count) are enforced in Postgres, not here."""
    window = int(datetime.now(UTC).timestamp() // 60)
    key = f"rate:{name}:{window}"
    try:
        async with state.redis.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, 120)
            count, _ = await pipe.execute()
    except (RedisError, OSError):
        log.warning("rate limiter unavailable")
        return
    if count > per_minute:
        raise AppError(429, "TOO_MANY_REQUESTS", "Too many requests. Wait a minute.")


def parse_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise AppError(404, "NOT_FOUND", "Not found.") from None
