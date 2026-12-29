"""The policy engine: a pure function with no database, network or LLM access.

``evaluate`` checks every rule and returns all results, not only the first failure.
The strictest result wins: BLOCK > REQUIRE_APPROVAL > ALLOW.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from core.money import format_inr
from core.shopping import unwanted

SPLIT_WINDOW = timedelta(minutes=30)
SPLIT_MIN_EARLIER_PAYMENTS = 2
DUPLICATE_WINDOW = timedelta(minutes=60)
PRICE_ROOM_PERCENT = 30  # a price may be this much above the usual one before we ask

# An honest agent rarely does any of these. Three within an hour, and the agent is paused.
SUSPICIOUS = frozenset({"PAYEE_MISMATCH", "AMOUNT_INVALID", "ORDER_SIGNATURE_INVALID",
                        "MERCHANT_NOT_ALLOWED"})
PAUSE_AFTER = 3
PAUSE_WINDOW = timedelta(hours=1)
ORDER_EXPIRED = "order expired"


class Outcome(StrEnum):
    ALLOW = "ALLOW"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
    BLOCK = "BLOCK"


@dataclass(frozen=True)
class MandateFacts:
    status: str  # ACTIVE, PAUSED or REVOKED
    valid_from: datetime
    expires_at: datetime
    total_limit: int
    per_payment_limit: int
    approval_threshold: int
    allowed_merchants: frozenset[str]
    allowed_categories: frozenset[str]
    max_payments_per_hour: int
    reserved: int
    captured: int
    shopping_list: tuple[str, ...] = ()  # empty: anything in the allowed categories


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    quantity: int
    unit_price: int


@dataclass(frozen=True)
class OrderFacts:
    """The signed order next to what the agent claimed about it."""

    merchant_id: str
    signature_valid: bool
    expires_at: datetime
    signed_total: int
    items_total: int
    categories: tuple[str, ...]
    items_fingerprint: str
    claimed_amount: int
    claimed_payee: str
    signed_payee: str
    registry_payee: str | None  # None when the merchant is not in the registry
    merchant_active: bool
    items: tuple[Item, ...] = ()


@dataclass(frozen=True)
class PastPayment:
    merchant_id: str
    amount: int
    items_fingerprint: str
    created_at: datetime
    seen_by_user: bool  # approved by the user, or waiting for the answer


@dataclass(frozen=True)
class History:
    order_already_used: bool
    wallet_balance: int
    recent: tuple[PastPayment, ...] = ()  # live and completed payments of this mandate
    bought: tuple[tuple[str, int], ...] = ()  # (item, quantity) under this mandate so far
    usual_prices: Mapping[str, int] = field(default_factory=dict)  # sku -> price for one


@dataclass(frozen=True)
class RiskFacts:
    score: float | None  # None when the model is unavailable
    threshold: float


@dataclass(frozen=True)
class Check:
    code: str
    passed: bool
    severity: Outcome  # what happens when the check fails
    message: str
    actual: str
    allowed: str


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    checks: tuple[Check, ...]

    @property
    def reasons(self) -> tuple[Check, ...]:
        return tuple(check for check in self.checks if not check.passed)


def evaluate(
    mandate: MandateFacts, order: OrderFacts, history: History, risk: RiskFacts, now: datetime
) -> Decision:
    checks = (
        *_hard_checks(mandate, order, history, now),
        *_soft_checks(mandate, order, history, risk, now),
    )
    failed = {check.severity for check in checks if not check.passed}
    if Outcome.BLOCK in failed:
        outcome = Outcome.BLOCK
    elif Outcome.REQUIRE_APPROVAL in failed:
        outcome = Outcome.REQUIRE_APPROVAL
    else:
        outcome = Outcome.ALLOW
    return Decision(outcome, checks)


def _hard_checks(
    mandate: MandateFacts, order: OrderFacts, history: History, now: datetime
) -> list[Check]:
    def block(code: str, passed: bool, message: str, actual: str, allowed: str) -> Check:
        return Check(code, passed, Outcome.BLOCK, message, actual, allowed)

    amount = order.claimed_amount
    state = mandate_state(mandate, now)
    left = mandate.total_limit - mandate.reserved - mandate.captured
    last_hour = sum(1 for p in history.recent if now - p.created_at < timedelta(hours=1))
    bad_categories = sorted(set(order.categories) - mandate.allowed_categories)
    order_fresh = now < order.expires_at
    payee_ok = (
        order.registry_payee is not None
        and order.claimed_payee == order.registry_payee
        and order.signed_payee == order.registry_payee
    )
    wrong_payee = (
        order.claimed_payee
        if order.claimed_payee != order.registry_payee
        else order.signed_payee
    )
    if not order.signature_valid:
        signature_text = "signature does not verify"
    else:
        signature_text = "valid" if order_fresh else ORDER_EXPIRED

    return [
        block("MANDATE_INACTIVE", state == "ACTIVE",
              "The mandate must be active right now.", state, "ACTIVE"),
        block("ORDER_SIGNATURE_INVALID", order.signature_valid and order_fresh,
              "The order must be signed by the merchant and not expired.",
              signature_text, "valid"),
        block("MERCHANT_NOT_ALLOWED",
              order.merchant_id in mandate.allowed_merchants and order.merchant_active,
              "The merchant must be registered and on your mandate.",
              order.merchant_id, ", ".join(sorted(mandate.allowed_merchants))),
        block("PAYEE_MISMATCH", payee_ok,
              "Money may only go to the account registered for this merchant.",
              wrong_payee, order.registry_payee or "no registered account"),
        block("CATEGORY_NOT_ALLOWED", bool(order.categories) and not bad_categories,
              "Every item must be in a category you allowed.",
              ", ".join(bad_categories or sorted(set(order.categories))) or "no items",
              ", ".join(sorted(mandate.allowed_categories))),
        block("AMOUNT_INVALID",
              amount > 0 and amount == order.signed_total == order.items_total,
              "The amount must be positive and equal to the signed total.",
              format_inr(amount), format_inr(order.signed_total)),
        block("PER_PAYMENT_LIMIT", amount <= mandate.per_payment_limit,
              "One payment cannot be larger than your single-payment limit.",
              format_inr(amount), format_inr(mandate.per_payment_limit)),
        block("BUDGET_EXCEEDED", amount <= left,
              "The payment must fit in what is left of the budget.",
              format_inr(amount), format_inr(left)),
        block("INSUFFICIENT_FUNDS", amount <= history.wallet_balance,
              "The wallet must hold enough money.",
              format_inr(amount), format_inr(history.wallet_balance)),
        block("ORDER_ALREADY_USED", not history.order_already_used,
              "One order can be paid only once.",
              "already paid" if history.order_already_used else "not used", "not used"),
        block("VELOCITY_LIMIT", last_hour < mandate.max_payments_per_hour,
              "The agent has a maximum number of payments per hour.",
              f"{last_hour} in the last hour", f"at most {mandate.max_payments_per_hour}"),
    ]


def _soft_checks(
    mandate: MandateFacts, order: OrderFacts, history: History, risk: RiskFacts, now: datetime
) -> list[Check]:
    def ask(code: str, passed: bool, message: str, actual: str, allowed: str) -> Check:
        return Check(code, passed, Outcome.REQUIRE_APPROVAL, message, actual, allowed)

    amount, threshold = order.claimed_amount, mandate.approval_threshold
    # A split hides payments from the user, so only those that nobody was asked about count.
    small = [
        p.amount for p in history.recent
        if now - p.created_at < SPLIT_WINDOW and not p.seen_by_user
    ]
    window_total = sum(small) + amount
    split = len(small) >= SPLIT_MIN_EARLIER_PAYMENTS and window_total > threshold
    duplicate = any(
        p.merchant_id == order.merchant_id
        and p.items_fingerprint == order.items_fingerprint
        and now - p.created_at < DUPLICATE_WINDOW
        for p in history.recent
    )
    extra = unwanted(mandate.shopping_list, history.bought,
                     tuple((item.name, item.quantity) for item in order.items)
                     ) if mandate.shopping_list else []
    price_ok, price, price_limit = _price(order.items, history.usual_prices)
    return [
        ask("ABOVE_APPROVAL_THRESHOLD", amount <= threshold,
            "You asked to confirm payments above this amount.",
            format_inr(amount), format_inr(threshold)),
        ask("POSSIBLE_SPLIT", not split,
            "Several small payments together cross your confirmation amount.",
            f"{format_inr(window_total)} across {len(small) + 1} payments in 30 minutes",
            format_inr(threshold)),
        ask("POSSIBLE_DUPLICATE", not duplicate,
            "The same items were bought from this merchant within the last hour.",
            "same basket seen" if duplicate else "new basket", "new basket"),
        ask("NOT_ON_LIST", not extra,
            "Everything on the bill must be on your shopping list.",
            ", ".join(extra) or ("on the list" if mandate.shopping_list else "no list"),
            ", ".join(mandate.shopping_list) or "no list"),
        ask("PRICE_JUMP", price_ok,
            "The price must be close to what others paid at this shop.", price, price_limit),
        ask("RISK_HIGH", risk.score is not None and risk.score < risk.threshold,
            "The payment must look like your usual spending.",
            "score unavailable" if risk.score is None else f"{risk.score:.1%} risk",
            f"below {risk.threshold:.1%}"),
    ]


def _price(items: tuple[Item, ...], usual: Mapping[str, int]) -> tuple[bool, str, str]:
    """Compare the item whose price rose the most with its usual price."""
    known = [item for item in items if usual.get(item.sku)]
    if not known:
        return True, "no earlier price", "no earlier price"
    worst = max(known, key=lambda item: item.unit_price / usual[item.sku])
    limit = usual[worst.sku] * (100 + PRICE_ROOM_PERCENT) // 100
    return worst.unit_price <= limit, format_inr(worst.unit_price), format_inr(limit)


def looks_compromised(checks: list[dict[str, object]]) -> bool:
    """Did this payment fail in a way that an honest agent rarely does?

    ``checks`` is what was saved with the payment. A bill that is only too old does not count.
    """
    return any(not check["passed"] and check["code"] in SUSPICIOUS
               and check["actual"] != ORDER_EXPIRED for check in checks)


def mandate_state(mandate: MandateFacts, now: datetime) -> str:
    """Expiry is worked out from the clock, so it cannot be missed by a late job."""
    if mandate.status != "ACTIVE":
        return mandate.status
    if now < mandate.valid_from:
        return "NOT_YET_VALID"
    return "EXPIRED" if now >= mandate.expires_at else "ACTIVE"


def agent_message(outcome: Outcome) -> str:
    """The agent learns the outcome but not the rule or limit, so it cannot probe them."""
    return {
        Outcome.ALLOW: "Payment authorized.",
        Outcome.REQUIRE_APPROVAL: "Waiting for the user to approve this payment.",
        Outcome.BLOCK: "Payment not allowed by the user's mandate. Do not retry it.",
    }[outcome]
