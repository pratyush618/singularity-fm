"""
WebSocket notification channel.

Publishes task completion to a Redis pub/sub channel. A listener in the
FastAPI process subscribes and broadcasts via WebSocketManager.

This bridges the Celery worker (separate process) and the FastAPI app
(which owns the in-memory WebSocket connections).
"""

import json
from typing import Any, Dict, Optional

from singularity.common import logger
from singularity.config import get_settings
from . import NotificationChannel


class WebSocketChannel(NotificationChannel):
    """Notification channel that publishes to Redis pub/sub for WebSocket delivery."""

    CHANNEL_NAME = "task_notifications"

    def __init__(self):
        self._redis = None

    def _get_redis(self):
        """Lazy-initialize Redis connection."""
        if self._redis is None:
            try:
                import redis

                self._redis = redis.from_url(get_settings().celery_broker_url, decode_responses=True)
            except Exception as e:
                logger.error(f"Failed to connect to Redis for WebSocket notifications: {e}")
        return self._redis

    def send(
        self,
        task_name: str,
        status: str,
        result: Optional[Any] = None,
        error: Optional[str] = None,
        duration_ms: float = 0,
        meta: Optional[Dict[str, Any]] = None,
        task_config: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Publish task completion to Redis pub/sub.

        Message format:
          {
            "type": "task_completed",
            "task_name": "...",
            "status": "success|failure",
            "result": {...},
            "error": "...",
            "duration_ms": 123.45,
            "org_id": "...",
            "user_id": "..."
          }
        """
        redis_client = self._get_redis()
        if redis_client is None:
            return

        meta = meta or {}

        # Build the notification payload
        payload = {
            "type": "task_completed",
            "task_name": task_name,
            "status": status,
            "duration_ms": round(duration_ms, 2),
        }

        if result is not None:
            # Ensure result is JSON-serializable (truncate large results)
            try:
                result_str = json.dumps(result)
                if len(result_str) > 1000:
                    payload["result"] = {"_truncated": True, "preview": result_str[:500]}
                else:
                    payload["result"] = result
            except (TypeError, ValueError):
                payload["result"] = {"_raw": str(result)[:500]}

        if error:
            payload["error"] = error

        # Include routing info from meta
        if "org_id" in meta:
            payload["org_id"] = str(meta["org_id"])
        if "user_id" in meta:
            payload["user_id"] = str(meta["user_id"])

        try:
            redis_client.publish(self.CHANNEL_NAME, json.dumps(payload))
        except Exception as e:
            logger.error(
                "Failed to publish WebSocket notification",
                task_name=task_name,
                error=str(e),
            )
