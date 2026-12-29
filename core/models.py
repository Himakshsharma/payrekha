"""Database tables. Triggers, checks and grants live in ``migrations/``."""

import uuid
from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[Any]: JSONB,
        uuid.UUID: UUID(as_uuid=True),
        str: Text,
        bool: Boolean,
        float: Float,
        int: Integer,
    }


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(server_default=func.now())


def paise(default: int | None = None) -> Mapped[int]:
    return mapped_column(BigInteger) if default is None else mapped_column(
        BigInteger, default=default
    )


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str]
    password_hash: Mapped[str]
    is_operator: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = created()


class UserSession(Base):
    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    csrf_token: Mapped[str]
    expires_at: Mapped[datetime]


class Agent(Base):
    __tablename__ = "agents"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    key_hash: Mapped[str]
    active_mandate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mandates.id"))
    created_at: Mapped[datetime] = created()


class Merchant(Base):
    __tablename__ = "merchants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    payee: Mapped[str]
    categories: Mapped[list[Any]]
    public_key: Mapped[str]
    status: Mapped[str] = mapped_column(default="ACTIVE")
    is_lab: Mapped[bool] = mapped_column(default=False)


class Mandate(Base):
    """Current version of a mandate plus its running totals."""

    __tablename__ = "mandates"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    agent_id: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(default=1)
    purpose: Mapped[str] = mapped_column(default="")
    total_limit_paise: Mapped[int] = paise()
    per_payment_limit_paise: Mapped[int] = paise()
    approval_threshold_paise: Mapped[int] = paise()
    allowed_merchants: Mapped[list[Any]]
    allowed_categories: Mapped[list[Any]]
    max_payments_per_hour: Mapped[int]
    valid_from: Mapped[datetime]
    expires_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(default="ACTIVE")
    shopping_list: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    paused_by: Mapped[str | None]  # OWNER or GUARD
    watched_since: Mapped[datetime] = mapped_column(server_default=func.now())
    reserved_paise: Mapped[int] = paise(0)
    captured_paise: Mapped[int] = paise(0)
    created_at: Mapped[datetime] = created()


class MandateVersion(Base):
    """Append-only copy of the limits in every version."""

    __tablename__ = "mandate_versions"
    mandate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mandates.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    limits: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = created()


class PriceSeen(Base):
    """What one unit cost at a shop. It has no customer in it. Rows are only added."""

    __tablename__ = "prices_seen"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"))
    sku: Mapped[str]
    unit_price_paise: Mapped[int] = paise()
    seen_at: Mapped[datetime] = created()


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id"))
    mandate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mandates.id"))
    mandate_version: Mapped[int]
    merchant_id: Mapped[str | None] = mapped_column(ForeignKey("merchants.id"))
    claimed_merchant_id: Mapped[str]
    order_id: Mapped[str]
    order_body: Mapped[dict[str, Any]]
    order_signature: Mapped[str]
    items_fingerprint: Mapped[str]
    amount_paise: Mapped[int] = paise()
    claimed_payee: Mapped[str]
    payee: Mapped[str | None]
    agent_note: Mapped[str] = mapped_column(default="")
    status: Mapped[str]
    decision: Mapped[str]
    checks: Mapped[list[Any]]
    risk_score: Mapped[float | None]
    risk_reasons: Mapped[list[Any]]
    authorization_hash: Mapped[str | None]
    user_approved: Mapped[bool] = mapped_column(default=False)
    bank_reference: Mapped[str | None]
    bank_expires_at: Mapped[datetime | None]
    failure_reason: Mapped[str | None]
    refunded_paise: Mapped[int] = paise(0)
    refund_pending_paise: Mapped[int] = paise(0)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id"), primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[uuid.UUID] = pk()
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(default="PENDING")
    expires_at: Mapped[datetime]
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = created()


class LedgerAccount(Base):
    __tablename__ = "ledger_accounts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str]
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Only the database trigger writes this column.
    balance_paise: Mapped[int] = mapped_column(BigInteger, server_default="0")
    lock_marker: Mapped[bool] = mapped_column(default=False)


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str]
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id"))
    refund_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("refunds.id"))
    memo: Mapped[str] = mapped_column(default="")
    created_txid: Mapped[int] = mapped_column(BigInteger, server_default=func.txid_current())
    created_at: Mapped[datetime] = created()


class JournalLine(Base):
    __tablename__ = "journal_lines"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entry_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("journal_entries.id"))
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("ledger_accounts.id"))
    side: Mapped[str]
    amount_paise: Mapped[int] = paise()


class Refund(Base):
    __tablename__ = "refunds"
    id: Mapped[uuid.UUID] = pk()
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"))
    amount_paise: Mapped[int] = paise()
    idempotency_key: Mapped[str]
    status: Mapped[str] = mapped_column(default="PENDING")
    bank_reference: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class OutboxJob(Base):
    __tablename__ = "outbox_jobs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str]
    target_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="READY")
    attempts: Mapped[int] = mapped_column(default=0)
    run_at: Mapped[datetime] = mapped_column(server_default=func.now())
    lease_until: Mapped[datetime | None]
    last_error: Mapped[str | None]
    created_at: Mapped[datetime] = created()


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    event_id: Mapped[str] = mapped_column(primary_key=True)
    type: Mapped[str]
    payload: Mapped[dict[str, Any]]
    outcome: Mapped[str]
    received_at: Mapped[datetime] = created()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    mandate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mandates.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str]
    payload: Mapped[dict[str, Any]]
    occurred_at: Mapped[str]
    prev_hash: Mapped[str]
    hash: Mapped[str]


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"
    id: Mapped[uuid.UUID] = pk()
    file_hash: Mapped[str]
    summary: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = created()


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_items"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("reconciliation_runs.id"))
    reference: Mapped[str]
    category: Mapped[str]
    ledger_amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    bank_amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    ledger_status: Mapped[str | None]
    bank_status: Mapped[str | None]


class AttackRun(Base):
    __tablename__ = "attack_runs"
    id: Mapped[uuid.UUID] = pk()
    status: Mapped[str] = mapped_column(default="RUNNING")
    done: Mapped[int] = mapped_column(default=0)
    total: Mapped[int] = mapped_column(default=0)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created()


class AttackResult(Base):
    __tablename__ = "attack_results"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("attack_runs.id"))
    case_id: Mapped[str]
    result: Mapped[dict[str, Any]]
