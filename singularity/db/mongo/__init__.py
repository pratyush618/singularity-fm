"""MongoDB extension — async client + Beanie ODM.

Requires the ``[mongo]`` extra::

    pip install singularity-fm[mongo]

Imports from this module fail with ``ImportError`` when the extra is not
installed, which is the signal :class:`singularity.core.acquire.Acquire` uses
to decide whether ``self.mongo`` is wired up.

Lives alongside the SQL extension at :mod:`singularity.db` — they share the
``db`` namespace but are otherwise independent (no shared imports, no shared
state, no shared dependencies).
"""

# ruff: noqa: F401
from .engine import (
    close_mongo,
    get_mongo_client,
    get_mongo_database,
    init_mongo,
)
from .models import Document, TimestampedDocument, TimestampMixin

__all__ = [
    "Document",
    "TimestampMixin",
    "TimestampedDocument",
    "close_mongo",
    "get_mongo_client",
    "get_mongo_database",
    "init_mongo",
]
