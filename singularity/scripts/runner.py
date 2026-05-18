#!/usr/bin/env python3
"""
Script runner utility for discovering and executing auto-run scripts.
This module provides functionality to automatically run scripts marked with auto_run=True
during application startup.
"""

import argparse
import asyncio
import contextlib
import importlib
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import click
from sqlalchemy import text

from singularity.common.logger import logger
from singularity.db.engine import get_async_session
from singularity.scripts.base_script import BaseScript


class ScriptRunner:
  """
  Utility class for discovering and running scripts.
  Supports both auto-run functionality and manual script execution.
  """

  def __init__(self, scripts_directory: str = "scripts/executable"):
    """
    Initialize the script runner.

    Args:
        scripts_directory: Directory containing executable scripts
    """
    self.scripts_directory = scripts_directory
    self.discovered_scripts: List[Tuple[str, BaseScript]] = []
    self.script_map: Dict[str, BaseScript] = {}

  def discover_scripts(self) -> List[Tuple[str, BaseScript]]:
    """
    Discover all Python scripts in the executable directory and instantiate them.

    Returns:
        List of tuples containing (script_name, script_instance)
    """
    scripts_path = Path(self.scripts_directory)
    if not scripts_path.exists():
      return []

    discovered = []

    # Get all Python files in the executable directory
    for script_file in scripts_path.glob("*.py"):
      if script_file.name.startswith("__"):  # Skip __init__.py and similar
        continue

      script_name = script_file.stem
      module_path = f"scripts.executable.{script_name}"

      try:
        # Import the module
        module = importlib.import_module(module_path)

        # Look for classes that inherit from BaseScript
        for attr_name in dir(module):
          attr = getattr(module, attr_name)

          # Check if it's a class that inherits from BaseScript (but not BaseScript itself)
          if isinstance(attr, type) and issubclass(attr, BaseScript) and attr is not BaseScript:
            try:
              # Instantiate the script
              script_instance = attr()
              discovered.append((script_name, script_instance))
              self.script_map[script_name] = script_instance
              # Discovered script (silent)
              break  # Assume one script class per file
            except Exception as e:
              logger.error(f"Failed to instantiate script {script_name}: {e}")

      except Exception as e:
        logger.error(f"Failed to import script module {module_path}: {e}")

    self.discovered_scripts = discovered
    return discovered

  def get_auto_run_scripts(self) -> List[Tuple[str, BaseScript]]:
    """
    Get all scripts that are marked for auto-run.

    Returns:
        List of tuples containing (script_name, script_instance) for auto-run scripts
    """
    if not self.discovered_scripts:
      self.discover_scripts()

    auto_run_scripts = []

    for name, script_instance in self.discovered_scripts:
      if script_instance.auto_run:
        if script_instance.deprecated:
          click.echo(f"⚠️  Skipping deprecated auto-run script: {name}")
          continue
        auto_run_scripts.append((name, script_instance))

    return auto_run_scripts

  async def run_auto_scripts(self) -> None:
    """
    Run all scripts that are marked for auto-run.
    Scripts are executed in parallel where possible, based on table dependencies.
    """
    auto_run_scripts = self.get_auto_run_scripts()

    if not auto_run_scripts:
      click.echo("No auto-run scripts found")
      return

    click.echo(f"Found {len(auto_run_scripts)} auto-run scripts")

    # Sort scripts by name for consistent processing order
    auto_run_scripts.sort(key=lambda x: x[0])

    # Check executed status first to filter out scripts that don't need to run
    # This optimization prevents acquiring DB connections for scripts that seek to skip
    scripts_to_run = []

    async with get_async_session()() as db:
      for name, script in auto_run_scripts:
        # Skip if force rerun is False and already executed
        if not script.rerun:
          already_executed = await script.check_script_executed(db)
          script_modified = await script.check_script_modified(db)

          if already_executed and not script_modified:
            continue

        scripts_to_run.append((name, script))

    if not scripts_to_run:
      click.echo("All auto-run scripts are up to date.")
      return

    # Identify all unique tables and create locks for them
    all_affected_tables = set()
    for _, script in scripts_to_run:
      all_affected_tables.update(script.affected_tables)

    # Dictionary mapping table names to asyncio Locks
    self.table_locks: Dict[str, asyncio.Lock] = {table: asyncio.Lock() for table in all_affected_tables}

    # Launch all scripts in parallel, letting the locks handle synchronization
    tasks = []
    for name, script in scripts_to_run:
      tasks.append(self._run_script_with_locks(name, script))

    # Wait for all scripts to complete
    # return_exceptions=True ensures one failure doesn't cancel others
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Process results (logging is done within _run_script_with_locks)
    failed_count = 0
    success_count = 0
    for result in results:
      if isinstance(result, Exception):
        failed_count += 1
      else:
        success_count += 1

    click.echo(f"\n📊 Execution Summary: {success_count} succeeded, {failed_count} failed.")

  async def _run_script_with_locks(self, name: str, script: BaseScript) -> None:
    """
    Run a single script, acquiring necessary table locks first.
    Acquires locks in alphabetical order to prevent deadlocks.
    """
    required_tables = sorted(list(set(script.affected_tables)))
    locks_to_acquire = [self.table_locks[table] for table in required_tables if table in self.table_locks]

    # Use AsyncExitStack to acquire a dynamic number of locks
    async with contextlib.AsyncExitStack() as stack:
      # Acquire all locks
      for lock in locks_to_acquire:
        await stack.enter_async_context(lock)

      # Once all locks are acquired, run the scriptSafely
      click.echo(f"  ▶️  Starting: {name} (Locks: {required_tables})")
      try:
        await script.run_script(force_rerun=script.rerun)
        click.echo(f"  ✅ Completed: {name}")
      except Exception as e:
        logger.error(f"Script failed: {name} - {e}")
        raise e

  def list_discovered_scripts(self, detailed: bool = False) -> None:
    """
    List all discovered scripts with their auto-run status and assigned IDs.

    Args:
        detailed: Whether to show detailed information including descriptions
    """
    if not self.discovered_scripts:
      self.discover_scripts()

    if not self.discovered_scripts:
      click.echo("No scripts discovered")
      return

    # Sort scripts for consistent ID assignment
    sorted_scripts = sorted(self.script_map.items())

    if detailed:
      click.echo(f"\n🚀 Available Scripts ({len(sorted_scripts)} found)")
      click.echo("=" * 145)
      click.echo(f"{'ID':<4} {'Script Name':<30} {'Auto-run':<10} {'Rerun':<8} {'Deprecated':<12} {'Affected Tables':<35} {'Description'}")
      click.echo("-" * 145)

      for idx, (script_name, script) in enumerate(sorted_scripts, 1):
        auto_run = "🟢" if script.auto_run else "🔴"
        rerun = "🟢" if script.rerun else "🔴"
        deprecated = "⚠️ Yes" if script.deprecated else "No"

        if script.__class__.__doc__:
          description = script.__class__.__doc__.strip().split("\n")[0]
          # Truncate long descriptions
          if len(description) > 35:
            description = description[:32] + "..."

        # Get affected tables (triggers inference if needed)
        tables = list(script.affected_tables)
        tables_str = ", ".join(tables)[:30] + "..." if len(str(tables)) > 30 else ", ".join(tables) if tables else "None"

        click.echo(f"{idx:<4} {script_name:<30} {auto_run:<10} {rerun:<8} {deprecated:<12} {tables_str:<35} {description}")

      click.echo("\n" + "=" * 145)
      click.echo("📋 Usage Examples:")
      click.echo("  scripts list                    # Show this list")
      click.echo("  scripts <script_name>           # Run script by name")
      click.echo("  scripts <ID>                    # Run script by ID")
      click.echo("  scripts <script_name> status    # Check script status")
      click.echo("  scripts <script_name> rollback  # Rollback script")
      click.echo("  scripts 1 run --force           # Run script ID 1 with force")
      click.echo("\n🔧 Commands: run (default), status, rollback")
      click.echo("🟢 = Enabled  🔴 = Disabled  ⚠️ = Deprecated")
    else:
      click.echo(f"\n📋 Discovered {len(sorted_scripts)} scripts:")
      click.echo("-" * 60)

      for idx, (script_name, script_instance) in enumerate(sorted_scripts, 1):
        auto_run_status = "🟢" if script_instance.auto_run else "🔴"
        rerun_status = "🟢" if script_instance.rerun else "🔴"
        deprecated_status = "⚠️ DEPRECATED" if script_instance.deprecated else ""

        click.echo(f"{idx:>2}. {script_name:<35} | Auto-run: {auto_run_status} | Rerun: {rerun_status} {deprecated_status}")

      click.echo("\n💡 Use 'scripts list' for detailed view with descriptions")

  def resolve_script_identifier(self, identifier: str) -> Optional[str]:
    """
    Resolve script identifier (name or ID) to script name.

    Args:
        identifier: Script name or numeric ID

    Returns:
        Script name if found, None otherwise
    """
    if not self.script_map:
      self.discover_scripts()

    # Check if it's a script name directly
    if identifier in self.script_map:
      return identifier

    # Check if it's a numeric ID
    try:
      script_id = int(identifier)
      sorted_scripts = sorted(self.script_map.keys())
      if 1 <= script_id <= len(sorted_scripts):
        return sorted_scripts[script_id - 1]
    except ValueError:
      pass

    return None

  def run_script_by_name(self, identifier: str, command: str = "run", args: Optional[List[str]] = None) -> None:
    """
    Run a specific script by name or ID.

    Args:
        identifier: Script name or numeric ID
        command: Command to execute (run, rollback, status)
        args: Additional arguments to pass to the script
    """
    script_name = self.resolve_script_identifier(identifier)

    if not script_name:
      click.echo(f"❌ Error: Script '{identifier}' not found.")

      # Check if it looks like an ID
      try:
        script_id = int(identifier)
        sorted_scripts = sorted(self.script_map.keys())
        click.echo(f"💡 Available script IDs: 1-{len(sorted_scripts)}")
      except ValueError:
        # It's not a number, show suggestions
        suggestions = self.find_script_suggestions(identifier)

        if suggestions:
          click.echo("🤔 Did you mean one of these?")
          sorted_scripts = sorted(self.script_map.keys())
          for suggestion in suggestions:
            script_id = sorted_scripts.index(suggestion) + 1
            click.echo(f"  {script_id}. {suggestion}")
        else:
          click.echo("📋 Available scripts:")
          for idx, name in enumerate(sorted(self.script_map.keys()), 1):
            click.echo(f"  {idx}. {name}")
      return

    script_instance = self.script_map[script_name]

    # Show what we're about to run
    sorted_scripts = sorted(self.script_map.keys())
    script_id = sorted_scripts.index(script_name) + 1
    click.echo(f"🚀 Running script #{script_id}: {script_name} ({command})")

    try:
      # Prepare arguments for the script CLI
      script_args = [command]
      if args:
        script_args.extend(args)

      # Temporarily modify sys.argv to pass arguments to the script
      original_argv = sys.argv.copy()
      sys.argv = [f"scripts.executable.{script_name}"] + script_args

      # Run the script's CLI
      script_instance.run_cli()

    except SystemExit:
      # Expected when script completes normally
      pass
    except Exception as e:
      logger.error(f"Error running script '{script_name}': {e}")
    finally:
      # Restore original argv
      sys.argv = original_argv

  def find_script_suggestions(self, partial_name: str) -> List[str]:
    """
    Find script name suggestions based on partial input.

    Args:
        partial_name: Partial script name to match

    Returns:
        List of matching script names
    """
    if not self.script_map:
      self.discover_scripts()

    suggestions = []
    for script_name in self.script_map.keys():
      if partial_name.lower() in script_name.lower():
        suggestions.append(script_name)

    return sorted(suggestions)

  async def display_executed_scripts(self, detailed: bool = True) -> None:
    """
    Display all executed scripts from the database with their status and metadata.

    Args:
        detailed: Whether to show detailed information
    """
    async with get_async_session()() as db:
      if not self.script_map:
        self.discover_scripts()

      try:
        # Fetch all executed scripts from database
        result = await db.execute(
          text("""
            SELECT script_name, status, executed_at, updated_at, error_message, content_hash
            FROM script_run_tracker
            ORDER BY updated_at DESC
          """)
        )
        rows = result.fetchall()

        if not rows:
          click.echo("No scripts have been executed yet.")
          return

        click.echo(f"\n📊 Executed Scripts History ({len(rows)} total)")
        click.echo("=" * 120)

        if detailed:
          click.echo(f"{'Script Name':<35} {'Status':<12} {'Executed At':<20} {'Modified':<10} {'Hash'}")
          click.echo("-" * 120)

          for row in rows:
            script_name, status, executed_at, updated_at, error_message, content_hash = row

            # Status indicator
            status_icon = {"success": "✅", "failed": "❌", "pending": "⏳", "rolled_back": "↩️"}.get(status, "❓")

            # Check if script is modified (if we have it in our script map)
            modified_indicator = ""
            if script_name in self.script_map:
              script_instance = self.script_map[script_name]
              current_hash = script_instance.calculate_script_hash()
              if content_hash and current_hash != content_hash:
                modified_indicator = "🔄 CHANGED"
              else:
                modified_indicator = "✓ Current"
            else:
              modified_indicator = "❓ Missing"

            # Format timestamp
            timestamp = updated_at.strftime("%Y-%m-%d %H:%M:%S") if updated_at else "N/A"

            # Truncate hash for display
            hash_display = content_hash[:12] + "..." if content_hash else "N/A"

            click.echo(f"{script_name:<35} {status_icon} {status:<10} {timestamp:<20} {modified_indicator:<10} {hash_display}")

            # Show error message if failed
            if status == "failed" and error_message:
              click.echo(f"  └─ Error: {error_message[:100]}..." if len(error_message) > 100 else f"  └─ Error: {error_message}")

        else:
          # Simple view
          for row in rows:
            script_name, status, executed_at, updated_at, error_message, content_hash = row
            status_icon = {"success": "✅", "failed": "❌", "pending": "⏳", "rolled_back": "↩️"}.get(status, "❓")
            click.echo(f"{status_icon} {script_name} - {status}")

        click.echo("\n" + "=" * 120)
        click.echo("\n📝 Legend:")
        click.echo("  ✅ Success  ❌ Failed  ⏳ Pending  ↩️  Rolled Back")
        click.echo("  🔄 CHANGED - Script modified since last execution")
        click.echo("  ✓ Current - Script unchanged")
        click.echo("  ❓ Missing - Script not found in executable directory")

      except Exception as e:
        logger.error(f"Failed to fetch executed scripts: {e}")

  async def sync_script_hashes(self) -> None:
    """
    Populate missing content hashes for scripts that were executed before hash tracking.
    This updates the database with current file hashes for scripts with NULL content_hash.
    """
    async with get_async_session()() as db:
      try:
        # Fetch all scripts without hashes
        result = await db.execute(
          text("""
            SELECT script_name, status
            FROM script_run_tracker
            WHERE content_hash IS NULL
            ORDER BY script_name
          """)
        )
        rows = result.fetchall()

        if not rows:
          click.echo("\n✅ All scripts already have content hashes.")
          return

        click.echo(f"\n🔄 Found {len(rows)} scripts without content hashes")
        click.echo("=" * 80)

        # Discover scripts to get their instances
        if not self.script_map:
          self.discover_scripts()

        updated_count = 0
        missing_count = 0

        for row in rows:
          script_name, status = row

          # Check if script exists in our script map
          if script_name in self.script_map:
            script_instance = self.script_map[script_name]
            current_hash = script_instance.calculate_script_hash()

            if current_hash:
              # Update the hash in database
              await db.execute(
                text("""
                  UPDATE script_run_tracker
                  SET content_hash = :content_hash,
                      updated_at = CURRENT_TIMESTAMP
                  WHERE script_name = :script_name
                """),
                {"script_name": script_name, "content_hash": current_hash},
              )
              await db.commit()
              updated_count += 1
              click.echo(f"  ✅ Updated: {script_name:<40} Hash: {current_hash[:12]}...")
            else:
              missing_count += 1
              click.echo(f"  ⚠️  Failed:  {script_name:<40} Could not calculate hash")
          else:
            missing_count += 1
            click.echo(f"  ⚠️  Missing: {script_name:<40} Script file not found")

        click.echo("\n" + "=" * 80)
        click.echo("\n📊 Summary:")
        click.echo(f"  ✅ Updated:  {updated_count} scripts")
        click.echo(f"  ⚠️  Skipped:  {missing_count} scripts (missing or failed)")
        click.echo("\n💡 Tip: Missing scripts won't auto-rerun on changes until their files are restored.")

      except Exception as e:
        await db.rollback()
        logger.error(f"Failed to sync script hashes: {e}")


