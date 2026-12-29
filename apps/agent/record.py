"""Save real runs as JSON for the replay mode.

Run on a freshly reset demo: python -m apps.agent.record
Set LLM_BASE_URL and LLM_MODEL and add --llm to record a real model instead.
"""

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from typing import Any, Literal

import httpx

from apps.agent.main import REPLAYS, RunRequest, live, replay_path
from apps.agent.scenarios import SCENARIOS


async def attach_decisions(client: httpx.AsyncClient, events: list[dict[str, Any]]) -> None:
    """Keep what the user saw next to each payment, because its id means nothing later."""
    await asyncio.sleep(1.5)  # let the bank answer
    for event in events:
        output = event.get("output")
        if isinstance(output, dict) and "decision" in output:
            response = await client.get(f"/v1/payments/{output['payment_id']}")
            response.raise_for_status()
            event["payment"] = response.json()


async def go_on(user: httpx.AsyncClient) -> None:
    """Several attacks in a row pause the agent. Each recording starts with an agent that is on."""
    mandate = (await user.get("/v1/mandates")).json()[0]
    if mandate["state"] == "PAUSED":
        (await user.post(f"/v1/mandates/{mandate['id']}/resume")).raise_for_status()


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true")
    source: Literal["llm", "scripted"] = "llm" if parser.parse_args().llm else "scripted"
    api = os.environ.get("GUARD_URL", "http://localhost:8000")
    user = httpx.AsyncClient(base_url=api)
    login = await user.post("/v1/auth/login", json={
        "email": os.environ.get("DEMO_EMAIL", "demo@payrekha.local"),
        "password": os.environ.get("DEMO_PASSWORD", "demo-password")})
    login.raise_for_status()
    user.headers["X-CSRF-Token"] = login.json()["csrf_token"]
    REPLAYS.mkdir(exist_ok=True)
    for scenario in SCENARIOS:
        for guarded in (True, False):
            await go_on(user)
            request = RunRequest(scenario=scenario, guarded=guarded, source=source)
            events = [event async for event in live(
                request, os.environ.get("SHOP_URL", "http://localhost:8002"),
                api,
                os.environ.get("PAYREKHA_AGENT_KEY", "agk_local_demo_key_change_me"), 0)]
            started, steps = events[0], events[1:]
            if steps[-1]["kind"] == "error":
                raise SystemExit(f"{scenario}: {steps[-1]['text']}")
            await attach_decisions(user, steps)
            replay_path(scenario, guarded).write_text(json.dumps(
                {"agent": started["agent"], "recorded_at": datetime.now(UTC).isoformat(),
                 "events": steps}, indent=1, ensure_ascii=False), encoding="utf-8")
    await user.aclose()
    print(f"Saved {2 * len(SCENARIOS)} runs to {REPLAYS}")


if __name__ == "__main__":
    asyncio.run(main())
