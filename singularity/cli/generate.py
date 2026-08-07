"""singularity generate — scaffolding for services, tasks, and scripts."""

from pathlib import Path

import click


@click.group()
def generate():
    """Generate service, task, or script boilerplate."""
    pass


# ── Service ──


@generate.command()
@click.argument("name")
@click.option("--description", "-d", default="", help="Service description")
@click.option("--template", "-t", "base", default="crud", type=click.Choice(["crud", "minimal", "empty", "webhook"]), help="Base template")
@click.option("--rpc", is_flag=True, help="Enable RPC exposure")
@click.option("--websocket", is_flag=True, help="Add WebSocket endpoint")
@click.option("--auth", is_flag=True, help="Add JWT authentication")
@click.option("--db", is_flag=True, help="Add database session")
def service(name, description, base, rpc, websocket, auth, db):
    """Generate a new service."""
    from singularity.core.generator import ServiceGenerator

    services_dir = Path.cwd() / "services"
    if not services_dir.exists():
        click.echo("Error: No services/ directory found. Are you in a Singularity project?", err=True)
        raise SystemExit(1)

    generator = ServiceGenerator(services_dir=services_dir)

    valid, error = generator.validate_service_name(name)
    if not valid:
        click.echo(f"Error: {error}", err=True)
        raise SystemExit(1)

    path = generator.create_service(
        name=name,
        description=description,
        base=base,
        rpc=rpc,
        websocket=websocket,
        auth=auth,
        db=db,
    )
    click.echo(f"Service created: {path}")


# ── Task ──


@generate.command()
@click.argument("name")
@click.option("--description", "-d", default="", help="Task description")
def task(name, description):
    """Generate a new background task."""
    from singularity.tasks.generator import TaskGenerator

    tasks_dir = Path.cwd() / "tasks" / "executable"
    if not tasks_dir.exists():
        click.echo("Error: No tasks/executable/ directory found. Are you in a Singularity project?", err=True)
        raise SystemExit(1)

    generator = TaskGenerator(tasks_dir=tasks_dir)

    valid, error = generator.validate_task_name(name)
    if not valid:
        click.echo(f"Error: {error}", err=True)
        raise SystemExit(1)

    path = generator.create_task(name, description)
    click.echo(f"Task created: {path}")
