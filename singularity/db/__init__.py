"""Database extensions for Singularity.

Two independent backends live here, each gated behind its own extra:

* :mod:`singularity.db.postgres` — SQLAlchemy + Alembic (``[sql]``)
* :mod:`singularity.db.mongo`    — Async PyMongo + Beanie (``[mongo]``)

The subpackages share this namespace but are otherwise independent: no shared
imports, no shared state, no shared dependencies. A project may install one,
the other, or both.

The re-exports below are guarded with ``contextlib.suppress(ImportError)`` so
that ``import singularity.db`` succeeds in every combination — including the
``[mongo]``-only and no-extras cases. The relevant symbols are simply absent
when their extra is missing.
"""

# ruff: noqa: F401
from contextlib import suppress

with suppress(ImportError):  # [sql] extra not installed
    from .postgres import (
        CRUD,
        Base,
        UUIDMixin,
        async_session,
        get_async_engine,
        get_async_session,
        get_db,
        get_sync_engine,
        get_sync_session,
        sync_session,
    )

with suppress(ImportError):  # [mongo] extra not installed
    from .mongo import (
        Document,
        TimestampedDocument,
        close_mongo,
        get_mongo_client,
        get_mongo_database,
        init_mongo,
    )

__all__ = [
    # Postgres
    "Base",
    "CRUD",
    "UUIDMixin",
    "async_session",
    "get_async_engine",
    "get_async_session",
    "get_db",
    "get_sync_engine",
    "get_sync_session",
    "sync_session",
    # Mongo
    "Document",
    "TimestampedDocument",
    "close_mongo",
    "get_mongo_client",
    "get_mongo_database",
    "init_mongo",
]
