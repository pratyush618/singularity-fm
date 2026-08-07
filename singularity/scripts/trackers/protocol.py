"""The :class:`ScriptTracker` port — the contract every backend must satisfy."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any, Optional, Protocol, runtime_checkable


@runtime_checkable
class ScriptTracker(Protocol):
    """Persists script execution state across runs.

    Backends are responsible for whatever storage / locking / atomicity
    guarantees their substrate provides; ``BaseScript`` does not assume any.
    """

    def session(self) -> AbstractAsyncContextManager[Any]:
        """Async context manager yielding the backend's DB handle.

        The yielded value is passed straight to user-implemented ``execute``,
        ``rollback``, and ``verify`` methods. Type varies by backend:

        * Postgres → ``sqlalchemy.ext.asyncio.AsyncSession``
        * Mongo    → ``pymongo.asynchronous.database.AsyncDatabase``
        * Noop     → ``None``
        """
        ...

    async def is_executed(self, script_name: str) -> bool:
        """Return True if the last run of ``script_name`` succeeded."""
        ...

    async def is_modified(self, script_name: str, current_hash: str) -> bool:
        """Return True if ``current_hash`` differs from the stored hash."""
        ...

    async def log(
        self,
        script_name: str,
        status: str,
        *,
        error_message: Optional[str] = None,
        content_hash: Optional[str] = None,
    ) -> None:
        """Upsert the execution record for ``script_name``."""
        ...

    async def status(self, script_name: str) -> Optional[dict[str, Any]]:
        """Return ``{status, error_message, updated_at}`` or ``None``."""
        ...

    async def list_runs(self) -> list[dict[str, Any]]:
        """Return every recorded execution, newest first.

        Each row carries ``{script_name, status, updated_at, error_message,
        content_hash}``; backends that lack a field should yield ``None``.
        """
        ...

    async def update_hash(self, script_name: str, content_hash: str) -> bool:
        """Update only the stored content hash. Returns True if a row was changed."""
        ...

    def startup_lock(self) -> AbstractAsyncContextManager[bool]:
        """Async context manager that yields whether a process-wide lock was acquired.

        Used to coordinate auto-run scripts across multiple worker processes:
        only the worker that yields ``True`` should run the scripts. Backends
        without distributed-lock primitives may always yield ``True``.
        """
        ...
