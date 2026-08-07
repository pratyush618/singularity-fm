"""PostgreSQL-backed :class:`ScriptTracker`.

Stores execution records in a ``script_run_tracker`` table that is created
on first use. The schema is intentionally narrow — adding columns is a
breaking change for installed projects, so additions live alongside as
nullable fields.

This module imports SQLAlchemy at module scope, so it is only imported by
:mod:`singularity.scripts.trackers` when the ``[sql]`` extra is installed.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, AsyncIterator, Optional

from sqlalchemy import CursorResult, text
from sqlalchemy.ext.asyncio import AsyncSession

from singularity.common.logger import log as logger
from singularity.db.postgres.engine import get_async_session

_TABLE_DDL = text("""
  CREATE TABLE IF NOT EXISTS script_run_tracker (
    script_name    TEXT PRIMARY KEY,
    status         TEXT NOT NULL,
    error_message  TEXT,
    content_hash   TEXT,
    updated_at     TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
  )
""")


class PostgresScriptTracker:
    """SQLAlchemy + ``script_run_tracker`` table backend."""

    _table_ready: bool = False

    async def _ensure_table(self, session: AsyncSession) -> None:
        if PostgresScriptTracker._table_ready:
            return
        try:
            await session.execute(_TABLE_DDL)
            await session.commit()
            PostgresScriptTracker._table_ready = True
        except Exception as exc:
            await session.rollback()
            logger.warning(f"Scripts: could not ensure script_run_tracker table: {exc}")

    def session(self) -> AbstractAsyncContextManager[AsyncSession]:
        @asynccontextmanager
        async def _ctx() -> AsyncIterator[AsyncSession]:
            session_factory = get_async_session()
            async with session_factory() as db:
                await self._ensure_table(db)
                yield db

        return _ctx()

    async def is_executed(self, script_name: str) -> bool:
        async with self.session() as db:
            result = await db.execute(
                text("SELECT status FROM script_run_tracker WHERE script_name = :name ORDER BY updated_at DESC LIMIT 1"),
                {"name": script_name},
            )
            row = result.fetchone()
            return bool(row and row[0] == "success")

    async def is_modified(self, script_name: str, current_hash: str) -> bool:
        if not current_hash:
            return True
        async with self.session() as db:
            result = await db.execute(
                text("SELECT content_hash FROM script_run_tracker WHERE script_name = :name ORDER BY updated_at DESC LIMIT 1"),
                {"name": script_name},
            )
            row = result.fetchone()
            if not row or not row[0]:
                return True
            return row[0] != current_hash

    async def log(
        self,
        script_name: str,
        status: str,
        *,
        error_message: Optional[str] = None,
        content_hash: Optional[str] = None,
    ) -> None:
        async with self.session() as db:
            try:
                await db.execute(
                    text("""
            INSERT INTO script_run_tracker (script_name, status, error_message, content_hash, updated_at)
            VALUES (:name, :status, :err, :hash, CURRENT_TIMESTAMP)
            ON CONFLICT (script_name)
            DO UPDATE SET status = EXCLUDED.status,
                          error_message = EXCLUDED.error_message,
                          content_hash = EXCLUDED.content_hash,
                          updated_at = CURRENT_TIMESTAMP
          """),
                    {"name": script_name, "status": status, "err": error_message, "hash": content_hash},
                )
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    async def status(self, script_name: str) -> Optional[dict[str, Any]]:
        async with self.session() as db:
            result = await db.execute(
                text("SELECT status, error_message, updated_at FROM script_run_tracker WHERE script_name = :name ORDER BY updated_at DESC LIMIT 1"),
                {"name": script_name},
            )
            row = result.fetchone()
            if not row:
                return None
            return {"status": row[0], "error_message": row[1], "updated_at": row[2]}

    async def list_runs(self) -> list[dict[str, Any]]:
        async with self.session() as db:
            result = await db.execute(
                text("SELECT script_name, status, updated_at, error_message, content_hash FROM script_run_tracker ORDER BY updated_at DESC")
            )
            return [
                {
                    "script_name": row[0],
                    "status": row[1],
                    "updated_at": row[2],
                    "error_message": row[3],
                    "content_hash": row[4],
                }
                for row in result.fetchall()
            ]

    async def update_hash(self, script_name: str, content_hash: str) -> bool:
        async with self.session() as db:
            try:
                result = await db.execute(
                    text("UPDATE script_run_tracker SET content_hash = :hash, updated_at = CURRENT_TIMESTAMP WHERE script_name = :name"),
                    {"name": script_name, "hash": content_hash},
                )
                await db.commit()
                if isinstance(result, CursorResult):
                    return (result.rowcount or 0) > 0
                return True
            except Exception:
                await db.rollback()
                raise

    # Unique advisory-lock key for startup-script coordination across workers.
    _STARTUP_LOCK_KEY = 1234567890

    def startup_lock(self) -> AbstractAsyncContextManager[bool]:
        @asynccontextmanager
        async def _ctx() -> AsyncIterator[bool]:
            session_factory = get_async_session()
            async with session_factory() as db:
                result = await db.execute(
                    text("SELECT pg_try_advisory_lock(:key)"),
                    {"key": self._STARTUP_LOCK_KEY},
                )
                acquired = bool(result.scalar())
                try:
                    yield acquired
                finally:
                    if acquired:
                        try:
                            await db.execute(
                                text("SELECT pg_advisory_unlock(:key)"),
                                {"key": self._STARTUP_LOCK_KEY},
                            )
                        except Exception as exc:
                            logger.warning(f"Scripts: failed to release advisory lock: {exc}")

        return _ctx()
