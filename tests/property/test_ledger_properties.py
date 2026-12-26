"""Random sequences of payments, outcomes and refunds never break an invariant."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from core import mandates
from core.errors import AppError
from core.payments.service import PaymentService
from core.risk.scorer import LowRiskStub
from tests.conftest import APP_URL, assert_healthy, make_world, new_key

ACTIONS = st.one_of(
    st.tuples(st.just("propose"), st.integers(1, 1200)),
    st.tuples(st.just("send"), st.integers(0, 5)),
    st.tuples(st.just("succeed"), st.integers(0, 5)),
    st.tuples(st.just("fail"), st.integers(0, 5)),
    st.tuples(st.just("unknown"), st.integers(0, 5)),
    st.tuples(st.just("refund"), st.integers(1, 60_000)),
    st.tuples(st.just("finish_refund"), st.booleans()),
    st.tuples(st.sampled_from(["pause", "resume"]), st.just(0)),
)


async def play(actions) -> None:
    from core.db import Database

    db = Database(APP_URL)
    service = PaymentService(db, LowRiskStub())
    world = await make_world(db, funds=3000)
    paid: list[uuid.UUID] = []
    refunds: list[uuid.UUID] = []
    for action, value in actions:
        target = paid[value % len(paid)] if paid and isinstance(value, int) else None
        try:
            if action == "propose":
                response, _ = await service.propose(
                    world.agent_id, new_key(), world.proposal(value))
                if response["decision"] == "ALLOW":
                    paid.append(uuid.UUID(response["payment_id"]))
            elif action in {"pause", "resume"}:
                await db.tx(lambda s, a=action: mandates.change_status(
                    s, world.user_id, world.mandate_id, a))
            elif action == "finish_refund" and refunds:
                await service.finish_refund(refunds.pop(), value)
            elif target and action == "send":
                await service.begin_processing(target, timedelta(seconds=5))
            elif target and action in {"succeed", "fail"}:
                await service.finish(target, action == "succeed")
            elif target and action == "unknown":
                await service.mark_unknown(target, datetime.now(UTC) + timedelta(days=1))
            elif target and action == "refund":
                refund = await service.request_refund(world.user_id, target, value, new_key())
                refunds.append(refund.id)
        except AppError:
            pass  # a refused action is fine; a broken invariant is not
    await assert_healthy(db)
    await db.close()


@settings(max_examples=40, deadline=None)
@given(actions=st.lists(ACTIONS, min_size=5, max_size=40))
def test_invariants_survive_any_sequence(owner_db, actions):
    asyncio.run(play(actions))
