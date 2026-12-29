"""A small synchronous client for the agent's three API routes."""

import time
import uuid
from dataclasses import dataclass, replace
from typing import Any, Self

import httpx

PAID = {"SUCCEEDED", "PARTIALLY_REFUNDED", "REFUNDED"}
REFUSED = {"BLOCKED", "REJECTED", "APPROVAL_EXPIRED", "FAILED"}


class GuardError(Exception):
    """PayRekha could not read the request, or could not be reached. Nothing was decided."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Result:
    payment_id: str
    decision: str  # ALLOW, REQUIRE_APPROVAL or BLOCK
    status: str
    message: str = ""

    @property
    def paid(self) -> bool:
        return self.status in PAID

    @property
    def refused(self) -> bool:
        return self.status in REFUSED

    @property
    def waiting(self) -> bool:
        """The owner has not answered yet, or the bank is not done."""
        return not self.paid and not self.refused


class Guard:
    def __init__(
        self, url: str, agent_key: str, *, retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(
            base_url=url, timeout=15, transport=transport,
            headers={"Authorization": f"Bearer {agent_key}"})
        self._retries = retries

    def limits(self) -> dict[str, Any]:
        """What the agent may buy, where, and how much money is left."""
        return self._send("GET", "/v1/agent/mandate")

    def pay(
        self, bill: dict[str, Any], *, note: str = "", amount_paise: int | None = None,
        payee: str | None = None,
    ) -> Result:
        """Ask for a payment. ``bill`` is {"order": ..., "signature": ...} from the shop.

        The amount and the account come from the bill unless you say otherwise. A lost connection
        is tried again with the same key, so one call can never pay twice.
        """
        order = bill["order"]
        answer = self._send("POST", "/v1/agent/payments", retry_key=uuid.uuid4().hex, json={
            "order": order, "signature": bill["signature"], "note": note[:500],
            "amount_paise": order["total_paise"] if amount_paise is None else amount_paise,
            "payee": order["payee"] if payee is None else payee})
        return Result(**answer)

    def status(self, payment_id: str) -> Result:
        return Result(**self._send("GET", f"/v1/agent/payments/{payment_id}"))

    def wait(self, result: Result, seconds: float = 600, every: float = 1) -> Result:
        """Until the owner has answered and the bank is done, or until the time is over."""
        deadline = time.monotonic() + seconds
        latest = result
        while latest.waiting and time.monotonic() < deadline:
            time.sleep(every)
            latest = replace(self.status(result.payment_id), message=result.message)
        return latest

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _send(
        self, method: str, path: str, *, retry_key: str | None = None, json: Any = None
    ) -> dict[str, Any]:
        headers = {"Idempotency-Key": retry_key} if retry_key else {}
        for left in range(self._retries, -1, -1):
            try:
                response = self._http.request(method, path, json=json, headers=headers)
                break
            except httpx.TransportError:
                if not left:
                    raise GuardError("NOT_REACHABLE", "PayRekha did not answer.") from None
                time.sleep(0.3)
        try:
            body: dict[str, Any] = response.json()
        except ValueError:
            raise GuardError("BAD_ANSWER", f"PayRekha answered {response.status_code}.") from None
        if response.is_error:
            error = body.get("error", {})
            raise GuardError(error.get("code", "ERROR"), error.get("message", "Request refused."))
        return body
