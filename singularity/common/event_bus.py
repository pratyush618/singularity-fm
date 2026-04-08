"""Inter-service event bus with optional Redis pub/sub for cross-process delivery."""

import asyncio
import json
import uuid
from contextlib import suppress
from typing import Any, Callable

from singularity.common.logger import log as logger

_CHANNEL_PREFIX = "singularity:events:"


class EventBus:
    """Publish/subscribe event bus.

    Local dispatch is always available. When Redis is configured,
    events are also published to Redis pub/sub for cross-process delivery.

    Usage::

        bus = EventBus()
        bus.subscribe("orders.created", handler)
        await bus.publish("orders.created", {"id": 1})
    """

    def __init__(self):
        self._subscribers: dict[str, list[Callable]] = {}
        self._redis = None
        self._pubsub = None
        self._listener_task: asyncio.Task | None = None
        self._instance_id = uuid.uuid4().hex[:8]

    def subscribe(self, event: str, handler: Callable) -> None:
        """Register a handler for an event type."""
        self._subscribers.setdefault(event, []).append(handler)

    async def publish(self, event: str, data: Any) -> None:
        """Publish an event locally and to Redis (if connected)."""
        # Local dispatch (same process)
        await self._dispatch(event, data)

        # Redis publish (cross-process)
        if self._redis:
            try:
                payload = json.dumps({"sender": self._instance_id, "event": event, "data": data}, default=str)
                await self._redis.publish(f"{_CHANNEL_PREFIX}{event}", payload)
            except Exception as e:
                logger.warning(f"EventBus: Redis publish failed for {event}: {e}")

    async def start(self) -> None:
        """Connect to Redis and start listening for events."""
        try:
            import redis.asyncio as aioredis

            from singularity.config import get_settings

            url = get_settings().celery_broker_url
            if not url:
                return

            self._redis = aioredis.from_url(url, decode_responses=True)
            self._pubsub = self._redis.pubsub()
            await self._pubsub.psubscribe(f"{_CHANNEL_PREFIX}*")
            self._listener_task = asyncio.create_task(self._listen())
            logger.info("EventBus: Redis listener started")
        except ImportError:
            logger.info("EventBus: redis package not available, running local-only")
        except Exception as e:
            logger.warning(f"EventBus: Failed to connect to Redis: {e}")

    async def stop(self) -> None:
        """Stop the listener and close Redis."""
        if self._listener_task:
            self._listener_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._listener_task
        if self._pubsub:
            await self._pubsub.unsubscribe()
            await self._pubsub.aclose()
        if self._redis:
            await self._redis.aclose()
        logger.info("EventBus: Stopped")

    async def _listen(self) -> None:
        """Listen for Redis pub/sub messages and dispatch to local handlers."""
        if self._pubsub is None:
            return
        while True:
            try:
                message = await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message is None:
                    await asyncio.sleep(0.01)
                    continue

                raw = message.get("data")
                if not isinstance(raw, str):
                    continue

                payload = json.loads(raw)
                # Skip events we published ourselves
                if payload.get("sender") == self._instance_id:
                    continue

                event = payload.get("event", "")
                data = payload.get("data")
                await self._dispatch(event, data)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"EventBus: Listener error: {e}")
                await asyncio.sleep(1)

    async def _dispatch(self, event: str, data: Any) -> None:
        """Dispatch an event to all local subscribers."""
        handlers = self._subscribers.get(event, [])
        for handler in handlers:
            try:
                result = handler(data)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as e:
                logger.error(f"EventBus: Handler failed for {event}: {e}")
