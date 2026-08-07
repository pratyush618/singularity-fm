"""
Tests for the service hooks system.

Tests hook execution (before/after/error), ordering, short-circuiting,
lifecycle methods, and service events — all using inline service classes
and the _wrap_with_hooks function directly.
"""

from unittest.mock import AsyncMock, MagicMock

from singularity.core.hooks import HookContext, _collect_hooks, _wrap_with_hooks


# ── Helper: run a hooked endpoint ──


async def _run_hooked(service_instance, method_name, *args, **kwargs):
    """Wrap a method with hooks and call it."""
    original = getattr(service_instance, method_name)
    wrapped = _wrap_with_hooks(service_instance, method_name, original)
    return await wrapped(*args, **kwargs)


# ── Tests ──


async def test_no_hooks_passthrough():
    """Service with no hooks — method runs unchanged."""

    class PlainService:
        async def get(self):
            return {"status": "ok"}

    svc = PlainService()
    svc._service_name = "plain"
    result = await _run_hooked(svc, "get")
    assert result == {"status": "ok"}


async def test_before_hook_runs():
    """Before hook runs and can observe the context."""
    log = []

    async def track(ctx: HookContext):
        log.append(f"before:{ctx.method}")

    class TrackedService:
        hooks = {"before": {"all": [track]}}

        async def get(self):
            return {"status": "ok"}

    svc = TrackedService()
    svc._service_name = "tracked"
    result = await _run_hooked(svc, "get")
    assert result == {"status": "ok"}
    assert log == ["before:get"]


async def test_before_hook_modifies_kwargs():
    """Before hook can modify ctx.kwargs to transform input."""

    async def inject_user(ctx: HookContext):
        ctx.kwargs["user_id"] = "injected_123"

    class UserService:
        hooks = {"before": {"all": [inject_user]}}

        async def get(self, user_id: str = "default"):
            return {"user_id": user_id}

    svc = UserService()
    svc._service_name = "users"
    result = await _run_hooked(svc, "get")
    assert result["user_id"] == "injected_123"


async def test_before_hook_short_circuits():
    """Before hook sets ctx.result to skip the service method."""
    method_called = False

    async def cached_response(ctx: HookContext):
        ctx.result = {"cached": True}

    class CachedService:
        hooks = {"before": {"all": [cached_response]}}

        async def get(self):
            nonlocal method_called
            method_called = True
            return {"cached": False}

    svc = CachedService()
    svc._service_name = "cached"
    result = await _run_hooked(svc, "get")
    assert result == {"cached": True}
    assert not method_called


async def test_after_hook_transforms_result():
    """After hook can modify ctx.result."""

    async def add_metadata(ctx: HookContext):
        ctx.result["_meta"] = {"hooked": True}

    class MetaService:
        hooks = {"after": {"all": [add_metadata]}}

        async def get(self):
            return {"data": [1, 2, 3]}

    svc = MetaService()
    svc._service_name = "meta"
    result = await _run_hooked(svc, "get")
    assert result == {"data": [1, 2, 3], "_meta": {"hooked": True}}


async def test_error_hook_receives_exception():
    """Error hook gets the exception in ctx.error."""
    captured_error = None

    async def capture_error(ctx: HookContext):
        nonlocal captured_error
        captured_error = ctx.error
        ctx.result = {"error": "handled"}

    class FailingService:
        hooks = {"error": {"all": [capture_error]}}

        async def get(self):
            raise ValueError("something broke")

    svc = FailingService()
    svc._service_name = "failing"
    result = await _run_hooked(svc, "get")
    assert result == {"error": "handled"}
    assert isinstance(captured_error, ValueError)
    assert str(captured_error) == "something broke"


async def test_error_hook_reraises_if_no_result():
    """Error hook that doesn't set ctx.result lets the exception propagate."""
    log = []

    async def log_error(ctx: HookContext):
        log.append(str(ctx.error))

    class FailingService:
        hooks = {"error": {"all": [log_error]}}

        async def get(self):
            raise RuntimeError("boom")

    svc = FailingService()
    svc._service_name = "failing"
    try:
        await _run_hooked(svc, "get")
        assert False, "Should have raised"
    except RuntimeError as e:
        assert str(e) == "boom"
    assert log == ["boom"]


async def test_hook_ordering_all_before_method():
    """'all' hooks run before method-specific hooks."""
    order = []

    async def all_hook(ctx: HookContext):
        order.append("all")

    async def get_hook(ctx: HookContext):
        order.append("get")

    class OrderedService:
        hooks = {"before": {"all": [all_hook], "get": [get_hook]}}

        async def get(self):
            return {"ok": True}

    svc = OrderedService()
    svc._service_name = "ordered"
    await _run_hooked(svc, "get")
    assert order == ["all", "get"]


async def test_method_specific_hook_only_runs_for_that_method():
    """A hook registered for 'post' doesn't run for 'get'."""
    log = []

    async def post_only(ctx: HookContext):
        log.append("post_hook")

    class SelectiveService:
        hooks = {"before": {"post": [post_only]}}

        async def get(self):
            return {"method": "get"}

        async def post(self, data: dict):
            return {"method": "post"}

    svc = SelectiveService()
    svc._service_name = "selective"

    await _run_hooked(svc, "get")
    assert log == []

    await _run_hooked(svc, "post", data={"x": 1})
    assert log == ["post_hook"]


