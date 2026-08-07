"""Singularity CLI — project scaffolding, dev server, and management tools."""

import importlib
import os
import sys
from typing import Optional

import click

# Subcommand groups that live in their own modules, imported only when invoked.
# `tasks` applies gevent monkey-patching at import time, so eager registration
# would impose it on every CLI call.
_LAZY_GROUPS = {
  "services": "singularity.cli.services:cli",
  "tasks": "singularity.cli.tasks:cli",
  "scripts": "singularity.cli.scripts:cli",
}


class LazyGroup(click.Group):
  """Group that resolves heavyweight subcommands on first use."""

  def list_commands(self, ctx: click.Context) -> list[str]:
    return sorted([*super().list_commands(ctx), *_LAZY_GROUPS])

  def get_command(self, ctx: click.Context, cmd_name: str) -> Optional[click.Command]:
    target = _LAZY_GROUPS.get(cmd_name)
    if target is None:
      return super().get_command(ctx, cmd_name)

    module_name, _, attr = target.partition(":")
    group = getattr(importlib.import_module(module_name), attr)
    group.short_help = group.__doc__.strip().splitlines()[0] if group.__doc__ else ""
    return group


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
