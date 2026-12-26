"""Double-entry postings and the invariant checker.

The five money movements are the only ways to write to the ledger. The database
checks that each entry balances, keeps rows append-only and maintains balances.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import JournalEntry, JournalLine, LedgerAccount

WALLET, CLEARING, BANK = "USER_WALLET", "PAYMENT_CLEARING", "BANK_SETTLEMENT"

# entry kind -> (account to debit, account to credit)
POSTINGS = {
    "FUNDS_ADDED": (BANK, WALLET),
    "PAYMENT_AUTHORIZED": (WALLET, CLEARING),
    "PAYMENT_SETTLED": (CLEARING, BANK),
    "PAYMENT_REVERSED": (CLEARING, WALLET),
    "REFUND_SETTLED": (BANK, WALLET),
}


async def open_accounts(session: AsyncSession, user_id: uuid.UUID) -> None:
    for kind in (WALLET, CLEARING):
        await session.execute(
            pg_insert(LedgerAccount)
            .values(kind=kind, user_id=user_id)
            .on_conflict_do_nothing()
        )


async def lock_accounts(
    session: AsyncSession, user_id: uuid.UUID, kinds: tuple[str, ...]
) -> dict[str, LedgerAccount]:
    """Lock in ascending id order. Callers already hold the mandate and payment locks."""
    rows = await session.scalars(
        select(LedgerAccount)
        .where(
            LedgerAccount.kind.in_(kinds),
            (LedgerAccount.user_id == user_id) | LedgerAccount.user_id.is_(None),
        )
        .order_by(LedgerAccount.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {row.kind: row for row in rows}


async def post(
    session: AsyncSession,
    kind: str,
    user_id: uuid.UUID,
    amount_paise: int,
    *,
    payment_id: uuid.UUID | None = None,
    refund_id: uuid.UUID | None = None,
    memo: str = "",
) -> int:
    debit, credit = POSTINGS[kind]
    accounts = await lock_accounts(session, user_id, (debit, credit))
    entry_id = await session.scalar(
        insert(JournalEntry)
        .values(kind=kind, payment_id=payment_id, refund_id=refund_id, memo=memo)
        .returning(JournalEntry.id)
    )
    assert entry_id is not None
    # Two statements, because the balance trigger must see each line on its own.
    for account, side in ((accounts[debit], "DEBIT"), (accounts[credit], "CREDIT")):
        await session.execute(
            insert(JournalLine).values(
                entry_id=entry_id, account_id=account.id, side=side, amount_paise=amount_paise
            )
        )
    return entry_id


async def wallet_balance(session: AsyncSession, user_id: uuid.UUID) -> int:
    balance = await session.scalar(
        select(LedgerAccount.balance_paise).where(
            LedgerAccount.kind == WALLET, LedgerAccount.user_id == user_id
        )
    )
    return balance or 0


@dataclass(frozen=True)
class Invariant:
    code: str
    title: str
    sql: str  # returns one row per violation, so an empty result means healthy


INVARIANTS = (
    Invariant("ENTRIES_BALANCE", "Debits equal credits in every journal entry", """
        SELECT e.id::text AS ref FROM journal_entries e LEFT JOIN journal_lines l ON l.entry_id = e.id
        GROUP BY e.id HAVING coalesce(sum(CASE side WHEN 'DEBIT' THEN amount_paise ELSE -amount_paise END), 1) <> 0"""),
    Invariant("BANK_MATCHES_OWED", "Bank money equals wallets plus money on hold", """
        SELECT 'difference ' || d AS ref FROM (
          SELECT coalesce(sum(CASE kind WHEN 'BANK_SETTLEMENT' THEN balance_paise ELSE -balance_paise END), 0) AS d
          FROM ledger_accounts) t WHERE d <> 0"""),
    Invariant("NO_NEGATIVE_WALLET", "No wallet is below zero", """
        SELECT id::text AS ref FROM ledger_accounts WHERE balance_paise < 0"""),
    Invariant("MANDATE_WITHIN_LIMIT", "Every mandate is within its limit", """
        SELECT id::text AS ref FROM mandates WHERE reserved_paise + captured_paise > total_limit_paise"""),
    Invariant("ONE_PAYMENT_PER_ORDER", "No order was paid twice", """
        SELECT merchant_id || '/' || order_id AS ref FROM payments
        WHERE status IN ('AUTHORIZED','PROCESSING','UNKNOWN','SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED')
        GROUP BY merchant_id, order_id HAVING count(*) > 1"""),
    Invariant("REFUNDS_WITHIN_PAYMENT", "Refunds never exceed the payment", """
        SELECT p.id::text AS ref FROM payments p JOIN refunds r ON r.payment_id = p.id AND r.status = 'SUCCEEDED'
        GROUP BY p.id, p.amount_paise, p.refunded_paise
        HAVING sum(r.amount_paise) > p.amount_paise OR sum(r.amount_paise) <> p.refunded_paise"""),
    Invariant("CLEARING_MATCHES_IN_FLIGHT", "Money on hold equals payments in progress", """
        SELECT a.user_id::text AS ref FROM ledger_accounts a LEFT JOIN payments p
          ON p.user_id = a.user_id AND p.status IN ('AUTHORIZED','PROCESSING','UNKNOWN')
        WHERE a.kind = 'PAYMENT_CLEARING'
        GROUP BY a.id, a.user_id, a.balance_paise HAVING a.balance_paise <> coalesce(sum(p.amount_paise), 0)"""),
    Invariant("BALANCES_MATCH_JOURNAL", "Stored balances equal the sum of journal lines", """
        SELECT a.id::text AS ref FROM ledger_accounts a LEFT JOIN journal_lines l ON l.account_id = a.id
        GROUP BY a.id, a.kind, a.balance_paise
        HAVING a.balance_paise <> coalesce(sum(CASE WHEN (a.kind = 'BANK_SETTLEMENT') = (l.side = 'DEBIT')
          THEN l.amount_paise ELSE -l.amount_paise END), 0)"""),
    Invariant("MANDATE_TOTALS_MATCH_PAYMENTS", "Mandate totals equal their payments", """
        SELECT m.id::text AS ref FROM mandates m LEFT JOIN payments p ON p.mandate_id = m.id
        GROUP BY m.id HAVING
          m.reserved_paise <> coalesce(sum(p.amount_paise) FILTER (WHERE p.status IN ('AUTHORIZED','PROCESSING','UNKNOWN')), 0)
          OR m.captured_paise <> coalesce(sum(p.amount_paise) FILTER (WHERE p.status IN ('SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED')), 0)"""),
)


async def check_invariants(session: AsyncSession) -> list[dict[str, Any]]:
    """Run every check on one snapshot, so concurrent payments cannot cause false alarms."""
    await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    results: list[dict[str, Any]] = []
    for invariant in INVARIANTS:
        rows: list[str] = list((await session.execute(text(invariant.sql))).scalars())
        results.append(
            {"code": invariant.code, "title": invariant.title, "ok": not rows,
             "violations": [str(row) for row in rows[:20]]}
        )
    return results
