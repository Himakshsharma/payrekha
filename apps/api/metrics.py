"""Prometheus metrics. Gauges are read from the database when scraped."""

from prometheus_client import Counter, Gauge, Histogram
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DECISIONS = Counter("payrekha_decisions_total", "Policy decisions", ["decision"])
DECISION_SECONDS = Histogram(
    "payrekha_decision_seconds", "Time to decide one proposal",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))
UNKNOWN = Gauge("payrekha_unknown_payments", "Payments waiting for a bank answer")
OUTBOX_DELAY = Gauge("payrekha_outbox_delay_seconds", "Age of the oldest job that is due")
ATTENTION = Gauge("payrekha_jobs_needing_attention", "Jobs that ran out of attempts")


async def refresh(session: AsyncSession) -> None:
    row = (await session.execute(text("""
        SELECT (SELECT count(*) FROM payments WHERE status = 'UNKNOWN'),
               (SELECT coalesce(extract(epoch FROM now() - min(run_at)), 0) FROM outbox_jobs
                 WHERE status = 'READY' AND run_at <= now()),
               (SELECT count(*) FROM outbox_jobs WHERE status = 'NEEDS_ATTENTION')"""))).one()
    UNKNOWN.set(row[0])
    OUTBOX_DELAY.set(float(row[1]))
    ATTENTION.set(row[2])
