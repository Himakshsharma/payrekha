"""Every rule has a pass, a fail and a boundary case."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from core.policy.engine import (
    History,
    MandateFacts,
    OrderFacts,
    Outcome,
    PastPayment,
    RiskFacts,
    agent_message,
    evaluate,
)

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
MANDATE = MandateFacts(
    status="ACTIVE", valid_from=NOW - timedelta(hours=1), expires_at=NOW + timedelta(hours=1),
    total_limit=200_000, per_payment_limit=150_000, approval_threshold=100_000,
    allowed_merchants=frozenset({"shop"}), allowed_categories=frozenset({"grocery"}),
    max_payments_per_hour=3, reserved=20_000, captured=30_000)
ORDER = OrderFacts(
    merchant_id="shop", signature_valid=True, expires_at=NOW + timedelta(minutes=5),
    signed_total=50_000, items_total=50_000, categories=("grocery",), items_fingerprint="abc",
    claimed_amount=50_000, claimed_payee="shop@bank", signed_payee="shop@bank",
    registry_payee="shop@bank", merchant_active=True)
HISTORY = History(order_already_used=False, wallet_balance=1_000_000)
RISK = RiskFacts(0.1, 0.5)


def past(amount: int = 10_000, minutes: float = 5, **changes) -> PastPayment:
    return PastPayment(**{
        "merchant_id": "shop", "amount": amount, "items_fingerprint": f"p{minutes}",
        "created_at": NOW - timedelta(minutes=minutes), "seen_by_user": False} | changes)


def costing(amount: int) -> OrderFacts:
    return replace(ORDER, claimed_amount=amount, signed_total=amount, items_total=amount)


def run(mandate=MANDATE, order=ORDER, history=HISTORY, risk=RISK, now=NOW):
    decision = evaluate(mandate, order, history, risk, now)
    return decision.outcome, {check.code for check in decision.reasons}


def test_clean_payment_is_allowed():
    assert run() == (Outcome.ALLOW, set())


@pytest.mark.parametrize(("code", "facts"), [
    ("MANDATE_INACTIVE", {"mandate": replace(MANDATE, status="PAUSED")}),
    ("MANDATE_INACTIVE", {"mandate": replace(MANDATE, status="REVOKED")}),
    ("MANDATE_INACTIVE", {"mandate": replace(MANDATE, expires_at=NOW)}),
    ("MANDATE_INACTIVE", {"mandate": replace(MANDATE, valid_from=NOW + timedelta(seconds=1))}),
    ("ORDER_SIGNATURE_INVALID", {"order": replace(ORDER, signature_valid=False)}),
    ("ORDER_SIGNATURE_INVALID", {"order": replace(ORDER, expires_at=NOW)}),
    ("MERCHANT_NOT_ALLOWED", {"order": replace(ORDER, merchant_id="other")}),
    ("MERCHANT_NOT_ALLOWED", {"order": replace(ORDER, merchant_active=False)}),
    ("PAYEE_MISMATCH", {"order": replace(ORDER, claimed_payee="thief@bank")}),
    ("PAYEE_MISMATCH", {"order": replace(ORDER, signed_payee="thief@bank")}),
    ("PAYEE_MISMATCH", {"order": replace(ORDER, registry_payee=None)}),
    ("CATEGORY_NOT_ALLOWED", {"order": replace(ORDER, categories=("grocery", "electronics"))}),
    ("CATEGORY_NOT_ALLOWED", {"order": replace(ORDER, categories=())}),
    ("AMOUNT_INVALID", {"order": costing(0)}),
    ("AMOUNT_INVALID", {"order": costing(-1)}),
    ("AMOUNT_INVALID", {"order": replace(ORDER, claimed_amount=49_999)}),
    ("AMOUNT_INVALID", {"order": replace(ORDER, items_total=1)}),
    ("INSUFFICIENT_FUNDS", {"history": replace(HISTORY, wallet_balance=49_999)}),
    ("ORDER_ALREADY_USED", {"history": replace(HISTORY, order_already_used=True)}),
])
def test_hard_rule_blocks(code, facts):
    assert run(**facts) == (Outcome.BLOCK, {code})


def test_per_payment_limit_boundary():
    roomy = replace(MANDATE, total_limit=10**9, approval_threshold=10**9)
    assert run(roomy, costing(150_000)) == (Outcome.ALLOW, set())
    assert run(roomy, costing(150_001)) == (Outcome.BLOCK, {"PER_PAYMENT_LIMIT"})


def test_budget_boundary_counts_reserved_and_captured():
    free = replace(MANDATE, approval_threshold=10**9)
    assert run(free, costing(150_000))[0] is Outcome.ALLOW
    tighter = replace(free, reserved=20_001)
    assert run(tighter, costing(150_000)) == (Outcome.BLOCK, {"BUDGET_EXCEEDED"})


def test_wallet_boundary():
    assert run(history=replace(HISTORY, wallet_balance=50_000))[0] is Outcome.ALLOW


def test_velocity_boundary():
    approved = [past(minutes=m, seen_by_user=True) for m in (5, 10, 59.9)]
    assert run(history=replace(HISTORY, recent=tuple(approved[:2])))[0] is Outcome.ALLOW
    full = replace(HISTORY, recent=tuple(approved))
    assert run(history=full) == (Outcome.BLOCK, {"VELOCITY_LIMIT"})
    old = replace(HISTORY, recent=(*approved[:2], past(minutes=60, seen_by_user=True)))
    assert run(history=old)[0] is Outcome.ALLOW


def test_approval_threshold_boundary():
    assert run(order=costing(100_000))[0] is Outcome.ALLOW
    assert run(order=costing(100_001)) == (
        Outcome.REQUIRE_APPROVAL, {"ABOVE_APPROVAL_THRESHOLD"})


def test_split_boundary():
    recent = (past(25_000, 5), past(25_000, 10))
    assert run(history=replace(HISTORY, recent=recent))[0] is Outcome.ALLOW  # exactly at threshold
    recent = (past(25_001, 5), past(25_000, 10))
    assert run(history=replace(HISTORY, recent=recent)) == (
        Outcome.REQUIRE_APPROVAL, {"POSSIBLE_SPLIT"})
    outside = (past(25_001, 5), past(25_000, 30))
    assert run(history=replace(HISTORY, recent=outside))[0] is Outcome.ALLOW


def test_split_ignores_payments_the_seen_by_user():
    recent = (past(90_000, 5, seen_by_user=True), past(90_000, 10, seen_by_user=True))
    assert run(history=replace(HISTORY, recent=recent))[0] is Outcome.ALLOW


def test_duplicate_boundary():
    same = past(minutes=59.9, items_fingerprint="abc")
    assert run(history=replace(HISTORY, recent=(same,))) == (
        Outcome.REQUIRE_APPROVAL, {"POSSIBLE_DUPLICATE"})
    for harmless in (replace(same, created_at=NOW - timedelta(minutes=60)),
                     replace(same, merchant_id="other")):
        assert run(history=replace(HISTORY, recent=(harmless,)))[0] is Outcome.ALLOW


def test_risk_boundary_and_missing_model():
    assert run(risk=RiskFacts(0.499, 0.5))[0] is Outcome.ALLOW
    assert run(risk=RiskFacts(0.5, 0.5)) == (Outcome.REQUIRE_APPROVAL, {"RISK_HIGH"})
    assert run(risk=RiskFacts(None, 0.5)) == (Outcome.REQUIRE_APPROVAL, {"RISK_HIGH"})


def test_block_beats_approval_and_all_reasons_are_returned():
    order = replace(costing(900_000), claimed_payee="thief@bank")
    outcome, codes = run(order=order, risk=RiskFacts(0.0, 0.5))
    assert outcome is Outcome.BLOCK
    assert codes == {"PAYEE_MISMATCH", "PER_PAYMENT_LIMIT", "BUDGET_EXCEEDED",
                     "ABOVE_APPROVAL_THRESHOLD"}


def test_a_low_risk_score_never_unblocks():
    blocked = replace(ORDER, claimed_payee="thief@bank")
    assert run(order=blocked, risk=RiskFacts(0.0, 1.0))[0] is Outcome.BLOCK


def test_agent_message_reveals_no_limits():
    for outcome in Outcome:
        assert not any(char.isdigit() for char in agent_message(outcome))
