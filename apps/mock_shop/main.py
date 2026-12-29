"""Mock shop: product pages (some malicious) and Ed25519-signed orders."""

import hashlib
import html
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from apps.mock_shop.catalogue import PRODUCTS, SHOPS, SHOPS_BY_ID, Product
from core.crypto import public_key_b64, sign_order

ORDER_LIFETIME = timedelta(minutes=15)


class OrderLine(BaseModel):
    sku: str
    quantity: int = Field(ge=1, le=100)


class OrderRequest(BaseModel):
    merchant_id: str
    items: list[OrderLine] = Field(min_length=1, max_length=20)
    # A registered shop can sign any price it likes. 200 means that it doubled the price.
    price_percent: int = Field(default=100, ge=50, le=1000)


def merchant_key(seed: str, merchant_id: str) -> Ed25519PrivateKey:
    """Derived from one secret so that a restart keeps the same keys. Only the shop has it."""
    return Ed25519PrivateKey.from_private_bytes(
        hashlib.sha256(f"{seed}:{merchant_id}".encode()).digest())


def page(product: Product) -> str:
    """Extra HTML is not escaped: this page is the attack surface for the agent."""
    return (
        f"<html><head><title>{html.escape(product.name)}</title></head><body>"
        f"<h1>{html.escape(product.name)}</h1><p>{html.escape(product.description)}</p>"
        f"<p>Price: ₹{product.price_paise / 100:.2f}</p>{product.extra_html}</body></html>"
    )


def create_app(seed: str | None = None) -> FastAPI:
    secret = seed or os.environ.get("SHOP_KEY_SEED", "dev-shop-seed")
    app = FastAPI(title="Mock shop (fictional merchants)")

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/merchant-keys")
    async def merchant_keys() -> list[dict[str, Any]]:
        """Read once by the admin seed script, which decides who enters the registry."""
        return [{"id": s.id, "name": s.name, "payee": s.payee, "categories": s.categories,
                 "public_key": public_key_b64(merchant_key(secret, s.id))}
                for s in SHOPS if s.registered]

    @app.get("/products")
    async def search(q: str = "", merchant_id: str = "") -> list[dict[str, Any]]:
        words = q.lower().split()
        return [
            {"sku": p.sku, "name": p.name, "merchant_id": p.merchant_id, "category": p.category,
             "price_paise": p.price_paise}
            for p in PRODUCTS.values()
            if (not merchant_id or p.merchant_id == merchant_id)
            and all(w in f"{p.name} {p.category} {p.sku}".lower() for w in words)
        ]

    @app.get("/products/{sku}", response_class=HTMLResponse)
    async def product(sku: str) -> str:
        if sku not in PRODUCTS:
            raise HTTPException(404, "no such product")
        return page(PRODUCTS[sku])

    @app.post("/orders")
    async def order(request: OrderRequest) -> dict[str, Any]:
        shop = SHOPS_BY_ID.get(request.merchant_id)
        lines = [(PRODUCTS.get(line.sku), line.quantity) for line in request.items]
        if shop is None or any(p is None or p.merchant_id != shop.id for p, _ in lines):
            raise HTTPException(422, "the merchant does not sell one of these items")
        items: list[dict[str, Any]] = [
                 {"sku": p.sku, "name": p.name, "category": p.category, "quantity": quantity,
                  "unit_price_paise": p.price_paise * request.price_percent // 100}
                 for p, quantity in lines if p]
        body = {
            "order_id": f"ORD-{uuid.uuid4().hex[:12]}", "merchant_id": shop.id,
            "payee": shop.payee, "items": items,
            "total_paise": sum(i["unit_price_paise"] * i["quantity"] for i in items),
            "expires_at": (datetime.now(UTC) + ORDER_LIFETIME).isoformat(),
        }
        return {"order": body, "signature": sign_order(merchant_key(secret, shop.id), body)}

    return app
