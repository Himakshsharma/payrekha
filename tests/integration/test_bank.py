"""The worker against a real mock bank process: every failure mode, webhooks, crashes."""

import asyncio
import contextlib
import json
import socket
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import uvicorn
from redis.asyncio import Redis
from sqlalchemy import select, text, update

from apps.api.main import create_app
from apps.mock_bank.main import create_app as create_bank
from apps.worker.main import MAX_ATTEMPTS, Worker, payment_reference
from core import mandates
from core.bank_client import BankClient
from core.crypto import sign_webhook
from core.errors import AppError
from core.events import Events
from core.models import OutboxJob, Refund
from core.risk.scorer import LowRiskStub
from tests.conftest import assert_healthy, make_world, new_key


def free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return found.getsockname()[1]


@contextlib.asynccontextmanager
async def serve(app, port):
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error", ws="none"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    await task


@pytest.fixture(scope="module")
async def stack(db, settings, tmp_path_factory):
    api = create_app(settings, LowRiskStub())
    api_port, bank_port = free_port(), free_port()
    bank = create_bank(str(tmp_path_factory.mktemp("bank") / "bank.db"),
                       f"http://127.0.0.1:{api_port}/v1/webhooks/bank",
                       settings.bank_webhook_secret, hang=0.5, controls=True)
    async with serve(api, api_port) as api_url, serve(bank, bank_port) as bank_url:
        client = BankClient(bank_url, settings.bank_timeout_seconds)
        worker = Worker(db, api.state.payrekha.payments, client,
                        Events(Redis.from_url(settings.redis_url)),
                        settings.bank_request_ttl_seconds)
        async with db.sessions() as session, session.begin():
            await session.execute(update(OutboxJob).values(status="DONE"))  # left by other tests
        yield worker, bank.state.bank, api_url
        await client.close()


async def pay(world, worker, bank, mode="success", count=1, rupees=100):
    bank.mode, bank.remaining = mode, count
    response, _ = await worker.service.propose(
        world.agent_id, new_key(), world.proposal(rupees))
    await worker.drain()
    await asyncio.sleep(0.05)  # let the webhooks land
    return await world.payment(response["payment_id"])


@pytest.mark.parametrize(("mode", "count", "status"), [
    ("success", 1, "SUCCEEDED"),
    ("decline", 1, "FAILED"),
    ("server_error", 2, "SUCCEEDED"),
    ("timeout_after_debit", 1, "SUCCEEDED"),
    ("timeout_before_debit", 1, "FAILED"),
    ("late_debit", 1, "SUCCEEDED"),
    ("duplicate_webhook", 1, "SUCCEEDED"),
    ("out_of_order_webhook", 1, "SUCCEEDED"),
    ("bad_signature_webhook", 1, "SUCCEEDED"),
    ("webhook_only", 1, "SUCCEEDED"),
])
async def test_every_failure_mode_ends_with_correct_balances(
    db, stack, monkeypatch, mode, count, status
):
    worker, bank, _ = stack
    if mode == "server_error":  # leave time for the retries before the request expires
        monkeypatch.setattr(worker, "request_ttl", timedelta(seconds=10))
    world = await make_world(db)
    payment = await pay(world, worker, bank, mode, count)
    assert payment.status == status
    mandate = await world.mandate()
    spent = 10_000 if status == "SUCCEEDED" else 0
    assert (mandate.reserved_paise, mandate.captured_paise) == (0, spent)
    assert await world.wallet() == 1_000_000 - spent
    booked = bank.store.get(payment_reference(payment.id))
    assert (booked is not None and booked["status"] == "SUCCESS") == (status == "SUCCEEDED")
    await assert_healthy(db)


async def test_timeout_is_unknown_and_money_stays_on_hold(db, stack):
    worker, bank, _ = stack
    world = await make_world(db)
    bank.mode, bank.remaining = "timeout_before_debit", 1
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    await worker.run_once()
    payment = await world.payment(response["payment_id"])
    assert payment.status == "UNKNOWN"
    assert await world.wallet() == 990_000
    await worker.drain()
    assert await world.wallet() == 1_000_000


async def test_not_found_is_not_failure_before_the_request_expires(db, stack):
    worker, bank, _ = stack
    world = await make_world(db)
    bank.mode, bank.remaining = "timeout_before_debit", 1
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    await worker.run_once()
    async with db.sessions() as session, session.begin():
        await session.execute(update(OutboxJob).where(
            OutboxJob.kind == "BANK_INQUIRY", OutboxJob.status == "READY")
            .values(run_at=datetime.now(UTC)))
    await asyncio.sleep(0.02)
    await worker.run_once()
    assert (await world.payment(response["payment_id"])).status == "UNKNOWN"
    await worker.drain()
    assert (await world.payment(response["payment_id"])).status == "FAILED"


