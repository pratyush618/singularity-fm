"""Async MongoDB client + lifecycle helpers.

Uses PyMongo 4.9+ ``AsyncMongoClient`` directly (Motor is deprecated as of
May 2026). A single client is held at module scope: ``MongoClient`` instances
own a connection pool that is loop/thread-safe and meant to be shared across
the entire process.

Public entry points:

* :func:`get_mongo_client`   — the lazy module-level ``AsyncMongoClient``
* :func:`get_mongo_database` — the configured database handle
* :func:`init_mongo`         — call once at app startup; pings the server and
  runs Beanie's ``init_beanie`` if a document list is supplied
* :func:`close_mongo`        — call once at shutdown; closes the pool

These helpers fail loudly if ``settings.mongo_url`` is unset — the optional
``[mongo]`` extra is the off-switch, not the URL.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pymongo import AsyncMongoClient

if TYPE_CHECKING:
    from beanie import Document
    from pymongo.asynchronous.database import AsyncDatabase

_client: AsyncMongoClient | None = None
_database: "AsyncDatabase | None" = None
_initialized: bool = False


def _require_url() -> tuple[str, str]:
    """Read mongo_url + mongo_db_name from settings, erroring if unset."""
    from singularity.common.error import MongoError
    from singularity.config import get_settings

    settings = get_settings()
    url = getattr(settings, "mongo_url", None)
    db_name = getattr(settings, "mongo_db_name", None)
    if not url:
        raise MongoError("MongoDB is enabled but `mongo_url` is not configured. Set MONGO_URL in the environment or .env file.")
    if not db_name:
        raise MongoError("MongoDB is enabled but `mongo_db_name` is not configured. Set MONGO_DB_NAME in the environment or .env file.")
    return url, db_name


def get_mongo_client() -> AsyncMongoClient:
    """Return the process-wide ``AsyncMongoClient`` (created on first call)."""
    global _client
    if _client is None:
        url, _ = _require_url()
        _client = AsyncMongoClient(url, tz_aware=True)
    return _client


def get_mongo_database() -> "AsyncDatabase":
    """Return the configured ``AsyncDatabase`` handle."""
    global _database
    if _database is None:
        _, db_name = _require_url()
        _database = get_mongo_client()[db_name]
    return _database


async def init_mongo(document_models: list[type["Document"]] | None = None) -> None:
    """Open the connection, ping the server, and register Beanie documents.

    Safe to call multiple times — subsequent invocations are no-ops. Index
    creation happens here (via Beanie) rather than on first request, so the
    cold-start latency is paid once at startup.
    """
    global _initialized
    if _initialized:
        return

    from beanie import init_beanie

    from singularity.common.error import MongoError

    client = get_mongo_client()
    try:
        await client.admin.command("ping")
    except Exception as exc:
        raise MongoError(f"MongoDB ping failed: {exc}", details={"exc": str(exc)}) from exc

    database = get_mongo_database()
    await init_beanie(database=database, document_models=document_models or [])
    _initialized = True


async def close_mongo() -> None:
    """Close the client and reset module state. Idempotent."""
    global _client, _database, _initialized
    if _client is not None:
        await _client.close()
    _client = None
    _database = None
    _initialized = False
