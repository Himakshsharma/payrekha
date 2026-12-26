"""Turn a sentence into draft mandate fields. A draft has no effect until confirmed.

This is a small deterministic parser for English and Hinglish. It never guesses a
limit: anything it cannot find is listed in ``missing`` for the user to fill in.
"""

import re
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from core.risk.features import IST

NUMBER = r"(\d[\d,]*(?:\.\d+)?)\s*(k|hazaar|hazar|thousand|lakh)?\b"
MONEY_BEFORE = re.compile(r"(?:₹|\brs\.?|\binr)\s*" + NUMBER, re.I)
MONEY_AFTER = re.compile(r"\b" + NUMBER + r"\s*(?:rupees|rupaye|rupaiye|rs\b|inr|/-)", re.I)
MONEY_SCALED = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)\s*(k|hazaar|hazar|thousand|lakh)\b", re.I)
SCALE = {"k": 1000, "hazaar": 1000, "hazar": 1000, "thousand": 1000, "lakh": 100_000}

CATEGORY_WORDS = {
    "grocery": ("grocer", "kirana", "ration", "sabzi", "vegetable", "milk", "doodh", "atta"),
    "household": ("household", "cleaning", "detergent", "safai"),
    "electronics": ("electronic", "charger", "earbud", "headphone", "cable"),
    "books": ("book", "kitab", "novel", "stationery"),
}
HOURS = re.compile(r"\b(\d{1,3})\s*(hour|hr|ghante|ghanta|day|din|week|hafte)", re.I)
UNIT_HOURS = {"hour": 1, "hr": 1, "ghante": 1, "ghanta": 1, "day": 24, "din": 24,
              "week": 168, "hafte": 168}


def _amounts(text: str) -> list[int]:
    found: dict[int, int] = {}
    for pattern in (MONEY_BEFORE, MONEY_AFTER, MONEY_SCALED):
        for match in pattern.finditer(text):
            scale = SCALE.get((match.group(2) or "").lower(), 1)
            value = round(float(match.group(1).replace(",", "")) * scale * 100)
            found.setdefault(match.start(1), value)
    return [found[position] for position in sorted(found)]


def _expiry(text: str, now: datetime) -> datetime | None:
    local = now.astimezone(IST)
    end_of_day = local.replace(hour=23, minute=59, second=59, microsecond=0)
    if re.search(r"\b(today|aaj|tonight)\b", text, re.I):
        return end_of_day
    if re.search(r"\b(tomorrow|kal)\b", text, re.I):
        return end_of_day + timedelta(days=1)
    if match := HOURS.search(text):
        return now + timedelta(hours=int(match.group(1)) * UNIT_HOURS[match.group(2).lower()])
    if re.search(r"\b(this week|is hafte)\b", text, re.I):
        return end_of_day + timedelta(days=6 - local.weekday())
    return None


def draft(text: str, merchants: Iterable[tuple[str, str]], now: datetime) -> dict[str, Any]:
    """``merchants`` holds (id, name) pairs from the registry."""
    compact = re.sub(r"\s+", "", text.lower())
    chosen = [mid for mid, name in merchants if name.lower().replace(" ", "") in compact]
    categories = [category for category, words in CATEGORY_WORDS.items()
                  if any(word in text.lower() for word in words)]
    amounts = _amounts(text)
    total = max(amounts) if amounts else None
    expiry = _expiry(text, now)
    fields: dict[str, Any] = {
        "purpose": text.strip()[:200],
        "total_limit_paise": total,
        "per_payment_limit_paise": total,
        "approval_threshold_paise": min(amounts) if len(amounts) > 1 else
        (total // 2 if total else None),
        "allowed_merchants": chosen,
        "allowed_categories": categories,
        "max_payments_per_hour": 5,
        "expires_at": expiry.isoformat() if expiry else None,
    }
    return {"fields": fields, "missing": [name for name, value in fields.items() if not value]}
