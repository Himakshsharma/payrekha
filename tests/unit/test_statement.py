"""The balance after each payment in the bank statement."""

from hosted.statement import rows


def payment(name, minute, amount, status, shop="QuickBasket"):
    return {"id": name, "created_at": f"2026-12-28T10:{minute:02}:00+00:00", "status": status,
            "amount_paise": amount, "merchant": {"name": shop},
            "items": [{"name": "Rice", "quantity": 1}],
            "untrusted": {"claimed_payee": "thief@okpay"}}


def entry(kind, minute, amount, payment_id=None):
    return {"kind": kind, "created_at": f"2026-12-28T10:{minute:02}:30+00:00",
            "payment_id": payment_id, "lines": [{"amount_paise": amount}]}


def test_every_payment_has_the_balance_after_it():
    payments = [payment("d", 6, 900, "PENDING_APPROVAL"), payment("c", 4, 300, "FAILED"),
                payment("b", 3, 9000, "BLOCKED"), payment("a", 1, 400, "REFUNDED")]
    ledger = {"balances": {"USER_WALLET": 10_000}, "entries": [
        entry("REFUND_SETTLED", 7, 400, "a"), entry("PAYMENT_REVERSED", 5, 300, "c"),
        entry("PAYMENT_AUTHORIZED", 4, 300, "c"), entry("PAYMENT_SETTLED", 2, 400, "a"),
        entry("PAYMENT_AUTHORIZED", 1, 400, "a"), entry("FUNDS_ADDED", 0, 10_000)]}
    found = [(row.title, row.status, row.balance) for row in rows(payments, ledger)]
    assert found == [
        ("Refund from QuickBasket", "REFUNDED", 10_000),
        ("QuickBasket", "PENDING_APPROVAL", 9_600),
        ("Back from QuickBasket", "REVERSED", 9_600),
        ("QuickBasket", "FAILED", 9_300),
        ("thief@okpay", "BLOCKED", 9_600),
        ("QuickBasket", "REFUNDED", 9_600),
        ("Pretend money added", "OPENING", 10_000),
    ]


def test_an_older_payment_that_is_not_in_the_list_keeps_the_balance_right():
    ledger = {"balances": {"USER_WALLET": 600},
              "entries": [entry("PAYMENT_AUTHORIZED", 1, 400, "x"), entry("FUNDS_ADDED", 0, 1000)]}
    assert [(row.title, row.balance) for row in rows([], ledger)] == [
        ("Payment", 600), ("Pretend money added", 1000)]
