"""
Notification system for task completion.

Provides a pluggable architecture for dispatching notifications
when background tasks complete (success or failure).

Built-in channels:
  - callback: Invokes on_complete function or submit-time callable
  - log: Structured Loguru log message
  - websocket: Redis pub/sub → WebSocketManager broadcast
  - webhook: HTTP POST to external URL
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from singularity.common import logger


class NotificationChannel(ABC):
    """Abstract base class for notification channels.

    All notification channels must implement the `send` method.
    Channels run synchronously inside the Celery worker process.
    """

    @abstractmethod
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
        """Send a notification about task completion.

        Args:
          task_name: The unique task identifier.
          status: "success" or "failure".
          result: The return value of the task (on success).
          error: Error message (on failure).
          duration_ms: Task execution duration in milliseconds.
          meta: Contextual metadata (user_id, org_id, etc.) passed at submit time.
          task_config: Per-task channel configuration defined in @task(notify_config={...}).
        """
        pass


class NotificationRegistry:
    """Registry of notification channel instances.

    Channels are registered by name and looked up during dispatch.
    """

    def __init__(self):
        self._channels: Dict[str, NotificationChannel] = {}

    def register(self, name: str, channel: NotificationChannel) -> None:
        """Register a notification channel by name."""
        self._channels[name] = channel

    def get(self, name: str) -> Optional[NotificationChannel]:
        """Get a notification channel by name."""
        return self._channels.get(name)

    def dispatch(
        self,
        channel_names: List[str],
        task_name: str,
        status: str,
        result: Optional[Any] = None,
        error: Optional[str] = None,
        duration_ms: float = 0,
        meta: Optional[Dict[str, Any]] = None,
        notify_config: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        """Dispatch notifications to the specified channels.

        Errors in individual channels are logged but don't propagate,
        so one failing channel doesn't block others.
        """
        notify_config = notify_config or {}
        for name in channel_names:
            channel = self._channels.get(name)
            if channel is None:
                logger.warning(f"Notification channel '{name}' not found, skipping", task_name=task_name)
                continue
            try:
                channel.send(
                    task_name=task_name,
                    status=status,
                    result=result,
                    error=error,
                    duration_ms=duration_ms,
                    meta=meta,
                    task_config=notify_config.get(name),
                )
            except Exception as e:
                logger.error(
                    f"Notification channel '{name}' failed",
                    task_name=task_name,
                    error=str(e),
                    error_type=type(e).__name__,
                )


# Re-export channels after classes are defined to avoid circular imports
from .callback_channel import CallbackChannel  # noqa: F401, E402
from .log_channel import LogChannel  # noqa: F401, E402
from .webhook_channel import WebhookChannel, WebhookConfig  # noqa: F401, E402
from .websocket_channel import WebSocketChannel  # noqa: F401, E402
