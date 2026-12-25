import json
import logging
from typing import Any, AsyncGenerator

import redis.asyncio as aioredis

from app.core.config import get_settings

logger = logging.getLogger("nexus.redis")

EVENT_CHANNEL = "nexus:events"
WINDOW_KEY_PREFIX = "nexus:window:"
COOLDOWN_KEY = "nexus:cooldown:auto_incident"


class RedisEventBus:
    """
    Production Redis layer for Nexus RCA:
      1. 15s sliding-window telemetry ring buffer per service (O(1) push/read)
      2. Distributed incident cooldown lock (SET NX EX)
      3. Real-time Pub/Sub event bus powering SSE live UI updates
    Degrades gracefully if Redis is unavailable (e.g., isolated unit tests).
    """

    def __init__(self) -> None:
        self._client: aioredis.Redis | None = None

    def _get_client(self) -> aioredis.Redis:
        if self._client is None:
            settings = get_settings()
            self._client = aioredis.from_url(
                settings.redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=5.0,
            )
        return self._client

    async def ping(self) -> bool:
        try:
            return bool(await self._get_client().ping())
        except Exception:
            return False

    async def push_metric_sample(self, service_name: str, sample: dict[str, Any], max_items: int = 30) -> None:
        try:
            client = self._get_client()
            key = f"{WINDOW_KEY_PREFIX}{service_name}"
            pipe = client.pipeline()
            pipe.rpush(key, json.dumps(sample))
            pipe.ltrim(key, -max_items, -1)
            pipe.expire(key, 3600)
            await pipe.execute()
        except Exception as exc:
            logger.debug("Redis push_metric_sample skipped: %s", exc)

    async def get_recent_window(self, service_name: str, limit: int = 24) -> list[dict[str, Any]]:
        try:
            client = self._get_client()
            key = f"{WINDOW_KEY_PREFIX}{service_name}"
            raw_items = await client.lrange(key, -limit, -1)
            return [json.loads(x) for x in raw_items]
        except Exception:
            return []

    async def acquire_incident_cooldown(self, ttl_seconds: int = 90) -> bool:
        """Atomic distributed lock preventing duplicate auto-incident storms."""
        try:
            client = self._get_client()
            acquired = await client.set(COOLDOWN_KEY, "1", nx=True, ex=ttl_seconds)
            return bool(acquired)
        except Exception:
            # If Redis is unreachable, allow caller to fall back to DB cooldown check
            return True

    async def publish_event(self, event_type: str, payload: dict[str, Any]) -> None:
        try:
            client = self._get_client()
            msg = json.dumps({"type": event_type, "payload": payload})
            await client.publish(EVENT_CHANNEL, msg)
        except Exception as exc:
            logger.debug("Redis publish_event skipped: %s", exc)

    async def subscribe_events(self) -> AsyncGenerator[dict[str, Any], None]:
        client = self._get_client()
        pubsub = client.pubsub()
        await pubsub.subscribe(EVENT_CHANNEL)
        try:
            async for message in pubsub.listen():
                if message.get("type") == "message":
                    try:
                        yield json.loads(message["data"])
                    except Exception:
                        continue
        finally:
            try:
                await pubsub.unsubscribe(EVENT_CHANNEL)
                await pubsub.close()
            except Exception:
                pass


_redis_bus = RedisEventBus()


def get_redis_bus() -> RedisEventBus:
    return _redis_bus
