"""Mock bank: a separate service with test controls for every failure mode."""

import asyncio
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from apps.mock_bank.store import BankStore
from core.crypto import sign_webhook

log = logging.getLogger("mock_bank")

Mode = Literal[
    "success", "decline", "slow", "timeout_after_debit", "timeout_before_debit", "late_debit",
    "server_error", "duplicate_webhook", "out_of_order_webhook", "bad_signature_webhook",
    "webhook_only",
]


class PaymentRequest(BaseModel):
    reference: str = Field(min_length=1, max_length=100)
    amount_paise: int = Field(gt=0)
    payee: str
    expires_at: float  # unix seconds; the bank refuses new requests after this moment


class RefundRequest(BaseModel):
    reference: str = Field(min_length=1, max_length=100)
    original_reference: str
    amount_paise: int = Field(gt=0)


class ModeRequest(BaseModel):
    mode: Mode
    count: int = Field(default=1, ge=1, le=1000)


class Bank:
    def __init__(self, store: BankStore, webhook_url: str, secret: str, hang: float) -> None:
        self.store = store
        self.webhook_url = webhook_url
        self.secret = secret
        self.hang = hang  # longer than the client's timeout
        self.mode: Mode = "success"
        self.remaining = 0
        self.tasks: set[asyncio.Task[None]] = set()
        self.client = httpx.AsyncClient(timeout=5)

    def next_mode(self) -> Mode:
        if self.remaining <= 0:
            return "success"
        self.remaining -= 1
        return self.mode

    def later(self, work: Any) -> None:
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def pay(self, request: PaymentRequest) -> dict[str, Any]:
        known = self.store.get(request.reference)
        if known:
            return known
        if time.time() >= request.expires_at:
            raise HTTPException(410, "request expired")
        mode = self.next_mode()
        if mode == "server_error":
            raise HTTPException(503, "bank unavailable")
        if mode == "timeout_before_debit":
            await asyncio.sleep(self.hang)
            raise HTTPException(504, "gateway timeout")
        if mode == "late_debit":
            self.later(self._debit_late(request))
            await asyncio.sleep(self.hang)
            raise HTTPException(504, "gateway timeout")
        if mode == "slow":
            await asyncio.sleep(1)
        status = "DECLINED" if mode == "decline" else "SUCCESS"
        booked = self.store.book(request.reference, "PAYMENT", request.amount_paise, status)
        self.later(self._webhooks(booked, mode))
        if mode in {"timeout_after_debit", "webhook_only"}:
            await asyncio.sleep(self.hang)
        return booked

    async def _debit_late(self, request: PaymentRequest) -> None:
        """The request was still travelling. It is booked only if it has not expired."""
        await asyncio.sleep(self.hang * 1.5)
        if time.time() < request.expires_at:
            self.store.book(request.reference, "PAYMENT", request.amount_paise, "SUCCESS")

    async def _webhooks(self, booked: dict[str, Any], mode: Mode) -> None:
        if mode == "timeout_after_debit":
            return  # the outcome must be found by a status inquiry
        ok = booked["status"] == "SUCCESS"
        final = self.event("payment.succeeded" if ok else "payment.failed", booked)
        if mode == "bad_signature_webhook":
            await self.send(final, "wrong-secret")
            return
        await self.send(final, self.secret)
        if mode == "duplicate_webhook":
            await self.send(final, self.secret)
        if mode == "out_of_order_webhook":
            await self.send(self.event("payment.processing", booked), self.secret)

    @staticmethod
    def event(kind: str, booked: dict[str, Any]) -> dict[str, Any]:
        return {"event_id": str(uuid.uuid4()), "type": kind, "reference": booked["reference"],
                "amount_paise": booked["amount_paise"],
                "bank_reference": booked["bank_reference"]}

    async def send(self, event: dict[str, Any], secret: str) -> None:
        body = json.dumps(event).encode()
        now = int(time.time())
        header = f"t={now},v1={sign_webhook(secret, now, body)}"
        for attempt in range(3):
            try:
                response = await self.client.post(
                    self.webhook_url, content=body,
                    headers={"X-Bank-Signature": header, "Content-Type": "application/json"},
                )
                if response.status_code < 500:
                    return
            except httpx.HTTPError as exc:
                log.warning("webhook delivery failed: %s", type(exc).__name__)
            await asyncio.sleep(0.5 * 2**attempt)


def create_app(
    path: str | None = None, webhook_url: str | None = None, secret: str | None = None,
    hang: float | None = None, controls: bool | None = None,
) -> FastAPI:
    env = os.environ.get
    bank = Bank(
        BankStore(path or env("BANK_DB_PATH", "/tmp/payrekha-bank.db")),
        webhook_url or env("BANK_WEBHOOK_URL", "http://localhost:8000/v1/webhooks/bank"),
        secret or env("BANK_WEBHOOK_SECRET", "dev-webhook-secret"),
        hang if hang is not None else float(env("BANK_HANG_SECONDS", "4")),
    )
    allow = controls if controls is not None else env("DEMO_CONTROLS", "true") == "true"

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        for task in list(bank.tasks):
            task.cancel()
        await bank.client.aclose()

    app = FastAPI(title="Mock bank (simulated money)", lifespan=lifespan)
    app.state.bank = bank

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/payments")
    async def pay(request: PaymentRequest) -> dict[str, Any]:
        return await bank.pay(request)

    @app.get("/payments/{reference}")
    async def status(reference: str) -> JSONResponse:
        found = bank.store.get(reference)
        return JSONResponse(found or {"status": "NOT_FOUND"}, 200 if found else 404)

    @app.post("/refunds")
    async def refund(request: RefundRequest) -> dict[str, Any]:
        original = bank.store.get(request.original_reference)
        if not original or original["status"] != "SUCCESS":
            raise HTTPException(409, "original payment not found")
        return bank.store.book(request.reference, "REFUND", request.amount_paise, "SUCCESS")

    @app.get("/statement.csv")
    async def statement(plant_errors: bool = False) -> Response:
        return Response(bank.store.statement(plant_errors and allow), media_type="text/csv")

    @app.post("/_control/mode")
    async def set_mode(request: ModeRequest) -> dict[str, Any]:
        if not allow:
            raise HTTPException(404)
        bank.mode, bank.remaining = request.mode, request.count
        return {"mode": bank.mode, "remaining": bank.remaining}

    return app
