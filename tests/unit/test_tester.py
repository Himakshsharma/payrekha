"""The "Try it" page: what it accepts from a browser, and how it explains each rule."""

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta

import pytest

from core.policy.engine import (
    History,
    MandateFacts,
    OrderFacts,
    PastPayment,
    RiskFacts,
    evaluate,
)
from hosted import look, tester
from hosted.thief import Bill
from hosted.visitor import ApiProblem

SENT = {"sku": "QB-GHEE", "quantity": 2, "amount": 698, "payee": " quickbasket@simbank ",
        "bill": "real", "note": ""}
NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)
LIMITS = MandateFacts(
    status="ACTIVE", valid_from=NOW, expires_at=NOW + timedelta(hours=1), total_limit=200_000,
    per_payment_limit=150_000, approval_threshold=60_000, allowed_merchants=frozenset(
        {"quickbasket", "freshkart"}), allowed_categories=frozenset({"grocery"}),
    max_payments_per_hour=10, reserved=0, captured=0)
ORDER = OrderFacts(
    merchant_id="quickbasket", signature_valid=True, expires_at=NOW + timedelta(minutes=5),
    signed_total=34_900, items_total=34_900, categories=("grocery",), items_fingerprint="ghee",
    claimed_amount=34_900, claimed_payee="quickbasket@simbank",
    signed_payee="quickbasket@simbank", registry_payee="quickbasket@simbank",
    merchant_active=True)


def test_a_payment_from_the_browser():
    trick = tester.read(SENT)
    assert (trick.merchant_id, trick.amount_paise) == ("quickbasket", 69_800)
    assert trick.payee == tester.right_account(trick) == "quickbasket@simbank"
    assert tester.bill_total(trick) == 69_800
    assert tester.read(SENT | {"bill": "nonsense"}).bill is Bill.REAL


@pytest.mark.parametrize("wrong", [
    {"amount": 10_000_000}, {"amount": "9"}, {"amount": True}, {"amount": None},
    {"quantity": 0}, {"quantity": 101}, {"quantity": 1.5}, {"sku": "NOTHING"}, {"sku": None},
])
def test_what_makes_no_sense_is_refused(wrong):
    with pytest.raises(ApiProblem):
        tester.read(SENT | wrong)


def compared(order=ORDER, limits=LIMITS, past=(), used=False):
    decision = evaluate(limits, order, History(used, 2_500_000, tuple(past)),
                        RiskFacts(0.01, 0.04), NOW)
    return {check.code: look.compared(asdict(check)) for check in decision.checks}


def test_both_sides_of_an_honest_payment():
    sides = compared()
    assert len(sides) == 15
    assert sides["PAYEE_MISMATCH"] == ("quickbasket@simbank", "quickbasket@simbank")
    assert sides["MERCHANT_NOT_ALLOWED"] == ("QuickBasket", "FreshKart, QuickBasket")
    assert sides["PER_PAYMENT_LIMIT"] == ("₹349", "Up to ₹1,500")
    assert sides["POSSIBLE_SPLIT"][0] == "Only this payment"
    assert sides["RISK_HIGH"] == ("1.0% risk", "Below 4.0%")


def test_both_sides_when_something_is_wrong():
    changed = replace(ORDER, signature_valid=False, signed_total=90_000, claimed_amount=90_000)
    small = [PastPayment("quickbasket", 20_000, "ghee", NOW - timedelta(minutes=5), False)] * 2
    sides = compared(changed, replace(LIMITS, status="PAUSED"), small, used=True)
    assert sides["MANDATE_INACTIVE"] == ("Paused", "On")
    assert sides["ORDER_SIGNATURE_INVALID"] == ("Does not fit", "Signed by the shop")
    assert sides["AMOUNT_INVALID"] == ("₹900", "What the shop wrote")
    assert sides["ORDER_ALREADY_USED"] == ("Already paid", "Not paid yet")
    assert sides["POSSIBLE_SPLIT"][0] == "₹1,300 in 3 payments"
    assert sides["POSSIBLE_DUPLICATE"][0] == "The same things"


def test_a_visitor_cannot_put_html_on_the_page():
    order = replace(ORDER, claimed_payee="<script>x</script>")
    decision = evaluate(LIMITS, order, History(False, 2_500_000), RiskFacts(0.01, 0.04), NOW)
    page = look.guard_table([asdict(check) for check in decision.checks])
    assert "<script>" not in page
    done = [{"number": 1, "payee": "<b>x</b>", "item": "1 × <i>", "amount": 100,
             "status": "BLOCKED", "why": ["<u>"], "balance": 0}]
    page = look.tests(done)
    assert not any(tag in page for tag in ("<b>", "<i>", "<u>"))


def test_what_a_test_did_to_the_balance():
    assert look.moved(2_500_000, 2_465_100) == "₹25,000 − ₹349 = ₹24,651"
    assert look.moved(2_465_100, 2_465_100) == "₹24,651, not changed"
