"""Hash-chained audit log, one chain per mandate.

The chain is tamper-evident, not tamper-proof: someone who can rewrite the whole
table can also rebuild every hash. Exporting the latest hash elsewhere closes that gap.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.crypto import canonical_json, sha256_hex
from core.models import AuditEvent

GENESIS = "0" * 64


def event_hash(
    mandate_id: uuid.UUID, seq: int, kind: str, payload: dict[str, Any], at: str, prev: str
) -> str:
    return sha256_hex(canonical_json([str(mandate_id), seq, kind, payload, at, prev]))


async def append(
    session: AsyncSession, mandate_id: uuid.UUID, kind: str, payload: dict[str, Any]
) -> None:
    """The caller must hold the mandate row lock, which keeps the sequence gap-free."""
    last = (
        await session.execute(
            select(AuditEvent.seq, AuditEvent.hash)
            .where(AuditEvent.mandate_id == mandate_id)
            .order_by(AuditEvent.seq.desc())
            .limit(1)
        )
    ).first()
    seq, prev = (last.seq + 1, last.hash) if last else (1, GENESIS)
    at = datetime.now(UTC).isoformat()
    await session.execute(
        insert(AuditEvent).values(
            mandate_id=mandate_id, seq=seq, type=kind, payload=payload, occurred_at=at,
            prev_hash=prev, hash=event_hash(mandate_id, seq, kind, payload, at, prev),
        )
    )


def verify(events: list[AuditEvent]) -> int | None:
    """Return the sequence number of the first broken event, or None if the chain is intact."""
    prev = GENESIS
    for position, event in enumerate(events, start=1):
        expected = event_hash(
            event.mandate_id, event.seq, event.type, event.payload, event.occurred_at, prev
        )
        if event.seq != position or event.prev_hash != prev or event.hash != expected:
            return position
        prev = event.hash
    return None
