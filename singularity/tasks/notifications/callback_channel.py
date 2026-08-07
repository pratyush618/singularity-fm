"""
Callback notification channel.

Invokes the task's on_complete function (registered via @task_fn.on_complete)
and/or a callable passed at submit time via _on_complete in meta.

Runs synchronously inside the Celery worker.
"""

from typing import Any, Dict, Optional

from singularity.common import logger
from . import NotificationChannel


class CallbackChannel(NotificationChannel):
    """Notification channel that invokes callback functions."""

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
        """Invoke registered callbacks with task results.

        Looks for callbacks in two places (both are called if present):
        1. The TaskWrapper's on_complete_fn (registered via @task.on_complete decorator)
        2. A callable in meta["_on_complete"] (passed at submit time)
        """
        meta = meta or {}

        # 1. Invoke the decorator-registered on_complete callback
        on_complete_fn = meta.get("_on_complete_fn")
        if callable(on_complete_fn):
            try:
                on_complete_fn(status=status, result=result, meta=meta)
            except Exception as e:
                logger.error(
                    "on_complete callback failed",
                    task_name=task_name,
                    error=str(e),
                    error_type=type(e).__name__,
                )

        # 2. Invoke submit-time callback (passed via _on_complete kwarg)
        submit_callback = meta.get("_on_complete")
        if callable(submit_callback):
            try:
                submit_callback(status=status, result=result, meta=meta)
            except Exception as e:
                logger.error(
                    "Submit-time on_complete callback failed",
                    task_name=task_name,
                    error=str(e),
                    error_type=type(e).__name__,
                )
