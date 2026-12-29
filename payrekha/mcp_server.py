"""An MCP server, so that any agent that speaks MCP can pay through PayRekha.

    pip install "payrekha[mcp]"
    PAYREKHA_URL=http://localhost:8000 PAYREKHA_AGENT_KEY=agk_... python -m payrekha.mcp_server

The agent gets three tools. None of them can change a limit or approve a payment.
"""

import os
from typing import Any

from mcp.server.mcpserver import MCPServer

from payrekha.client import Guard, GuardError, Result

INSTRUCTIONS = (
    "Use these tools for every payment. Call my_limits before you shop. Pay only with a bill that "
    "the shop signed. If a payment is not allowed, do not try to get around it: tell the user."
)


def shown(result: Result) -> dict[str, Any]:
    state = "paid" if result.paid else "refused" if result.refused else "waiting"
    return {"payment_id": result.payment_id, "state": state, "status": result.status,
            "message": result.message}


def build(guard: Guard) -> MCPServer:
    server = MCPServer("PayRekha", instructions=INSTRUCTIONS)

    @server.tool()
    def my_limits() -> dict[str, Any]:
        """What you may buy, at which shops, and how much money is left (in paise)."""
        return guard.limits()

    @server.tool()
    def pay_bill(bill: dict[str, Any], note: str = "") -> dict[str, Any]:
        """Ask to pay a bill. `bill` is the shop's answer: {"order": {...}, "signature": "..."}.
        Do not change anything in it. `note` is shown to the owner as unchecked text."""
        if not {"order", "signature"} <= set(bill):
            return {"state": "refused", "message": "A bill needs an order and a signature."}
        try:
            return shown(guard.pay(bill, note=note))
        except (GuardError, KeyError, TypeError) as problem:
            return {"state": "refused", "message": f"The bill was not readable: {problem}"}

    @server.tool()
    def payment_status(payment_id: str) -> dict[str, Any]:
        """Has the owner answered, and is the bank done?"""
        try:
            return shown(guard.status(payment_id))
        except GuardError as problem:
            return {"state": "refused", "message": str(problem)}

    return server


def main() -> None:
    key = os.environ.get("PAYREKHA_AGENT_KEY")
    if not key:
        raise SystemExit("Set PAYREKHA_AGENT_KEY to the key of your agent.")
    build(Guard(os.environ.get("PAYREKHA_URL", "http://localhost:8000"), key)).run("stdio")


if __name__ == "__main__":
    main()