async def test_multiple_before_hooks_chain():
    """Multiple before hooks run in order."""
    order = []

    async def first(ctx: HookContext):
        order.append("first")

    async def second(ctx: HookContext):
        order.append("second")

    async def third(ctx: HookContext):
        order.append("third")

    class ChainedService:
        hooks = {"before": {"all": [first, second, third]}}

        async def get(self):
            return {"ok": True}

    svc = ChainedService()
    svc._service_name = "chained"
    await _run_hooked(svc, "get")
    assert order == ["first", "second", "third"]


async def test_after_hooks_run_on_short_circuit():
    """After hooks still run when a before hook short-circuits."""
    log = []

    async def short_circuit(ctx: HookContext):
        ctx.result = {"short": True}

    async def after_hook(ctx: HookContext):
        log.append("after")

    class ShortService:
        hooks = {
            "before": {"all": [short_circuit]},
            "after": {"all": [after_hook]},
        }

        async def get(self):
            return {"should_not": "run"}

    svc = ShortService()
    svc._service_name = "short"
    result = await _run_hooked(svc, "get")
    assert result == {"short": True}
    assert log == ["after"]


async def test_collect_hooks_empty():
    """_collect_hooks returns empty lists for service with no hooks."""

    class NoHookService:
        pass

    before, after, error = _collect_hooks(NoHookService, "get")
    assert before == []
    assert after == []
    assert error == []


async def test_hook_context_has_acquire():
    """HookContext.acquire is set when the service has one."""
    captured_acquire = None

    async def check_acquire(ctx: HookContext):
        nonlocal captured_acquire
        captured_acquire = ctx.acquire

    class AcquireService:
        hooks = {"before": {"all": [check_acquire]}}

        def __init__(self):
            self.acquire = {"mock": "acquire"}

        async def get(self):
            return {"ok": True}

    svc = AcquireService()
    svc._service_name = "acq"
    await _run_hooked(svc, "get")
    assert captured_acquire == {"mock": "acquire"}


async def test_service_events_emit():
    """Service events auto-emit via ws_manager.broadcast after post()."""
    ws_manager = AsyncMock()

    class EventService:
        service_events = ["created"]

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.ws_manager = ws_manager

        async def post(self, data: dict):
            return {"id": "new_1", "data": data}

    svc = EventService()
    svc._service_name = "items"
    result = await _run_hooked(svc, "post", data={"name": "test"})
    assert result["id"] == "new_1"

    ws_manager.broadcast.assert_awaited_once()
    call_args = ws_manager.broadcast.call_args[0][0]
    assert call_args["event"] == "items.created"
    assert call_args["data"]["id"] == "new_1"


async def test_service_events_no_emit_for_unmapped_method():
    """Service events don't emit for 'get' (no event mapping)."""
    ws_manager = AsyncMock()

    class EventService:
        service_events = ["created"]

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.ws_manager = ws_manager

        async def get(self):
            return {"items": []}

    svc = EventService()
    svc._service_name = "items"
    await _run_hooked(svc, "get")
    ws_manager.broadcast.assert_not_awaited()


async def test_service_events_no_emit_if_event_not_declared():
    """Events don't emit if service_events doesn't include the event type."""
    ws_manager = AsyncMock()

    class EventService:
        service_events = ["removed"]  # only removed, not created

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.ws_manager = ws_manager

        async def post(self, data: dict):
            return {"created": True}

    svc = EventService()
    svc._service_name = "items"
    await _run_hooked(svc, "post", data={})
    ws_manager.broadcast.assert_not_awaited()


async def test_full_hook_chain():
    """Full chain: before → method → after with all phases working together."""
    log = []

    async def before_all(ctx: HookContext):
        log.append("before_all")

    async def before_post(ctx: HookContext):
        log.append("before_post")

    async def after_all(ctx: HookContext):
        log.append("after_all")
        ctx.result["hooked"] = True

    class FullService:
        hooks = {
            "before": {"all": [before_all], "post": [before_post]},
            "after": {"all": [after_all]},
        }

        async def post(self, data: dict):
            log.append("method")
            return {"data": data}

    svc = FullService()
    svc._service_name = "full"
    result = await _run_hooked(svc, "post", data={"x": 1})
    assert log == ["before_all", "before_post", "method", "after_all"]
    assert result == {"data": {"x": 1}, "hooked": True}


# ── Cache hook tests ──


async def test_cache_hit_short_circuits():
    """Cache before-hook returns cached result, skipping the method."""
    method_called = False
    mock_cache = AsyncMock()
    mock_cache.get.return_value = {"cached": True}

    class CachedService:
        cache = {"get": {"ttl": 60, "key": "test:get"}}

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.deps_cache = mock_cache

        async def get(self):
            nonlocal method_called
            method_called = True
            return {"cached": False}

    svc = CachedService()
    svc._service_name = "test"
    result = await _run_hooked(svc, "get")
    assert result == {"cached": True}
    assert not method_called
    mock_cache.get.assert_awaited_once_with("test:get")


