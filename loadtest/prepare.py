"""Create load-test agents and pre-signed proposals. Writes loadtest/data.json.

Signing happens here, not in k6, so that the test measures the API and nothing else.
"""

import argparse
import asyncio
import json
from pathlib import Path

from attacks.cases import Case
from attacks.runner import Lab
from core.config import get_settings
from core.db import Database


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agents", type=int, default=50)
    parser.add_argument("--orders", type=int, default=100, help="orders for each agent")
    options = parser.parse_args()
    db = Database(get_settings().database_url)
    lab = Lab(db)
    await lab.register()
    terms = {"total": 50_000, "per_payment": 50_000, "threshold": 50_000, "per_hour": 1000}
    agents = []
    for number in range(options.agents):
        case = Case(id=f"LOAD-{number}", title="load", language="en", expect="ANY",
                    attempts=[{"amount": 25}], mandate=terms)
        key, _ = await lab.prepare(case)
        bodies = []
        for _ in range(options.orders):
            signed = lab.order({"amount": 25})
            bodies.append(signed | {"amount_paise": 2500, "note": "",
                                    "payee": signed["order"]["payee"]})
        agents.append({"key": key, "bodies": bodies})
    path = Path(__file__).parent / "data.json"
    path.write_text(json.dumps(agents), encoding="utf-8")
    print(f"{options.agents} agents with {options.orders} orders each saved to {path}")
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
