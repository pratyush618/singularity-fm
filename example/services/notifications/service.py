"""Notification service.

Demonstrates:
  - Event bus subscriptions (subscribe attribute)
  - Reacting to events from other services
"""

from singularity.core.acquire import Acquire


class NotificationsService:
    """Listens to events from other services and sends notifications."""

    subscribe = {
        "users.created": "on_user_created",
        "todos.created": "on_todo_created",
    }

    def __init__(self, acquire: Acquire):
        self.acquire = acquire

    async def get(self):
        """List notification settings."""
        return {"subscriptions": list(self.subscribe.keys())}

    async def on_user_created(self, event: dict):
        """React to new user creation."""
        self.acquire.logger.info(
            "New user notification",
            event=event.get("event"),
            data=event.get("data"),
        )

    async def on_todo_created(self, event: dict):
        """React to new todo creation."""
        self.acquire.logger.info(
            "New todo notification",
            event=event.get("event"),
            data=event.get("data"),
        )
