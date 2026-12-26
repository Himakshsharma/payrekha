"""Outbox worker: bank calls, status inquiries, refunds and approval expiry.

A job is claimed in one short transaction, the bank is called with no transaction
open, and the result is saved in another. If the worker dies anywhere in between,
the lease runs out and another worker repeats the job with the same bank reference.
"""

import asyncio
import logging
import random
import signal
import uuid
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import select, text, update

from core.bank_client import BankAnswer, BankClient
from core.config import get_settings
from core.db import Database
from core.events import Events
from core.logs import setup_logging
from core.models import OutboxJob, Payment, Refund
from core.payments.service import PaymentService
from core.risk.scorer import LowRiskStub

log = logging.getLogger("worker")

MAX_ATTEMPTS = 8
LEASE = timedelta(seconds=30)
EXPIRY_GRACE = timedelta(seconds=2)  # allows for small clock differences with the bank

CLAIM = text("""
    UPDATE outbox_jobs SET status = 'RUNNING', attempts = attempts + 1,
           lease_until = now() + :lease
    WHERE id = (
        SELECT id FROM outbox_jobs
        WHERE (status = 'READY' AND run_at <= now())
           OR (status = 'RUNNING' AND lease_until < now())
        ORDER BY run_at LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING id, kind, target_id, attempts
""")


class Retry(Exception):
    """The job must run again later."""

    def __init__(self, why: str, at: datetime | None = None) -> None:
        super().__init__(why)
        self.at = at


def backoff(attempt: int) -> timedelta:
    """Exponential backoff with full jitter, capped at 20 seconds."""
    return timedelta(seconds=random.uniform(0.2, min(20, 0.5 * 2**attempt)))


def payment_reference(payment_id: uuid.UUID) -> str:
    return f"PAY-{payment_id}"


def refund_reference(refund_id: uuid.UUID) -> str:
    return f"REF-{refund_id}"


