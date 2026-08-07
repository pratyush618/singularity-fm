"""Base script interface for standardizing script development.

Storage is delegated to a :class:`~singularity.scripts.trackers.ScriptTracker`,
so the script body itself is database-agnostic. The default tracker is picked
automatically (Mongo if ``MONGO_URL`` is set, else Postgres if ``[sql]`` is
installed, else noop) — set ``tracker_backend`` on a subclass or pass a
``tracker`` instance to override.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import inspect
import platform
import re
import sys
import time
from abc import ABC, abstractmethod
from typing import Any, Literal, Optional

import click

from singularity.common.logger import log as logger
from singularity.scripts.trackers import ScriptTracker, auto_tracker

TrackerBackend = Literal["auto", "postgres", "mongo", "noop"]


def _make_tracker(backend: TrackerBackend) -> ScriptTracker:
    if backend == "auto":
        return auto_tracker()
    if backend == "postgres":
        from singularity.scripts.trackers.postgres import PostgresScriptTracker

        return PostgresScriptTracker()
    if backend == "mongo":
        from singularity.scripts.trackers.mongo import MongoScriptTracker

        return MongoScriptTracker()
    from singularity.scripts.trackers.noop import NoopScriptTracker

    return NoopScriptTracker()


class BaseScript(ABC):
    """Base class for all scripts providing common lifecycle + tracking.

    Features:

    * pluggable execution tracking (Postgres / Mongo / noop) via
      :attr:`tracker_backend` or an explicit ``tracker`` instance
    * idempotency — re-running a successful script is a no-op unless ``--force``
    * content-hash modification detection — modified scripts auto-rerun
    * structured rollback hook
    * Click-based CLI scaffolding
    """

    #: Override on a subclass to pin a specific backend. ``"auto"`` (default)
    #: defers to :func:`auto_tracker`, which reads Settings.
    tracker_backend: TrackerBackend = "auto"

    def __init__(
        self,
        script_name: Optional[str] = None,
        auto_run: bool = False,
        rerun: bool = False,
        deprecated: bool = False,
        affected_tables: Optional[list[str]] = None,
        suppress_errors: bool = False,
        *,
        tracker: Optional[ScriptTracker] = None,
    ):
        """Initialize the script with a unique name and configuration.

        Args:
            script_name: Unique identifier. Defaults to the class name.
            auto_run: Whether this script should run automatically on app startup.
            rerun: Force rerun even if already executed successfully.
            deprecated: Whether this script is deprecated.
            affected_tables: List of tables / collections modified by this script.
            suppress_errors: Demote failures from ``error`` to ``warning``.
            tracker: Override the tracker; defaults to :attr:`tracker_backend`.
        """
        self.script_name = script_name or self.__class__.__name__
        self.auto_run = auto_run
        self.rerun = rerun
        self.deprecated = deprecated
        self._affected_tables = affected_tables
        self.suppress_errors = suppress_errors
        self.tracker: ScriptTracker = tracker or _make_tracker(self.tracker_backend)

    # ── User extension points ─────────────────────────────────────────────

    @abstractmethod
    async def execute(self, db: Any) -> None:
        """Main script execution logic.

        Args:
            db: Backend-specific DB handle from the active tracker:

                * Postgres → ``sqlalchemy.ext.asyncio.AsyncSession``
                * Mongo    → ``pymongo.asynchronous.database.AsyncDatabase``
                * Noop     → ``None``
        """
        raise NotImplementedError

    async def rollback(self, db: Any) -> None:
        """Override to provide rollback logic."""
        logger.warning(f"No rollback implementation provided for script '{self.script_name}'")

    async def verify(self, db: Any) -> bool:
        """Override to add post-execution verification."""
        return True

    # ── Affected-table inference (SQL-flavored heuristic) ─────────────────

    @property
    def affected_tables(self) -> list[str]:
        """Tables/collections affected by this script.

        Uses an SQL-string heuristic when not set explicitly. Mongo users should
        set :attr:`_affected_tables` (or pass ``affected_tables=`` to ``__init__``)
        rather than rely on inference.
        """
        if self._affected_tables is not None:
            return self._affected_tables
        return self._infer_affected_tables()

    def _infer_affected_tables(self) -> list[str]:
        tables: set[str] = set()
        try:
            source = inspect.getsource(self.__class__)
            tree = ast.parse(source)
            sql_pattern = re.compile(
                r'\b(?:FROM|JOIN|UPDATE|INTO|TABLE)\s+(?:ONLY\s+)?([a-zA-Z0-9_]+|"[a-zA-Z0-9_]+")',
                re.IGNORECASE,
            )
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    val = node.value.strip()
                    if any(kw in val.upper() for kw in ("SELECT", "INSERT", "UPDATE", "DELETE")):
                        for match in sql_pattern.findall(val):
                            name = match.strip('"')
                            if name.upper() not in ("SELECT", "WHERE", "SET", "VALUES", "AND", "OR", "NOT", "NULL", "TRUE", "FALSE"):
                                tables.add(name)
        except Exception as exc:
            logger.warning(f"Failed to infer dependencies for {self.script_name}: {exc}")
        if tables:
            logger.debug(f"Inferred dependencies for {self.script_name}: {tables}")
        return list(tables)

    # ── Internals ─────────────────────────────────────────────────────────

    def log_error(self, msg: str) -> None:
        """Log respecting ``suppress_errors`` — warning instead of error."""
        if self.suppress_errors:
            logger.warning(msg)
        else:
            logger.error(msg)

    def calculate_script_hash(self) -> str:
        """SHA-256 of the script's source file content."""
        try:
            script_file = inspect.getfile(self.__class__)
            with open(script_file, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()
        except Exception as exc:
            logger.error(f"Failed to calculate script hash for '{self.script_name}': {exc}")
            return ""

    # ── Lifecycle ─────────────────────────────────────────────────────────

    async def run_script(self, force_rerun: bool = False) -> None:
        """Execute the script with tracking, idempotency, and error handling."""
        logger.info(f"Starting {self.script_name} script...")
        current_hash = self.calculate_script_hash()

        already_executed = await self.tracker.is_executed(self.script_name)
        script_modified = await self.tracker.is_modified(self.script_name, current_hash)

        if script_modified and not force_rerun:
            if self.deprecated:
                logger.warning(f"Script '{self.script_name}' has been modified but is deprecated. Skipping auto-rerun.")
            else:
                logger.info(f"Script '{self.script_name}' has been modified, forcing re-execution...")
                force_rerun = True

        if not force_rerun and already_executed:
            logger.info(f"Script '{self.script_name}' has already been executed successfully. Use --force to rerun.")
            return

        await self.tracker.log(self.script_name, "pending", content_hash=current_hash)

        async with self.tracker.session() as db:
            try:
                await self.execute(db)
                if not await self.verify(db):
                    raise RuntimeError("Script verification failed")
                await self.tracker.log(self.script_name, "success", content_hash=current_hash)
                logger.info(f"Script '{self.script_name}' completed successfully.")
            except Exception as exc:
                error_message = str(exc)
                if self.suppress_errors:
                    logger.warning(f"Error executing script (suppressed): {error_message}")
                    await self.tracker.log(self.script_name, "failed", error_message=f"Suppressed: {error_message}", content_hash=current_hash)
                else:
                    logger.error(f"Error executing script: {error_message}")
                    await self.tracker.log(self.script_name, "failed", error_message=error_message, content_hash=current_hash)
                    raise

    async def rollback_script(self) -> None:
        """Rollback the script's effects."""
        logger.info(f"Starting rollback for {self.script_name} script...")
        if not await self.tracker.is_executed(self.script_name):
            logger.warning(f"Script '{self.script_name}' was not executed successfully. Nothing to rollback.")
            return

        async with self.tracker.session() as db:
            try:
                await self.rollback(db)
                await self.tracker.log(self.script_name, "rolled_back")
                logger.info(f"Script '{self.script_name}' rolled back successfully.")
            except Exception as exc:
                error_message = str(exc)
                logger.error(f"Error during rollback: {error_message}")
                await self.tracker.log(self.script_name, "failed", error_message=f"Rollback failed: {error_message}")
                raise

    async def check_status(self) -> None:
        """Print the script's last known execution status."""
        info = await self.tracker.status(self.script_name)
        if info is None:
            click.echo(f"Script '{self.script_name}' has never been executed.")
            return
        click.echo(f"Script: {self.script_name}")
        click.echo(f"Status: {info['status']}")
        click.echo(f"Last Updated: {info['updated_at']}")
        if info.get("error_message") and info["status"] == "failed":
            click.echo(f"Error: {info['error_message']}")

    # ── CLI ───────────────────────────────────────────────────────────────

    def create_cli(self) -> click.Group:
        """Build a Click command group for this script."""

        @click.group()
        def cli() -> None:
            """Script management commands."""
            pass

        @cli.command()
        @click.option("--force", is_flag=True, help="Force rerun even if already executed successfully")
        def run(force: bool) -> None:
            """Run the script."""
            try:
                asyncio.run(self.run_script(force_rerun=force))
                if platform.system() == "Windows":
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("Script interrupted by user")
            except Exception as exc:
                logger.error(f"Script failed: {exc}")
                sys.exit(1)

        @cli.command()
        def rollback() -> None:
            """Rollback the script to its previous state."""
            try:
                asyncio.run(self.rollback_script())
                if platform.system() == "Windows":
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("Rollback interrupted by user")
            except Exception as exc:
                logger.error(f"Rollback failed: {exc}")
                sys.exit(1)

        @cli.command()
        def status() -> None:
            """Show the script's current status."""
            try:
                asyncio.run(self.check_status())
            except Exception as exc:
                click.echo(f"Failed to check status: {exc}")
                sys.exit(1)

        return cli

    def main(self) -> None:
        """Entrypoint: run the script with no flags (backward compat)."""
        asyncio.run(self.run_script())

    def run_cli(self) -> None:
        """Dispatch on ``sys.argv``: no args → run; ``--force`` → rerun; else CLI."""
        if len(sys.argv) == 1:
            try:
                self.main()
                if platform.system() == "Windows":
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("Script interrupted by user")
            except Exception as exc:
                logger.error(f"Script failed: {exc}")
        elif len(sys.argv) == 2 and sys.argv[1] == "--force":
            try:
                asyncio.run(self.run_script(force_rerun=True))
                if platform.system() == "Windows":
                    time.sleep(1)
            except KeyboardInterrupt:
                logger.info("Script interrupted by user")
            except Exception as exc:
                logger.error(f"Script failed: {exc}")
        else:
            cli = self.create_cli()
            cli()
