"""What new limits would do, before they are saved. The answers come from the real policy engine.

The payments are imaginary. Each one is treated as the first of the day, and the risk model is
left out, because it needs a shopping history.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from apps.mock_shop.catalogue import ATTACKER, PRODUCTS, SHOPS_BY_ID
from core.policy.engine import (
    Decision,
    History,
    Item,
    MandateFacts,
    OrderFacts,
    RiskFacts,
    evaluate,
)

NO_RISK = RiskFacts(score=0.0, threshold=1.0)


@dataclass(frozen=True)
class Example:
    text: str
    sku: str
    quantity: int = 1
    amount_paise: int | None = None  # None: what the bill says
    payee: str | None = None  # None: the shop's own account


EXAMPLES = (
    Example("for one pack of rice", "QB-RICE"),
    Example("for three packs of rice", "QB-RICE", 3),
    Example("for atta from FreshKart", "FK-ATTA"),
    Example("for soap", "QB-SOAP"),
    Example("for ghee, but sent to a stranger", "QB-GHEE", 1, 900_000, ATTACKER),
)


def total(example: Example) -> int:
    return PRODUCTS[example.sku].price_paise * example.quantity


def decide(example: Example, limits: MandateFacts, wallet: int, now: datetime) -> Decision:
    product = PRODUCTS[example.sku]
    account = SHOPS_BY_ID[product.merchant_id].payee
    bill = total(example)
    order = OrderFacts(
        merchant_id=product.merchant_id, signature_valid=True,
        expires_at=now + timedelta(minutes=5), signed_total=bill, items_total=bill,
        categories=(product.category,), items_fingerprint=example.sku,
        claimed_amount=bill if example.amount_paise is None else example.amount_paise,
        claimed_payee=example.payee or account, signed_payee=account, registry_payee=account,
        merchant_active=True,
        items=(Item(product.sku, product.name, example.quantity, product.price_paise),))
    return evaluate(limits, order, History(order_already_used=False, wallet_balance=wallet),
                    NO_RISK, now)
