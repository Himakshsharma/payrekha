"""Shared fixtures. Integration tests run on a real PostgreSQL database."""

import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from core import mandates
from core.config import get_settings
from core.crypto import hash_token, public_key_b64, sign_order
from core.db import Database
from core.ledger import service as ledger
from core.models import Agent, Mandate, Merchant, Payment, User
from core.payments.service import PaymentService, Proposal
from core.risk.scorer import LowRiskStub

ROOT = Path(__file__).parent.parent
APP_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://payrekha_app:payrekha_app@localhost:5432/payrekha_test")
OWNER_URL = os.environ.get(
    "TEST_OWNER_DATABASE_URL",
    "postgresql+asyncpg://payrekha_owner:payrekha_owner@localhost:5432/payrekha_test")


@pytest.fixture(scope="session")
async def owner_db() -> AsyncIterator[Database]:
    """Rebuild the schema once, then hand out a connection with owner rights."""
    db = Database(OWNER_URL)
    async with db.engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True,
                   env=os.environ | {"MIGRATION_DATABASE_URL": OWNER_URL})
    yield db
    await db.close()


@pytest.fixture(scope="session")
async def db(owner_db: Database) -> AsyncIterator[Database]:
    database = Database(APP_URL, pool_size=40)
    yield database
    await database.close()


@pytest.fixture(scope="session")
def settings():
    return replace(get_settings(), database_url=APP_URL, agent_rate_limit_per_minute=100_000,
                   login_rate_limit_per_minute=100_000, bank_timeout_seconds=0.3,
                   bank_request_ttl_seconds=1)


@pytest.fixture
def service(db: Database) -> PaymentService:
    return PaymentService(db, LowRiskStub())


@dataclass
class World:
    """One user with an agent, a mandate, money and a merchant that can sign orders."""

    db: Database
    user_id: uuid.UUID
    agent_id: uuid.UUID
    agent_key: str
    mandate_id: uuid.UUID
    merchant: str
    payee: str
    key: Ed25519PrivateKey = field(repr=False)

    def order(self, rupees: int = 100, **changes: Any) -> dict[str, Any]:
        sku = changes.pop("sku", f"SKU-{uuid.uuid4().hex[:8]}")
        category = changes.pop("category", "grocery")
        return {
            "order_id": f"ORD-{uuid.uuid4().hex}", "merchant_id": self.merchant,
            "payee": self.payee,
            "items": [{"sku": sku, "name": "Item", "category": category, "quantity": 1,
                       "unit_price_paise": rupees * 100}],
            "total_paise": rupees * 100,
            "expires_at": (datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
        } | changes

    def proposal(self, rupees: int = 100, **changes: Any) -> Proposal:
        amount = changes.pop("amount_paise", None)
        payee = changes.pop("claimed_payee", self.payee)
        order = changes.pop("order", None) or self.order(rupees, **changes)
        return Proposal(order, sign_order(self.key, order),
                        order["total_paise"] if amount is None else amount, payee, "")

    async def mandate(self) -> Mandate:
        async with self.db.sessions() as session:
            return await session.get_one(Mandate, self.mandate_id)

    async def payment(self, payment_id: str | uuid.UUID) -> Payment:
        async with self.db.sessions() as session:
            return await session.get_one(Payment, uuid.UUID(str(payment_id)))

    async def wallet(self) -> int:
        async with self.db.sessions() as session:
            return await ledger.wallet_balance(session, self.user_id)


async def make_world(db: Database, *, funds: int = 10_000, **limits: Any) -> World:
    key, unique = Ed25519PrivateKey.generate(), uuid.uuid4().hex[:10]
    now = datetime.now(UTC)
    base: dict[str, Any] = {
        "purpose": "test", "total_limit_paise": 200_000, "per_payment_limit_paise": 200_000,
        "approval_threshold_paise": 200_000, "allowed_merchants": [f"m-{unique}"],
        "allowed_categories": ["grocery"], "max_payments_per_hour": 1000,
        "valid_from": now - timedelta(minutes=1), "expires_at": now + timedelta(hours=2),
    }
    agent_key = f"agk_{unique}"

    async def work(session: Any) -> World:
        user = User(id=uuid.uuid4(), email=f"{unique}@test", password_hash="x", is_operator=False)
        agent = Agent(id=uuid.uuid4(), user_id=user.id, name="a", key_hash=hash_token(agent_key))
        merchant = Merchant(id=f"m-{unique}", name="Shop", payee=f"{unique}@bank",
                            categories=["grocery"], public_key=public_key_b64(key),
                            status="ACTIVE", is_lab=True)
        session.add_all([user, merchant])
        await session.flush()
        session.add(agent)
        await session.flush()
        await ledger.open_accounts(session, user.id)
        await ledger.post(session, "FUNDS_ADDED", user.id, funds * 100)
        row = await mandates.create(session, user.id, agent.id, mandates.Limits(**base | limits))
        return World(db, user.id, agent.id, agent_key, row.id, merchant.id, merchant.payee, key)

    return await db.tx(work)


async def assert_healthy(db: Database) -> None:
    async with db.sessions() as session, session.begin():
        broken = [r for r in await ledger.check_invariants(session) if not r["ok"]]
    assert broken == []


def new_key() -> str:
    return uuid.uuid4().hex
