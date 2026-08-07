"""
CLI for managing and executing background tasks.
Exposes TaskRunner functionality via command line.
"""

import sys

# CRITICAL: Parse pool argument FIRST to apply gevent monkey patching before any imports
# This must happen before ANY other imports that use socket/threading
pool_type = "threads"  # default
for i, arg in enumerate(sys.argv):
    if arg == "--pool" and i + 1 < len(sys.argv):
        pool_type = sys.argv[i + 1]
        break

if pool_type == "gevent":
    try:
        from gevent import monkey

        monkey.patch_all()
        # We can't use click here yet as imports are restricted
        # print("Gevent monkey patching applied successfully")
    except ImportError:
        # Rich not yet importable here (pre-import phase), use plain print
        print("Error: gevent is not installed. Install with: uv add gevent")
        sys.exit(1)

import json
import platform
import subprocess
from typing import Optional

import click

from singularity.common.errors import format_error
from celery.result import AsyncResult


@click.group(invoke_without_command=True)
@click.option("--list", "-l", "show_list", is_flag=True, help="List all available tasks")
@click.pass_context
def cli(ctx, show_list):
    """
    Task Management Utility.
    Manage, list, run, and serve background tasks.
    """
    if show_list:
        ctx.invoke(list_tasks)
    elif ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


# --- List Command ---
@cli.command(name="list")
def list_tasks():
    """List all available background tasks."""
    try:
        from singularity.tasks.runner import TaskRunner

        runner = TaskRunner()
        # Skip registration for cleaner output
        tasks = runner.discover_tasks(register=False)

        if not tasks:
            click.echo("No tasks found.")
            return

        click.echo(f"Found {len(tasks)} tasks:")
        click.echo("-" * 70)
        click.echo(f"{'Name':<25} | {'Description':<30} | {'Params':<6}")
        click.echo("-" * 70)

        for name, wrapper in tasks.items():
            desc = (wrapper.description or "").split("\n")[0][:28]
            param_count = len([p for p in wrapper.params if p["kind"] not in ("VAR_POSITIONAL", "VAR_KEYWORD")])
            click.echo(f"{name:<25} | {desc:<30} | {param_count}")

        click.echo()
        click.echo("Use 'tasks info <task_name>' for parameter details.")

    except Exception as e:
        format_error("List Failed", f"Could not list tasks: {e}")


# --- Info Command ---
@cli.command()
@click.argument("task_name")
def info(task_name: str):
    """
    Show detailed info and parameters for a task.

    Displays the function signature, parameter types, defaults,
    and task configuration so you know exactly what to pass.
    """
    try:
        from singularity.tasks.runner import TaskRunner

        runner = TaskRunner()
        tasks = runner.discover_tasks(register=False)

        wrapper = tasks.get(task_name)
        if not wrapper:
            available = list(tasks.keys())
            hint = f"Available tasks: {', '.join(available)}" if available else "No tasks discovered."
            format_error(
                "Task Not Found",
                f"Task '{task_name}' not found.",
                hint=f"{hint}\n\nRun: tasks list",
            )
            return

        # Header
        click.echo()
        click.echo(f"Task: {wrapper.name}")
        desc = (wrapper.description or "").strip()
        if desc:
            click.echo(f"    {desc}")
        click.echo()

        # Parameters table
        params = wrapper.params
        if not params:
            click.echo("    No parameters.")
        else:
            click.echo("    Parameters:")
            click.echo(f"    {'-' * 50}")
            click.echo(f"    {'Name':<15} {'Type':<10} {'Required':<10} {'Default':<12}")
            click.echo(f"    {'-' * 50}")
            for p in params:
                if p["kind"] in ("VAR_POSITIONAL", "VAR_KEYWORD"):
                    prefix = "*" if p["kind"] == "VAR_POSITIONAL" else "**"
                    click.echo(f"    {prefix}{p['name']:<14} {p['type']:<10} {'-':<10} {'-':<12}")
                else:
                    req = "Y" if p["required"] else ""
                    default = repr(p["default"]) if p["default"] is not None else "-"
                    click.echo(f"    {p['name']:<15} {p['type']:<10} {req:<10} {default:<12}")

        # Config
        click.echo()
        click.echo("    Config:")
        notify = ", ".join(wrapper.notify_channels) if wrapper.notify_channels else "none"
        click.echo(f"      Notifications: {notify}")
        click.echo(f"      Max Retries: {wrapper.max_retries} | Retry Delay: {wrapper.retry_delay}s | Time Limit: {wrapper.time_limit}s")
        click.echo()

    except Exception as e:
        format_error("Info Failed", f"Could not get task info: {e}")


# --- Create Command ---
@cli.command()
@click.argument("task_name")
@click.option("--description", "-d", default="", help="Description of the task")
@click.option("--overwrite", "-i", is_flag=True, help="Overwrite existing task file")
def create(task_name: str, description: str, overwrite: bool):
    """
    Create a new task file with boilerplate.

    TASK_NAME must be snake_case (e.g., 'send_email').
    """
    try:
        from singularity.tasks.generator import TaskGenerator

        generator = TaskGenerator()
        path = generator.create_task(task_name, description, overwrite)
        click.echo(f"Created task: {path}")
        click.echo(f"Run it with: tasks run {task_name}")

    except Exception as e:
        format_error("Create Failed", str(e))


