"""
Webhook notification channel.

Sends task completion as an HTTP request to an external URL.
Configuration is provided via WebhookConfig dataclass.

Usage:
    from tasks.notifications.webhook_channel import WebhookConfig

    webhook = WebhookConfig(
        url="https://hooks.example.com/email",
        headers={"Authorization": "Bearer token123"},
    )

    @task(name="send_email", notify=["webhook"], notify_config={"webhook": webhook})
    def send_email(...): ...
"""

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import httpx

from singularity.common import logger
from . import NotificationChannel


@dataclass
class WebhookConfig:
    """Configuration for a webhook notification target.

    Attributes:
      url: The webhook endpoint URL (required).
      headers: HTTP headers to include (e.g. Authorization, API keys).
      method: HTTP method — "POST" or "PUT" (default: "POST").
      timeout: Request timeout in seconds (default: 10).
    """

    url: str
    headers: Dict[str, str] = field(default_factory=dict)
    method: str = "POST"
    timeout: int = 10


class WebhookChannel(NotificationChannel):
    """Notification channel that sends HTTP requests to an external URL."""

    def send(
        self,
        task_name: str,
        status: str,
        result: Optional[Any] = None,
        error: Optional[str] = None,
        duration_ms: float = 0,
        meta: Optional[Dict[str, Any]] = None,
        task_config: Optional[Any] = None,
    ) -> None:
        """Send task completion to a webhook URL.

        Config is resolved from (in priority order):
        1. task_config — a WebhookConfig instance from @task(notify_config={"webhook": config})
        2. meta["webhook_url"] — simple URL-only override at submit time
        3. If neither is set, the notification is skipped with a warning.
        """
        meta = meta or {}

        # Resolve webhook config
        if isinstance(task_config, WebhookConfig):
            config = task_config
        elif isinstance(task_config, dict) and "url" in task_config:
            # Allow plain dict for backwards compatibility
            config = WebhookConfig(**task_config)
        elif meta.get("webhook_url"):
            config = WebhookConfig(url=meta["webhook_url"])
        else:
            logger.warning("No webhook config found, skipping webhook notification", task_name=task_name)
            return

        # Build the payload
        payload: Dict[str, Any] = {
            "task_name": task_name,
            "status": status,
            "duration_ms": round(duration_ms, 2),
        }

        if result is not None:
            try:
                json.dumps(result)  # test serializability
                payload["result"] = result
            except (TypeError, ValueError):
                payload["result"] = str(result)[:500]

        if error:
            payload["error"] = error

        # Include safe meta (exclude internal keys)
        safe_meta = {k: str(v) for k, v in meta.items() if not k.startswith("_") and k != "webhook_url"}
        if safe_meta:
            payload["meta"] = safe_meta

        # Merge default Content-Type with user-provided headers
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(config.headers)

        try:
            response = httpx.request(
                method=config.method,
                url=config.url,
                json=payload,
                headers=request_headers,
                timeout=config.timeout,
            )
            if response.status_code >= 400:
                logger.warning(
                    "Webhook returned error status",
                    task_name=task_name,
                    status_code=response.status_code,
                    url=config.url,
                )
        except Exception as e:
            logger.error(
                "Webhook notification failed",
                task_name=task_name,
                error=str(e),
                url=config.url,
            )