async def test_revoked_mandate_is_reversed_before_the_bank_call(db, stack):
    worker, bank, _ = stack
    world = await make_world(db)
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    await db.tx(lambda s: mandates.change_status(s, world.user_id, world.mandate_id, "revoke"))
    await worker.drain()
    payment = await world.payment(response["payment_id"])
    assert (payment.status, payment.failure_reason) == ("FAILED", "MANDATE_REVOKED")
    assert bank.store.get(payment_reference(payment.id)) is None
    assert await world.wallet() == 1_000_000


async def crash(worker, monkeypatch, target, name):
    """Kill the worker in the middle of a job, as a power cut would."""
    async def die(*_args, **_kwargs):
        raise asyncio.CancelledError

    with monkeypatch.context() as patch:
        patch.setattr(target, name, die)
        with contextlib.suppress(asyncio.CancelledError):
            await worker.run_once()
    async with worker.db.sessions() as session, session.begin():  # the lease runs out
        changed = await session.execute(text(
            "UPDATE outbox_jobs SET lease_until = now() - interval '1 second' "
            "WHERE status = 'RUNNING' RETURNING id"))
        assert len(changed.all()) == 1


async def test_crash_before_the_bank_call(db, stack, monkeypatch):
    worker, bank, _ = stack
    world = await make_world(db)
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    await crash(worker, monkeypatch, worker.bank, "pay")
    payment = await world.payment(response["payment_id"])
    assert payment.status == "PROCESSING"
    assert bank.store.get(payment_reference(payment.id)) is None
    await worker.drain()
    assert (await world.payment(payment.id)).status == "SUCCEEDED"
    assert await world.wallet() == 990_000


async def test_crash_after_the_bank_call_does_not_pay_twice(db, stack, monkeypatch):
    worker, bank, _ = stack
    world = await make_world(db)
    monkeypatch.setattr(bank, "_webhooks", lambda *_: asyncio.sleep(0))
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    await crash(worker, monkeypatch, worker, "_finish")
    payment = await world.payment(response["payment_id"])
    assert payment.status == "PROCESSING"
    assert bank.store.get(payment_reference(payment.id))["status"] == "SUCCESS"
    await worker.drain()
    assert (await world.payment(payment.id)).status == "SUCCEEDED"
    assert await world.wallet() == 990_000
    assert (await world.mandate()).captured_paise == 10_000
    await assert_healthy(db)


async def test_webhook_races_with_status_inquiry(db, stack):
    worker, _, _ = stack
    for _ in range(10):
        world = await make_world(db)
        response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
        payment_id = uuid.UUID(response["payment_id"])
        await worker.service.begin_processing(payment_id, timedelta(seconds=1))
        results = await asyncio.gather(*(
            worker.service.finish(payment_id, True, amount_paise=10_000) for _ in range(4)))
        assert sorted(outcome for _, outcome in results) == [
            "APPLIED", "DUPLICATE", "DUPLICATE", "DUPLICATE"]
        assert (await world.mandate()).captured_paise == 10_000
    await worker.drain()
    await assert_healthy(db)


async def send_webhook(api_url, settings, event, secret=None, at=None):
    body, now = json.dumps(event).encode(), at or int(time.time())
    signature = sign_webhook(secret or settings.bank_webhook_secret, now, body)
    async with httpx.AsyncClient() as client:
        return await client.post(f"{api_url}/v1/webhooks/bank", content=body,
                                 headers={"X-Bank-Signature": f"t={now},v1={signature}"})