# --- Run Command ---
@cli.command()
@click.argument("task_name")
@click.argument("args", nargs=-1)
@click.option("--kwargs", "-k", help="JSON dictionary of keyword arguments")
@click.option("--countdown", "-c", type=int, help="Countdown in seconds")
def run(task_name: str, args, kwargs: Optional[str], countdown: Optional[int]):
    """
    Trigger a task manually.

    ARGS: Positional arguments for the task.
    """
    try:
        from singularity.tasks.runner import TaskRunner

        runner = TaskRunner()
        runner.discover_tasks()  # Ensure registration

        # Parse kwargs
        kw = {}
        if kwargs:
            parsed = None
            try:
                parsed = json.loads(kwargs)
            except json.JSONDecodeError:
                try:
                    import ast

                    parsed = ast.literal_eval(kwargs)
                except (ValueError, SyntaxError):
                    format_error(
                        "Invalid Arguments",
                        "Could not parse --kwargs as JSON or Python dict.",
                        hint=f"Received: {kwargs!r}\n\nExpected format: " + '\'{"key": "value"}\'',
                    )
                    return

            if not isinstance(parsed, dict):
                format_error("Invalid Arguments", "kwargs must be a dictionary, not a list or scalar.")
                return
            kw = parsed

        # Submit
        result = runner.submit(task_name, *args, _countdown=countdown, **kw)

        click.echo(f"Task submitted: {task_name}")
        click.echo(f"ID: {result.id}")
        click.echo(f"Check status: tasks result {result.id}")

    except ValueError as e:
        format_error("Task Error", str(e))
    except Exception as e:
        format_error("Unexpected Error", str(e))


# --- Result Command ---
@cli.command()
@click.argument("task_id")
def result(task_id: str):
    """Check the status and result of a task."""
    try:
        from singularity.common.celery import get_celery_app

        res = AsyncResult(task_id, app=get_celery_app())

        state = res.state
        click.echo(f"Task ID: {task_id}")
        click.echo(f"State: {state}")

        if state == "SUCCESS":
            click.echo(f"Result: {res.result}")
        elif state == "FAILURE":
            click.echo(f"Error: {res.result}")
        elif state == "REVOKED":
            click.echo("Task was revoked")

    except Exception as e:
        format_error("Result Check Failed", str(e))


# --- Worker Command ---
@cli.command(name="worker")
@click.option("--concurrency", type=int, default=2, help="Number of concurrent worker processes")
@click.option("--loglevel", type=click.Choice(["debug", "info", "warning", "error", "critical"]), default="info", help="Logging level")
@click.option("--queues", default="celery", help="Comma-separated list of queues to consume from")
@click.option("--hostname", help="Set custom hostname for the worker")
@click.option("--max-tasks-per-child", type=int, default=1000, help="Max tasks per child process")
@click.option("--prefetch-multiplier", type=int, default=1, help="Prefetch multiplier")
@click.option("--pool", type=click.Choice(["prefork", "eventlet", "gevent", "threads", "solo"]), default="threads", help="Pool implementation")
@click.option("--autoscale", help="Enable autoscaling (max,min)")
@click.option("--beat", is_flag=True, help="Enable Celery Beat scheduler")
def worker(concurrency, loglevel, queues, hostname, max_tasks_per_child, prefetch_multiplier, pool, autoscale, beat):
    """Start a Celery worker instance."""

    click.echo("=" * 60)
    click.echo("Starting Celery Worker (via tasks CLI)")
    click.echo("=" * 60)
    click.echo(f"Concurrency: {concurrency}")
    click.echo(f"Log Level: {loglevel}")
    click.echo(f"Queues: {queues}")
    click.echo(f"Pool: {pool}")

    # Imports inside function
    from singularity.common.celery import get_celery_app
    from singularity.tasks.runner import TaskRunner

    celery_app = get_celery_app()

    # Discovery
    click.echo("Discovering tasks...")
    runner = TaskRunner()
    # Must register for worker execution
    discovered = runner.discover_tasks(register=True)
    click.echo(f"Registered {len(discovered)} tasks with Celery")

    # Build worker arguments
    worker_args = [
        "--loglevel",
        loglevel,
        "--queues",
        queues,
        "--pool",
        pool,
        "--max-tasks-per-child",
        str(max_tasks_per_child),
        "--prefetch-multiplier",
        str(prefetch_multiplier),
    ]

    if hostname:
        worker_args.extend(["--hostname", hostname])
    else:
        import socket

        worker_args.extend(["--hostname", f"worker@{socket.gethostname()}"])

    if autoscale:
        worker_args.extend(["--autoscale", autoscale])
    elif concurrency:
        worker_args.extend(["--concurrency", str(concurrency)])

    beat_process = None

    if beat and platform.system() == "Windows":
        # Windows Beat workaround
        click.echo("Starting Celery Beat as separate process (Windows)...")
        beat_cmd = [sys.executable, "-m", "celery", "-A", "common.q:celery_app", "beat", "--loglevel", loglevel]
        # We need to ensure CWD is correct (should be project root)
        beat_process = subprocess.Popen(beat_cmd)
    elif beat:
        worker_args.append("--beat")

    try:
        # Start worker
        celery_app.worker_main(["worker"] + worker_args)
    except KeyboardInterrupt:
        click.echo("\nStopping Celery worker...")
    except Exception as e:
        format_error(
            "Worker Failed",
            "Could not start Celery worker.",
            hint=(
                f"Original error: {e}\n\n"
                "Common causes:\n"
                "1. Redis/broker is not running\n"
                "2. Port conflict with another worker\n"
                "3. Missing task modules"
            ),
        )
        sys.exit(1)
    finally:
        if beat_process:
            click.echo("Stopping Celery Beat process...")
            beat_process.terminate()
            beat_process.wait()


def main():
    cli()


if __name__ == "__main__":
    main()
