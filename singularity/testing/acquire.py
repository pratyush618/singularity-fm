"""
Lightweight mock of the Acquire dependency injection container.

Provides the same interface as the real Acquire but backed by mocks
instead of real DB, Redis, Celery, etc.
"""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock


class TestAcquire:
    """Mock Acquire for unit testing services."""

    def __init__(self, settings: dict[str, Any] | None = None, **overrides: Any):
        self.settings = SimpleNamespace(**(settings or {}))
        self.db_session = AsyncMock()
        self.mongo = AsyncMock()
        self.logger = MagicMock()
        self.cache = MagicMock()
        self.deps_cache = MagicMock()
        self.ws_manager = MagicMock()
        self.tasks = MagicMock()
        self.services: dict = {}
        self.schemas: dict = {}
        self.utils = MagicMock()

        for key, value in overrides.items():
            setattr(self, key, value)
