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
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from fastapi.responses import JSONResponse

from singularity.common.logger import log as logger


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


# ── Visibility ──

_VALID_VISIBILITY = {"public", "protected", "private"}


def _get_visibility(instance: Any, method_name: str) -> str:
    """Get visibility level for a service method. Defaults to 'public'."""
    level = getattr(instance, "visibility", {}).get(method_name, "public")
    if level not in _VALID_VISIBILITY:
        logger.warning(f"Invalid visibility '{level}' for {type(instance).__name__}.{method_name}, defaulting to 'public'")
        return "public"
    return level


# Method-to-event mapping for service events
_METHOD_EVENTS: dict[str, str] = {
    "post": "created",
    "put": "updated",
    "patch": "updated",
    "delete": "removed",
}


def _collect_hooks(
    service_class: type,
    method_name: str,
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
    service_instance: Any,
    method_name: str,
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

        event_data = {"event": f"{ctx.service_name}.{event_name}", "data": ctx.result}

        # Publish to event bus (local + Redis cross-process)
        event_bus = getattr(ctx.acquire, "event_bus", None)
        if event_bus:
            try:
                await event_bus.publish(f"{ctx.service_name}.{event_name}", event_data)
            except Exception as e:
                logger.warning(f"Event bus publish failed: {e}")

        # Also broadcast to WebSocket clients (backward compat)
        ws_manager = getattr(ctx.acquire, "ws_manager", None)
        if ws_manager:
            broadcast = getattr(ws_manager, "broadcast", None)
            if broadcast:
                try:
                    await broadcast(event_data)
                except Exception as e:
                    logger.warning(f"Service event broadcast failed: {e}")

    return _emit_event


# ── Cache key generation ──


def _cache_key(service_name: str, method_name: str, key_template: str | None, kwargs: dict) -> str:
    """Generate a cache key. Uses explicit key if provided, else auto-generates."""
    if key_template:
        return key_template
    kwargs_hash = hashlib.md5(json.dumps(kwargs, sort_keys=True, default=str).encode()).hexdigest()[:12]
    return f"{service_name}:{method_name}:{kwargs_hash}"


# ── Cache hook builders ──


def _build_cache_before_hook(
    service_name: str,
    method_name: str,
    config: dict,
) -> Callable | None:
    """Build a before-hook that short-circuits on cache hit. None if no ttl."""
    if "ttl" not in config:
        return None
    key_template = config.get("key")

    async def _cache_check(ctx: HookContext) -> None:
        deps_cache = getattr(ctx.acquire, "deps_cache", None) if ctx.acquire else None
        if deps_cache is None:
            return
        cached = await deps_cache.get(_cache_key(service_name, method_name, key_template, ctx.kwargs))
        if cached is not None:
            ctx.result = cached

    return _cache_check


def _build_cache_after_hook(
    service_name: str,
    method_name: str,
    config: dict,
    full_config: dict,
) -> Callable | None:
    """Build an after-hook that stores results and/or invalidates keys."""
    ttl = config.get("ttl")
    invalidates: list[str] = config.get("invalidates", [])
    key_template = config.get("key")
    if not ttl and not invalidates:
        return None

    async def _cache_store(ctx: HookContext) -> None:
        deps_cache = getattr(ctx.acquire, "deps_cache", None) if ctx.acquire else None
        if deps_cache is None:
            return
        if ttl and ctx.result is not None:
            await deps_cache.set(_cache_key(service_name, method_name, key_template, ctx.kwargs), ctx.result, ttl_seconds=ttl)
        for target in invalidates:
            target_key = full_config.get(target, {}).get("key")
            if target_key:
                await deps_cache.delete(target_key)

    return _cache_store


def _wrap_with_hooks(
    service_instance: Any,
    method_name: str,
    original_endpoint: Callable,
) -> Callable:
    """
    Wrap a service endpoint with the hook chain.

    If the service has no hooks, cache, exception_filters, or service_events,
    returns the original endpoint unchanged (zero overhead).
    """
    service_class = type(service_instance)
    service_name = getattr(service_instance, "_service_name", "unknown")
    before_hooks, after_hooks, error_hooks = _collect_hooks(service_class, method_name)

    # ── Cache hooks ──
    cache_config: dict = getattr(service_instance, "cache", {})
    if method_name in cache_config:
        method_cache = cache_config[method_name]
        cache_before = _build_cache_before_hook(service_name, method_name, method_cache)
        if cache_before:
            before_hooks = [cache_before] + list(before_hooks)
        cache_after = _build_cache_after_hook(service_name, method_name, method_cache, cache_config)
        if cache_after:
            after_hooks = list(after_hooks) + [cache_after]

    # Append event hook to after chain if applicable
    event_hook = _build_event_hook(service_instance, method_name)
    if event_hook:
        after_hooks = list(after_hooks) + [event_hook]

    # ── Exception filters ──
    exception_filters: dict = getattr(service_instance, "exception_filters", {})

    # No hooks/filters at all — return original endpoint unchanged
    if not before_hooks and not after_hooks and not error_hooks and not exception_filters:
        return original_endpoint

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
                # ── Exception filters (checked before error hooks) ──
                for exc_type, filter_cfg in exception_filters.items():
                    if isinstance(exc, exc_type):
                        return JSONResponse(
                            status_code=filter_cfg.get("status", 500),
                            content={"error": filter_cfg.get("message", str(exc)), "error_type": type(exc).__name__, "detail": str(exc)},
                        )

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
