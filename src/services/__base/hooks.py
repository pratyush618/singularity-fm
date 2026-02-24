"""
Service hooks — composable middleware for service methods.

Provides before/after/error hooks that run around service method calls,
inspired by FeatherJS. Hooks are declared as a class attribute on services:

    class UsersService:
        hooks = {
            "before": {"all": [authenticate], "delete": [require_admin]},
            "after": {"all": [log_response]},
            "error": {"all": [handle_error]},
        }

Hook functions are async and receive a HookContext:

    async def authenticate(ctx: HookContext):
        if not ctx.kwargs.get("token"):
            raise HTTPException(status_code=401)
"""

import functools
from dataclasses import dataclass, field
from typing import Any, Callable

from common.logger import log as logger


@dataclass
class HookContext:
  """Context object passed through the hook chain."""

  service: Any
  """The service instance."""

  service_name: str
  """Service name (e.g. 'users')."""

  method: str
  """HTTP method name (e.g. 'get', 'post')."""

  args: tuple
  """Positional args passed to the endpoint."""

  kwargs: dict[str, Any] = field(default_factory=dict)
  """Keyword args passed to the endpoint (mutable — before hooks can modify)."""

  result: Any = None
  """Method result. Set after method runs; after hooks can modify.
  Before hooks can set this to short-circuit (skip the method)."""

  error: Exception | None = None
  """Exception, if any. Set in error hooks."""

  acquire: Any = None
  """The Acquire instance (if the service has one)."""


# Method-to-event mapping for service events
_METHOD_EVENTS: dict[str, str] = {
  "post": "created",
  "put": "updated",
  "patch": "updated",
  "delete": "removed",
}


def _collect_hooks(
  service_class: type, method_name: str,
) -> tuple[list[Callable], list[Callable], list[Callable]]:
  """
  Collect hooks for a specific method from the service class.

  Returns (before_hooks, after_hooks, error_hooks) with 'all' hooks
  followed by method-specific hooks.
  """
  hooks_dict: dict = getattr(service_class, "hooks", {})
  if not hooks_dict:
    return [], [], []

  before: list[Callable] = []
  after: list[Callable] = []
  error: list[Callable] = []

  for phase, target in [("before", before), ("after", after), ("error", error)]:
    phase_hooks = hooks_dict.get(phase, {})
    target.extend(phase_hooks.get("all", []))
    target.extend(phase_hooks.get(method_name, []))

  return before, after, error


def _build_event_hook(
  service_instance: Any, method_name: str,
) -> Callable | None:
  """
  Build an internal after-hook for auto-emitting service events.

  Returns None if the service doesn't declare service_events
  or the method doesn't map to an event.
  """
  service_events: list[str] = getattr(service_instance, "service_events", [])
  if not service_events:
    return None

  event_name = _METHOD_EVENTS.get(method_name)
  if not event_name or event_name not in service_events:
    return None

  async def _emit_event(ctx: HookContext) -> None:
    if ctx.acquire is None:
      return
    ws_manager = getattr(ctx.acquire, "ws_manager", None)
    if ws_manager is None:
      return
    broadcast = getattr(ws_manager, "broadcast", None)
    if broadcast is None:
      return
    try:
      await broadcast({
        "event": f"{ctx.service_name}.{event_name}",
        "data": ctx.result,
      })
    except Exception as e:
      logger.warning(f"Service event broadcast failed: {e}")

  return _emit_event


def _wrap_with_hooks(
  service_instance: Any,
  method_name: str,
  original_endpoint: Callable,
) -> Callable:
  """
  Wrap a service endpoint with the hook chain.

  If the service has no hooks and no service_events, returns the
  original endpoint unchanged (zero overhead).
  """
  service_class = type(service_instance)
  before_hooks, after_hooks, error_hooks = _collect_hooks(service_class, method_name)

  # Append event hook to after chain if applicable
  event_hook = _build_event_hook(service_instance, method_name)
  if event_hook:
    after_hooks = list(after_hooks) + [event_hook]

  # No hooks at all — return original endpoint unchanged
  if not before_hooks and not after_hooks and not error_hooks:
    return original_endpoint

  service_name = getattr(service_instance, "_service_name", "unknown")
  acquire = getattr(service_instance, "acquire", None)

  @functools.wraps(original_endpoint)
  async def _hooked_endpoint(*args: Any, **kwargs: Any) -> Any:
    ctx = HookContext(
      service=service_instance,
      service_name=service_name,
      method=method_name,
      args=args,
      kwargs=kwargs,
      acquire=acquire,
    )

    # ── Before hooks ──
    for hook in before_hooks:
      try:
        await hook(ctx)
      except Exception as exc:
        _log_hook_error("before", hook, service_name, method_name, exc)
        raise
      if ctx.result is not None:
        # Short-circuit: skip the service method, still run after hooks
        break

    # ── Service method ──
    if ctx.result is None:
      try:
        ctx.result = await original_endpoint(*ctx.args, **ctx.kwargs)
      except Exception as exc:
        # ── Error hooks ──
        ctx.error = exc
        for hook in error_hooks:
          try:
            await hook(ctx)
          except Exception as hook_exc:
            _log_hook_error("error", hook, service_name, method_name, hook_exc)
            raise
          if ctx.result is not None:
            # Error swallowed — return the result
            return ctx.result
        # No error hook handled it — re-raise
        raise

    # ── After hooks ──
    for hook in after_hooks:
      try:
        await hook(ctx)
      except Exception as exc:
        _log_hook_error("after", hook, service_name, method_name, exc)
        raise

    return ctx.result

  return _hooked_endpoint


def _log_hook_error(
  phase: str,
  hook: Callable,
  service_name: str,
  method_name: str,
  exc: Exception,
) -> None:
  """Log a hook failure with diagnostic context."""
  hook_name = getattr(hook, "__name__", repr(hook))
  hook_module = getattr(hook, "__module__", "unknown")
  hook_doc = (getattr(hook, "__doc__", "") or "").strip().split("\n")[0]

  logger.error(
    f"Hook failed: {phase} hook '{hook_name}' on {service_name}.{method_name} — {exc}",
    hook=hook_name,
    hook_module=hook_module,
    hook_doc=hook_doc,
    phase=phase,
    service=service_name,
    method=method_name,
  )
