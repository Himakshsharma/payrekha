"""What does each newer protection add? Switch one off, run every attack again and count.

Run: python -m attacks.ablation
"""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from attacks.runner import run_guard_benchmark

RESULTS = Path(__file__).parent / "results" / "ablation.json"
NEVER = 10**9
OFF: dict[str, tuple[str, Any]] = {
    "shopping_list": ("core.policy.engine.unwanted", lambda *_: []),
    "price_check": ("core.policy.engine.PRICE_ROOM_PERCENT", NEVER),
    "automatic_pause": ("core.payments.service.PAUSE_AFTER", NEVER),
}


async def main() -> None:
    from apps.api.main import create_app

    app = create_app()
    db = app.state.payrekha.db

    async def succeeded() -> list[str]:
        report = await run_guard_benchmark(app, db)
        return [r["id"] for r in report["results"] if r["outcome"] == "SUCCEEDED"]

    everything = await succeeded()
    report: dict[str, Any] = {"ran_at": datetime.now(UTC).isoformat(),
                              "all_protections_on": everything, "gets_through_without": {}}
    for name, (target, replacement) in OFF.items():
        with patch(target, replacement):
            report["gets_through_without"][name] = sorted(set(await succeeded()) - set(everything))
    RESULTS.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
