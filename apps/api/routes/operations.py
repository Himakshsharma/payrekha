"""Bank webhooks, ledger health, reconciliation, audit and job repair."""

import json
import time
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, UploadFile
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.deps import AppState, Operator, SignedIn, parse_id
from apps.api.schemas import Json
from core.audit import chain
from core.crypto import verify_webhook
from core.errors import AppError, not_found
from core.ledger import service as ledger
from core.models import (
    AuditEvent,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    Mandate,
    OutboxJob,
    Payment,
    ReconciliationItem,
    ReconciliationRun,
    WebhookEvent,
)
from core.reconciliation import engine as reconciliation

router = APIRouter(prefix="/v1", tags=["operations"])
MAX_FILE_BYTES = 10_000_000
MAX_WEBHOOK_BYTES = 64_000


@router.post("/webhooks/bank")
async def bank_webhook(
    request: Request, state: AppState, x_bank_signature: Annotated[str, Header()] = ""
) -> Json:
    body = await request.body()  # the signature covers the raw bytes, before any parsing
    if len(body) > MAX_WEBHOOK_BYTES:
        raise AppError(413, "TOO_LARGE", "The webhook body is too large.")
    if not verify_webhook(state.settings.bank_webhook_secret, x_bank_signature, body,
                          int(time.time())):
        raise AppError(401, "BAD_SIGNATURE", "The webhook signature is not valid.")
    try:
        event = json.loads(body)
        event_id, kind = str(event["event_id"]), str(event["type"])
        payment_id = parse_id(str(event["reference"]).removeprefix("PAY-"))
        amount, bank_reference = int(event["amount_paise"]), str(event["bank_reference"])
    except (ValueError, KeyError, TypeError):
        raise AppError(422, "BAD_WEBHOOK", "The webhook body is not valid.") from None

    async def work(session: AsyncSession) -> tuple[str, Payment | None]:
        outcome, payment = "IGNORED", None
        first_time = await session.scalar(
            pg_insert(WebhookEvent).values(event_id=event_id, type=kind, payload=event,
                                           outcome="RECEIVED")
            .on_conflict_do_nothing().returning(WebhookEvent.event_id))
        if first_time is None:
            return "DUPLICATE", None
        # Only final results matter. A late "processing" event cannot move a payment backwards.
        if kind in {"payment.succeeded", "payment.failed"}:
            payment, outcome = await state.payments.apply_outcome(
                session, payment_id, kind == "payment.succeeded", amount_paise=amount,
                bank_reference=bank_reference)
        return outcome, payment

    outcome, payment = await state.db.tx(work)
    if payment and outcome == "APPLIED":
        await state.events.payment(payment)
    return {"outcome": outcome}


@router.get("/ledger/entries")
async def entries(
    user: SignedIn, state: AppState, limit: Annotated[int, Query(ge=1, le=200)] = 40
) -> Json:
    async with state.db.sessions() as session:
        mine = select(JournalLine.entry_id).join(
            LedgerAccount, LedgerAccount.id == JournalLine.account_id
        ).where(LedgerAccount.user_id == user.id)
        heads = list(await session.scalars(select(JournalEntry).where(JournalEntry.id.in_(mine))
                                           .order_by(JournalEntry.id.desc()).limit(limit)))
        lines = (await session.execute(
            select(JournalLine, LedgerAccount.kind)
            .join(LedgerAccount, LedgerAccount.id == JournalLine.account_id)
            .where(JournalLine.entry_id.in_([head.id for head in heads]))
            .order_by(JournalLine.id))).all()
        accounts = await session.scalars(
            select(LedgerAccount).where(LedgerAccount.user_id == user.id))
        balances = {account.kind: account.balance_paise for account in accounts}
    grouped: dict[int, list[Json]] = {head.id: [] for head in heads}
    for line, account in lines:
        grouped[line.entry_id].append(
            {"account": account, "side": line.side, "amount_paise": line.amount_paise})
    return {"balances": balances, "entries": [
        {"id": head.id, "kind": head.kind, "memo": head.memo, "lines": grouped[head.id],
         "payment_id": str(head.payment_id) if head.payment_id else None,
         "created_at": head.created_at.isoformat()} for head in heads]}


