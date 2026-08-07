"""
Log notification channel.

Logs task completion as a structured Loguru message with task metadata.
"""

from typing import Any, Dict, Optional

from singularity.common import logger
from . import NotificationChannel


class LogChannel(NotificationChannel):
    """Notification channel that logs task completion via Loguru."""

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
        """Log task completion with structured metadata."""
        # Truncate result for log readability
        result_summary = str(result)[:200] if result is not None else None

        log_data = {
            "task_name": task_name,
            "status": status,
            "duration_ms": round(duration_ms, 2),
        }

        if result_summary:
            log_data["result"] = result_summary
        if error:
            log_data["error"] = error
        if meta:
            # Only log safe meta keys (exclude internal ones starting with _)
            safe_meta = {k: v for k, v in meta.items() if not k.startswith("_")}
            if safe_meta:
                log_data["meta"] = safe_meta

        if status == "success":
            logger.info("Task completed", **log_data)
        else:
            logger.error("Task failed", **log_data)
