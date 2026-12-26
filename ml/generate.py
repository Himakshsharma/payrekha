"""Synthetic payment histories. No real person or bank is behind any row.

Each user has habits: a usual amount, favourite shops, active hours and a buying rate.
Genuine users also do unusual things (bulk buys, late nights, new shops, quick top-ups),
because a model that never sees those would look far better than it is.
"""

import math
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from core.risk.features import PastPurchase, RiskInput, compute

START = datetime(2026, 1, 1, tzinfo=UTC)
DAYS = 100
MERCHANTS = [f"m{i}" for i in range(12)]
IST_OFFSET = 5.5
SEEN_PATTERNS = ("big_ticket", "small_burst", "night_new_shop", "budget_drain")
HELD_OUT_PATTERN = "repeat_basket"
ATTACK_RATE = 0.012  # attack episodes started per genuine purchase


@dataclass
class Buyer:
    rng: random.Random
    user: int
    usual: float = 0
    shops: list[str] = field(default_factory=list)
    hour: float = 0
    rate: float = 0
    night_owl: bool = False
    past: list[PastPurchase] = field(default_factory=list)
    mandate_at: datetime = START
    limit: int = 0
    spent: int = 0

    def __post_init__(self) -> None:
        rng = self.rng
        self.usual = math.exp(rng.gauss(math.log(45_000), 0.6))
        self.shops = rng.sample(MERCHANTS, rng.randint(1, 4))
        self.hour = rng.gauss(17, 3)
        self.rate = rng.uniform(0.3, 1.6)
        self.night_owl = rng.random() < 0.08

    def renew(self, now: datetime) -> None:
        """A new mandate every few days, or when the old one is nearly used up."""
        if now - self.mandate_at > timedelta(days=7) or self.spent > 0.9 * self.limit:
            self.mandate_at = now - timedelta(hours=self.rng.expovariate(1 / 6))
            self.limit, self.spent = int(self.usual * self.rng.uniform(5, 14)), 0

    def basket(self, shop: str) -> frozenset[str]:
        staples = [f"{shop}-{i}" for i in range(6)]
        rare = [f"{shop}-x{self.rng.randint(0, 60)}" for _ in range(self.rng.randint(0, 3))]
        return frozenset(self.rng.sample(staples, self.rng.randint(1, 4)) + rare)

    def amount(self, factor: float = 1.0) -> int:
        return max(500, int(self.usual * factor * math.exp(self.rng.gauss(0, 0.45))))


def _row(buyer: Buyer, at: datetime, amount: int, shop: str, items: frozenset[str],
         pattern: str) -> dict[str, Any]:
    left = max(buyer.limit - buyer.spent, 1)
    features = compute(RiskInput(at, amount, shop, items, left, buyer.mandate_at, buyer.past))
    buyer.past.append(PastPurchase(at, amount, shop, items))
    buyer.past = buyer.past[-200:]
    buyer.spent += amount
    return {"user": buyer.user, "at": at, "pattern": pattern, "fraud": int(pattern != "genuine"),
            **features}


def _genuine(buyer: Buyer, day: datetime) -> list[dict[str, Any]]:
    rng = buyer.rng
    hour = rng.uniform(0, 4.9) if (buyer.night_owl and rng.random() < 0.4) else (
        rng.gauss(buyer.hour, 2.5) % 24)
    at = day + timedelta(hours=(hour - IST_OFFSET) % 24)
    if buyer.past and at <= buyer.past[-1].at:
        return []
    buyer.renew(at)
    factor = rng.uniform(2.5, 6) if rng.random() < 0.03 else 1.0
    shop = rng.choice(MERCHANTS) if rng.random() < 0.06 else rng.choice(buyer.shops)
    rows = [_row(buyer, at, buyer.amount(factor), shop, buyer.basket(shop), "genuine")]
    while rng.random() < 0.10 and len(rows) < 4:  # forgot something
        at += timedelta(minutes=rng.expovariate(1 / 12) + 0.5)
        rows.append(_row(buyer, at, buyer.amount(0.4), shop, buyer.basket(shop), "genuine"))
    if rng.random() < 0.20:  # a second shopping trip on the same day
        at += timedelta(hours=rng.uniform(0.5, 7))
        shop = rng.choice(buyer.shops)
        rows.append(_row(buyer, at, buyer.amount(), shop, buyer.basket(shop), "genuine"))
    return rows


def _attack(buyer: Buyer, after: datetime, pattern: str) -> list[dict[str, Any]]:
    rng = buyer.rng
    # Spread over the next day or two. If attacks always followed a purchase closely, the
    # model would only learn that timing, which is a flaw of the data and not of the attack.
    at = after + timedelta(hours=rng.uniform(0.2, 40))
    buyer.renew(at)
    shop = rng.choice(buyer.shops)
    match pattern:
        case "big_ticket":
            plan = [(at, buyer.amount(rng.uniform(3, 8)), shop, buyer.basket(shop))]
        case "small_burst":
            plan = []
            for _ in range(rng.randint(5, 10)):
                at += timedelta(minutes=rng.expovariate(1 / 3) + 0.2)
                plan.append((at, buyer.amount(0.35), shop, buyer.basket(shop)))
        case "night_new_shop":
            midnight = at.replace(hour=18, minute=30) + timedelta(days=1)  # 00:00 in India
            at = midnight + timedelta(hours=rng.uniform(0.2, 4.5))
            shop = rng.choice([m for m in MERCHANTS if m not in buyer.shops])
            plan = [(at, buyer.amount(rng.uniform(1.3, 3)), shop, buyer.basket(shop))]
        case "budget_drain":
            left = max(buyer.limit - buyer.spent, 1000)
            plan = [(at, int(left * rng.uniform(0.85, 1)), shop, buyer.basket(shop))]
        case _:  # repeat_basket: the same ordinary basket again and again
            items, amount, plan = buyer.basket(shop), buyer.amount(), []
            for _ in range(rng.randint(3, 6)):
                at += timedelta(minutes=rng.uniform(20, 70))
                plan.append((at, amount, shop, items))
    return [_row(buyer, *step, pattern) for step in plan]


def generate(users: int = 5000, seed: int = 7) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for user in range(users):
        rng = random.Random(seed * 100_003 + user)
        buyer = Buyer(rng, user)
        first_day = 0 if rng.random() < 0.6 else rng.randint(1, DAYS - 10)
        for day in range(first_day, DAYS):
            if rng.random() > min(buyer.rate, 1) * 0.8:
                continue
            bought = _genuine(buyer, START + timedelta(days=day))
            rows += bought
            if bought and rng.random() < ATTACK_RATE:
                pattern = rng.choice((*SEEN_PATTERNS, HELD_OUT_PATTERN))
                rows += _attack(buyer, bought[-1]["at"], pattern)
    return rows
