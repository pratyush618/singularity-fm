"""
Tasks package — developer-friendly background task interface.

Built on top of Celery, providing @task decorator with .on_complete
callback chaining and pluggable notification channels.

Quick Start:
    # Define a task
    from singularity.tasks import task

    @task(name="my_task", notify=["log", "callback"])
    def my_task(data: str) -> dict:
        return {"processed": data}

    @my_task.on_complete
    def on_done(status, result, meta):
        print(f"Task finished: {status}")

    # Submit from a service
    acquire.tasks.submit("my_task", data="hello", _meta={"user_id": "..."})
"""

# ruff: noqa: F401
from .base_task import task, TaskWrapper, get_task_registry
from .runner import TaskRunner
from .notifications import (
    NotificationChannel,
    NotificationRegistry,
    CallbackChannel,
    LogChannel,
    WebhookChannel,
    WebhookConfig,
    WebSocketChannel,
)

__all__ = [
    "task",
    "TaskRunner",
    "TaskWrapper",
    "get_task_registry",
    "NotificationChannel",
    "NotificationRegistry",
    "CallbackChannel",
    "LogChannel",
    "WebhookChannel",
    "WebhookConfig",
    "WebSocketChannel",
]
