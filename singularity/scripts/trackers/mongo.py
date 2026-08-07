"""MongoDB-backed :class:`ScriptTracker`.

Mirrors the Mongock changelog pattern: each script gets a document keyed by
``_id = script_name`` in a ``script_run_tracker`` collection, with an
atomic upsert on every log call. An index on ``script_name`` is created
once per process lifetime; subsequent calls are no-ops.

Imported only when the ``[mongo]`` extra is installed.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Optional

from pymongo.asynchronous.database import AsyncDatabase

from singularity.common.logger import log as logger
from singularity.db.mongo.engine import get_mongo_database

_COLLECTION_NAME = "script_run_tracker"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MongoScriptTracker:
    """Async PyMongo + ``script_run_tracker`` collection backend."""

    _index_ready: bool = False

    async def _ensure_indexes(self, database: AsyncDatabase) -> None:
        if MongoScriptTracker._index_ready:
            return
        try:
            # script_name is the _id, but we also index updated_at for status queries.
            await database[_COLLECTION_NAME].create_index("updated_at")
            MongoScriptTracker._index_ready = True
        except Exception as exc:
            logger.warning(f"Scripts: could not ensure script_run_tracker indexes: {exc}")

    def session(self) -> AbstractAsyncContextManager[AsyncDatabase]:
        @asynccontextmanager
        async def _ctx() -> AsyncIterator[AsyncDatabase]:
            database = get_mongo_database()
            await self._ensure_indexes(database)
            yield database

        return _ctx()

    async def is_executed(self, script_name: str) -> bool:
        async with self.session() as database:
            doc = await database[_COLLECTION_NAME].find_one({"_id": script_name}, {"status": 1})
            return bool(doc and doc.get("status") == "success")

    async def is_modified(self, script_name: str, current_hash: str) -> bool:
        if not current_hash:
            return True
        async with self.session() as database:
            doc = await database[_COLLECTION_NAME].find_one({"_id": script_name}, {"content_hash": 1})
            stored = doc.get("content_hash") if doc else None
            if not stored:
                return True
            return stored != current_hash

    async def log(
        self,
        script_name: str,
        status: str,
        *,
        error_message: Optional[str] = None,
        content_hash: Optional[str] = None,
    ) -> None:
        async with self.session() as database:
            update_fields: dict[str, Any] = {
                "status": status,
                "error_message": error_message,
                "updated_at": _utcnow(),
            }
            # Don't clobber a stored hash with None — only write it when supplied.
            if content_hash is not None:
                update_fields["content_hash"] = content_hash
            await database[_COLLECTION_NAME].update_one(
                {"_id": script_name},
                {"$set": update_fields, "$setOnInsert": {"created_at": _utcnow()}},
                upsert=True,
            )

    async def status(self, script_name: str) -> Optional[dict[str, Any]]:
        async with self.session() as database:
            doc = await database[_COLLECTION_NAME].find_one({"_id": script_name})
            if not doc:
                return None
            return {
                "status": doc.get("status"),
                "error_message": doc.get("error_message"),
                "updated_at": doc.get("updated_at"),
            }

    async def list_runs(self) -> list[dict[str, Any]]:
        async with self.session() as database:
            cursor = database[_COLLECTION_NAME].find({}).sort("updated_at", -1)
            return [
                {
                    "script_name": doc.get("_id"),
                    "status": doc.get("status"),
                    "updated_at": doc.get("updated_at"),
                    "error_message": doc.get("error_message"),
                    "content_hash": doc.get("content_hash"),
                }
                async for doc in cursor
            ]

    async def update_hash(self, script_name: str, content_hash: str) -> bool:
        async with self.session() as database:
            result = await database[_COLLECTION_NAME].update_one(
                {"_id": script_name},
                {"$set": {"content_hash": content_hash, "updated_at": _utcnow()}},
            )
            return result.modified_count > 0

    # Mongo coordination doc — only one worker wins the upsert race.
    _STARTUP_LOCK_ID = "__singularity_startup_lock__"
    _STARTUP_LOCK_TTL_SECONDS = 600  # 10 min — long enough for any startup batch

    def startup_lock(self) -> AbstractAsyncContextManager[bool]:
        from datetime import timedelta

        @asynccontextmanager
        async def _ctx() -> AsyncIterator[bool]:
            database = get_mongo_database()
            collection = database[_COLLECTION_NAME]
            now = _utcnow()
            stale_cutoff = now - timedelta(seconds=self._STARTUP_LOCK_TTL_SECONDS)
            acquired = False
            try:
                # Race: insert-only — succeeds for exactly one worker; the rest
                # collide on the unique _id. If a previous holder crashed, allow
                # take-over once the lock is older than TTL.
                try:
                    await collection.insert_one({"_id": self._STARTUP_LOCK_ID, "acquired_at": now})
                    acquired = True
                except Exception:
                    result = await collection.find_one_and_update(
                        {"_id": self._STARTUP_LOCK_ID, "acquired_at": {"$lt": stale_cutoff}},
                        {"$set": {"acquired_at": now}},
                    )
                    acquired = result is not None
                yield acquired
            finally:
                if acquired:
                    try:
                        await collection.delete_one({"_id": self._STARTUP_LOCK_ID})
                    except Exception as exc:
                        logger.warning(f"Scripts: failed to release startup lock: {exc}")

        return _ctx()
