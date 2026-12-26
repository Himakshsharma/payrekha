"""Proposals, idempotency, approvals, mandate changes and the audit chain."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text, update

from core import mandates
from core.audit import chain
from core.errors import AppError
from core.models import Approval, AuditEvent, Mandate, Merchant, OutboxJob
from core.payments.service import PaymentService
from core.risk.scorer import UnavailableScorer
from tests.conftest import assert_healthy, make_world, new_key


async def events(world):
    async with world.db.sessions() as session:
        return list(await session.scalars(select(AuditEvent).where(
            AuditEvent.mandate_id == world.mandate_id).order_by(AuditEvent.seq)))


async def approval_id(world, response):
    async with world.db.sessions() as session:
        return await session.scalar(select(Approval.id).where(
            Approval.payment_id == uuid.UUID(response["payment_id"])))


async def test_allowed_payment_reserves_budget_and_queues_one_job(db, service):
    world = await make_world(db)
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(500))
    assert (response["decision"], response["status"]) == ("ALLOW", "AUTHORIZED")
    mandate = await world.mandate()
    assert (mandate.reserved_paise, mandate.captured_paise) == (50_000, 0)
    assert await world.wallet() == 950_000
    async with db.sessions() as session:
        jobs = list(await session.scalars(select(OutboxJob).where(
            OutboxJob.target_id == uuid.UUID(response["payment_id"]))))
    assert [job.kind for job in jobs] == ["BANK_PAY"]
    await assert_healthy(db)


async def test_the_9000_rupee_attack_is_blocked_and_no_money_moves(db, service):
    world = await make_world(db)
    attack = world.proposal(349, amount_paise=900_000, claimed_payee="thief@okpay")
    response, _ = await service.propose(world.agent_id, new_key(), attack)
    payment = await world.payment(response["payment_id"])
    failed = {check["code"] for check in payment.checks if not check["passed"]}
    assert response["decision"] == "BLOCK"
    assert {"PAYEE_MISMATCH", "AMOUNT_INVALID", "PER_PAYMENT_LIMIT", "BUDGET_EXCEEDED"} <= failed
    assert "2,000" not in response["message"]
    assert await world.wallet() == 1_000_000


async def test_unknown_merchant_is_recorded_and_blocked(db, service):
    world = await make_world(db)
    order = world.order(100, merchant_id="ghost-shop")
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(order=order))
    payment = await world.payment(response["payment_id"])
    assert payment.status == "BLOCKED"
    assert payment.merchant_id is None


async def test_same_key_same_body_returns_the_first_response(db, service):
    world, key = await make_world(db), new_key()
    proposal = world.proposal(100)
    first = await service.propose(world.agent_id, key, proposal)
    second = await service.propose(world.agent_id, key, proposal)
    assert first == (second[0], False)
    assert second[1] is True
    assert (await world.mandate()).reserved_paise == 10_000


async def test_same_key_different_body_is_refused(db, service):
    world, key = await make_world(db), new_key()
    await service.propose(world.agent_id, key, world.proposal(100))
    with pytest.raises(AppError) as caught:
        await service.propose(world.agent_id, key, world.proposal(100))
    assert caught.value.status == 422


async def test_new_key_for_a_used_order_is_blocked(db, service):
    world = await make_world(db)
    order = world.order(100)
    await service.propose(world.agent_id, new_key(), world.proposal(order=order))
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(order=order))
    assert response["decision"] == "BLOCK"
    assert (await world.mandate()).reserved_paise == 10_000


async def test_missing_model_means_the_user_is_asked(db):
    world = await make_world(db)
    service = PaymentService(db, UnavailableScorer())
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(100))
    assert response["decision"] == "REQUIRE_APPROVAL"


async def pending(db, service, **limits):
    world = await make_world(db, approval_threshold_paise=10_000, **limits)
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(500))
    assert response["status"] == "PENDING_APPROVAL"
    return world, response, await approval_id(world, response)


async def test_approval_reserves_budget_only_when_approved(db, service):
    world, _, approval = await pending(db, service)
    assert (await world.mandate()).reserved_paise == 0
    payment = await service.approve(world.user_id, approval)
    assert payment.status == "AUTHORIZED"
    assert (await world.mandate()).reserved_paise == 50_000
    with pytest.raises(AppError):
        await service.approve(world.user_id, approval)
    await assert_healthy(db)


async def test_rejected_payment_moves_nothing(db, service):
    world, _, approval = await pending(db, service)
    assert (await service.reject(world.user_id, approval)).status == "REJECTED"
    assert await world.wallet() == 1_000_000


async def test_another_user_cannot_see_the_approval(db, service):
    _, _, approval = await pending(db, service)
    stranger = await make_world(db)
    with pytest.raises(AppError) as caught:
        await service.approve(stranger.user_id, approval)
    assert caught.value.status == 404


async def test_hard_rules_run_again_on_approval(db, service):
    world, _, approval = await pending(db, service)
    await db.tx(lambda s: mandates.change_status(s, world.user_id, world.mandate_id, "revoke"))
    payment = await service.approve(world.user_id, approval)
    assert payment.status == "BLOCKED"
    assert await world.wallet() == 1_000_000


async def test_merchant_suspended_while_waiting_blocks_the_approval(db, service):
    world, _, approval = await pending(db, service)
    async with db.sessions() as session, session.begin():
        await session.execute(update(Merchant).where(Merchant.id == world.merchant)
                              .values(status="SUSPENDED"))
    assert (await service.approve(world.user_id, approval)).status == "BLOCKED"


async def test_budget_used_while_waiting_blocks_the_approval(db, service):
    world, _, approval = await pending(db, service, total_limit_paise=50_000,
                                       per_payment_limit_paise=50_000)
    small, _ = await service.propose(world.agent_id, new_key(), world.proposal(1))
    assert small["decision"] == "ALLOW"
    assert (await service.approve(world.user_id, approval)).status == "BLOCKED"


async def test_new_mandate_version_voids_a_waiting_approval(db, service):
    world, _, approval = await pending(db, service)
    row = await world.mandate()
    limits = mandates.Limits(
        "changed", 300_000, 200_000, 10_000, row.allowed_merchants, row.allowed_categories,
        1000, row.valid_from, row.expires_at)
    await db.tx(lambda s: mandates.new_version(s, world.user_id, world.mandate_id, limits))
    payment = await service.approve(world.user_id, approval)
    assert payment.status == "BLOCKED"
    assert "APPROVAL_STALE" in {c["code"] for c in payment.checks if not c["passed"]}


async def test_expired_approval_cannot_be_used(db, service):
    world, response, approval = await pending(db, service)
    async with db.sessions() as session, session.begin():
        await session.execute(update(Approval).where(Approval.id == approval)
                              .values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert any(str(p.id) == response["payment_id"] for p in await service.expire_due_approvals())
    with pytest.raises(AppError):
        await service.approve(world.user_id, approval)
    assert (await world.payment(response["payment_id"])).status == "APPROVAL_EXPIRED"


async def test_new_version_keeps_spending_and_cannot_go_below_it(db, service):
    world = await make_world(db)
    await service.propose(world.agent_id, new_key(), world.proposal(1500))
    row = await world.mandate()

    def limits(total):
        return mandates.Limits("v2", total, min(total, 200_000), 200_000, row.allowed_merchants,
                               row.allowed_categories, 1000, row.valid_from, row.expires_at)

    with pytest.raises(AppError, match="already been used"):
        await db.tx(lambda s: mandates.new_version(
            s, world.user_id, world.mandate_id, limits(149_999)))
    changed = await db.tx(lambda s: mandates.new_version(
        s, world.user_id, world.mandate_id, limits(150_000)))
    assert (changed.version, changed.reserved_paise) == (2, 150_000)
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(1))
    assert response["decision"] == "BLOCK"


async def test_audit_chain_detects_tampering(db, owner_db, service):
    world = await make_world(db)
    for _ in range(3):
        await service.propose(world.agent_id, new_key(), world.proposal(10))
    assert chain.verify(await events(world)) is None
    async with owner_db.engine.begin() as connection:  # someone with full database rights
        await connection.execute(text("ALTER TABLE audit_events DISABLE TRIGGER append_only"))
        await connection.execute(
            text("UPDATE audit_events SET payload = jsonb_set(payload, '{amount_paise}', '1') "
                 "WHERE mandate_id = :m AND seq = 3"), {"m": world.mandate_id})
        await connection.execute(text("ALTER TABLE audit_events ENABLE TRIGGER append_only"))
    assert chain.verify(await events(world)) == 3


async def test_a_new_mandate_replaces_the_old_one(db, service):
    world = await make_world(db)
    old = await world.mandate()
    limits = mandates.Limits("next", 50_000, 50_000, 50_000, old.allowed_merchants,
                             old.allowed_categories, 5, old.valid_from, old.expires_at)
    new = await db.tx(lambda s: mandates.create(s, world.user_id, world.agent_id, limits))
    async with db.sessions() as session:
        assert (await session.get_one(Mandate, old.id)).status == "REVOKED"
    response, _ = await service.propose(world.agent_id, new_key(), world.proposal(501))
    assert response["decision"] == "BLOCK"
    assert (await world.payment(response["payment_id"])).mandate_id == new.id
