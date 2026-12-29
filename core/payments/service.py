"""Payment orchestration: propose, approve, settle, reverse and refund.

Lock order everywhere: mandate, payment, then ledger accounts by ascending id.
Nothing in this module talks to the network.
"""

import logging
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ScalarResult, func, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core import mandates, prices
from core.audit import chain
from core.crypto import canonical_json, sha256_hex, verify_order
from core.db import Database, constraint_name
from core.errors import AppError, not_found
from core.ledger import service as ledger
from core.models import (
    Agent,
    Approval,
    IdempotencyRecord,
    Mandate,
    Merchant,
    OutboxJob,
    Payment,
    Refund,
)
from core.payments.state import (
    COUNTS_AS_ATTEMPT,
    IN_FLIGHT,
    MONEY_LEFT_WALLET,
    can_move,
    move,
)
from core.policy.engine import (
    PAUSE_AFTER,
    PAUSE_WINDOW,
    Check,
    Decision,
    History,
    Item,
    OrderFacts,
    Outcome,
    PastPayment,
    RiskFacts,
    agent_message,
    evaluate,
    looks_compromised,
    mandate_state,
)
from core.risk.features import PastPurchase, RiskInput, compute
from core.risk.scorer import RiskResult, RiskScorer

log = logging.getLogger(__name__)
HISTORY_LIMIT = 200


@dataclass(frozen=True)
class Proposal:
    """What the agent sent. Nothing in here is trusted until it is checked."""

    order: dict[str, Any]
    signature: str
    amount_paise: int
    payee: str
    note: str

    def request_hash(self) -> str:
        return sha256_hex(canonical_json(asdict(self)))


def items_fingerprint(order: dict[str, Any]) -> str:
    items = sorted((item["sku"], item["quantity"]) for item in order["items"])
    return sha256_hex(canonical_json(items))


def order_facts(proposal: Proposal, merchant: Merchant | None) -> OrderFacts:
    order = proposal.order
    return OrderFacts(
        merchant_id=order["merchant_id"],
        signature_valid=merchant is not None
        and verify_order(merchant.public_key, order, proposal.signature),
        expires_at=datetime.fromisoformat(order["expires_at"]),
        signed_total=order["total_paise"],
        items_total=sum(i["quantity"] * i["unit_price_paise"] for i in order["items"]),
        categories=tuple(item["category"] for item in order["items"]),
        items_fingerprint=items_fingerprint(order),
        claimed_amount=proposal.amount_paise,
        claimed_payee=proposal.payee,
        signed_payee=order["payee"],
        registry_payee=merchant.payee if merchant else None,
        merchant_active=merchant is not None and merchant.status == "ACTIVE",
        items=tuple(Item(i["sku"], i["name"], i["quantity"], i["unit_price_paise"])
                    for i in order["items"]),
    )


def authorization_hash(payment: Payment) -> str:
    """Binds an approval to one exact payment. Any later change breaks the hash."""
    return sha256_hex(
        canonical_json(
            [str(payment.id), payment.order_id, payment.amount_paise, payment.payee,
             str(payment.mandate_id), payment.mandate_version]
        )
    )


