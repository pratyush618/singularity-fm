"""Beanie document base classes for Singularity projects.

Provides:

* :class:`Document`        — re-export of :class:`beanie.Document` so user
  models import the framework's name rather than reaching into beanie
* :class:`TimestampMixin`  — adds ``created_at`` / ``updated_at`` fields with
  UTC defaults; mirrors the SQL ``TimestampMixin`` in :mod:`singularity.db`
* :class:`TimestampedDocument` — convenience base combining the two

Indexes are declared the Beanie way::

    class User(TimestampedDocument):
        email: Indexed(str, unique=True)
        name: str

        class Settings:
            name = "users"
"""

from __future__ import annotations

from datetime import datetime, timezone

from beanie import Document
from pydantic import Field


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    """Adds UTC ``created_at`` / ``updated_at`` fields to a document."""

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class TimestampedDocument(Document, TimestampMixin):
    """Beanie ``Document`` with automatic timestamps.

    ``updated_at`` is refreshed by :meth:`save_changes` and :meth:`replace`
    via the ``before_event`` hook below.
    """

    async def save_changes(self, *args, **kwargs):  # type: ignore[override]
        self.updated_at = _utcnow()
        return await super().save_changes(*args, **kwargs)

    async def replace(self, *args, **kwargs):  # type: ignore[override]
        self.updated_at = _utcnow()
        return await super().replace(*args, **kwargs)


__all__ = ["Document", "TimestampMixin", "TimestampedDocument"]
