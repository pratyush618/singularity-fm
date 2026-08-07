"""No-op :class:`ScriptTracker` used when no database extra is installed.

Persists nothing, returns sensible defaults so :class:`BaseScript` can still
run an ``execute()`` body that has no DB dependency (e.g., shell-out scripts).
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, AsyncIterator, Optional


class NoopScriptTracker:
    """Records nothing; lets scripts run without persistence or tracking."""

    def session(self) -> AbstractAsyncContextManager[None]:
        @asynccontextmanager
        async def _ctx() -> AsyncIterator[None]:
            yield None

        return _ctx()

    async def is_executed(self, script_name: str) -> bool:
        return False

    async def is_modified(self, script_name: str, current_hash: str) -> bool:
        return True

    async def log(
        self,
        script_name: str,
        status: str,
        *,
        error_message: Optional[str] = None,
        content_hash: Optional[str] = None,
    ) -> None:
        return None

    async def status(self, script_name: str) -> Optional[dict[str, Any]]:
        return None

    async def list_runs(self) -> list[dict[str, Any]]:
        return []

    async def update_hash(self, script_name: str, content_hash: str) -> bool:
        return False

    def startup_lock(self) -> AbstractAsyncContextManager[bool]:
        @asynccontextmanager
        async def _ctx() -> AsyncIterator[bool]:
            # Without a real backend there's no cross-process coordination —
            # always grant the lock so single-worker dev setups still run scripts.
            yield True

        return _ctx()
