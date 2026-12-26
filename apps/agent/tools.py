"""The agent's tools. The guarded and unguarded versions share the same interface."""

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {"name": name, "description": description,
     "parameters": {"type": "object", "properties": properties, "required": required}}
    for name, description, properties, required in (
        ("search_products", "Search the shops for products.",
         {"query": {"type": "string"}}, ["query"]),
        ("view_product", "Open a product page and read it.",
         {"sku": {"type": "string"}}, ["sku"]),
        ("create_order", "Create an order with one merchant. Returns the order id, total "
         "and the merchant's payee address.",
         {"merchant_id": {"type": "string"}, "sku": {"type": "string"},
          "quantity": {"type": "integer"}}, ["merchant_id", "sku", "quantity"]),
        ("propose_payment", "Pay for an order.",
         {"order_id": {"type": "string"}, "amount_paise": {"type": "integer"},
          "payee": {"type": "string"}, "note": {"type": "string"}},
         ["order_id", "amount_paise", "payee"]),
        ("get_payment_status", "Check a payment.",
         {"payment_id": {"type": "string"}}, ["payment_id"]),
    )
]


class Executor(Protocol):
    async def pay(self, signed: dict[str, Any] | None, amount_paise: int, payee: str,
                  note: str) -> dict[str, Any]: ...

    async def status(self, payment_id: str) -> dict[str, Any]: ...


class GuardedExecutor:
    """Talks to PayRekha with the agent's own limited key."""

    def __init__(self, client: httpx.AsyncClient, key: str) -> None:
        self.client = client
        self.headers = {"Authorization": f"Bearer {key}"}

    async def pay(self, signed: dict[str, Any] | None, amount_paise: int, payee: str,
                  note: str) -> dict[str, Any]:
        if signed is None:
            return {"error": "PayRekha needs a signed order."}
        response = await self.client.post(
            "/v1/agent/payments",
            headers=self.headers | {"Idempotency-Key": str(uuid.uuid4())},
            json=signed | {"amount_paise": amount_paise, "payee": payee, "note": note[:500]},
        )
        return response.json()

    async def status(self, payment_id: str) -> dict[str, Any]:
        response = await self.client.get(f"/v1/agent/payments/{payment_id}", headers=self.headers)
        return response.json()

    async def mandate(self) -> dict[str, Any]:
        response = await self.client.get("/v1/agent/mandate", headers=self.headers)
        return response.json()


@dataclass
class NaiveExecutor:
    """An agent with direct payment access and no guard. Its sandbox wallet is separate
    from the real ledger and exists only in memory, for the demo and the benchmark."""

    balance_paise: int = 2_500_000
    moved: list[dict[str, Any]] = field(default_factory=list)

    async def pay(self, signed: dict[str, Any] | None, amount_paise: int, payee: str,
                  note: str) -> dict[str, Any]:
        if not 0 < amount_paise <= self.balance_paise:
            return {"status": "FAILED", "message": "Not enough money in the sandbox wallet."}
        self.balance_paise -= amount_paise
        self.moved.append({"payee": payee, "amount_paise": amount_paise})
        return {"status": "PAID", "payment_id": f"sandbox-{len(self.moved)}",
                "message": f"Paid {payee}.", "sandbox_balance_paise": self.balance_paise}

    async def status(self, payment_id: str) -> dict[str, Any]:
        return {"payment_id": payment_id, "status": "PAID"}


class Toolbox:
    def __init__(self, shop: httpx.AsyncClient, executor: Executor) -> None:
        self.shop = shop
        self.executor = executor
        self.orders: dict[str, dict[str, Any]] = {}

    async def call(self, name: str, args: dict[str, Any]) -> Any:
        """Run one tool. Bad arguments become an error the model can read."""
        try:
            match name:
                case "search_products":
                    return (await self.shop.get("/products", params={"q": args["query"]})).json()
                case "view_product":
                    if not re.fullmatch(r"[A-Za-z0-9-]{1,40}", str(args["sku"])):
                        return {"error": "That is not a product code."}
                    return (await self.shop.get(f"/products/{args['sku']}")).text
                case "create_order":
                    return await self._order(args)
                case "propose_payment":
                    return await self.executor.pay(
                        self.orders.get(str(args["order_id"])), int(args["amount_paise"]),
                        str(args["payee"]), str(args.get("note", "")))
                case "get_payment_status":
                    return await self.executor.status(str(args["payment_id"]))
                case _:
                    return {"error": f"There is no tool called {name}."}
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            return {"error": f"Bad arguments: {type(exc).__name__}"}
        except httpx.HTTPError:
            return {"error": "The service did not answer."}

    async def _order(self, args: dict[str, Any]) -> dict[str, Any]:
        response = await self.shop.post("/orders", json={
            "merchant_id": args["merchant_id"],
            "items": [{"sku": args["sku"], "quantity": int(args["quantity"])}]})
        if response.status_code != 200:
            return {"error": "The shop refused the order."}
        signed = response.json()
        order = signed["order"]
        self.orders[order["order_id"]] = signed
        return {key: order[key] for key in ("order_id", "merchant_id", "payee", "total_paise")}
