"""The "Try it" page: a visitor writes any payment, and the real rules check it.

Each test gets a new account with the visitor's own limits and the money that the last test left. So
the balance goes down like in a real wallet, but the rules about repeated payments see only what
the visitor wrote now. The visitor can also ask to count the earlier tests.
"""

from typing import Any

import httpx

from apps.mock_shop.catalogue import PRODUCTS, SHOPS_BY_ID
from core.shopping import split
from hosted.runtime import API_PORT, SHOP_PORT, Runtime, url
from hosted.thief import Bill, Trick, Try, attempt
from hosted.visitor import ApiProblem, Visitor

MOST = 1_000_000


def whole(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def read(sent: dict[str, Any]) -> Trick:
    """What the browser sent is checked like any other input."""
    amount, quantity = sent.get("amount"), sent.get("quantity")
    product = PRODUCTS.get(str(sent.get("sku")))
    if not whole(amount, -MOST, MOST) or product is None:
        raise ApiProblem("Write an amount up to ₹10,00,000.")
    if not whole(quantity, 1, 100):
        raise ApiProblem("Choose a quantity from 1 to 100.")
    return Trick(product.merchant_id, product.sku, int(str(quantity)), int(str(amount)) * 100,
                 str(sent.get("payee", "")).strip()[:100],
                 Bill(sent["bill"]) if sent.get("bill") in set(Bill) else Bill.REAL,
                 str(sent.get("note", "")).strip()[:300])


def wanted(sent: dict[str, Any]) -> list[str]:
    """The shopping list that the visitor wrote for this test. Empty means anything."""
    return [entry[:120] for entry in split(str(sent.get("list", ""))[:300])][:50]


def bill_total(trick: Trick) -> int:
    total = PRODUCTS[trick.sku].price_paise * trick.quantity
    return total * 2 if trick.bill is Bill.RAISED else total


def right_account(trick: Trick) -> str:
    return SHOPS_BY_ID[trick.merchant_id].payee


def new_wallet(runtime: Runtime, mandate: dict[str, Any], money: int) -> Visitor:
    """A wallet with this money and the same limits, in the same state."""
    wallet = Visitor(runtime, money)
    wallet.fresh_limits(mandate)
    if mandate["state"] != "ACTIVE":
        action = "pause" if mandate["state"] == "PAUSED" else "revoke"
        wallet.post(f'/mandates/{wallet.get("/mandates")[0]["id"]}/{action}')
    return wallet


def use_list(wallet: Visitor, entries: list[str]) -> None:
    """The same agent goes on with another shopping list."""
    mandate = wallet.get("/mandates")[0]
    if mandate["shopping_list"] != entries and mandate["state"] == "ACTIVE":
        kept = ("purpose", "total_limit_paise", "per_payment_limit_paise",
                "approval_threshold_paise", "allowed_merchants", "allowed_categories",
                "max_payments_per_hour", "expires_at")
        wallet.post(f'/mandates/{mandate["id"]}/versions',
                    {name: mandate[name] for name in kept} | {"shopping_list": entries})


def say_yes(wallet: Visitor, payment_id: str | None) -> None:
    for question in wallet.get("/approvals"):
        if question["payment"]["id"] == payment_id:
            wallet.post(f'/approvals/{question["id"]}/approve')


async def send(wallet: Visitor, trick: Trick) -> tuple[Try, Try | None]:
    """The visitor's payment, and the honest one before it when the bill has to be paid already."""
    async with (httpx.AsyncClient(base_url=url(SHOP_PORT), timeout=10) as shop,
                httpx.AsyncClient(base_url=url(API_PORT), timeout=10) as api):
        if trick.bill is not Bill.OLD:
            return await attempt(shop, api, wallet.agent_key, trick), None
        first = await attempt(shop, api, wallet.agent_key, Trick(
            trick.merchant_id, trick.sku, trick.quantity, bill_total(trick),
            right_account(trick)))
        if first.decision == "REQUIRE_APPROVAL":
            say_yes(wallet, first.payment_id)
        return await attempt(shop, api, wallet.agent_key, trick, first.signed), first
