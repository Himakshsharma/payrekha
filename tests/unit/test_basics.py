"""Money format, signatures, state machine, drafting, features and reconciliation."""

import itertools
import json
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from core.crypto import (
    canonical_json,
    public_key_b64,
    sign_order,
    sign_webhook,
    verify_order,
    verify_webhook,
)
from core.drafting import draft
from core.errors import AppError
from core.money import format_inr
from core.payments.state import TRANSITIONS, can_move
from core.reconciliation.engine import BankRow, LedgerRow, parse_statement, reconcile
from core.risk.features import FEATURES, PastPurchase, RiskInput, compute
from core.risk.scorer import ModelScorer, UnavailableScorer, load_scorer


@pytest.mark.parametrize(("paise", "text"), [
    (0, "₹0"), (5, "₹0.05"), (100, "₹1"), (99_999, "₹999.99"), (100_000, "₹1,000"),
    (12_000_000, "₹1,20,000"), (1_234_567_890, "₹1,23,45,678.90"), (-50_000, "-₹500"),
])
def test_indian_number_format(paise, text):
    assert format_inr(paise) == text


def test_order_signature_covers_every_field():
    key = Ed25519PrivateKey.generate()
    body = {"order_id": "1", "total_paise": 100, "note": "नमस्ते"}
    signature = sign_order(key, body)
    assert verify_order(public_key_b64(key), dict(reversed(body.items())), signature)
    assert not verify_order(public_key_b64(key), body | {"total_paise": 101}, signature)
    assert not verify_order(public_key_b64(Ed25519PrivateKey.generate()), body, signature)
    assert not verify_order(public_key_b64(key), body, "not base64!")
    assert canonical_json({"b": 1, "a": 2}) == b'{"a":2,"b":1}'


def test_webhook_signature_and_timestamp():
    header = f"t=1000,v1={sign_webhook('secret', 1000, b'{}')}"
    assert verify_webhook("secret", header, b"{}", 1000)
    assert verify_webhook("secret", header, b"{}", 1300)
    assert not verify_webhook("secret", header, b"{}", 1301)
    assert not verify_webhook("secret", header, b"{ }", 1000)
    assert not verify_webhook("other", header, b"{}", 1000)
    for bad in ("", "t=1", "t=x,v1=y", "garbage"):
        assert not verify_webhook("secret", bad, b"{}", 1000)


def test_state_machine_matches_the_specification():
    allowed = {(a, b) for a, targets in TRANSITIONS.items() for b in targets}
    assert allowed == {
        ("PROPOSED", "BLOCKED"), ("PROPOSED", "PENDING_APPROVAL"), ("PROPOSED", "AUTHORIZED"),
        ("PENDING_APPROVAL", "AUTHORIZED"), ("PENDING_APPROVAL", "REJECTED"),
        ("PENDING_APPROVAL", "APPROVAL_EXPIRED"), ("PENDING_APPROVAL", "BLOCKED"),
        ("AUTHORIZED", "PROCESSING"), ("AUTHORIZED", "FAILED"),
        ("PROCESSING", "SUCCEEDED"), ("PROCESSING", "FAILED"), ("PROCESSING", "UNKNOWN"),
        ("UNKNOWN", "SUCCEEDED"), ("UNKNOWN", "FAILED"),
        ("SUCCEEDED", "PARTIALLY_REFUNDED"), ("SUCCEEDED", "REFUNDED"),
        ("PARTIALLY_REFUNDED", "PARTIALLY_REFUNDED"), ("PARTIALLY_REFUNDED", "REFUNDED"),
    }
    final = {"BLOCKED", "REJECTED", "APPROVAL_EXPIRED", "FAILED", "REFUNDED"}
    for start, end in itertools.product(final, {b for _, b in allowed}):
        assert not can_move(start, end)


MERCHANTS = [("quickbasket", "QuickBasket"), ("freshkart", "FreshKart")]
NOON = datetime(2026, 12, 1, 6, 30, tzinfo=UTC)  # 12:00 in India


