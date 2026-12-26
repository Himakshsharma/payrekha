"""Sign in, sign out and the current user."""

import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, insert, select

from apps.api.deps import SESSION_COOKIE, AppState, SignedIn, rate_limit
from apps.api.schemas import Json, LoginBody
from core.crypto import hash_token, new_token
from core.errors import AppError
from core.models import User, UserSession

router = APIRouter(prefix="/v1/auth", tags=["auth"])
hasher = PasswordHasher()
SESSION_LENGTH = timedelta(hours=12)
# Verified when the email is unknown, so both cases take the same time.
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(16))


def password_matches(stored: str, password: str) -> bool:
    try:
        return hasher.verify(stored, password)
    except (Argon2Error, InvalidHashError):
        return False


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response, state: AppState) -> Json:
    address = request.client.host if request.client else "unknown"
    await rate_limit(state, f"login:{address}", state.settings.login_rate_limit_per_minute)
    async with state.db.sessions() as session, session.begin():
        user = await session.scalar(select(User).where(User.email == body.email.lower()))
        ok = await run_in_threadpool(
            password_matches, user.password_hash if user else DUMMY_HASH, body.password
        )
        if user is None or not ok:
            raise AppError(401, "BAD_LOGIN", "The email or password is not right.")
        token, csrf = new_token("ses"), secrets.token_urlsafe(24)
        await session.execute(insert(UserSession).values(
            token_hash=hash_token(token), user_id=user.id, csrf_token=csrf,
            expires_at=datetime.now(UTC) + SESSION_LENGTH))
    response.set_cookie(
        SESSION_COOKIE, token, max_age=int(SESSION_LENGTH.total_seconds()), httponly=True,
        samesite="strict", secure=state.settings.secure_cookies, path="/",
    )
    return {"email": user.email, "is_operator": user.is_operator, "csrf_token": csrf}


@router.get("/me")
async def me(user: SignedIn) -> Json:
    return {"email": user.email, "is_operator": user.is_operator, "csrf_token": user.csrf_token}


@router.post("/logout")
async def logout(user: SignedIn, request: Request, response: Response, state: AppState) -> Json:
    token = request.cookies[SESSION_COOKIE]
    async with state.db.sessions() as session, session.begin():
        await session.execute(
            delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"signed_out": True}
