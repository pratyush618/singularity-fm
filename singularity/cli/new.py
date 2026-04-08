"""singularity new — scaffold a new project."""

import os
import shutil
from importlib import resources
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


@click.command()
@click.argument("name")
def new(name: str):
  """Create a new Singularity project."""
  project_dir = Path(name) if os.path.isabs(name) else Path.cwd() / name
  project_name = project_dir.name  # Use just the directory name, not full path

  if project_dir.exists():
    click.echo(f"Error: Directory '{project_name}' already exists.", err=True)
    raise SystemExit(1)

  click.echo(f"Creating project '{project_name}'...")

  # Create project directory
  project_dir.mkdir(parents=True)

  # Create subdirectories
  for d in TEMPLATE_DIRS:
    (project_dir / d).mkdir(parents=True, exist_ok=True)
    # Add __init__.py to each directory and its parents
    parts = Path(d).parts
    for i in range(len(parts)):
      init_file = project_dir / Path(*parts[: i + 1]) / "__init__.py"
      if not init_file.exists():
        init_file.write_text("")

  # Copy template files with substitution
  template_pkg = resources.files("singularity.templates.project")
  _copy_template_files(template_pkg, project_dir, {"{{project_name}}": project_name})

  # Print success message
  click.echo("")
  click.echo(f"  Project '{project_name}' created successfully!")
  click.echo("")
  click.echo("  Get started:")
  click.echo(f"    cd {project_name}")
  click.echo("    uv sync")
  click.echo("    singularity dev")
  click.echo("")
  click.echo("  Generate a service:")
  click.echo("    singularity generate service users")
  click.echo("")


def _copy_template_files(source, dest: Path, replacements: dict):
  """Copy template files, applying string replacements."""
  for item in source.iterdir():
    item_name = item.name

    # Skip __pycache__ and __init__.py (we create our own)
    if item_name in ("__pycache__", "__init__.py"):
      continue

    # Rename env.template -> .env
    out_name = ".env" if item_name == "env.template" else item_name
    dest_path = dest / out_name

    if item.is_file():
      content = item.read_text()
      for old, new in replacements.items():
        content = content.replace(old, new)
      dest_path.write_text(content)
    elif item.is_dir():
      dest_path.mkdir(exist_ok=True)
      _copy_template_files(item, dest_path, replacements)