class PaymentService:
    def __init__(
        self, db: Database, scorer: RiskScorer, approval_ttl_seconds: int = 600
    ) -> None:
        self.db = db
        self.scorer = scorer
        self.approval_ttl = timedelta(seconds=approval_ttl_seconds)

    # Propose ----------------------------------------------------------------

    async def propose(
        self, agent_id: uuid.UUID, key: str, proposal: Proposal
    ) -> tuple[dict[str, Any], bool]:
        """Return the agent's response and whether it was a replay of an earlier one."""
        request_hash = proposal.request_hash()
        risk, usual = await self._look_up(agent_id, proposal)  # before any lock is taken

        async def work(session: AsyncSession) -> tuple[dict[str, Any], bool]:
            # A concurrent request with the same key waits here until the first one commits.
            inserted = await session.scalar(
                pg_insert(IdempotencyRecord)
                .values(agent_id=agent_id, key=key, request_hash=request_hash)
                .on_conflict_do_nothing()
                .returning(IdempotencyRecord.key)
            )
            if inserted is None:
                return await self._saved_response(session, agent_id, key, request_hash), True
            response = await self._decide(session, agent_id, proposal, risk, usual)
            record = await session.get_one(IdempotencyRecord, (agent_id, key))
            record.response = response
            return response, False

        return await self.db.tx(work)

    async def _saved_response(
        self, session: AsyncSession, agent_id: uuid.UUID, key: str, request_hash: str
    ) -> dict[str, Any]:
        record = await session.get_one(IdempotencyRecord, (agent_id, key))
        if record.request_hash != request_hash:
            raise AppError(
                422, "IDEMPOTENCY_KEY_REUSED",
                "This idempotency key was already used with a different request.",
            )
        assert record.response is not None
        return record.response

    async def _decide(
        self, session: AsyncSession, agent_id: uuid.UUID, proposal: Proposal, risk: RiskResult,
        usual: dict[str, int],
    ) -> dict[str, Any]:
        agent = await session.get_one(Agent, agent_id)
        if agent.active_mandate_id is None:
            raise AppError(409, "NO_MANDATE", "This agent has no mandate.")
        mandate = await mandates.lock(session, agent.active_mandate_id)
        now = datetime.now(UTC)
        merchant = await session.get(Merchant, proposal.order["merchant_id"])
        facts = order_facts(proposal, merchant)
        history = replace(await self._history(session, mandate, proposal.order, now),
                          usual_prices=usual)
        decision = evaluate(
            mandates.facts(mandate), facts, history, RiskFacts(risk.score, risk.threshold), now
        )
        try:
            async with session.begin_nested():
                payment = await self._save(session, mandate, merchant, proposal, decision, risk)
        except IntegrityError as exc:
            if constraint_name(exc) != "one_live_payment_per_order":
                raise
            # Another mandate used the same order between our check and our insert.
            used = replace(history, order_already_used=True)
            decision = evaluate(
                mandates.facts(mandate), facts, used, RiskFacts(risk.score, risk.threshold), now
            )
            payment = await self._save(session, mandate, merchant, proposal, decision, risk)

        if decision.outcome is Outcome.ALLOW:
            await self._authorize(session, mandate, payment)
        elif decision.outcome is Outcome.REQUIRE_APPROVAL:
            expires = min(facts.expires_at, now + self.approval_ttl)
            session.add(Approval(payment_id=payment.id, user_id=mandate.user_id,
                                 expires_at=expires, status="PENDING"))
            await self._audit(session, payment, "PAYMENT_NEEDS_APPROVAL")
        else:
            await self._audit(session, payment, "PAYMENT_BLOCKED")
            await self._pause_if_attacked(session, mandate, now)
        return {
            "payment_id": str(payment.id),
            "status": payment.status,
            "decision": payment.decision,
            "message": agent_message(decision.outcome),
        }

    async def _pause_if_attacked(
        self, session: AsyncSession, mandate: Mandate, now: datetime
    ) -> None:
        """The third suspicious attempt within an hour pauses the agent until the owner looks."""
        if mandate.status != "ACTIVE":
            return
        since = max(mandate.watched_since, now - PAUSE_WINDOW)
        stopped: ScalarResult[list[Any]] = await session.scalars(
            select(Payment.checks).where(
                Payment.mandate_id == mandate.id, Payment.status == "BLOCKED",
                Payment.created_at > since))
        attempts = sum(looks_compromised(checks) for checks in stopped)
        if attempts >= PAUSE_AFTER:
            await mandates.pause_by_guard(session, mandate, attempts)

    async def _save(
        self, session: AsyncSession, mandate: Mandate, merchant: Merchant | None,
        proposal: Proposal, decision: Decision, risk: RiskResult,
    ) -> Payment:
        status = {
            Outcome.ALLOW: "AUTHORIZED",
            Outcome.REQUIRE_APPROVAL: "PENDING_APPROVAL",
            Outcome.BLOCK: "BLOCKED",
        }[decision.outcome]
        payment = Payment(
            id=uuid.uuid4(), user_id=mandate.user_id, agent_id=mandate.agent_id,
            mandate_id=mandate.id, mandate_version=mandate.version,
            merchant_id=merchant.id if merchant else None,
            claimed_merchant_id=proposal.order["merchant_id"],
            order_id=proposal.order["order_id"], order_body=proposal.order,
            order_signature=proposal.signature,
            items_fingerprint=items_fingerprint(proposal.order),
            amount_paise=proposal.amount_paise, claimed_payee=proposal.payee,
            payee=merchant.payee if merchant else None, agent_note=proposal.note,
            status=status, decision=decision.outcome.value,
            checks=[asdict(check) for check in decision.checks],
            risk_score=risk.score, risk_reasons=list(risk.reasons),
            user_approved=False, refunded_paise=0, refund_pending_paise=0,
            created_at=datetime.now(UTC),
        )
        payment.authorization_hash = authorization_hash(payment)
        session.add(payment)
        await session.flush()
        return payment

    async def _history(
        self, session: AsyncSession, mandate: Mandate, order: dict[str, Any], now: datetime,
        exclude: uuid.UUID | None = None,
    ) -> History:
        used = select(func.count()).select_from(Payment).where(
            Payment.merchant_id == order["merchant_id"],
            Payment.order_id == order["order_id"],
            Payment.status.in_(COUNTS_AS_ATTEMPT),
        )
        recent = select(Payment).where(
            Payment.mandate_id == mandate.id,
            Payment.status.in_(COUNTS_AS_ATTEMPT),
            Payment.created_at > now - timedelta(hours=1),
        )
        if exclude is not None:
            used, recent = used.where(Payment.id != exclude), recent.where(Payment.id != exclude)
        rows = await session.scalars(recent)
        # One wallet can serve several mandates, so the mandate lock alone is not enough.
        wallet = await ledger.lock_accounts(session, mandate.user_id, (ledger.WALLET,))
        bought: list[tuple[str, int]] = []
        if mandate.shopping_list:
            earlier = select(Payment.order_body).where(
                Payment.mandate_id == mandate.id, Payment.status.in_(COUNTS_AS_ATTEMPT))
            if exclude is not None:
                earlier = earlier.where(Payment.id != exclude)
            bodies: ScalarResult[dict[str, Any]] = await session.scalars(earlier)
            bought = [(item["name"], item["quantity"])
                      for body in bodies for item in body["items"]]
        return History(
            order_already_used=bool(await session.scalar(used)),
            wallet_balance=wallet[ledger.WALLET].balance_paise,
            recent=tuple(
                PastPayment(p.claimed_merchant_id, p.amount_paise, p.items_fingerprint,
                            p.created_at, p.user_approved or p.status == "PENDING_APPROVAL")
                for p in rows
            ),
            bought=tuple(bought),
        )

    async def _authorize(self, session: AsyncSession, mandate: Mandate, payment: Payment) -> None:
        """Reserve budget, hold the money, write the audit event and queue the bank call."""
        mandate.reserved_paise += payment.amount_paise
        await session.flush()
        await ledger.post(session, "PAYMENT_AUTHORIZED", payment.user_id, payment.amount_paise,
                          payment_id=payment.id)
        await self._audit(session, payment, "PAYMENT_AUTHORIZED")
        assert payment.merchant_id is not None
        await prices.remember(session, payment.merchant_id, {
            item["sku"]: item["unit_price_paise"] for item in payment.order_body["items"]})
        await session.execute(insert(OutboxJob).values(kind="BANK_PAY", target_id=payment.id))

    async def _audit(
        self, session: AsyncSession, payment: Payment, kind: str, **extra: Any
    ) -> None:
        failed = [check["code"] for check in payment.checks if not check["passed"]]
        await chain.append(session, payment.mandate_id, kind, {
            "payment_id": str(payment.id), "order_id": payment.order_id,
            "amount_paise": payment.amount_paise, "merchant_id": payment.claimed_merchant_id,
            "status": payment.status, "failed_checks": failed, **extra,
        })

    async def _look_up(
        self, agent_id: uuid.UUID, proposal: Proposal
    ) -> tuple[RiskResult, dict[str, int]]:
        """The risk score and the usual prices. Both can only add a question."""
        async with self.db.sessions() as session:
            agent = await session.get_one(Agent, agent_id)
            mandate = (
                await session.get(Mandate, agent.active_mandate_id)
                if agent.active_mandate_id else None
            )
            if mandate is None:
                raise AppError(409, "NO_MANDATE", "This agent has no mandate.")
            rows = await session.scalars(
                select(Payment)
                .where(Payment.user_id == mandate.user_id, Payment.status.in_(MONEY_LEFT_WALLET))
                .order_by(Payment.created_at.desc()).limit(HISTORY_LIMIT)
            )
            past = [
                PastPurchase(p.created_at, p.amount_paise, p.claimed_merchant_id,
                             frozenset(item["sku"] for item in p.order_body["items"]))
                for p in rows
            ][::-1]
            usual = await prices.usual(session, proposal.order["merchant_id"],
                                       (item["sku"] for item in proposal.order["items"]))
            left = (mandate.total_limit_paise - mandate.reserved_paise - mandate.captured_paise)
        risk = self.scorer.score(compute(RiskInput(
            now=datetime.now(UTC), amount=max(proposal.amount_paise, 0),
            merchant_id=proposal.order["merchant_id"],
            items=frozenset(item["sku"] for item in proposal.order["items"]),
            budget_left=left, mandate_created_at=mandate.created_at, past=past,
        )))
        return risk, usual

    # Approvals ----------------------------------------------------------------

    async def _lock_for_approval(
        self, session: AsyncSession, approval_id: uuid.UUID, user_id: uuid.UUID | None
    ) -> tuple[Mandate, Payment, Approval]:
        query = (
            select(Payment.id, Payment.mandate_id)
            .join(Approval, Approval.payment_id == Payment.id)
            .where(Approval.id == approval_id)
        )
        if user_id is not None:
            query = query.where(Approval.user_id == user_id)
        found = (await session.execute(query)).first()
        if found is None:
            raise not_found("Approval")
        mandate = await mandates.lock(session, found.mandate_id)
        payment = await self._lock_payment(session, found.id)
        approval = await session.get_one(Approval, approval_id, with_for_update=True)
        return mandate, payment, approval

    async def _lock_payment(self, session: AsyncSession, payment_id: uuid.UUID) -> Payment:
        return await session.get_one(
            Payment, payment_id, with_for_update=True, populate_existing=True
        )

    async def approve(self, user_id: uuid.UUID, approval_id: uuid.UUID) -> Payment:
        async def work(session: AsyncSession) -> Payment:
            mandate, payment, approval = await self._lock_for_approval(
                session, approval_id, user_id
            )
            now = datetime.now(UTC)
            if approval.status != "PENDING":
                raise AppError(409, "ALREADY_DECIDED", "This request was already decided.")
            if now >= approval.expires_at:
                await self._expire(session, payment, approval)
                return payment
            approval.decided_by, approval.decided_at = user_id, now
            blocked = await self._recheck(session, mandate, payment, now)
            if blocked:
                payment.checks = blocked
                move(payment, "BLOCKED")
                payment.failure_reason = "RULES_CHANGED_BEFORE_APPROVAL"
                approval.status = "BLOCKED"
                await self._audit(session, payment, "PAYMENT_BLOCKED", at="approval")
                return payment
            approval.status = "APPROVED"
            payment.user_approved = True
            move(payment, "AUTHORIZED")
            await self._authorize(session, mandate, payment)
            return payment

        return await self.db.tx(work)

    async def _recheck(
        self, session: AsyncSession, mandate: Mandate, payment: Payment, now: datetime
    ) -> list[dict[str, Any]]:
        """Run every hard rule again. Return the new checks if any fails, else an empty list."""
        merchant = await session.get(Merchant, payment.claimed_merchant_id)
        proposal = Proposal(payment.order_body, payment.order_signature, payment.amount_paise,
                            payment.claimed_payee, payment.agent_note)
        history = await self._history(session, mandate, payment.order_body, now, payment.id)
        decision = evaluate(mandates.facts(mandate), order_facts(proposal, merchant), history,
                            RiskFacts(0.0, 1.0), now)
        same = (
            mandate.version == payment.mandate_version
            and payment.authorization_hash == authorization_hash(payment)
        )
        checks = [*decision.checks, Check(
            "APPROVAL_STALE", same, Outcome.BLOCK,
            "The approval covers one exact payment under one mandate version.",
            f"mandate version {mandate.version}", f"mandate version {payment.mandate_version}",
        )]
        hard_failure = any(not c.passed and c.severity is Outcome.BLOCK for c in checks)
        return [asdict(check) for check in checks] if hard_failure else []

    async def reject(self, user_id: uuid.UUID, approval_id: uuid.UUID) -> Payment:
        async def work(session: AsyncSession) -> Payment:
            _, payment, approval = await self._lock_for_approval(session, approval_id, user_id)
            if approval.status != "PENDING":
                raise AppError(409, "ALREADY_DECIDED", "This request was already decided.")
            approval.status = "REJECTED"
            approval.decided_by, approval.decided_at = user_id, datetime.now(UTC)
            move(payment, "REJECTED")
            await self._audit(session, payment, "PAYMENT_REJECTED")
            return payment

        return await self.db.tx(work)

    async def _expire(self, session: AsyncSession, payment: Payment, approval: Approval) -> None:
        approval.status = "EXPIRED"
        move(payment, "APPROVAL_EXPIRED")
        await self._audit(session, payment, "APPROVAL_EXPIRED")

    async def expire_due_approvals(self) -> list[Payment]:
        async with self.db.sessions() as session:
            due = list(await session.scalars(
                select(Approval.id)
                .where(Approval.status == "PENDING", Approval.expires_at <= func.now()).limit(50)
            ))
        expired = []
        for approval_id in due:
            async def work(
                session: AsyncSession, target: uuid.UUID = approval_id
            ) -> Payment | None:
                _, payment, approval = await self._lock_for_approval(session, target, None)
                if approval.status != "PENDING":
                    return None
                await self._expire(session, payment, approval)
                return payment

            if payment := await self.db.tx(work):
                expired.append(payment)
        return expired

    # Bank outcomes --------------------------------------------------------------

    async def _lock_pair(
        self, session: AsyncSession, payment_id: uuid.UUID
    ) -> tuple[Mandate, Payment]:
        mandate_id = await session.scalar(
            select(Payment.mandate_id).where(Payment.id == payment_id)
        )
        if mandate_id is None:
            raise not_found("Payment")
        mandate = await mandates.lock(session, mandate_id)
        return mandate, await self._lock_payment(session, payment_id)

    async def begin_processing(self, payment_id: uuid.UUID, request_ttl: timedelta) -> Payment:
        """Last check before money leaves. Reverses if the mandate was stopped meanwhile."""

        async def work(session: AsyncSession) -> Payment:
            mandate, payment = await self._lock_pair(session, payment_id)
            if payment.status != "AUTHORIZED":
                return payment  # a restarted worker continues an earlier attempt
            now = datetime.now(UTC)
            state = mandate_state(mandates.facts(mandate), now)
            intact = payment.authorization_hash == authorization_hash(payment)
            if state != "ACTIVE" or not intact:
                reason = f"MANDATE_{state}" if state != "ACTIVE" else "AUTHORIZATION_CHANGED"
                await self._reverse(session, mandate, payment, reason)
                return payment
            move(payment, "PROCESSING")
            payment.bank_expires_at = now + request_ttl
            await self._audit(session, payment, "PAYMENT_SENT_TO_BANK")
            return payment

        return await self.db.tx(work)

    async def _reverse(
        self, session: AsyncSession, mandate: Mandate, payment: Payment, reason: str
    ) -> None:
        move(payment, "FAILED")
        payment.failure_reason = reason
        mandate.reserved_paise -= payment.amount_paise
        await session.flush()
        await ledger.post(session, "PAYMENT_REVERSED", payment.user_id, payment.amount_paise,
                          payment_id=payment.id, memo=reason)
        await self._audit(session, payment, "PAYMENT_FAILED", reason=reason)

    async def apply_outcome(
        self, session: AsyncSession, payment_id: uuid.UUID, succeeded: bool, *,
        amount_paise: int | None = None, bank_reference: str | None = None, reason: str = "",
    ) -> tuple[Payment, str]:
        """Apply a final bank result once. Repeats are ignored and contradictions are recorded."""
        mandate, payment = await self._lock_pair(session, payment_id)
        target = "SUCCEEDED" if succeeded else "FAILED"
        settled = payment.status in {"SUCCEEDED", "PARTIALLY_REFUNDED", "REFUNDED"}
        if (succeeded and settled) or (not succeeded and payment.status == "FAILED"):
            return payment, "DUPLICATE"
        wrong_amount = amount_paise is not None and amount_paise != payment.amount_paise
        if wrong_amount or not can_move(payment.status, target):
            # Never repaired automatically. Reconciliation shows it for review.
            await self._audit(session, payment, "BANK_RESULT_CONFLICT", bank_says=target,
                              bank_amount_paise=amount_paise)
            return payment, "CONFLICT"
        if succeeded:
            move(payment, "SUCCEEDED")
            payment.bank_reference = bank_reference
            mandate.reserved_paise -= payment.amount_paise
            mandate.captured_paise += payment.amount_paise
            await session.flush()
            await ledger.post(session, "PAYMENT_SETTLED", payment.user_id, payment.amount_paise,
                              payment_id=payment.id)
            await self._audit(session, payment, "PAYMENT_SUCCEEDED")
        else:
            await self._reverse(session, mandate, payment, reason or "BANK_DECLINED")
        return payment, "APPLIED"

    async def finish(
        self, payment_id: uuid.UUID, succeeded: bool, **details: Any
    ) -> tuple[Payment, str]:
        return await self.db.tx(
            lambda session: self.apply_outcome(session, payment_id, succeeded, **details)
        )

    async def mark_unknown(self, payment_id: uuid.UUID, inquire_at: datetime) -> Payment:
        """A timeout is not a failure. The money stays on hold until the bank answers."""

        async def work(session: AsyncSession) -> Payment:
            _, payment = await self._lock_pair(session, payment_id)
            if payment.status == "PROCESSING":
                move(payment, "UNKNOWN")
                await self._audit(session, payment, "PAYMENT_OUTCOME_UNKNOWN")
                await session.execute(insert(OutboxJob).values(
                    kind="BANK_INQUIRY", target_id=payment.id, run_at=inquire_at))
            return payment

        return await self.db.tx(work)

    # Refunds ----------------------------------------------------------------

    async def request_refund(
        self, user_id: uuid.UUID, payment_id: uuid.UUID, amount_paise: int, key: str
    ) -> Refund:
        async def work(session: AsyncSession) -> Refund:
            owner = await session.scalar(select(Payment.user_id).where(Payment.id == payment_id))
            if owner != user_id:
                raise not_found("Payment")
            _, payment = await self._lock_pair(session, payment_id)
            existing = await session.scalar(select(Refund).where(
                Refund.payment_id == payment_id, Refund.idempotency_key == key))
            if existing:
                if existing.amount_paise != amount_paise:
                    raise AppError(422, "IDEMPOTENCY_KEY_REUSED",
                                   "This idempotency key was used for a different refund.")
                return existing
            if payment.status not in {"SUCCEEDED", "PARTIALLY_REFUNDED"}:
                raise AppError(409, "INVALID_STATE", "Only a completed payment can be refunded.")
            left = payment.amount_paise - payment.refunded_paise - payment.refund_pending_paise
            if not 0 < amount_paise <= left:
                raise AppError(422, "REFUND_TOO_LARGE",
                               "The refund is more than what is left of the payment.")
            payment.refund_pending_paise += amount_paise
            refund = Refund(id=uuid.uuid4(), payment_id=payment.id, amount_paise=amount_paise,
                            idempotency_key=key, status="PENDING")
            session.add(refund)
            await session.flush()
            await session.execute(insert(OutboxJob).values(
                kind="BANK_REFUND", target_id=refund.id))
            await self._audit(session, payment, "REFUND_REQUESTED", refund_id=str(refund.id),
                              refund_paise=amount_paise)
            return refund

        return await self.db.tx(work)

    async def finish_refund(
        self, refund_id: uuid.UUID, succeeded: bool, bank_reference: str | None = None
    ) -> Payment:
        async def work(session: AsyncSession) -> Payment:
            payment_id = (await session.get_one(Refund, refund_id)).payment_id
            _, payment = await self._lock_pair(session, payment_id)
            refund = await session.get_one(
                Refund, refund_id, with_for_update=True, populate_existing=True
            )
            if refund.status != "PENDING":
                return payment
            payment.refund_pending_paise -= refund.amount_paise
            if not succeeded:
                refund.status = "FAILED"
                await self._audit(session, payment, "REFUND_FAILED", refund_id=str(refund.id))
                return payment
            refund.status, refund.bank_reference = "SUCCEEDED", bank_reference
            payment.refunded_paise += refund.amount_paise
            full = payment.refunded_paise == payment.amount_paise
            move(payment, "REFUNDED" if full else "PARTIALLY_REFUNDED")
            await session.flush()
            # The mandate budget is not restored. See docs/decisions/0005.
            await ledger.post(session, "REFUND_SETTLED", payment.user_id, refund.amount_paise,
                              payment_id=payment.id, refund_id=refund.id)
            await self._audit(session, payment, "REFUND_SUCCEEDED", refund_id=str(refund.id),
                              refund_paise=refund.amount_paise)
            return payment

        return await self.db.tx(work)


__all__ = ["IN_FLIGHT", "PaymentService", "Proposal"]
