"""singularity new — scaffold a Singularity project into the current directory.

Mirrors the `uv init` / `cargo init` / `django-admin startproject . ` convention:
Singularity must already be installed, which means a project directory and a
Python environment already exist. `new` only lays down the framework's
expected layout and starter files; existing files are never overwritten.
"""

from __future__ import annotations

import re
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path

import click

TEMPLATE_DIRS = [
    "services",
    "tasks/executable",
    "scripts/executable",
    "models",
    "schemas",
    "middlewares",
    "tests",
]

_PROJECT_NAME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")


def _normalize_project_name(raw: str) -> str:
    """Coerce a directory name into a valid Python distribution name."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw).strip("-_")
    return cleaned or "singularity-project"


@click.command()
@click.argument("name", required=False)
@click.option(
    "--force",
    is_flag=True,
    help="Overwrite existing starter files (pyproject.toml, .env, app.py, settings.py).",
)
def new(name: str | None, force: bool) -> None:
    """Scaffold a Singularity project in the current directory.

    Singularity must already be installed in the active environment, so this
    command only lays down framework files — it does not create or manage the
    Python venv. Pass NAME to override the project name used in pyproject.toml
    and the .env DATABASE_URL; it defaults to the current directory's name.
    """
    project_dir = Path.cwd()
    raw_name = name or project_dir.name
    project_name = _normalize_project_name(raw_name)

    if not _PROJECT_NAME_RE.match(project_name):
        click.echo(
            f"Error: '{project_name}' is not a valid project name. Use letters, numbers, underscores, or hyphens; start with a letter.",
            err=True,
        )
        raise SystemExit(1)

    click.echo(f"Scaffolding '{project_name}' in {project_dir}")

    for d in TEMPLATE_DIRS:
        (project_dir / d).mkdir(parents=True, exist_ok=True)
        parts = Path(d).parts
        for i in range(len(parts)):
            init_file = project_dir / Path(*parts[: i + 1]) / "__init__.py"
            if not init_file.exists():
                init_file.write_text("")

    template_pkg = resources.files("singularity.templates.project")
    created, skipped = _copy_template_files(
        template_pkg,
        project_dir,
        {"{{project_name}}": project_name},
        force=force,
    )

    for path in sorted(created):
        click.echo(f"  created  {path}")
    for path in sorted(skipped):
        click.echo(f"  skipped  {path} (exists; pass --force to overwrite)")

    click.echo("")
    click.echo(f"  Project '{project_name}' scaffolded.")
    click.echo("")
    click.echo("  Next steps:")
    click.echo("    singularity generate service users")
    click.echo("    singularity dev")
    click.echo("")


def _copy_template_files(
    source: Traversable,
    dest: Path,
    replacements: dict[str, str],
    *,
    force: bool,
) -> tuple[list[str], list[str]]:
    """Copy template files into ``dest``, applying string replacements.

    Returns (created_paths, skipped_paths) relative to ``dest``.
    Existing files are skipped unless ``force=True``.
    """
    created: list[str] = []
    skipped: list[str] = []

    for item in source.iterdir():
        item_name = item.name

        if item_name in ("__pycache__", "__init__.py"):
            continue

        out_name = ".env" if item_name == "env.template" else item_name
        dest_path = dest / out_name

        if item.is_file():
            if dest_path.exists() and not force:
                skipped.append(out_name)
                continue
            content = item.read_text()
            for old, new_value in replacements.items():
                content = content.replace(old, new_value)
            dest_path.write_text(content)
            created.append(out_name)
        elif item.is_dir():
            dest_path.mkdir(exist_ok=True)
            sub_created, sub_skipped = _copy_template_files(item, dest_path, replacements, force=force)
            created.extend(f"{out_name}/{p}" for p in sub_created)
            skipped.extend(f"{out_name}/{p}" for p in sub_skipped)

    return created, skipped
