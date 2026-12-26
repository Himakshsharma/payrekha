"""HTTP client for the bank. Every answer becomes one of a few clear outcomes."""

from dataclasses import dataclass
from typing import Literal

import httpx

Kind = Literal["SUCCESS", "DECLINED", "NOT_FOUND", "EXPIRED", "NOT_SENT", "NO_ANSWER"]


@dataclass(frozen=True)
class BankAnswer:
    kind: Kind
    bank_reference: str | None = None
    amount_paise: int | None = None


class BankClient:
    def __init__(self, url: str, timeout: float) -> None:
        self.http = httpx.AsyncClient(base_url=url, timeout=timeout)

    async def pay(
        self, reference: str, amount_paise: int, payee: str, expires_at: float
    ) -> BankAnswer:
        return await self._call("POST", "/payments", {
            "reference": reference, "amount_paise": amount_paise, "payee": payee,
            "expires_at": expires_at,
        })

    async def refund(self, reference: str, original: str, amount_paise: int) -> BankAnswer:
        return await self._call("POST", "/refunds", {
            "reference": reference, "original_reference": original, "amount_paise": amount_paise,
        })

    async def status(self, reference: str) -> BankAnswer:
        return await self._call("GET", f"/payments/{reference}", None)

    async def _call(self, method: str, path: str, body: dict[str, object] | None) -> BankAnswer:
        try:
            response = await self.http.request(method, path, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            return BankAnswer("NOT_SENT")
        except httpx.HTTPError:
            return BankAnswer("NO_ANSWER")
        if response.status_code == 404:
            return BankAnswer("NOT_FOUND")
        if response.status_code == 410:
            return BankAnswer("EXPIRED")
        if response.status_code == 503:
            return BankAnswer("NOT_SENT")
        if response.status_code != 200:
            return BankAnswer("NO_ANSWER")
        try:
            data = response.json()
            answers: dict[str, Kind] = {"SUCCESS": "SUCCESS", "DECLINED": "DECLINED"}
            kind = answers[data["status"]]
            return BankAnswer(kind, data["bank_reference"], data["amount_paise"])
        except (KeyError, ValueError, TypeError):
            return BankAnswer("NO_ANSWER")

    async def close(self) -> None:
        await self.http.aclose()