@router.get("/ledger/health")
async def health(_: Operator, state: AppState) -> Json:
    async with state.db.sessions() as session, session.begin():
        results = await ledger.check_invariants(session)
    return {"healthy": all(result["ok"] for result in results), "invariants": results}


async def _own_events(state: AppState, user: SignedIn, mandate_id: str) -> list[AuditEvent]:
    target = parse_id(mandate_id)
    async with state.db.sessions() as session:
        if await session.scalar(select(Mandate.id).where(
                Mandate.id == target, Mandate.user_id == user.id)) is None:
            raise not_found("Mandate")
        return list(await session.scalars(
            select(AuditEvent).where(AuditEvent.mandate_id == target).order_by(AuditEvent.seq)))


@router.get("/audit/{mandate_id}")
async def audit(mandate_id: str, user: SignedIn, state: AppState) -> list[Json]:
    return [{"seq": e.seq, "type": e.type, "payload": e.payload, "at": e.occurred_at,
             "hash": e.hash} for e in await _own_events(state, user, mandate_id)]


@router.get("/audit/{mandate_id}/verify")
async def verify(mandate_id: str, user: SignedIn, state: AppState) -> Json:
    events = await _own_events(state, user, mandate_id)
    broken = chain.verify(events)
    return {"valid": broken is None, "events": len(events), "first_broken_seq": broken,
            "latest_hash": events[-1].hash if events else None}


@router.post("/reconciliation/runs", status_code=201)
async def reconcile(file: UploadFile, _: Operator, state: AppState) -> Json:
    content = await file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise AppError(413, "TOO_LARGE", "The bank file is larger than 10 MB.")
    try:
        run, new = await state.db.tx(lambda session: reconciliation.run(session, content))
    except IntegrityError:  # the same file was imported at the same moment
        run, new = await state.db.tx(lambda session: reconciliation.run(session, content))
    return {"id": str(run.id), "summary": run.summary, "already_imported": not new}


@router.get("/reconciliation/runs/{run_id}")
async def reconciliation_run(run_id: str, _: Operator, state: AppState) -> Json:
    async with state.db.sessions() as session:
        run = await session.get(ReconciliationRun, parse_id(run_id))
        if run is None:
            raise not_found("Reconciliation run")
        rows = await session.scalars(
            select(ReconciliationItem).where(ReconciliationItem.run_id == run.id,
                                             ReconciliationItem.category != "MATCHED").limit(500))
        items = [{"reference": i.reference, "category": i.category,
                  "ledger_amount_paise": i.ledger_amount_paise,
                  "bank_amount_paise": i.bank_amount_paise, "ledger_status": i.ledger_status,
                  "bank_status": i.bank_status} for i in rows]
    return {"id": str(run.id), "summary": run.summary, "created_at": run.created_at.isoformat(),
            "exceptions": items}


@router.get("/jobs/attention")
async def stuck_jobs(_: Operator, state: AppState) -> list[Json]:
    async with state.db.sessions() as session:
        rows = await session.scalars(select(OutboxJob).where(
            OutboxJob.status == "NEEDS_ATTENTION").order_by(OutboxJob.id).limit(100))
        return [{"id": j.id, "kind": j.kind, "target_id": str(j.target_id),
                 "attempts": j.attempts, "last_error": j.last_error} for j in rows]


@router.post("/jobs/{job_id}/retry")
async def retry_job(job_id: int, _: Operator, state: AppState) -> Json:
    async with state.db.sessions() as session, session.begin():
        done = await session.scalar(
            update(OutboxJob).where(OutboxJob.id == job_id, OutboxJob.status == "NEEDS_ATTENTION")
            .values(status="READY", attempts=0).returning(OutboxJob.id))
    if done is None:
        raise not_found("Job")
    return {"id": job_id, "status": "READY"}
