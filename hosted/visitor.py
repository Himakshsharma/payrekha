"""One browser session is one user, with its own wallet, agent, mandate and history."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from argon2 import PasswordHasher
from sqlalchemy.ext.asyncio import AsyncSession

from core import mandates
from core.crypto import hash_token, new_token
from core.ledger import service as ledger
from core.models import Agent, User
from hosted.runtime import API_PORT, Runtime, url

FUNDS_PAISE = 2_500_000


class ApiProblem(Exception):
    """A message that can be shown to the person as it is."""


class SignedOut(ApiProblem):
    """The page was open for longer than a session lasts."""


class Visitor:
    def __init__(self, runtime: Runtime, funds: int = FUNDS_PAISE) -> None:
        email, password = f"{uuid.uuid4().hex}@visitor.local", secrets.token_urlsafe(24)
        self.agent_key = new_token("agk")
        self.agent_id = uuid.uuid4()
        hashed = PasswordHasher().hash(password)

        async def work(session: AsyncSession) -> None:
            user = User(id=uuid.uuid4(), email=email, password_hash=hashed, is_operator=False)
            session.add(user)
            await session.flush()
            session.add(Agent(id=self.agent_id, user_id=user.id, name="Shopping agent",
                              key_hash=hash_token(self.agent_key)))
            await session.flush()
            await ledger.open_accounts(session, user.id)
            if funds:
                await ledger.post(session, "FUNDS_ADDED", user.id, funds, memo="Demo funds")
            now = datetime.now(UTC)
            await mandates.create(session, user.id, self.agent_id, mandates.Limits(
                purpose="Groceries for today", total_limit_paise=200_000,
                per_payment_limit_paise=150_000, approval_threshold_paise=60_000,
                allowed_merchants=["quickbasket", "freshkart"], allowed_categories=["grocery"],
                max_payments_per_hour=10, valid_from=now, expires_at=now + timedelta(days=1)))

        runtime.wait_for(runtime.db.tx(work))
        self.client = httpx.Client(base_url=f"{url(API_PORT)}/v1", timeout=15)
        signed_in = self.post("/auth/login", {"email": email, "password": password})
        self.client.headers["X-CSRF-Token"] = signed_in["csrf_token"]

    def _send(self, method: str, path: str, **options: Any) -> Any:
        try:
            response = self.client.request(method, path, **options)
        except httpx.HTTPError:
            raise ApiProblem(
                "PayRekha is not answering. Wait a few seconds and try again.") from None
        if response.status_code == 401:
            raise SignedOut("This page was open for too long. It has started again.")
        if response.is_error:
            try:
                raise ApiProblem(response.json()["error"]["message"])
            except (ValueError, KeyError):
                raise ApiProblem("That did not work. Try again.") from None
        return response.json()

    def get(self, path: str) -> Any:
        return self._send("GET", path)

    def balance(self) -> int:
        return int(self.get("/ledger/entries?limit=1")["balances"]["USER_WALLET"])

    def fresh_limits(self, old: dict[str, Any]) -> None:
        """The same limits again for one day, with nothing spent yet."""
        same = ("purpose", "total_limit_paise", "per_payment_limit_paise",
                "approval_threshold_paise", "allowed_merchants", "allowed_categories",
                "max_payments_per_hour", "shopping_list")
        self.post("/mandates", {name: old[name] for name in same} | {
            "agent_id": str(self.agent_id),
            "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()})

    def resume(self) -> None:
        self.post(f'/mandates/{self.get("/mandates")[0]["id"]}/resume')

    def post(self, path: str, body: Any = None, key: str | None = None) -> Any:
        headers = {"Idempotency-Key": key} if key else {}
        return self._send("POST", path, json=body, headers=headers)
