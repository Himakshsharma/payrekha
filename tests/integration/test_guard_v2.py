"""The shopping list, the usual price and the automatic pause, on a real database."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from core import mandates, prices
from core.audit import chain
from core.models import AuditEvent
from tests.conftest import assert_healthy, make_world, new_key

STRANGER = {"claimed_payee": "stranger@bank"}


def item(name: str, rupees: int, sku: str = "S", quantity: int = 1) -> dict:
    return {"items": [{"sku": sku, "name": name, "category": "grocery", "quantity": quantity,
                       "unit_price_paise": rupees * 100}], "total_paise": rupees * quantity * 100}


async def propose(service, world, rupees=100, **changes):
    response, _ = await service.propose(world.agent_id, new_key(),
                                        world.proposal(rupees, **changes))
    failed = [c["code"] for c in (await world.payment(response["payment_id"])).checks
              if not c["passed"]]
    return response["decision"], failed


async def test_the_list_counts_across_payments(db, service):
    world = await make_world(db, shopping_list=["2 ghee"])
    assert await propose(service, world, **item("Cow ghee", 300, "G1")) == ("ALLOW", [])
    assert await propose(service, world, **item("Cow ghee small", 200, "G2")) == ("ALLOW", [])
    assert await propose(service, world, **item("Ghee tin", 100, "G3")) == (
        "REQUIRE_APPROVAL", ["NOT_ON_LIST"])
    assert await propose(service, world, **item("Jam", 100, "J")) == (
        "REQUIRE_APPROVAL", ["NOT_ON_LIST"])
    await assert_healthy(db)


async def test_a_paid_price_becomes_the_usual_price_for_everyone(db, service):
    first, second = await make_world(db), await make_world(db)
    second.merchant, second.payee, second.key = first.merchant, first.payee, first.key
    async with db.sessions() as session, session.begin():
        await mandates.new_version(session, second.user_id, second.mandate_id, mandates.Limits(
            "x", 200_000, 200_000, 200_000, [first.merchant], ["grocery"], 100,
            datetime.now(UTC) - timedelta(minutes=1), datetime.now(UTC) + timedelta(hours=1)))
    assert await propose(service, first, **item("Onions", 50)) == ("ALLOW", [])
    assert await propose(service, second, **item("Onions", 65)) == ("ALLOW", [])
    decision, failed = await propose(service, second, **item("Onions", 90))
    assert (decision, "PRICE_JUMP" in failed) == ("REQUIRE_APPROVAL", True)


async def test_a_stopped_payment_teaches_no_price(db, service):
    world = await make_world(db)
    await propose(service, world, **item("Onions", 900), **STRANGER)
    async with db.sessions() as session:
        assert await prices.usual(session, world.merchant, ["S"]) == {}


async def test_one_odd_price_does_not_change_the_usual_one(db):
    world = await make_world(db)
    async with db.sessions() as session, session.begin():
        for rupees in (50, 52, 5000, 49, 51):
            await prices.remember(session, world.merchant, {"S": rupees * 100})
        assert await prices.usual(session, world.merchant, ["S", "T"]) == {"S": 5100}


async def test_the_third_suspicious_try_pauses_the_agent(db, service):
    world = await make_world(db)
    for _ in range(2):
        assert (await propose(service, world, **STRANGER))[0] == "BLOCK"
    assert (await world.mandate()).status == "ACTIVE"
    await propose(service, world, **STRANGER)
    mandate = await world.mandate()
    assert (mandate.status, mandate.paused_by) == ("PAUSED", "GUARD")
    assert await propose(service, world) == ("BLOCK", ["MANDATE_INACTIVE"])

    async with db.sessions() as session, session.begin():
        await mandates.change_status(session, world.user_id, world.mandate_id, "resume")
    assert (await propose(service, world))[0] == "ALLOW"
    # The owner looked at the earlier tries, so counting starts again.
    await propose(service, world, **STRANGER)
    assert (await world.mandate()).status == "ACTIVE"
    async with db.sessions() as session:
        events = list(await session.scalars(select(AuditEvent).where(
            AuditEvent.mandate_id == world.mandate_id).order_by(AuditEvent.seq)))
    assert chain.verify(events) is None
    assert "AGENT_PAUSED_BY_GUARD" in [event.type for event in events]


@pytest.mark.parametrize("changes", [
    {"expires_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat()},
    {"category": "books"}, {"amount_rupees": 5000}])
async def test_honest_mistakes_do_not_pause_the_agent(db, service, changes):
    world = await make_world(db, per_payment_limit_paise=100_000)
    rupees = changes.pop("amount_rupees", 100) if "amount_rupees" in changes else 100
    for _ in range(4):
        assert (await propose(service, world, rupees, **changes))[0] == "BLOCK"
    assert (await world.mandate()).status == "ACTIVE"


async def test_a_payment_on_its_way_comes_back_when_the_guard_pauses(db, service):
    world = await make_world(db)
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(100))
    for _ in range(3):
        await propose(service, world, **STRANGER)
    payment = await service.begin_processing(response["payment_id"], timedelta(minutes=1))
    assert (payment.status, payment.failure_reason) == ("FAILED", "MANDATE_PAUSED")
    assert await world.wallet() == 1_000_000
    await assert_healthy(db)
