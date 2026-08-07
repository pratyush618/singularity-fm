"""
Unified CLI for Singularity script management.
"""

import asyncio
import sys
from typing import Optional

import click

from singularity.common.errors import format_error
from singularity.scripts.generator import ScriptGenerator
from singularity.scripts.runner import ScriptRunner, run_startup_scripts


@click.group(invoke_without_command=True)
@click.option("--list", "-l", "show_list", is_flag=True, help="List all executed scripts")
@click.pass_context
def cli(ctx, show_list):
    """
    Script Management Utility for Singularity.
    Manages database migrations, data patches, and maintenance scripts.
    """
    if show_list:
        ctx.invoke(list_scripts)
    elif ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


# --- Create Command ---
@cli.command()
@click.argument("script_name")
@click.option("--description", "-d", default="", help="Description of what the script does")
@click.option("--overwrite", "-i", is_flag=True, help="Overwrite existing script if it exists")
def create(script_name: str, description: str, overwrite: bool):
    """
    Create a new script with proper boilerplate code.

    Example:
        scripts create my_maintenance_task -d "Cleans up old logs"
    """
    try:
        generator = ScriptGenerator()
        script_path = generator.create_script(script_name, description, overwrite)

        click.echo(f"Successfully created script: {script_path}")
        click.echo("\nNext steps:")
        click.echo(f"1. Edit logic in: {script_path}")
        click.echo(f"2. Run it with: scripts run {script_name}")

    except Exception as e:
        format_error("Create Failed", str(e))
        sys.exit(1)


# --- Run Command ---
@cli.command()
@click.argument("identifier", required=False)
@click.argument("command", default="run", type=click.Choice(["run", "rollback", "status"]))
@click.argument("extra_args", nargs=-1)
@click.pass_context
def run(ctx, identifier: Optional[str], command: str, extra_args):
    """
    Run an existing script by name or ID.

    Arguments:
        IDENTIFIER: Script name (e.g., 'my_task') or ID (e.g., '1')
        COMMAND: Action to perform (run, rollback, status). Default: run

    Examples:
        scripts run my_task
        scripts run my_task rollback
        scripts run 1 status
    """
    runner = ScriptRunner()

    if not identifier:
        # If no identifier provided, list scripts comfortably
        runner.list_discovered_scripts(detailed=True)
        return

    # Pass extra args effectively
    # Note: script_runner uses sys.argv manipulation for the underlying script execution
    # We pass 'extra_args' list to the run_script_by_name method if supported,
    # but script_runner.run_script_by_name accepts 'args' list.

    runner.run_script_by_name(identifier, command, list(extra_args))


# --- List Command ---
@cli.command(name="list")
@click.option("--detailed/--simple", default=True, help="Show detailed information")
def list_scripts(detailed: bool):
    """List all available executable scripts."""
    runner = ScriptRunner()
    runner.list_discovered_scripts(detailed=detailed)


# --- History Command ---
@cli.command()
def history():
    """Show execution history of scripts."""
    runner = ScriptRunner()
    asyncio.run(runner.display_executed_scripts(detailed=True))


# --- Sync Hashes Command ---
@cli.command(name="sync-hashes")
def sync_hashes():
    """Update script content hashes in the database."""
    runner = ScriptRunner()
    asyncio.run(runner.sync_script_hashes())


# --- Startup Command ---
@cli.command()
def startup():
    """Run all auto-run scripts (used during app startup)."""
    asyncio.run(run_startup_scripts())


def main():
    cli()


if __name__ == "__main__":
    main()
