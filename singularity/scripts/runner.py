"""Script discovery + auto-run orchestrator.

This module is backend-agnostic: all persistence/locking calls go through
the :class:`~singularity.scripts.trackers.ScriptTracker` of each script.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import importlib
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import click

from singularity.common.logger import logger
from singularity.scripts.base_script import BaseScript
from singularity.scripts.trackers import ScriptTracker, auto_tracker


class ScriptRunner:
    """Discovers and runs scripts under ``scripts/executable/``."""

    def __init__(self, scripts_directory: str = "scripts/executable", *, tracker: Optional[ScriptTracker] = None):
        self.scripts_directory = scripts_directory
        self.discovered_scripts: List[Tuple[str, BaseScript]] = []
        self.script_map: Dict[str, BaseScript] = {}
        # Used for runner-level operations (history listing, hash sync, startup lock).
        # Individual scripts may use a different tracker via their own ``tracker_backend``.
        self.tracker: ScriptTracker = tracker or auto_tracker()

    # ── Discovery ─────────────────────────────────────────────────────────

    def discover_scripts(self) -> List[Tuple[str, BaseScript]]:
        """Import every ``scripts/executable/*.py`` and instantiate its script."""
        scripts_path = Path(self.scripts_directory)
        if not scripts_path.exists():
            return []

        discovered: List[Tuple[str, BaseScript]] = []
        for script_file in scripts_path.glob("*.py"):
            if script_file.name.startswith("__"):
                continue
            script_name = script_file.stem
            module_path = f"scripts.executable.{script_name}"
            try:
                module = importlib.import_module(module_path)
            except Exception as exc:
                logger.error(f"Failed to import script module {module_path}: {exc}")
                continue
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if isinstance(attr, type) and issubclass(attr, BaseScript) and attr is not BaseScript:
                    try:
                        script_instance = attr()
                        discovered.append((script_name, script_instance))
                        self.script_map[script_name] = script_instance
                        break  # one script class per file
                    except Exception as exc:
                        logger.error(f"Failed to instantiate script {script_name}: {exc}")

        self.discovered_scripts = discovered
        return discovered

    def get_auto_run_scripts(self) -> List[Tuple[str, BaseScript]]:
        """Return scripts marked ``auto_run=True``, dropping deprecated entries."""
        if not self.discovered_scripts:
            self.discover_scripts()
        auto_run: List[Tuple[str, BaseScript]] = []
        for name, script in self.discovered_scripts:
            if script.auto_run:
                if script.deprecated:
                    click.echo(f"⚠️  Skipping deprecated auto-run script: {name}")
                    continue
                auto_run.append((name, script))
        return auto_run

    # ── Auto-run pipeline ─────────────────────────────────────────────────

    async def run_auto_scripts(self) -> None:
        """Run every auto-run script that's pending or modified, in parallel."""
        auto_run_scripts = self.get_auto_run_scripts()
        if not auto_run_scripts:
            click.echo("No auto-run scripts found")
            return

        click.echo(f"Found {len(auto_run_scripts)} auto-run scripts")
        auto_run_scripts.sort(key=lambda x: x[0])

        scripts_to_run: List[Tuple[str, BaseScript]] = []
        for name, script in auto_run_scripts:
            if not script.rerun:
                current_hash = script.calculate_script_hash()
                if await script.tracker.is_executed(script.script_name) and not await script.tracker.is_modified(script.script_name, current_hash):
                    continue
            scripts_to_run.append((name, script))

        if not scripts_to_run:
            click.echo("All auto-run scripts are up to date.")
            return

        # Locks per affected table/collection — alphabetical acquisition order
        # prevents deadlocks between scripts that share dependencies.
        all_affected: set[str] = set()
        for _, script in scripts_to_run:
            all_affected.update(script.affected_tables)
        self.table_locks: Dict[str, asyncio.Lock] = {table: asyncio.Lock() for table in all_affected}

        results = await asyncio.gather(
            *(self._run_script_with_locks(name, script) for name, script in scripts_to_run),
            return_exceptions=True,
        )
        succeeded = sum(1 for r in results if not isinstance(r, Exception))
        failed = len(results) - succeeded
        click.echo(f"\n📊 Execution Summary: {succeeded} succeeded, {failed} failed.")

    async def _run_script_with_locks(self, name: str, script: BaseScript) -> None:
        required = sorted({t for t in script.affected_tables if t in self.table_locks})
        locks = [self.table_locks[t] for t in required]
        async with contextlib.AsyncExitStack() as stack:
            for lock in locks:
                await stack.enter_async_context(lock)
            click.echo(f"  ▶️  Starting: {name} (Locks: {required})")
            try:
                await script.run_script(force_rerun=script.rerun)
                click.echo(f"  ✅ Completed: {name}")
            except Exception as exc:
                logger.error(f"Script failed: {name} - {exc}")
                raise

    # ── History + hash maintenance ────────────────────────────────────────

    async def display_executed_scripts(self, detailed: bool = True) -> None:
        """Print recorded executions, newest first."""
        if not self.script_map:
            self.discover_scripts()
        rows = await self.tracker.list_runs()
        if not rows:
            click.echo("No scripts have been executed yet.")
            return

        click.echo(f"\n📊 Executed Scripts History ({len(rows)} total)")
        click.echo("=" * 120)

        if detailed:
            click.echo(f"{'Script Name':<35} {'Status':<12} {'Updated At':<20} {'Modified':<14} {'Hash'}")
            click.echo("-" * 120)
            for row in rows:
                name = row["script_name"]
                status = row.get("status") or "?"
                status_icon = {"success": "✅", "failed": "❌", "pending": "⏳", "rolled_back": "↩️"}.get(status, "❓")
                updated_at = row.get("updated_at")
                timestamp = updated_at.strftime("%Y-%m-%d %H:%M:%S") if updated_at else "N/A"
                stored_hash = row.get("content_hash") or ""

                if name in self.script_map:
                    current = self.script_map[name].calculate_script_hash()
                    modified = "🔄 CHANGED" if stored_hash and current and current != stored_hash else "✓ Current"
                else:
                    modified = "❓ Missing"

                hash_display = stored_hash[:12] + "..." if stored_hash else "N/A"
                click.echo(f"{name:<35} {status_icon} {status:<10} {timestamp:<20} {modified:<14} {hash_display}")
                err = row.get("error_message")
                if status == "failed" and err:
                    click.echo(f"  └─ Error: {err[:100] + '...' if len(err) > 100 else err}")
        else:
            for row in rows:
                name = row["script_name"]
                status = row.get("status") or "?"
                status_icon = {"success": "✅", "failed": "❌", "pending": "⏳", "rolled_back": "↩️"}.get(status, "❓")
                click.echo(f"{status_icon} {name} - {status}")

        click.echo("\n" + "=" * 120)
        click.echo("\n📝 Legend:")
        click.echo("  ✅ Success  ❌ Failed  ⏳ Pending  ↩️  Rolled Back")
        click.echo("  🔄 CHANGED - Script modified since last execution")
        click.echo("  ✓ Current - Script unchanged")
        click.echo("  ❓ Missing - Script not found in executable directory")

    async def sync_script_hashes(self) -> None:
        """Populate ``content_hash`` for any row that's missing one."""
        if not self.script_map:
            self.discover_scripts()
        rows = await self.tracker.list_runs()
        pending = [r for r in rows if not r.get("content_hash")]
        if not pending:
            click.echo("\n✅ All scripts already have content hashes.")
            return

        click.echo(f"\n🔄 Found {len(pending)} scripts without content hashes")
        click.echo("=" * 80)

        updated = 0
        skipped = 0
        for row in pending:
            name = row["script_name"]
            if name not in self.script_map:
                skipped += 1
                click.echo(f"  ⚠️  Missing: {name:<40} Script file not found")
                continue
            current = self.script_map[name].calculate_script_hash()
            if not current:
                skipped += 1
                click.echo(f"  ⚠️  Failed:  {name:<40} Could not calculate hash")
                continue
            changed = await self.tracker.update_hash(name, current)
            if changed:
                updated += 1
                click.echo(f"  ✅ Updated: {name:<40} Hash: {current[:12]}...")
            else:
                skipped += 1
                click.echo(f"  ⚠️  No-op:   {name:<40} tracker reported no change")

        click.echo("\n" + "=" * 80)
        click.echo("\n📊 Summary:")
        click.echo(f"  ✅ Updated:  {updated} scripts")
        click.echo(f"  ⚠️  Skipped:  {skipped} scripts (missing or failed)")

    # ── Single-script execution ───────────────────────────────────────────

    def list_discovered_scripts(self, detailed: bool = False) -> None:
        """Print every discovered script."""
        if not self.discovered_scripts:
            self.discover_scripts()
        if not self.discovered_scripts:
            click.echo("No scripts discovered")
            return

        sorted_scripts = sorted(self.script_map.items())
        if detailed:
            click.echo(f"\n🚀 Available Scripts ({len(sorted_scripts)} found)")
            click.echo("=" * 145)
            click.echo(f"{'ID':<4} {'Script Name':<30} {'Auto-run':<10} {'Rerun':<8} {'Deprecated':<12} {'Affected':<35} {'Description'}")
            click.echo("-" * 145)
            for idx, (name, script) in enumerate(sorted_scripts, 1):
                auto = "🟢" if script.auto_run else "🔴"
                rerun = "🟢" if script.rerun else "🔴"
                deprecated = "⚠️ Yes" if script.deprecated else "No"
                description = ""
                if script.__class__.__doc__:
                    description = script.__class__.__doc__.strip().split("\n")[0]
                    if len(description) > 35:
                        description = description[:32] + "..."
                tables = list(script.affected_tables)
                tables_str = (", ".join(tables)[:30] + "...") if len(str(tables)) > 30 else ", ".join(tables) if tables else "None"
                click.echo(f"{idx:<4} {name:<30} {auto:<10} {rerun:<8} {deprecated:<12} {tables_str:<35} {description}")
            click.echo("\n" + "=" * 145)
            click.echo("🟢 = Enabled  🔴 = Disabled  ⚠️ = Deprecated")
        else:
            click.echo(f"\n📋 Discovered {len(sorted_scripts)} scripts:")
            click.echo("-" * 60)
            for idx, (name, script) in enumerate(sorted_scripts, 1):
                auto = "🟢" if script.auto_run else "🔴"
                rerun = "🟢" if script.rerun else "🔴"
                deprecated = "⚠️ DEPRECATED" if script.deprecated else ""
                click.echo(f"{idx:>2}. {name:<35} | Auto-run: {auto} | Rerun: {rerun} {deprecated}")

    def resolve_script_identifier(self, identifier: str) -> Optional[str]:
        """Map a script name or 1-based ID to a registered script name."""
        if not self.script_map:
            self.discover_scripts()
        if identifier in self.script_map:
            return identifier
        try:
            idx = int(identifier)
            sorted_names = sorted(self.script_map.keys())
            if 1 <= idx <= len(sorted_names):
                return sorted_names[idx - 1]
        except ValueError:
            pass
        return None

    def run_script_by_name(self, identifier: str, command: str = "run", args: Optional[List[str]] = None) -> None:
        """Dispatch to a script's own Click CLI."""
        script_name = self.resolve_script_identifier(identifier)
        if not script_name:
            click.echo(f"❌ Error: Script '{identifier}' not found.")
            suggestions = self.find_script_suggestions(identifier)
            if suggestions:
                click.echo("🤔 Did you mean one of these?")
                sorted_names = sorted(self.script_map.keys())
                for s in suggestions:
                    click.echo(f"  {sorted_names.index(s) + 1}. {s}")
            else:
                click.echo("📋 Available scripts:")
                for idx, name in enumerate(sorted(self.script_map.keys()), 1):
                    click.echo(f"  {idx}. {name}")
            return

        script = self.script_map[script_name]
        sorted_names = sorted(self.script_map.keys())
        click.echo(f"🚀 Running script #{sorted_names.index(script_name) + 1}: {script_name} ({command})")

        original_argv = sys.argv.copy()
        try:
            sys.argv = [f"scripts.executable.{script_name}", command, *(args or [])]
            script.run_cli()
        except SystemExit:
            pass
        except Exception as exc:
            logger.error(f"Error running script '{script_name}': {exc}")
        finally:
            sys.argv = original_argv

    def find_script_suggestions(self, partial_name: str) -> List[str]:
        if not self.script_map:
            self.discover_scripts()
        return sorted([n for n in self.script_map if partial_name.lower() in n.lower()])


async def run_startup_scripts(scripts_directory: str = "scripts/executable") -> None:
    """Run all auto-run scripts, coordinated by the active tracker's startup lock.

    Multiple worker processes can call this concurrently; only the one that
    wins the lock executes scripts. Others get a friendly skip message.
    """
    runner = ScriptRunner(scripts_directory)
    async with runner.tracker.startup_lock() as acquired:
        if not acquired:
            click.echo("ℹ️  Another worker is already running startup scripts, skipping execution in this worker")
            return
        click.echo("Acquired startup scripts coordination lock, proceeding with auto-run scripts...")
        try:
            await runner.run_auto_scripts()
            click.echo("✅ Auto-run scripts completed successfully")
        except Exception as exc:
            logger.error(f"Error running auto-run scripts: {exc}")


def main() -> None:
    """CLI entry point for the script runner."""
    parser = argparse.ArgumentParser(
        description="Singularity Script Management Utility",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Commands:
  list                              : List all available scripts with IDs
  history                           : Show executed scripts history
  sync-hashes                       : Populate missing content hashes
  startup                           : Run all auto-run scripts
  <script_name> [command] [options] : Run a specific script

Script Commands:
  run      : Execute the script (default)
  status   : Check script execution status
  rollback : Rollback script changes
""",
    )
    parser.add_argument("script_name", nargs="?", help="Script name/ID, or 'list', 'history', 'sync-hashes', 'startup'")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "rollback", "status"])
    parser.add_argument("script_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    runner = ScriptRunner()

    if not args.script_name or args.script_name == "list":
        runner.list_discovered_scripts(detailed=True)
        return
    if args.script_name == "history":
        asyncio.run(runner.display_executed_scripts(detailed=True))
        return
    if args.script_name == "sync-hashes":
        asyncio.run(runner.sync_script_hashes())
        return
    if args.script_name == "startup":
        asyncio.run(run_startup_scripts())
        return

    runner.run_script_by_name(args.script_name, args.command, args.script_args)


if __name__ == "__main__":
    main()
