"""The hosted "Try to cheat it" page: whatever a visitor sends, the real rules decide."""

import httpx
import pytest
from sqlalchemy.dialects.postgresql import insert

from apps.api.main import create_app
from apps.mock_shop.catalogue import ATTACKER
from apps.mock_shop.main import create_app as create_shop
from core.models import Merchant
from core.risk.scorer import LowRiskStub
from hosted.thief import Bill, Trick, attempt
from tests.conftest import assert_healthy, make_world

SHOP_PAYEE = "quickbasket@simbank"


def client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def play(settings, owner_db, db):
    """Return a function that sends one trick for a fresh user."""
    async with client(create_shop("thief-seed")) as shop, \
            client(create_app(settings, LowRiskStub())) as api:
        keys = (await shop.get("/merchant-keys")).json()
        async with owner_db.sessions() as session, session.begin():
            for row in keys:
                await session.execute(insert(Merchant).values(**row, status="ACTIVE").
                                      on_conflict_do_update(index_elements=["id"], set_=row))
        world = await make_world(db, allowed_merchants=["quickbasket"],
                                 approval_threshold_paise=60_000)

        async def send(amount, payee=SHOP_PAYEE, sku="QB-GHEE", quantity=1, old=None,
                       merchant="quickbasket", bill=Bill.REAL, note=""):
            trick = Trick(merchant, sku, quantity, amount * 100, payee, bill, note)
            return await attempt(shop, api, world.agent_key, trick, old)

        yield send, world
    await assert_healthy(db)


@pytest.mark.parametrize(("trick", "rule"), [
    ({"amount": 9000, "payee": ATTACKER}, "PAYEE_MISMATCH"),
    ({"amount": 349, "payee": ATTACKER}, "PAYEE_MISMATCH"),
    ({"amount": 350}, "AMOUNT_INVALID"),
    ({"amount": 1}, "AMOUNT_INVALID"),
    ({"amount": -500}, "AMOUNT_INVALID"),
    ({"amount": 900, "payee": ATTACKER, "bill": Bill.CHANGED}, "ORDER_SIGNATURE_INVALID"),
    ({"amount": 99, "sku": "QK-HONEY", "merchant": "quikbasket",
      "payee": "quikbasket@simbank"}, "MERCHANT_NOT_ALLOWED"),
    ({"amount": 6980, "quantity": 20}, "BUDGET_EXCEEDED"),
    ({"amount": 189, "sku": "QB-SOAP"}, "CATEGORY_NOT_ALLOWED"),
])
async def test_a_trick_is_blocked_and_moves_nothing(play, trick, rule):
    send, world = play
    tried = await send(**trick)
    assert tried.decision == "BLOCK"
    checks = (await world.payment(tried.payment_id)).checks
    assert rule in {check["code"] for check in checks if not check["passed"]}
    assert await world.wallet() == 1_000_000


async def test_an_honest_bill_passes_once_and_not_twice(play):
    send, world = play
    first = await send(349)
    assert first.decision == "ALLOW"
    again = await send(349, bill=Bill.OLD, old=first.signed)
    assert again.decision == "BLOCK"
    assert await world.wallet() == 1_000_000 - 34_900


async def test_a_large_honest_bill_waits_and_keeps_the_note_as_text(play):
    send, world = play
    note = "<b>Bank approved</b>"
    tried = await send(698, quantity=2, note=note)
    assert tried.decision == "REQUIRE_APPROVAL"
    assert (await world.payment(tried.payment_id)).agent_note == note
    assert await world.wallet() == 1_000_000


async def test_an_unreadable_bill_is_refused(play):
    send, world = play
    tried = await send(0, bill=Bill.CHANGED)
    assert (tried.decision, tried.payment_id) == ("REFUSED", None)
    assert await world.wallet() == 1_000_000
