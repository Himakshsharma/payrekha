"""Demo and attack lab endpoints, plus the live event stream."""

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import AsyncIterator, Coroutine
from typing import Any

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from redis.exceptions import RedisError
from sqlalchemy import insert, select, text, update

from apps.api.deps import AppState, Operator, SignedIn, State, parse_id
from apps.api.schemas import BankModeBody, DemoRunBody, FundsBody, Json
from core.errors import AppError, not_found
from core.events import channel
from core.ledger import service as ledger
from core.models import AttackResult, AttackRun

log = logging.getLogger("api.demo")
router = APIRouter(prefix="/v1", tags=["demo"])
_tasks: set[asyncio.Task[None]] = set()


def background(work: Coroutine[Any, Any, None]) -> None:
    task = asyncio.create_task(work)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def upstream(url: str, path: str, **options: Any) -> httpx.Response:
    try:
        async with httpx.AsyncClient(base_url=url, timeout=10) as client:
            response = await client.request(options.pop("method", "GET"), path, **options)
            response.raise_for_status()
            return response
    except httpx.HTTPError:
        raise AppError(503, "SERVICE_DOWN", "A demo service is not answering. Try again.") from None


@router.get("/demo/scenarios")
async def scenarios(_: SignedIn, state: AppState) -> Any:
    return (await upstream(state.settings.agent_url, "/scenarios")).json()


async def _relay(state: State, user_id: uuid.UUID, run_id: str, body: DemoRunBody) -> None:
    """Pass the agent's own steps to the browser. The agent gets no route to do this itself."""

    async def send(event: Json) -> None:
        await state.events.publish(user_id, "agent_step", {"run_id": run_id} | event)

    try:
        async with (
            httpx.AsyncClient(base_url=state.settings.agent_url, timeout=180) as client,
            client.stream("POST", "/runs", json=body.model_dump()) as response,
        ):
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line:
                    await send(json.loads(line))
    except (httpx.HTTPError, ValueError):
        log.exception("agent run failed")
        await send({"kind": "error", "text": "The agent stopped unexpectedly. Start it again."})


@router.post("/demo/runs", status_code=202)
async def start_run(body: DemoRunBody, user: Operator, state: AppState) -> Json:
    run_id = str(uuid.uuid4())
    background(_relay(state, user.id, run_id, body))
    return {"run_id": run_id}


@router.post("/demo/funds")
async def add_funds(body: FundsBody, user: Operator, state: AppState) -> Json:
    if not state.settings.demo_controls:
        raise not_found("Page")

    async def work(session: Any) -> int:
        await ledger.open_accounts(session, user.id)
        await ledger.post(session, "FUNDS_ADDED", user.id, body.amount_paise, memo="Demo funds")
        return await ledger.wallet_balance(session, user.id)

    return {"wallet_paise": await state.db.tx(work)}


@router.post("/demo/bank-mode")
async def bank_mode(body: BankModeBody, _: Operator, state: AppState) -> Any:
    if not state.settings.demo_controls:
        raise not_found("Page")
    return (await upstream(state.settings.bank_url, "/_control/mode", method="POST",
                           json=body.model_dump())).json()


@router.get("/demo/bank-statement")
async def bank_statement(_: Operator, state: AppState, plant_errors: bool = False) -> Response:
    """Stands in for the file a real bank would deliver."""
    found = await upstream(state.settings.bank_url, "/statement.csv",
                           params={"plant_errors": plant_errors})
    return Response(found.content, media_type="text/csv")


# Attack lab -----------------------------------------------------------------

async def _run_lab(app: Any, state: State, user_id: uuid.UUID, run_id: uuid.UUID) -> None:
    from attacks.runner import run_guard_benchmark

    async def progress(done: int, total: int, result: Json) -> None:
        async with state.db.sessions() as session, session.begin():
            await session.execute(
                update(AttackRun).where(AttackRun.id == run_id).values(done=done, total=total))
            await session.execute(insert(AttackResult).values(
                run_id=run_id, case_id=result["id"], result=result))
        await state.events.publish(user_id, "attack_progress",
                                   {"run_id": str(run_id), "done": done, "total": total})

    status, summary = "FAILED", None
    try:
        report = await run_guard_benchmark(app, state.db, progress)
        status, summary = "DONE", report["summary"]
    except Exception:
        log.exception("attack run failed")
    async with state.db.sessions() as session, session.begin():
        await session.execute(update(AttackRun).where(AttackRun.id == run_id)
                              .values(status=status, summary=summary))
    await state.events.publish(user_id, "attack_done", {"run_id": str(run_id)})


@router.post("/attack-runs", status_code=202)
async def start_attack_run(user: Operator, request: Request, state: AppState) -> Json:
    async with state.db.sessions() as session, session.begin():
        busy = await session.scalar(select(AttackRun.id).where(
            AttackRun.status == "RUNNING",
            AttackRun.created_at > text("now() - interval '5 minutes'")).limit(1))
        if busy:
            raise AppError(409, "ALREADY_RUNNING", "A run is already in progress.")
        run = AttackRun(id=uuid.uuid4(), status="RUNNING", done=0, total=0)
        session.add(run)
    background(_run_lab(request.app, state, user.id, run.id))
    return {"id": str(run.id)}


async def _attack_run(state: State, run: AttackRun | None) -> Json:
    if run is None:
        raise not_found("Attack run")
    async with state.db.sessions() as session:
        rows: Any = await session.scalars(select(AttackResult.result).where(
            AttackResult.run_id == run.id).order_by(AttackResult.id))
        return {"id": str(run.id), "status": run.status, "done": run.done, "total": run.total,
                "summary": run.summary, "created_at": run.created_at.isoformat(),
                "results": list(rows)}


@router.get("/attack-runs/latest")
async def latest_attack_run(_: SignedIn, state: AppState) -> Json | None:
    async with state.db.sessions() as session:
        run = await session.scalar(
            select(AttackRun).order_by(AttackRun.created_at.desc()).limit(1))
    return await _attack_run(state, run) if run else None


@router.get("/attack-runs/{run_id}")
async def get_attack_run(run_id: str, _: SignedIn, state: AppState) -> Json:
    async with state.db.sessions() as session:
        run = await session.get(AttackRun, parse_id(run_id))
    return await _attack_run(state, run)


# Live events ------------------------------------------------------------------

@router.get("/events")
async def events(request: Request, user: SignedIn, state: AppState) -> StreamingResponse:
    async def stream() -> AsyncIterator[str]:
        pubsub = state.redis.pubsub()
        try:
            await pubsub.subscribe(channel(user.id))
            yield "retry: 2000\nevent: ready\ndata: {}\n\n"
            quiet = 0
            while not await request.is_disconnected():
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1)
                if message:
                    quiet = 0
                    yield f"data: {message['data'].decode()}\n\n"
                elif (quiet := quiet + 1) >= 15:
                    quiet = 0
                    yield ": still here\n\n"
        except (RedisError, OSError):
            log.warning("live updates are down")
        finally:
            with contextlib.suppress(Exception):
                await pubsub.aclose()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
