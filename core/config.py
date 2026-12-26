"""Runtime settings, read once from environment variables."""

import os
from dataclasses import dataclass
from functools import lru_cache


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    bank_url: str
    shop_url: str
    agent_url: str
    bank_webhook_secret: str
    demo_controls: bool
    secure_cookies: bool
    approval_ttl_seconds: int
    bank_timeout_seconds: float
    bank_request_ttl_seconds: int
    agent_rate_limit_per_minute: int
    login_rate_limit_per_minute: int
    risk_model_path: str


@lru_cache
def get_settings() -> Settings:
    env = os.environ.get
    return Settings(
        database_url=env(
            "DATABASE_URL",
            "postgresql+asyncpg://payrekha_app:payrekha_app@localhost:5432/payrekha",
        ),
        redis_url=env("REDIS_URL", "redis://localhost:6379/0"),
        bank_url=env("BANK_URL", "http://localhost:8003"),
        shop_url=env("SHOP_URL", "http://localhost:8002"),
        agent_url=env("AGENT_URL", "http://localhost:8001"),
        bank_webhook_secret=env("BANK_WEBHOOK_SECRET", "dev-webhook-secret"),
        demo_controls=_bool("DEMO_CONTROLS", True),
        secure_cookies=_bool("SECURE_COOKIES", False),
        approval_ttl_seconds=int(env("APPROVAL_TTL_SECONDS", "600")),
        bank_timeout_seconds=float(env("BANK_TIMEOUT_SECONDS", "2")),
        bank_request_ttl_seconds=int(env("BANK_REQUEST_TTL_SECONDS", "15")),
        agent_rate_limit_per_minute=int(env("AGENT_RATE_LIMIT_PER_MINUTE", "120")),
        login_rate_limit_per_minute=int(env("LOGIN_RATE_LIMIT_PER_MINUTE", "20")),
        risk_model_path=env("RISK_MODEL_PATH", "ml/artifacts/model.json"),
    )
