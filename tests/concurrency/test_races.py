"""Races that would lose money if a lock or a constraint were missing."""

import asyncio
import uuid
from collections import Counter

from sqlalchemy import select

from core import mandates
from core.errors import AppError
from core.models import Approval
from tests.conftest import assert_healthy, make_world, new_key


async def test_100_parallel_payments_give_exactly_20_authorizations(db, service):
    world = await make_world(db, total_limit_paise=200_000)
    results = await asyncio.gather(*(
        service.propose(world.agent_id, new_key(), world.proposal(100)) for _ in range(100)))
    assert Counter(r["decision"] for r, _ in results) == {"ALLOW": 20, "BLOCK": 80}
    assert (await world.mandate()).reserved_paise == 200_000
    assert await world.wallet() == 800_000
    await assert_healthy(db)


async def test_same_key_in_parallel_creates_one_payment(db, service):
    world, key = await make_world(db), new_key()
    proposal = world.proposal(100)
    results = await asyncio.gather(*(
        service.propose(world.agent_id, key, proposal) for _ in range(25)))
    assert len({r["payment_id"] for r, _ in results}) == 1
    assert sum(not replayed for _, replayed in results) == 1
    assert (await world.mandate()).reserved_paise == 10_000


async def test_same_order_in_parallel_is_paid_once(db, service):
    world = await make_world(db)
    proposal = world.proposal(100)
    results = await asyncio.gather(*(
        service.propose(world.agent_id, new_key(), proposal) for _ in range(25)))
    assert Counter(r["decision"] for r, _ in results) == {"ALLOW": 1, "BLOCK": 24}


async def test_two_users_race_for_the_same_order(db, service):
    """Different mandates do not share a lock, so the unique index has to decide."""
    for _ in range(10):
        first = await make_world(db)
        second = await make_world(db, allowed_merchants=[first.merchant])
        proposal = first.proposal(100)
        results = await asyncio.gather(
            service.propose(first.agent_id, new_key(), proposal),
            service.propose(second.agent_id, new_key(), proposal))
        assert Counter(r["decision"] for r, _ in results) == {"ALLOW": 1, "BLOCK": 1}
    await assert_healthy(db)


async def test_wallet_shared_by_two_mandates_is_not_overdrawn(db, service):
    """Two agents of one user have separate mandates but one wallet."""
    from core.crypto import hash_token
    from core.models import Agent

    world = await make_world(db, funds=1000)
    row = await world.mandate()
    limits = mandates.Limits("b", 200_000, 200_000, 200_000, row.allowed_merchants,
                             row.allowed_categories, 1000, row.valid_from, row.expires_at)

    async def add_agent(session):
        agent = Agent(id=uuid.uuid4(), user_id=world.user_id, name="b",
                      key_hash=hash_token(new_key()))
        session.add(agent)
        await session.flush()
        await mandates.create(session, world.user_id, agent.id, limits)
        return agent.id

    other = await db.tx(add_agent)
    results = await asyncio.gather(*(
        service.propose(agent, new_key(), world.proposal(100))
        for agent in (world.agent_id, other) for _ in range(15)), return_exceptions=True)
    assert [r for r in results if isinstance(r, BaseException)] == []
    assert Counter(r["decision"] for r, _ in results) == {"ALLOW": 10, "BLOCK": 20}
    assert await world.wallet() == 0
    await assert_healthy(db)


async def test_approve_races_with_revoke(db, service):
    seen = set()
    for _ in range(15):
        world = await make_world(db, approval_threshold_paise=1)
        response, _ = await service.propose(world.agent_id, new_key(), world.proposal(100))
        async with db.sessions() as session:
            approval = await session.scalar(select(Approval.id).where(
                Approval.payment_id == uuid.UUID(response["payment_id"])))
        payment, _ = await asyncio.gather(
            service.approve(world.user_id, approval),
            db.tx(lambda s, w=world: mandates.change_status(
                s, w.user_id, w.mandate_id, "revoke")))
        seen.add(payment.status)
        assert payment.status in {"AUTHORIZED", "BLOCKED"}
        reserved = (await world.mandate()).reserved_paise
        assert reserved == (10_000 if payment.status == "AUTHORIZED" else 0)
    assert seen
    await assert_healthy(db)


async def test_double_click_on_approve_authorizes_once(db, service):
    world = await make_world(db, approval_threshold_paise=1)
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(100))
    async with db.sessions() as session:
        approval = await session.scalar(select(Approval.id).where(
            Approval.payment_id == uuid.UUID(response["payment_id"])))
    results = await asyncio.gather(*(service.approve(world.user_id, approval) for _ in range(8)),
                                   return_exceptions=True)
    assert sum(not isinstance(r, BaseException) for r in results) == 1
    assert all(isinstance(r, AppError) for r in results if isinstance(r, BaseException))
    assert (await world.mandate()).reserved_paise == 10_000
