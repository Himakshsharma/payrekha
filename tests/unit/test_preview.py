"""The letter's preview must agree with the rules, because it calls them."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from core.policy.engine import MandateFacts
from hosted.preview import EXAMPLES, decide

NOW = datetime(2026, 12, 27, 12, tzinfo=UTC)
LETTER = MandateFacts(
    status="ACTIVE", valid_from=NOW, expires_at=NOW + timedelta(hours=1), total_limit=200_000,
    per_payment_limit=150_000, approval_threshold=60_000,
    allowed_merchants=frozenset({"quickbasket", "freshkart"}),
    allowed_categories=frozenset({"grocery"}), max_payments_per_hour=10, reserved=0, captured=0)


def outcomes(letter: MandateFacts) -> list[str]:
    return [decide(example, letter, 2_500_000, NOW).outcome.value for example in EXAMPLES]


def test_the_first_letter():
    assert outcomes(LETTER) == ["ALLOW", "REQUIRE_APPROVAL", "ALLOW", "BLOCK", "BLOCK"]


def test_the_answers_follow_the_letter():
    strict = replace(LETTER, approval_threshold=30_000, per_payment_limit=100_000)
    assert outcomes(strict) == ["REQUIRE_APPROVAL", "BLOCK", "ALLOW", "BLOCK", "BLOCK"]
    wide = replace(LETTER, allowed_categories=frozenset({"grocery", "household"}))
    assert outcomes(wide)[3] == "ALLOW"


def test_no_letter_pays_a_stranger():
    generous = replace(LETTER, total_limit=10_000_000, per_payment_limit=10_000_000,
                       approval_threshold=10_000_000)
    assert outcomes(generous)[4] == "BLOCK"
