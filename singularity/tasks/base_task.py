"""
Task decorator for defining background tasks.

Provides the @task decorator that wraps plain functions into Celery-compatible
tasks with built-in notification support and .on_complete callback chaining.

Usage:
    from singularity.tasks import task

    @task(name="send_email", notify=["log", "callback"])
    def send_email(to: str, subject: str, body: str) -> dict:
        return {"message_id": "123"}

    @send_email.on_complete
    def handle_result(status: str, result: dict, meta: dict):
        if status == "success":
            print(f"Email sent: {result['message_id']}")
"""

import inspect
from typing import Any, Callable, Dict, List, Optional


class TaskWrapper:
    """Wraps a task function with metadata and notification configuration.

    This is the object returned by the @task decorator. It stores the original
    function, task configuration, and any registered callbacks.

    Attributes:
      name: Unique task identifier.
      fn: The original task function.
      description: Human-readable description.
      notify_channels: List of notification channel names to dispatch on completion.
      max_retries: Maximum number of retry attempts.
      retry_delay: Seconds between retries.
      time_limit: Hard timeout in seconds.
      on_complete_fn: Callback registered via .on_complete decorator.
      params: Extracted parameter metadata from the function signature.
    """

    def __init__(
        self,
        fn: Callable,
        name: str,
        description: str = "",
        notify: Optional[List[str]] = None,
        notify_config: Optional[Dict[str, Dict[str, Any]]] = None,
        max_retries: int = 3,
        retry_delay: int = 60,
        time_limit: int = 3600,
    ):
        self.fn = fn
        self.name = name
        self.description = description or fn.__doc__ or ""
        self.notify_channels: List[str] = notify or []
        self.notify_config: Dict[str, Dict[str, Any]] = notify_config or {}
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.time_limit = time_limit
        self.on_complete_fn: Optional[Callable] = None
        self.params: List[Dict[str, Any]] = self._extract_params(fn)

        # Preserve original function metadata
        self.__name__ = fn.__name__
        self.__doc__ = fn.__doc__
        self.__module__ = fn.__module__

    def _extract_params(self, fn: Callable) -> List[Dict[str, Any]]:
        """Extract parameter metadata from the function signature.

        Uses inspect.signature to introspect the decorated function and build
        a list of parameter descriptors. This runs once at decoration time.

        Returns:
          List of dicts, each with keys: name, type, default, required, kind.
        """
        sig = inspect.signature(fn)
        params = []
        for pname, param in sig.parameters.items():
            # Resolve type annotation to a readable string
            annotation = param.annotation
            if annotation is inspect.Parameter.empty:
                type_str = "any"
            elif hasattr(annotation, "__name__"):
                type_str = annotation.__name__
            else:
                type_str = str(annotation)

            # Resolve default value
            has_default = param.default is not inspect.Parameter.empty
            default_val = param.default if has_default else None

            params.append({
                "name": pname,
                "type": type_str,
                "default": default_val,
                "required": not has_default
                and param.kind
                not in (
                    inspect.Parameter.VAR_POSITIONAL,
                    inspect.Parameter.VAR_KEYWORD,
                ),
                "kind": param.kind.name,
            })
        return params

    def on_complete(self, fn: Callable) -> Callable:
        """Decorator to register a completion callback.

        The callback receives (status, result, meta) and runs synchronously
        inside the Celery worker after the task finishes.

        Args:
          fn: Callback function with signature (status: str, result: dict, meta: dict) -> None

        Returns:
          The original callback function (unchanged).

        Usage:
          @my_task.on_complete
          def handle_result(status, result, meta):
              ...
        """
        self.on_complete_fn = fn
        return fn

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Execute the wrapped task function directly (used by Celery worker)."""
        return self.fn(*args, **kwargs)

    def __repr__(self) -> str:
        return f"<TaskWrapper name={self.name!r} notify={self.notify_channels}>"


# Global registry of all decorated tasks
_task_registry: Dict[str, TaskWrapper] = {}


def task(
    name: str,
    notify: Optional[List[str]] = None,
    notify_config: Optional[Dict[str, Dict[str, Any]]] = None,
    description: str = "",
    max_retries: int = 3,
    retry_delay: int = 60,
    time_limit: int = 3600,
) -> Callable:
    """Decorator to define a background task.

    Wraps a plain sync function into a TaskWrapper and registers it
    in the global task registry for auto-discovery by TaskRunner.

    Args:
      name: Unique task identifier (used for submission and Celery routing).
      notify: List of notification channel names (e.g. ["log", "callback", "websocket", "webhook"]).
      notify_config: Per-channel configuration dict. Keys are channel names, values are
        config dicts passed to the channel. Example:
        {"webhook": {"url": "https://hooks.example.com/my-task"}}
      description: Human-readable description of the task's purpose.
      max_retries: Maximum retry attempts on failure (default: 3).
      retry_delay: Seconds between retries (default: 60).
      time_limit: Hard timeout in seconds (default: 3600).

    Returns:
      A decorator that wraps the function in a TaskWrapper.

    Usage:
      @task(name="process_payment", notify=["log", "callback"])
      def process_payment(order_id: str, amount: float) -> dict:
          ...
    """

    def decorator(fn: Callable) -> TaskWrapper:
        wrapper = TaskWrapper(
            fn=fn,
            name=name,
            description=description,
            notify=notify,
            notify_config=notify_config,
            max_retries=max_retries,
            retry_delay=retry_delay,
            time_limit=time_limit,
        )
        _task_registry[name] = wrapper
        return wrapper

    return decorator


def get_task_registry() -> Dict[str, TaskWrapper]:
    """Return the global task registry."""
    return _task_registry