async def test_cache_miss_stores_result():
    """Cache miss: method runs, result stored in cache."""
    mock_cache = AsyncMock()
    mock_cache.get.return_value = None

    class CachedService:
        cache = {"get": {"ttl": 120, "key": "test:get"}}

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.deps_cache = mock_cache

        async def get(self):
            return {"data": [1, 2, 3]}

    svc = CachedService()
    svc._service_name = "test"
    result = await _run_hooked(svc, "get")
    assert result == {"data": [1, 2, 3]}
    mock_cache.set.assert_awaited_once_with("test:get", {"data": [1, 2, 3]}, ttl_seconds=120)


async def test_cache_invalidation():
    """Method with 'invalidates' deletes target cache keys after running."""
    mock_cache = AsyncMock()
    mock_cache.get.return_value = None

    class CachedService:
        cache = {
            "get": {"ttl": 60, "key": "items:list"},
            "post": {"invalidates": ["get"]},
        }

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.deps_cache = mock_cache

        async def post(self, data: dict):
            return {"created": True}

    svc = CachedService()
    svc._service_name = "test"
    result = await _run_hooked(svc, "post", data={"x": 1})
    assert result == {"created": True}
    mock_cache.delete.assert_awaited_once_with("items:list")


async def test_cache_no_acquire_graceful():
    """Cache hooks are no-ops when acquire is missing."""

    class CachedService:
        cache = {"get": {"ttl": 60, "key": "test:get"}}

        async def get(self):
            return {"ok": True}

    svc = CachedService()
    svc._service_name = "test"
    result = await _run_hooked(svc, "get")
    assert result == {"ok": True}


async def test_cache_with_auto_key():
    """Cache uses auto-generated key when no explicit key provided."""
    mock_cache = AsyncMock()
    mock_cache.get.return_value = None

    class CachedService:
        cache = {"get": {"ttl": 30}}

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.deps_cache = mock_cache

        async def get(self, user_id: str = "abc"):
            return {"user_id": user_id}

    svc = CachedService()
    svc._service_name = "svc"
    await _run_hooked(svc, "get", user_id="abc")
    # Verify cache.set was called with an auto-generated key
    call_args = mock_cache.set.call_args
    key = call_args[0][0]
    assert key.startswith("svc:get:")


# ── Exception filter tests ──


async def test_exception_filter_catches_matching():
    """Exception filter matches and returns JSONResponse."""
    from fastapi.responses import JSONResponse

    class FilteredService:
        exception_filters = {
            ValueError: {"status": 400, "message": "Bad input"},
        }

        async def get(self):
            raise ValueError("invalid value")

    svc = FilteredService()
    svc._service_name = "filtered"
    result = await _run_hooked(svc, "get")
    assert isinstance(result, JSONResponse)
    assert result.status_code == 400


async def test_exception_filter_no_match_propagates():
    """Unmatched exceptions propagate normally."""

    class FilteredService:
        exception_filters = {
            ValueError: {"status": 400, "message": "Bad input"},
        }

        async def get(self):
            raise RuntimeError("unexpected")

    svc = FilteredService()
    svc._service_name = "filtered"
    try:
        await _run_hooked(svc, "get")
        assert False, "Should have raised"
    except RuntimeError as e:
        assert str(e) == "unexpected"


async def test_exception_filter_subclass_matching():
    """Exception filter matches subclasses via isinstance."""
    from fastapi.responses import JSONResponse

    class CustomError(ValueError):
        pass

    class FilteredService:
        exception_filters = {
            ValueError: {"status": 422, "message": "Validation failed"},
        }

        async def get(self):
            raise CustomError("subclass error")

    svc = FilteredService()
    svc._service_name = "filtered"
    result = await _run_hooked(svc, "get")
    assert isinstance(result, JSONResponse)
    assert result.status_code == 422


async def test_exception_filter_before_error_hooks():
    """Exception filters take precedence over error hooks."""
    from fastapi.responses import JSONResponse

    error_hook_ran = False

    async def error_hook(ctx):
        nonlocal error_hook_ran
        error_hook_ran = True

    class FilteredService:
        hooks = {"error": {"all": [error_hook]}}
        exception_filters = {
            ValueError: {"status": 400, "message": "Caught by filter"},
        }

        async def get(self):
            raise ValueError("test")

    svc = FilteredService()
    svc._service_name = "filtered"
    result = await _run_hooked(svc, "get")
    assert isinstance(result, JSONResponse)
    assert not error_hook_ran


async def test_exception_filter_miss_falls_to_error_hook():
    """When no filter matches, error hooks run as usual."""

    async def handle_error(ctx):
        ctx.result = {"handled": True}

    class FilteredService:
        exception_filters = {
            ValueError: {"status": 400, "message": "Bad input"},
        }
        hooks = {"error": {"all": [handle_error]}}

        async def get(self):
            raise RuntimeError("not a ValueError")

    svc = FilteredService()
    svc._service_name = "filtered"
    result = await _run_hooked(svc, "get")
    assert result == {"handled": True}