async def test_webhook_checks(db, stack, settings):
    worker, _, api_url = stack
    world = await make_world(db)
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    payment_id = uuid.UUID(response["payment_id"])
    await worker.service.begin_processing(payment_id, timedelta(seconds=30))
    event = {"event_id": new_key(), "type": "payment.succeeded",
             "reference": f"PAY-{payment_id}", "amount_paise": 10_000, "bank_reference": "B1"}
    assert (await send_webhook(api_url, settings, event, secret="wrong")).status_code == 401
    old = int(time.time()) - 3600
    assert (await send_webhook(api_url, settings, event, at=old)).status_code == 401
    assert (await send_webhook(api_url, settings, {"event_id": "x"})).status_code == 422
    wrong_amount = event | {"event_id": new_key(), "amount_paise": 1}
    assert (await send_webhook(api_url, settings, wrong_amount)).json()["outcome"] == "CONFLICT"
    assert (await world.payment(payment_id)).status == "PROCESSING"
    assert (await send_webhook(api_url, settings, event)).json()["outcome"] == "APPLIED"
    assert (await send_webhook(api_url, settings, event)).json()["outcome"] == "DUPLICATE"
    late = event | {"event_id": new_key(), "type": "payment.failed"}
    assert (await send_webhook(api_url, settings, late)).json()["outcome"] == "CONFLICT"
    assert (await world.payment(payment_id)).status == "SUCCEEDED"
    await worker.drain()


async def test_partial_and_full_refund(db, stack):
    worker, bank, _ = stack
    world = await make_world(db)
    payment = await pay(world, worker, bank)
    key = new_key()
    first = await worker.service.request_refund(world.user_id, payment.id, 4_000, key)
    again = await worker.service.request_refund(world.user_id, payment.id, 4_000, key)
    assert first.id == again.id
    with pytest.raises(AppError):
        await worker.service.request_refund(world.user_id, payment.id, 6_001, new_key())
    await worker.drain()
    assert (await world.payment(payment.id)).status == "PARTIALLY_REFUNDED"
    await worker.service.request_refund(world.user_id, payment.id, 6_000, new_key())
    await worker.drain()
    assert (await world.payment(payment.id)).status == "REFUNDED"
    assert await world.wallet() == 1_000_000
    assert (await world.mandate()).captured_paise == 10_000  # the budget is not restored
    with pytest.raises(AppError):
        await worker.service.request_refund(world.user_id, payment.id, 1, new_key())
    await assert_healthy(db)


async def test_parallel_refunds_never_exceed_the_payment(db, stack):
    worker, bank, _ = stack
    world = await make_world(db)
    payment = await pay(world, worker, bank)
    results = await asyncio.gather(*(
        worker.service.request_refund(world.user_id, payment.id, 3_000, new_key())
        for _ in range(10)), return_exceptions=True)
    assert sum(isinstance(r, Refund) for r in results) == 3
    await worker.drain()
    assert await world.wallet() == 999_000
    await assert_healthy(db)


async def test_a_job_that_keeps_failing_needs_attention(db, stack, monkeypatch):
    worker, _, _ = stack
    world = await make_world(db)

    async def broken(*_args):
        raise RuntimeError("bug")

    monkeypatch.setattr(worker, "pay", broken)
    monkeypatch.setattr("apps.worker.main.backoff", lambda _: timedelta(0))
    response, _ = await worker.service.propose(world.agent_id, new_key(), world.proposal(100))
    for _ in range(MAX_ATTEMPTS):
        assert await worker.run_once()
    async with db.sessions() as session, session.begin():
        job = await session.scalar(select(OutboxJob).where(
            OutboxJob.target_id == uuid.UUID(response["payment_id"])))
        assert (job.status, job.last_error) == ("NEEDS_ATTENTION", "RuntimeError")
        assert await world.wallet() == 990_000  # still on hold, never lost
        job.status = "DONE"


async def test_planted_statement_errors_are_found(db, stack):
    from core.reconciliation import engine

    worker, bank, _ = stack
    world = await make_world(db)
    for rupees in (11, 12, 13, 14, 15):
        await pay(world, worker, bank, rupees=rupees)
    clean = bank.store.statement(False).encode()
    run, new = await db.tx(lambda s: engine.run(s, clean))
    assert new
    before = run.summary  # payments of other tests never went through this bank
    assert {"MISSING_IN_LEDGER", "AMOUNT_MISMATCH", "STATUS_MISMATCH",
            "DUPLICATE_IN_BANK"}.isdisjoint(before)
    planted = bank.store.statement(True).encode()
    run, _ = await db.tx(lambda s: engine.run(s, planted))
    change = {k: v - before.get(k, 0) for k, v in run.summary.items()}
    assert change == {
        "MATCHED": -4, "PENDING_TIMING": 0, "AMOUNT_MISMATCH": 1, "STATUS_MISMATCH": 1,
        "DUPLICATE_IN_BANK": 1,
        "MISSING_IN_BANK": 1, "MISSING_IN_LEDGER": 1}
    again, new = await db.tx(lambda s: engine.run(s, planted))
    assert (again.id, new) == (run.id, False)
    await assert_healthy(db)