def test_draft_from_english():
    fields = draft("Groceries, max ₹2,000, only from QuickBasket, valid today", MERCHANTS, NOON)
    assert fields["missing"] == []
    data = fields["fields"]
    assert data["total_limit_paise"] == 200_000
    assert data["allowed_merchants"] == ["quickbasket"]
    assert data["allowed_categories"] == ["grocery"]
    assert data["expires_at"].startswith("2026-12-01T23:59:59")


def test_draft_from_hinglish():
    data = draft("FreshKart se sabzi lao, 2 hazaar tak, 3 din ke liye", MERCHANTS, NOON)["fields"]
    assert data["total_limit_paise"] == 200_000
    assert data["allowed_merchants"] == ["freshkart"]
    assert data["expires_at"].startswith("2026-12-04")


def test_draft_never_invents_a_limit():
    result = draft("buy whatever you like", MERCHANTS, NOON)
    assert {"total_limit_paise", "allowed_merchants", "allowed_categories",
            "expires_at"} <= set(result["missing"])


def test_features_use_only_the_past():
    past = [PastPurchase(NOON - timedelta(minutes=m), a, "a", frozenset({"x"}))
            for m, a in ((600, 1000), (5, 100), (2, 100))]
    row = compute(RiskInput(NOON, 5000, "b", frozenset({"x", "y"}), 10_000,
                            NOON - timedelta(hours=1), past))
    assert tuple(row) == FEATURES
    assert row["amount_ratio"] == 50
    assert row["budget_share"] == 0.5
    assert (row["count_10m"], row["count_1h"], row["new_merchant"]) == (2, 2, 1)
    assert row["cart_similarity"] == 0.5


def test_missing_or_broken_model_means_no_score(tmp_path):
    assert isinstance(load_scorer(str(tmp_path / "none.json")), UnavailableScorer)
    model = tmp_path / "model.json"
    model.write_text(json.dumps({"kind": "logistic", "features": list(FEATURES),
                                 "threshold": 0.5, "calibration": [1, 0], "version": "t",
                                 "linear": {"mean": [], "scale": [], "weights": [], "bias": 0}}))
    assert ModelScorer(model).score(dict.fromkeys(FEATURES, 0.0)).score is None


def test_every_reconciliation_category():
    ledger = [LedgerRow(r, 100, s) for r, s in (
        ("ok", "SUCCESS"), ("not-at-bank", "SUCCESS"), ("amount", "SUCCESS"),
        ("status", "SUCCESS"), ("failed-here", "FAILED"), ("twice", "SUCCESS"),
        ("waiting", "PENDING"), ("both-failed", "FAILED"))]
    bank = [BankRow("ok", 100, "SUCCESS"), BankRow("stray", 5, "SUCCESS"),
            BankRow("amount", 101, "SUCCESS"), BankRow("status", 100, "DECLINED"),
            BankRow("failed-here", 100, "SUCCESS"), BankRow("twice", 100, "SUCCESS"),
            BankRow("twice", 100, "SUCCESS")]
    assert {item.reference: item.category for item in reconcile(ledger, bank)} == {
        "ok": "MATCHED", "not-at-bank": "MISSING_IN_BANK", "stray": "MISSING_IN_LEDGER",
        "amount": "AMOUNT_MISMATCH", "status": "STATUS_MISMATCH",
        "failed-here": "STATUS_MISMATCH", "twice": "DUPLICATE_IN_BANK",
        "waiting": "PENDING_TIMING"}


@pytest.mark.parametrize("content", [
    b"", b"a,b\n1,2\n", b"\xff\xfe\x00",
    b"reference,type,amount_paise,status\nX,PAYMENT,ten,SUCCESS\n",
    b"reference,type,amount_paise,status\nX,PAYMENT,10,MAYBE\n"])
def test_bad_statement_is_refused(content):
    with pytest.raises(AppError):
        parse_statement(content)
