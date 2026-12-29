"""The usual price of an item at a shop, from what customers of PayRekha paid there."""

from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession

from core.models import PriceSeen

# The middle of the last 20, so one odd price changes little.
USUAL = text("""
    SELECT sku, percentile_disc(0.5) WITHIN GROUP (ORDER BY unit_price_paise) AS price
    FROM unnest(CAST(:skus AS text[])) AS wanted(item)
    CROSS JOIN LATERAL (SELECT sku, unit_price_paise FROM prices_seen
                        WHERE merchant_id = :merchant AND sku = wanted.item
                        ORDER BY id DESC LIMIT 20) AS latest
    GROUP BY sku""")


async def usual(session: AsyncSession, merchant_id: str, skus: Iterable[str]) -> dict[str, int]:
    rows = await session.execute(USUAL, {"merchant": merchant_id, "skus": sorted(set(skus))})
    return {row.sku: row.price for row in rows}


async def remember(session: AsyncSession, merchant_id: str, prices: Mapping[str, int]) -> None:
    rows: list[dict[str, Any]] = [
        {"merchant_id": merchant_id, "sku": sku, "unit_price_paise": price}
        for sku, price in prices.items()]
    if rows:
        await session.execute(insert(PriceSeen), rows)


async def remember_list(session: AsyncSession, products: Iterable[dict[str, Any]]) -> None:
    """A registered shop starts with its price list, unless it already has a history."""
    shops: dict[str, dict[str, int]] = {}
    for product in products:
        shops.setdefault(product["merchant_id"], {})[product["sku"]] = product["price_paise"]
    known = set(await session.scalars(text("SELECT id FROM merchants WHERE NOT is_lab")))
    for merchant_id, prices in shops.items():
        if merchant_id in known and not await usual(session, merchant_id, prices):
            await remember(session, merchant_id, prices)
