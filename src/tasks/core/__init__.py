"""
Tasks core package — framework internals.

Contains the @task decorator, TaskRunner, and notification channel system.
These are re-exported from the parent tasks package for clean imports.
"""

# ruff: noqa: F401
from .base_task import task, TaskWrapper, get_task_registry
from .runner import TaskRunner
from .notifications import NotificationChannel, NotificationRegistry
from .notifications.callback_channel import CallbackChannel
from .notifications.log_channel import LogChannel
from .notifications.webhook_channel import WebhookChannel, WebhookConfig
from .notifications.websocket_channel import WebSocketChannel
