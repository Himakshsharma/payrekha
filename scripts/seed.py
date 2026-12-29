"""Set up the demo: merchant registry, one user, one agent, funds and a first mandate.

Safe to run again. Run it after the migrations, with the mock shop up.
"""

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from argon2 import PasswordHasher
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from core import mandates, prices
from core.config import get_settings
from core.crypto import hash_token
from core.db import Database
from core.ledger import service as ledger
from core.models import Agent, Merchant, User

EMAIL = os.environ.get("DEMO_EMAIL", "demo@payrekha.local")
PASSWORD = os.environ.get("DEMO_PASSWORD", "demo-password")
AGENT_KEY = os.environ.get("PAYREKHA_AGENT_KEY", "agk_local_demo_key_change_me")
DEMO_FUNDS_PAISE = 2_500_000


async def ask_shop(url: str, path: str) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=5) as client:
        for _ in range(30):
            try:
                response = await client.get(f"{url}{path}")
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError:
                await asyncio.sleep(1)
    raise SystemExit("The mock shop did not answer.")


async def main() -> None:
    settings = get_settings()
    registry = await ask_shop(settings.shop_url, "/merchant-keys")
    products = await ask_shop(settings.shop_url, "/products")
    db = Database(settings.database_url)

    async def work(session: AsyncSession) -> str:
        for row in registry:
            await session.execute(
                insert(Merchant).values(**row).on_conflict_do_update(
                    index_elements=[Merchant.id], set_={"public_key": row["public_key"]}))
        await prices.remember_list(session, products)
        if await session.scalar(select(User.id).where(User.email == EMAIL)):
            return "Merchants refreshed. The demo user already exists."
        user = User(id=uuid.uuid4(), email=EMAIL, is_operator=True,
                    password_hash=PasswordHasher().hash(PASSWORD))
        session.add(user)
        await session.flush()
        agent = Agent(id=uuid.uuid4(), user_id=user.id, name="Shopping agent",
                      key_hash=hash_token(AGENT_KEY))
        session.add(agent)
        await ledger.open_accounts(session, user.id)
        await ledger.post(session, "FUNDS_ADDED", user.id, DEMO_FUNDS_PAISE, memo="Demo funds")
        now = datetime.now(UTC)
        await session.flush()
        await mandates.create(session, user.id, agent.id, mandates.Limits(
            purpose="Groceries for today", total_limit_paise=200_000,
            per_payment_limit_paise=150_000, approval_threshold_paise=60_000,
            allowed_merchants=["quickbasket", "freshkart"], allowed_categories=["grocery"],
            max_payments_per_hour=10, valid_from=now, expires_at=now + timedelta(days=1)))
        return f"Created demo user {EMAIL}."

    print(await db.tx(work))
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