# Convenience function for application startup
async def run_startup_scripts(scripts_directory: str = "scripts/executable") -> None:
  """
  Convenience function to run all auto-run scripts during application startup.
  Uses PostgreSQL advisory locks to ensure only one worker process executes scripts
  when running with multiple Gunicorn/Uvicorn workers.

  Args:
      scripts_directory: Directory containing executable scripts
  """
  # Use a unique advisory lock key for startup scripts coordination
  # This ensures only one worker process executes startup scripts across all instances
  STARTUP_SCRIPTS_LOCK_KEY = 1234567890  # Unique integer key for advisory lock

  async with get_async_session()() as db:
    try:
      # Try to acquire PostgreSQL advisory lock (non-blocking)
      # pg_try_advisory_lock returns true if lock acquired, false if already held
      result = await db.execute(text("SELECT pg_try_advisory_lock(:lock_key)"), {"lock_key": STARTUP_SCRIPTS_LOCK_KEY})
      lock_acquired = result.scalar()

      if not lock_acquired:
        click.echo("ℹ️  Another worker is already running startup scripts, skipping execution in this worker")
        return

      click.echo("Acquired startup scripts coordination lock, proceeding with auto-run scripts...")

      # Only the worker that acquired the lock runs the scripts
      runner = ScriptRunner(scripts_directory)
      await runner.run_auto_scripts()
      click.echo("✅ Auto-run scripts completed successfully")

    except Exception as e:
      logger.error(f"Error running auto-run scripts: {e}")
      # Continue even if one script fails
      pass
    finally:
      # Explicitly release the advisory lock (though it would be auto-released on connection close)
      with contextlib.suppress(Exception):
        await db.execute(text("SELECT pg_advisory_unlock(:lock_key)"), {"lock_key": STARTUP_SCRIPTS_LOCK_KEY})


