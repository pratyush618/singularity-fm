"""Pluggable execution trackers for ``BaseScript``.

Each tracker persists script run state (status, error message, content hash)
in a backend of its choosing. The protocol is intentionally small so a project
can plug in its own store if neither bundled backend fits.

Built-in backends:

* :mod:`.postgres` — SQLAlchemy + a ``script_run_tracker`` table (``[sql]``)
* :mod:`.mongo`    — Async PyMongo + a ``script_run_tracker`` collection (``[mongo]``)
* :mod:`.noop`     — no-op, used as the final fallback when neither extra is
  installed; ``execute()`` is still invoked but ``db`` is ``None`` and no
  persistence happens

:func:`auto_tracker` picks the right one from :class:`singularity.config.Settings`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .protocol import ScriptTracker

if TYPE_CHECKING:
    from singularity.config import Settings


def auto_tracker(settings: Settings | None = None) -> ScriptTracker:
    """Pick a tracker based on which extras + env vars are configured.

    Order of preference:

    1. ``MONGO_URL`` + ``MONGO_DB_NAME`` set and ``[mongo]`` installed → Mongo
    2. ``[sql]`` installed → Postgres
    3. Otherwise → noop (warns at startup, never persists)
    """
    from singularity.common.logger import log as logger
    from singularity.config import get_settings

    s = settings or get_settings()

    if getattr(s, "mongo_url", None) and getattr(s, "mongo_db_name", None):
        try:
            from .mongo import MongoScriptTracker
        except ImportError:
            logger.warning("Scripts: MONGO_URL is set but the [mongo] extra is not installed; falling back to Postgres.")
        else:
            return MongoScriptTracker()

    try:
        from .postgres import PostgresScriptTracker
    except ImportError:
        pass
    else:
        return PostgresScriptTracker()

    from .noop import NoopScriptTracker

    logger.warning("Scripts: no database extra installed; using noop tracker. Install singularity-fm[sql] or [mongo] to enable execution tracking.")
    return NoopScriptTracker()


__all__ = ["ScriptTracker", "auto_tracker"]
