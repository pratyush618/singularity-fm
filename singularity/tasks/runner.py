"""
Task runner for auto-discovery, registration, and execution of tasks.

The TaskRunner scans tasks/ for @task-decorated functions, registers
them as Celery tasks, and provides a submit() method for the service layer.
"""

import importlib
import os
import time
from typing import Any, Callable, Dict, List, Optional

from singularity.common import logger

# from singularity.common.celery import get_celery_app; celery_app = get_celery_app()
from .base_task import TaskWrapper, get_task_registry
from .notifications import NotificationRegistry
from .notifications.callback_channel import CallbackChannel
from .notifications.log_channel import LogChannel
from .notifications.webhook_channel import WebhookChannel
from .notifications.websocket_channel import WebSocketChannel


class TaskRunner:
    """Discovers, registers, and manages background tasks.

    This is the main interface used by services to submit tasks.
    It's injected into the Acquire DI container as `acquire.tasks`.

    Usage:
      # In a service
      class MyService:
          def __init__(self, acquire: Acquire):
              self.tasks = acquire.tasks

          async def post(self, ...):
              ref = self.tasks.submit("send_email", to="x@y.com", subject="Hi")
              return {"task_id": ref.id}
    """

    def __init__(self, tasks_dir: str | None = None):
        self.task_map: Dict[str, TaskWrapper] = {}
        self._tasks_dir = tasks_dir
        self._notification_registry = self._init_notification_registry()
        self._celery_tasks_registered = False

    def _init_notification_registry(self) -> NotificationRegistry:
        """Initialize the built-in notification channels."""
        registry = NotificationRegistry()
        registry.register("callback", CallbackChannel())
        registry.register("log", LogChannel())
        registry.register("websocket", WebSocketChannel())
        registry.register("webhook", WebhookChannel())
        return registry

    def register_notification_channel(self, name: str, channel: Any) -> None:
        """Register a custom notification channel.

        Allows developers to add their own notification channels beyond
        the built-in ones (callback, log, websocket, webhook).

        Args:
          name: Channel name (used in @task(notify=[...]))
          channel: Instance implementing NotificationChannel
        """
        self._notification_registry.register(name, channel)

    def discover_tasks(self, register: bool = True) -> Dict[str, TaskWrapper]:
        """Discover all @task-decorated functions in tasks/executable/.

        Supports two task structures:
          1. Single-file: executable/my_task.py
          2. Multi-file:  executable/complex_task/__init__.py (+ helper modules)

        For multi-file tasks, all .py files in the directory are imported,
        allowing the @task decorator in any file to register the task.

        Args:
          register: Whether to register discovered tasks with Celery (triggers Celery init).
                    Set to False for CLI listing or inspection.

        Returns:
          Dictionary mapping task names to their TaskWrapper instances.
        """
        if self._tasks_dir:
            executable_dir = self._tasks_dir
        else:
            executable_dir = os.path.join(os.getcwd(), "tasks", "executable")

        if not os.path.isdir(executable_dir):
            logger.warning("No tasks/executable/ directory found, skipping task discovery")
            return self.task_map

        for item in os.listdir(executable_dir):
            if item.startswith("__"):
                continue

            item_path = os.path.join(executable_dir, item)

            if os.path.isdir(item_path):
                # Multi-file task directory — import all .py files
                self._discover_in_directory(item_path, f"tasks.executable.{item}")
            elif item.endswith(".py") and os.path.isfile(item_path):
                # Single-file task
                module_name = f"tasks.executable.{item[:-3]}"
                self._import_task_module(module_name)

        # Collect all registered tasks
        self.task_map = get_task_registry().copy()

        if self.task_map and register:
            logger.debug(f"Discovered {len(self.task_map)} task(s)", tasks=list(self.task_map.keys()))

        # Register with Celery
        if register:
            self._register_celery_tasks()

        return self.task_map

    def _discover_in_directory(self, directory: str, module_prefix: str) -> None:
        """Recursively discover tasks in a subdirectory."""
        for item in os.listdir(directory):
            if item.startswith("__"):
                continue
            item_path = os.path.join(directory, item)
            if item.endswith(".py") and os.path.isfile(item_path):
                module_name = f"{module_prefix}.{item[:-3]}"
                self._import_task_module(module_name)
            elif os.path.isdir(item_path):
                self._discover_in_directory(item_path, f"{module_prefix}.{item}")

    def _import_task_module(self, module_name: str) -> None:
        """Import a module to trigger @task decorator registration."""
        try:
            importlib.import_module(module_name)
        except Exception as e:
            logger.debug(f"Failed to import task module {module_name}: {e}")

    def _register_celery_tasks(self) -> None:
        """Register discovered tasks with Celery.

        Creates a Celery task for each TaskWrapper that wraps execution
        with timing, error handling, and notification dispatch.
        """
        if self._celery_tasks_registered:
            return

        for task_name, wrapper in self.task_map.items():
            self._register_single_task(task_name, wrapper)

        self._celery_tasks_registered = True

    def _register_single_task(self, task_name: str, wrapper: TaskWrapper) -> None:
        """Register a single task with Celery."""
        from singularity.common.celery import get_celery_app

        celery_app = get_celery_app()

        runner = self  # capture reference for closure

        @celery_app.task(
            name=task_name,
            bind=True,
            max_retries=wrapper.max_retries,
            default_retry_delay=wrapper.retry_delay,
            time_limit=wrapper.time_limit,
        )
        def celery_task_fn(self_celery, *args, **kwargs):
            """Celery task wrapper with notification dispatch."""
            # Extract internal meta from kwargs
            meta = kwargs.pop("_meta", {}) or {}
            on_complete_submit = kwargs.pop("_on_complete", None)

            # Inject the decorator-registered on_complete into meta for the callback channel
            if wrapper.on_complete_fn:
                meta["_on_complete_fn"] = wrapper.on_complete_fn
            if on_complete_submit:
                meta["_on_complete"] = on_complete_submit

            # Execute the task function
            start_time = time.time()
            status = "success"
            result = None
            error = None

            try:
                # Provide sync DB session via kwargs if the function accepts it
                result = wrapper.fn(*args, **kwargs)
            except Exception as e:
                status = "failure"
                error = str(e)
                logger.error(
                    "Task execution failed",
                    task_name=task_name,
                    error=error,
                    error_type=type(e).__name__,
                )
                raise
            finally:
                duration_ms = (time.time() - start_time) * 1000

                # Dispatch notifications
                if wrapper.notify_channels:
                    runner._notification_registry.dispatch(
                        channel_names=wrapper.notify_channels,
                        task_name=task_name,
                        status=status,
                        result=result,
                        error=error,
                        duration_ms=duration_ms,
                        meta=meta,
                        notify_config=wrapper.notify_config,
                    )

            return result

    def submit(
        self,
        task_name: str,
        *args: Any,
        _meta: Optional[Dict[str, Any]] = None,
        _countdown: Optional[int] = None,
        _on_complete: Optional[Callable] = None,
        **kwargs: Any,
    ) -> Any:
        """Submit a task for background execution.

        Args:
          task_name: The unique task identifier (as defined in @task(name=...)).
          *args: Positional arguments forwarded to the task function.
          _meta: Contextual metadata (user_id, org_id, webhook_url, etc.)
                 passed through to notification channels.
          _countdown: Delay in seconds before the task starts.
          _on_complete: Ad-hoc callback function invoked on completion
                        (in addition to any @task.on_complete callback).
          **kwargs: Keyword arguments forwarded to the task function.

        Returns:
          Celery AsyncResult reference (has .id for task tracking).

        Raises:
          ValueError: If the task_name is not found in the registry.
          TypeError: If required parameters are missing.
        """
        if task_name not in self.task_map:
            raise ValueError(
                f"Task '{task_name}' not found. Available tasks: {list(self.task_map.keys())}. Did you forget to import the task module?"
            )

        wrapper = self.task_map[task_name]

        # Validate required params against the task's introspected signature
        self._validate_params(wrapper, args, kwargs)

        # Pack meta and callback into kwargs for Celery serialization
        # Note: _on_complete callable can only work if tasks run in the same process
        # or if the callable is importable. For cross-process, use named callbacks.
        kwargs["_meta"] = _meta or {}
        if _on_complete:
            # Store the function reference — works for in-process execution
            kwargs["_on_complete"] = _on_complete

        logger.info(
            "Submitting task",
            task_name=task_name,
            args_count=len(args),
            countdown=_countdown,
        )

        from singularity.common.celery import get_celery_app

        celery_app = get_celery_app()

        result = celery_app.send_task(
            task_name,
            args=args,
            kwargs=kwargs,
            countdown=_countdown,
        )

        logger.info(
            "Task submitted",
            task_name=task_name,
            task_id=result.id if hasattr(result, "id") else "unknown",
        )

        return result

    def _validate_params(self, wrapper: TaskWrapper, args: tuple, kwargs: dict) -> None:
        """Validate submitted arguments against the task's parameter schema.

        Checks that all required parameters are satisfied by the provided
        positional and keyword arguments. On failure, raises a TypeError
        with a clear description of the expected parameters.
        """
        params = wrapper.params
        if not params:
            return

        # Count how many positional-or-keyword params are covered by *args
        positional_params = [p for p in params if p["kind"] in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD")]
        args_covered = min(len(args), len(positional_params))

        # Find required params not satisfied by either args or kwargs
        missing = []
        for i, p in enumerate(positional_params):
            if not p["required"]:
                continue
            if i < args_covered:
                continue  # covered by positional arg
            if p["name"] in kwargs:
                continue  # covered by kwarg
            missing.append(p)

        # Also check keyword-only required params
        for p in params:
            if p["kind"] == "KEYWORD_ONLY" and p["required"] and p["name"] not in kwargs:
                missing.append(p)

        if missing:
            param_lines = []
            for p in params:
                if p["kind"] in ("VAR_POSITIONAL", "VAR_KEYWORD"):
                    continue
                req = "required" if p["required"] else f"default={p['default']!r}"
                param_lines.append(f"  {p['name']}: {p['type']} ({req})")

            sig = "\n".join(param_lines)
            missing_names = ", ".join(m["name"] for m in missing)
            raise TypeError(f"Task '{wrapper.name}' missing required parameter(s): {missing_names}\nExpected parameters:\n{sig}")

    def get_task(self, task_name: str) -> Optional[TaskWrapper]:
        """Get a task wrapper by name for introspection."""
        return self.task_map.get(task_name)

    def list_tasks(self) -> List[Dict[str, Any]]:
        """List all registered tasks with their metadata."""
        return [
            {
                "name": wrapper.name,
                "description": wrapper.description,
                "notify_channels": wrapper.notify_channels,
                "max_retries": wrapper.max_retries,
                "time_limit": wrapper.time_limit,
                "params": wrapper.params,
            }
            for wrapper in self.task_map.values()
        ]

    def get_task_info(self, task_name: str) -> Optional[Dict[str, Any]]:
        """Get comprehensive info about a task including its parameters.

        Args:
          task_name: The unique task identifier.

        Returns:
          Dict with full task metadata, or None if not found.
        """
        wrapper = self.task_map.get(task_name)
        if not wrapper:
            return None
        return {
            "name": wrapper.name,
            "description": wrapper.description,
            "params": wrapper.params,
            "notify_channels": wrapper.notify_channels,
            "max_retries": wrapper.max_retries,
            "retry_delay": wrapper.retry_delay,
            "time_limit": wrapper.time_limit,
            "has_on_complete": wrapper.on_complete_fn is not None,
        }
