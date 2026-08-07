"""PostgreSQL extension — SQLAlchemy async + Alembic.

Requires the ``[sql]`` extra::

    pip install singularity-fm[sql]

Lives alongside the MongoDB extension at :mod:`singularity.db` — they share
the ``db`` namespace but are otherwise independent (no shared imports, no
shared state, no shared dependencies).

The asyncpg driver is the production default; ``psycopg2-binary`` is also
installed for Alembic's synchronous migration runner.
"""

# ruff: noqa: F401
from .engine import (
    async_session,
    get_async_engine,
    get_async_session,
    get_db,
    get_sync_engine,
    get_sync_session,
    sync_session,
)
from .models import CRUD, Base, TimestampMixin, UUIDMixin

__all__ = [
    "Base",
    "CRUD",
    "TimestampMixin",
    "UUIDMixin",
    "async_session",
    "get_async_engine",
    "get_async_session",
    "get_db",
    "get_sync_engine",
    "get_sync_session",
    "sync_session",
]
