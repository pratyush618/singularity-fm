"""
CLI tool for creating new tasks with proper boilerplate code.
Generates tasks that follow the standard pattern.
"""

import os
import re
from pathlib import Path
from typing import Optional

# Add the parent directory to the path so we can import from src
parent_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
# No need to insert if running via unit tests or installed package, but good for direct execution
# However, we rely on running via `tasks` command which handles path or `uv run`.


class TaskGenerator:
    """Generator for creating new tasks with proper boilerplate."""

    def __init__(self, tasks_dir: str | Path | None = None):
        self.tasks_dir = Path(tasks_dir) if tasks_dir else Path(__file__).parent.parent / "executable"

    def validate_task_name(self, name: str) -> tuple[bool, Optional[str]]:
        """
        Validate the task name follows Python naming conventions (snake_case).
        """
        if not name or not name.strip():
            return False, "Task name cannot be empty"

        name = name.strip()

        if not re.match(r"^[a-z][a-z0-9_]*$", name):
            return False, "Task name must start with a letter and contain only lowercase letters, numbers, and underscores"

        if len(name) < 3:
            return False, "Task name must be at least 3 characters long"

        import keyword

        if keyword.iskeyword(name):
            return False, f"'{name}' is a Python keyword and cannot be used as a task name"

        task_path = self.tasks_dir / f"{name}.py"
        if task_path.exists():
            return False, f"Task file '{name}.py' already exists in {self.tasks_dir}"

        # Also check directories for multi-file tasks
        if (self.tasks_dir / name).exists():
            return False, f"Task directory '{name}' already exists in {self.tasks_dir}"

        return True, None

    def get_task_template(self, task_name: str, description: str) -> str:
        """Generate the task template with proper substitutions."""
        if not description.strip():
            description = f"TODO: Add description for {task_name} task"

        template = f'''"""
{description}
"""

from typing import Dict, Any
from singularity.common.logger import logger
from singularity.tasks import task


@task(name="{task_name}", description="{description}")
def {task_name}(param: str) -> Dict[str, Any]:
    """
    {description}

    Args:
        param: TODO — describe this parameter.
    """
    logger.info("Starting {task_name} task", param=param)

    # TODO: Implement task logic here
    result = {{"status": "completed", "param": param}}

    return result


@{task_name}.on_complete
def on_{task_name}_complete(status: str, result: Any, meta: Dict[str, Any]):
    """
    Optional: Handle task completion.
    """
    if status == "success":
        logger.info("{task_name} succeeded", result=result)
    else:
        logger.error("{task_name} failed")
'''
        return template

    def create_task(self, task_name: str, description: str, overwrite: bool = False) -> Path:
        """
        Create a new task file with the proper template.
        """
        # Validate task name
        is_valid, error_msg = self.validate_task_name(task_name)
        if not is_valid and not overwrite:
            # If overwrite is True, we only care if syntax is valid, existence doesn't matter
            # But if existence check failed, error_msg contains "already exists"
            if error_msg and "already exists" not in error_msg:
                raise ValueError(error_msg)
        elif not is_valid:
            # overwrite=False, so any error is fatal
            raise ValueError(error_msg)

        task_path = self.tasks_dir / f"{task_name}.py"

        # Check existence again for overwrite safety if relying on validate_task_name
        # (simpler logic: validate name syntax separately, check existence separately)

        # Re-validate syntax only
        if not re.match(r"^[a-z][a-z0-9_]*$", task_name):
            raise ValueError("Invalid task name syntax")

        if task_path.exists() and not overwrite:
            raise FileExistsError(f"Task '{task_name}.py' already exists. Use --overwrite to replace it.")

        template_content = self.get_task_template(task_name, description)

        try:
            # Ensure directory exists
            self.tasks_dir.mkdir(parents=True, exist_ok=True)

            with open(task_path, "w", encoding="utf-8") as f:
                f.write(template_content)

            return task_path

        except Exception as e:
            raise RuntimeError(f"Failed to create task file: {e}")
