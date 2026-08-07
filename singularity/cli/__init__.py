"""Singularity CLI — project scaffolding, dev server, and management tools."""

import importlib
import os
import sys
from typing import Optional

import click

# Subcommand groups that live in their own modules, imported only when invoked.
# Some pull in optional extras (`tasks` needs celery) or monkey-patch at import
# time, so importing them eagerly would break a base install and slow every call.
# Help text is declared here so `--help` never has to import them.
_LAZY_GROUPS = {
    "services": ("singularity.cli.services:cli", "Discover, inspect, and manage services."),
    "tasks": ("singularity.cli.tasks:cli", "Run and inspect background tasks."),
    "scripts": ("singularity.cli.scripts:cli", "Create and run management scripts."),
}


class LazyGroup(click.Group):
    """Group that resolves heavyweight subcommands on first use."""

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted([*super().list_commands(ctx), *_LAZY_GROUPS])

    def get_command(self, ctx: click.Context, cmd_name: str) -> Optional[click.Command]:
        entry = _LAZY_GROUPS.get(cmd_name)
        if entry is None:
            return super().get_command(ctx, cmd_name)

        module_name, _, attr = entry[0].partition(":")
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            raise click.ClickException(
                f"The '{cmd_name}' commands need an optional dependency that is not installed.\n"
                f"Install it with:  uv add 'singularity-fm[all]'\n\n"
                f"Missing: {exc.name or exc}"
            ) from exc
        return getattr(module, attr)

    def format_commands(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Render the command list from the static table, importing nothing."""
        rows: list[tuple[str, str]] = []
        for name in self.list_commands(ctx):
            entry = _LAZY_GROUPS.get(name)
            if entry is not None:
                rows.append((name, entry[1]))
                continue
            command = super().get_command(ctx, name)
            if command is None or command.hidden:
                continue
            rows.append((name, command.get_short_help_str()))

        if rows:
            with formatter.section("Commands"):
                formatter.write_dl(rows)


@click.group(cls=LazyGroup)
@click.version_option(package_name="singularity-fm")
def cli():
    """Singularity — convention-based FastAPI microservices framework."""
    pass


# ── Dev command ──


@cli.command()
@click.option("--host", default="0.0.0.0", help="Host to bind to")
@click.option("--port", "-p", default=8000, type=int, help="Port to bind to")
@click.option("--no-heartbeat", is_flag=True, help="Disable RPC heartbeat")
def dev(host, port, no_heartbeat):
    """Start the dev server with hot reload."""
    import uvicorn

    if no_heartbeat:
        os.environ["SINGULARITY_NO_HEARTBEAT"] = "1"

    # Ensure cwd is on sys.path so user's app.py is importable
    cwd = os.getcwd()
    if cwd not in sys.path:
        sys.path.insert(0, cwd)

    click.echo(f"Starting Singularity dev server on {host}:{port}")
    uvicorn.run(
        "app:app.fastapi",
        host=host,
        port=port,
        reload=True,
        reload_excludes=["scripts/*", "tests/*"],
    )


# ── Lazy-loaded subcommands ──


def _register_subcommands():
    """Register subcommands from separate modules."""
    from singularity.cli.new import new
    from singularity.cli.generate import generate

    cli.add_command(new)
    cli.add_command(generate)


_register_subcommands()
