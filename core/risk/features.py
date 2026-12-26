"""Risk features. Training and serving both call ``compute``, so they cannot drift apart."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median

IST = timezone(timedelta(hours=5, minutes=30))
MAX_GAP_MINUTES = 60 * 24 * 30

FEATURES = (
    "amount_ratio", "budget_share", "is_night", "new_merchant", "has_history", "count_10m",
    "count_1h", "log_gap_minutes", "small_streak", "cart_similarity", "log_mandate_age_hours",
)


@dataclass(frozen=True)
class PastPurchase:
    at: datetime
    amount: int
    merchant_id: str
    items: frozenset[str]


@dataclass(frozen=True)
class RiskInput:
    now: datetime
    amount: int
    merchant_id: str
    items: frozenset[str]
    budget_left: int
    mandate_created_at: datetime
    past: Sequence[PastPurchase]  # oldest first, all strictly before ``now``


def compute(data: RiskInput) -> dict[str, float]:
    past = data.past
    usual = median(p.amount for p in past) if past else data.amount
    gap = (data.now - past[-1].at).total_seconds() / 60 if past else MAX_GAP_MINUTES
    streak = 0
    for purchase in reversed(past):
        if data.now - purchase.at > timedelta(hours=1) or purchase.amount >= usual:
            break
        streak += 1
    similarity = max(
        (len(data.items & p.items) / len(data.items | p.items) for p in past[-20:]
         if data.items | p.items),
        default=0.0,
    )
    age_hours = max((data.now - data.mandate_created_at).total_seconds() / 3600, 0)
    return {
        "amount_ratio": min(data.amount / max(usual, 1), 50.0),
        "budget_share": min(data.amount / max(data.budget_left, 1), 1.0),
        "is_night": float(data.now.astimezone(IST).hour < 5),
        "new_merchant": float(bool(past) and all(p.merchant_id != data.merchant_id for p in past)),
        "has_history": float(bool(past)),
        "count_10m": float(sum(data.now - p.at <= timedelta(minutes=10) for p in past)),
        "count_1h": float(sum(data.now - p.at <= timedelta(hours=1) for p in past)),
        "log_gap_minutes": math.log1p(min(max(gap, 0), MAX_GAP_MINUTES)),
        "small_streak": float(streak),
        "cart_similarity": similarity,
        "log_mandate_age_hours": math.log1p(age_hours),
    }
