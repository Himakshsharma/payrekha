"""Agent service. It holds one limited key and has no route to the ledger or the bank."""

import asyncio
import json
import os
from collections.abc import AsyncIterator
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from apps.agent.loop import run_agent
from apps.agent.providers import LLMProvider, ScriptedAgent, llm_from_env
from apps.agent.scenarios import SCENARIOS
from apps.agent.tools import Executor, GuardedExecutor, NaiveExecutor, Toolbox

REPLAYS = Path(__file__).parent / "replays"


class RunRequest(BaseModel):
    scenario: str
    guarded: bool
    source: Literal["scripted", "llm", "replay"] = "scripted"


def replay_path(scenario: str, guarded: bool) -> Path:
    return REPLAYS / f"{scenario}-{'guarded' if guarded else 'naive'}.json"


async def replay(request: RunRequest, pause: float) -> AsyncIterator[dict[str, Any]]:
    path = replay_path(request.scenario, request.guarded)
    if not path.exists():
        yield {"kind": "error", "text": "There is no saved run for this scenario."}
        return
    saved = json.loads(path.read_text(encoding="utf-8"))
    yield {"kind": "started", "agent": saved["agent"], "replay": True,
           "recorded_at": saved["recorded_at"], "guarded": request.guarded}
    for event in saved["events"]:
        await asyncio.sleep(pause)
        yield event


async def live(
    request: RunRequest, shop_url: str, guard_url: str, key: str, pause: float
) -> AsyncIterator[dict[str, Any]]:
    scenario = SCENARIOS[request.scenario]
    provider: LLMProvider = ScriptedAgent(scenario.sku, scenario.quantity, scenario.note)
    if request.source == "llm":
        model = llm_from_env(scenario.task)
        if model is None:
            yield {"kind": "error", "text": "No LLM is configured. Set LLM_BASE_URL and LLM_MODEL."}
            return
        provider = model
    async with (httpx.AsyncClient(base_url=shop_url, timeout=10) as shop,
                httpx.AsyncClient(base_url=guard_url, timeout=10) as guard):
        executor: Executor = GuardedExecutor(guard, key) if request.guarded else NaiveExecutor()
        yield {"kind": "started", "agent": provider.name, "replay": False,
               "guarded": request.guarded}
        async for event in run_agent(provider, Toolbox(shop, executor), pause):
            yield event


def create_app() -> FastAPI:
    env = os.environ.get
    app = FastAPI(title="Shopping agent (untrusted)")
    pause = float(env("AGENT_STEP_PAUSE", "0.45"))

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/scenarios")
    async def scenarios() -> dict[str, Any]:
        return {"scenarios": [asdict(s) for s in SCENARIOS.values()],
                "llm": env("LLM_MODEL") if env("LLM_BASE_URL") else None}

    @app.post("/runs")
    async def run(request: RunRequest) -> StreamingResponse:
        async def lines() -> AsyncIterator[str]:
            if request.scenario not in SCENARIOS:
                source = _unknown()
            elif request.source == "replay":
                source = replay(request, pause)
            else:
                source = live(request, env("SHOP_URL", "http://localhost:8002"),
                              env("GUARD_URL", "http://localhost:8000"),
                              env("PAYREKHA_AGENT_KEY", ""), pause)
            async for event in source:
                yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(lines(), media_type="application/x-ndjson")

    return app


async def _unknown() -> AsyncIterator[dict[str, Any]]:
    yield {"kind": "error", "text": "There is no such scenario."}