def main():
  """
  Main CLI entry point for the script runner.
  """
  parser = argparse.ArgumentParser(
    description="Script Management Utility for definable.backend",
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

Examples:
  ./scripts list                              # List all scripts
  ./scripts history                           # Show execution history
  ./scripts sync-hashes                       # Populate missing hashes
  ./scripts startup                           # Run all auto-run scripts

  ./scripts ensure_model_props                # Run script (default: run)
  ./scripts ensure_model_props status         # Check status
  ./scripts ensure_model_props run --force    # Force rerun
  ./scripts ensure_model_props rollback       # Rollback changes

  ./scripts 1 run                             # Run script by ID
  ./scripts populate_plan_settings run        # Run by name

Notes:
  - Scripts auto-rerun when modified (hash-based detection)
  - Use 'history' to see which scripts changed
  - Use 'sync-hashes' after migration to populate existing script hashes
        """,
  )

  parser.add_argument(
    "script_name",
    nargs="?",
    help="Script name or ID to run (use 'list', 'history', 'sync-hashes', or 'startup')",
  )

  parser.add_argument(
    "command", nargs="?", default="run", choices=["run", "rollback", "status"], help="Command to execute on the script (default: run)"
  )

  parser.add_argument("script_args", nargs=argparse.REMAINDER, help="Additional arguments to pass to the script")

  args = parser.parse_args()

  runner = ScriptRunner()

  # Handle special commands
  if not args.script_name or args.script_name == "list":
    runner.list_discovered_scripts(detailed=True)
    return

  if args.script_name == "history":
    import asyncio

    asyncio.run(runner.display_executed_scripts(detailed=True))
    return

  if args.script_name == "sync-hashes":
    import asyncio

    asyncio.run(runner.sync_script_hashes())
    return

  if args.script_name == "startup":
    import asyncio

    asyncio.run(run_startup_scripts())
    return

  # Run the specified script (handles both names and IDs)
  runner.run_script_by_name(args.script_name, args.command, args.script_args)


if __name__ == "__main__":
  main()
