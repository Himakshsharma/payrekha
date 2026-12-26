"""Compare our ledger with the bank's file. Reports only; it never changes money."""

import csv
import io
import uuid
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from core.crypto import sha256_hex
from core.errors import AppError
from core.models import ReconciliationItem, ReconciliationRun

COLUMNS = {"reference", "type", "amount_paise", "status"}
MAX_ROWS = 100_000


@dataclass(frozen=True)
class LedgerRow:
    reference: str
    amount_paise: int
    status: str  # SUCCESS, FAILED or PENDING


@dataclass(frozen=True)
class BankRow:
    reference: str
    amount_paise: int
    status: str  # SUCCESS or DECLINED


@dataclass(frozen=True)
class Item:
    reference: str
    category: str
    ledger_amount_paise: int | None
    bank_amount_paise: int | None
    ledger_status: str | None
    bank_status: str | None


def parse_statement(content: bytes) -> list[BankRow]:
    try:
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        if not set(reader.fieldnames or ()) >= COLUMNS:
            raise ValueError(f"the file needs these columns: {', '.join(sorted(COLUMNS))}")
        rows = []
        for number, row in enumerate(reader, start=2):
            if number > MAX_ROWS:
                raise ValueError(f"the file has more than {MAX_ROWS} rows")
            if row["status"] not in {"SUCCESS", "DECLINED"} or not row["reference"]:
                raise ValueError(f"line {number} has an unknown status or no reference")
            rows.append(BankRow(row["reference"], int(row["amount_paise"]), row["status"]))
        return rows
    except (UnicodeDecodeError, ValueError, TypeError, csv.Error) as exc:
        raise AppError(422, "BAD_STATEMENT", f"The bank file could not be read: {exc}.") from None


def reconcile(ledger: list[LedgerRow], bank: list[BankRow]) -> list[Item]:
    """Every reference gets exactly one category, the most serious one that applies."""
    ours = {row.reference: row for row in ledger}
    theirs: dict[str, list[BankRow]] = defaultdict(list)
    for row in bank:
        theirs[row.reference].append(row)
    items = []
    for reference in sorted(ours.keys() | theirs.keys()):
        mine, lines = ours.get(reference), theirs.get(reference, [])
        first = lines[0] if lines else None
        if len(lines) > 1:
            category = "DUPLICATE_IN_BANK"
        elif mine is None:
            category = "MISSING_IN_LEDGER"
        elif mine.status == "PENDING":
            category = "PENDING_TIMING"
        elif first is None:
            if mine.status == "FAILED":
                continue  # neither side moved money
            category = "MISSING_IN_BANK"
        elif (mine.status == "SUCCESS") != (first.status == "SUCCESS"):
            category = "STATUS_MISMATCH"
        elif mine.amount_paise != first.amount_paise:
            category = "AMOUNT_MISMATCH"
        else:
            category = "MATCHED"
        items.append(Item(
            reference, category, mine.amount_paise if mine else None,
            first.amount_paise if first else None, mine.status if mine else None,
            first.status if first else None))
    return items


LEDGER_ROWS = text("""
    SELECT 'PAY-' || id AS reference, amount_paise,
           CASE WHEN status IN ('SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED') THEN 'SUCCESS'
                WHEN status = 'FAILED' THEN 'FAILED' ELSE 'PENDING' END AS status
    FROM payments WHERE status IN ('AUTHORIZED','PROCESSING','UNKNOWN','SUCCEEDED',
                                   'PARTIALLY_REFUNDED','REFUNDED','FAILED')
    UNION ALL
    SELECT 'REF-' || id, amount_paise,
           CASE status WHEN 'SUCCEEDED' THEN 'SUCCESS' WHEN 'FAILED' THEN 'FAILED'
                       ELSE 'PENDING' END
    FROM refunds""")


async def run(session: AsyncSession, content: bytes) -> tuple[ReconciliationRun, bool]:
    """Return the run and whether it is new. The same file always gives the same run."""
    file_hash = sha256_hex(content)
    existing = await session.scalar(
        select(ReconciliationRun).where(ReconciliationRun.file_hash == file_hash))
    if existing:
        return existing, False
    bank = parse_statement(content)
    ledger = [LedgerRow(*row) for row in await session.execute(LEDGER_ROWS)]
    items = reconcile(ledger, bank)
    saved = ReconciliationRun(id=uuid.uuid4(), file_hash=file_hash,
                              summary=dict(Counter(item.category for item in items)))
    session.add(saved)
    await session.flush()
    if items:
        await session.execute(insert(ReconciliationItem),
                              [asdict(item) | {"run_id": saved.id} for item in items])
    return saved, True
