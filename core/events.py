"""Live updates through Redis. Best effort: losing one never affects money."""

import json
import logging
import uuid
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import RedisError

from core.models import Payment

log = logging.getLogger(__name__)


def channel(user_id: uuid.UUID) -> str:
    return f"events:{user_id}"


class Events:
    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    async def publish(self, user_id: uuid.UUID, kind: str, data: dict[str, Any]) -> None:
        try:
            await self.redis.publish(channel(user_id), json.dumps({"type": kind, "data": data}))
        except (RedisError, OSError):
            log.warning("live update dropped", extra={"kind": kind})

    async def payment(self, payment: Payment) -> None:
        await self.publish(payment.user_id, "payment",
                           {"id": str(payment.id), "status": payment.status})
