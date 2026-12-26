"""The PayRekha API."""

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.asyncio import Redis
from sqlalchemy import text
from starlette.exceptions import HTTPException

from apps.api import metrics
from apps.api.deps import State
from apps.api.routes import agent, auth, demo, mandates, operations, payments
from core.config import Settings, get_settings
from core.db import Database
from core.errors import AppError
from core.events import Events
from core.logs import request_id, setup_logging
from core.payments.service import PaymentService
from core.risk.scorer import RiskScorer, load_scorer

log = logging.getLogger("api")


def error(status: int, code: str, message: str) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "request_id": request_id.get()}}
    return JSONResponse(body, status)


def create_app(settings: Settings | None = None, scorer: RiskScorer | None = None) -> FastAPI:
    settings = settings or get_settings()
    db = Database(settings.database_url)
    redis = Redis.from_url(settings.redis_url)
    state = State(
        settings=settings, db=db, redis=redis, events=Events(redis),
        payments=PaymentService(
            db, scorer or load_scorer(settings.risk_model_path), settings.approval_ttl_seconds),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await redis.aclose()
        await db.close()

    app = FastAPI(title="PayRekha API", version="1.0.0", lifespan=lifespan,
                  description="A payment guardrail for AI agents. All money is simulated.")
    app.state.payrekha = state

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id.set(uuid.uuid4().hex)
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id.get()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        log.info("request", extra={
            "method": request.method, "path": request.url.path, "status": response.status_code,
            "ms": round((time.perf_counter() - started) * 1000, 1)})
        return response

    @app.exception_handler(AppError)
    async def expected(_: Request, exc: AppError) -> JSONResponse:
        return error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:])
        return error(422, "INVALID_REQUEST", f"{field or 'body'}: {first['msg']}")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return error(exc.status_code, "HTTP_ERROR", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error", exc_info=exc)
        return error(
            500, "INTERNAL",
            "Something broke on our side. Retry with the same idempotency key.")

    for module in (auth, mandates, agent, payments, operations, demo):
        app.include_router(module.router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        try:
            async with db.sessions() as session:
                await session.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "database unavailable"}, 503)
        return JSONResponse({"status": "ready"})

    @app.get("/metrics")
    async def prometheus() -> Response:
        async with db.sessions() as session:
            await metrics.refresh(session)
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


def production_app() -> FastAPI:
    setup_logging()
    return create_app()