class Worker:
    def __init__(
        self, db: Database, service: PaymentService, bank: BankClient, events: Events,
        request_ttl_seconds: float,
    ) -> None:
        self.db = db
        self.service = service
        self.bank = bank
        self.events = events
        self.request_ttl = timedelta(seconds=request_ttl_seconds)

    async def run_once(self) -> bool:
        """Claim and run one job. Return False when nothing is due."""
        async with self.db.sessions() as session, session.begin():
            job = (await session.execute(CLAIM, {"lease": LEASE})).first()
        if job is None:
            return False
        handler = {"BANK_PAY": self.pay, "BANK_INQUIRY": self.inquire,
                   "BANK_REFUND": self.refund}[job.kind]
        values: dict[str, object] = {"status": "DONE", "lease_until": None, "last_error": None}
        try:
            await handler(job.target_id, job.attempts)
        except Retry as retry:
            values = self._after_failure(job.attempts, str(retry), retry.at)
        except Exception as exc:
            log.exception("job failed", extra={"job_id": job.id, "job_kind": job.kind})
            values = self._after_failure(job.attempts, type(exc).__name__, None)
        async with self.db.sessions() as session, session.begin():
            await session.execute(
                update(OutboxJob).where(OutboxJob.id == job.id,
                                        OutboxJob.attempts == job.attempts).values(**values)
            )
        return True

    @staticmethod
    def _after_failure(attempts: int, error: str, at: datetime | None) -> dict[str, object]:
        if attempts >= MAX_ATTEMPTS:
            log.error("job needs attention", extra={"error": error})
            return {"status": "NEEDS_ATTENTION", "lease_until": None, "last_error": error}
        run_at = at or datetime.now(UTC) + backoff(attempts)
        return {"status": "READY", "lease_until": None, "run_at": run_at, "last_error": error}

    async def pay(self, payment_id: uuid.UUID, attempt: int) -> None:
        payment = await self.service.begin_processing(payment_id, self.request_ttl)
        await self.events.payment(payment)
        if payment.status != "PROCESSING":
            return
        assert payment.payee is not None and payment.bank_expires_at is not None
        answer = await self.bank.pay(
            payment_reference(payment.id), payment.amount_paise, payment.payee,
            payment.bank_expires_at.timestamp(),
        )
        if answer.kind in {"SUCCESS", "DECLINED"}:
            await self._finish(payment, answer)
        elif answer.kind == "NOT_SENT" and attempt < MAX_ATTEMPTS:
            raise Retry("bank not reachable")
        elif answer.kind == "EXPIRED":
            # Refused now, but an earlier attempt may have gone through. Ask, do not guess.
            await self._unknown(payment, timedelta(0))
        else:
            await self._unknown(payment, timedelta(seconds=0.5))

    async def _unknown(self, payment: Payment, wait: timedelta) -> None:
        updated = await self.service.mark_unknown(payment.id, datetime.now(UTC) + wait)
        await self.events.payment(updated)

    async def _finish(self, payment: Payment, answer: BankAnswer) -> None:
        updated, outcome = await self.service.finish(
            payment.id, answer.kind == "SUCCESS", amount_paise=answer.amount_paise,
            bank_reference=answer.bank_reference,
        )
        log.info("payment outcome", extra={"payment_id": str(payment.id),
                                           "status": updated.status, "outcome": outcome})
        await self.events.payment(updated)

    async def inquire(self, payment_id: uuid.UUID, attempt: int) -> None:
        async with self.db.sessions() as session:
            payment = await session.get_one(Payment, payment_id)
        if payment.status != "UNKNOWN":
            return  # a webhook was faster
        answer = await self.bank.status(payment_reference(payment.id))
        if answer.kind in {"SUCCESS", "DECLINED"}:
            await self._finish(payment, answer)
            return
        assert payment.bank_expires_at is not None
        safe_after = payment.bank_expires_at + EXPIRY_GRACE
        if answer.kind == "NOT_FOUND":
            if datetime.now(UTC) >= safe_after:
                # The bank can no longer accept this reference, so "not found" is now final.
                updated, _ = await self.service.finish(
                    payment.id, False, reason="NOT_RECEIVED_BY_BANK")
                await self.events.payment(updated)
                return
            raise Retry("bank does not know the payment yet",
                        min(datetime.now(UTC) + backoff(attempt), safe_after)
                        if attempt < MAX_ATTEMPTS - 2 else safe_after)
        raise Retry("no answer to status inquiry")

    async def refund(self, refund_id: uuid.UUID, attempt: int) -> None:
        async with self.db.sessions() as session:
            refund = await session.get_one(Refund, refund_id)
        if refund.status != "PENDING":
            return
        answer = await self.bank.refund(
            refund_reference(refund.id), payment_reference(refund.payment_id), refund.amount_paise
        )
        if answer.kind not in {"SUCCESS", "DECLINED"}:
            raise Retry("no answer to refund")  # safe: the reference is idempotent
        payment = await self.service.finish_refund(
            refund.id, answer.kind == "SUCCESS", answer.bank_reference)
        await self.events.payment(payment)

    async def drain(self, seconds: float = 30) -> None:
        """Run until no job is waiting. Used by tests and scripts."""
        deadline = asyncio.get_running_loop().time() + seconds
        while asyncio.get_running_loop().time() < deadline:
            if await self.run_once():
                continue
            async with self.db.sessions() as session:
                waiting = await session.scalar(
                    select(OutboxJob.id).where(OutboxJob.status.in_(("READY", "RUNNING"))).limit(1)
                )
            if waiting is None:
                return
            await asyncio.sleep(0.05)
        raise TimeoutError("the outbox did not drain in time")


async def main() -> None:
    setup_logging()
    settings = get_settings()
    db = Database(settings.database_url)
    events = Events(Redis.from_url(settings.redis_url))
    service = PaymentService(db, LowRiskStub())  # the worker never scores payments
    bank = BankClient(settings.bank_url, settings.bank_timeout_seconds)
    worker = Worker(db, service, bank, events, settings.bank_request_ttl_seconds)
    stop = asyncio.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)

    async def loop() -> None:
        while not stop.is_set():
            try:
                if not await worker.run_once():
                    await asyncio.sleep(0.1)
            except Exception:
                log.exception("worker loop error")
                await asyncio.sleep(1)

    async def expiry() -> None:
        while not stop.is_set():
            try:
                for payment in await service.expire_due_approvals():
                    await events.payment(payment)
            except Exception:
                log.exception("approval expiry error")
            await asyncio.sleep(2)

    log.info("worker started")
    await asyncio.gather(*(loop() for _ in range(4)), expiry())
    await bank.close()
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
