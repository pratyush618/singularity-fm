"""Singularity CLI — project scaffolding, dev server, and management tools."""

import os
import sys

import click


@click.group()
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
