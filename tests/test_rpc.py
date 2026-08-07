"""Tests for the RPC subsystem: registration, dispatch, wire encoding, and the inbound guard."""

import httpx
import pytest
from fastapi import FastAPI

from singularity.core.hooks import HookContext
from singularity.core.manager import Manager
from singularity.rpc import transport
from singularity.rpc.exceptions import RPCAccessDenied, RPCMethodNotFound, RPCRemoteError, RPCServiceUnavailable
from singularity.rpc.guard import RPCGuardMiddleware
from singularity.rpc.models import RemoteServiceEntry
from singularity.rpc.proxy import RPCProxy, _resolve_method_convention
from singularity.rpc.registry import RPCRegistry, join_path


# ── Helpers ──


class _StubPool:
    """Stands in for the transport's client pool, returning one ASGI-bound client."""

    def __init__(self, client: httpx.AsyncClient):
        self._client = client

    def get(self, key=None) -> httpx.AsyncClient:
        return self._client


@pytest.fixture
def route_to(monkeypatch):
    """Route every outbound RPC call to an in-process ASGI app instead of the network."""

    def _bind(app) -> httpx.AsyncClient:
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        monkeypatch.setattr(transport, "_clients", _StubPool(client))
        return client

    return _bind


def _register(registry: RPCRegistry, name: str, instance, segments=None, **kwargs) -> None:
    instance._service_name = name
    registry.register(name, instance, segments or [name], **kwargs)


# ── Registration & introspection ──


def test_endpoints_follow_the_app_prefix():
    """Published endpoints must use the prefix the app actually mounts, not a hardcoded /api."""

    class Svc:
        rpc_exposed = True

        async def get(self): ...

    registry = RPCRegistry()
    _register(registry, "widgets", Svc(), ["v1", "widgets"], prefix="/v2")

    spec = registry.generate_spec()
    assert spec["services"]["widgets"]["methods"]["get"]["endpoint"].endswith("/v2/v1/widgets")
    assert registry._local["widgets"].route_prefix == "/v2/v1/widgets"


def test_patch_is_exposed():
    class Svc:
        async def patch(self, data: dict): ...

    assert "patch" in RPCRegistry()._introspect_methods(Svc())


def test_websocket_routes_are_not_rpc_methods():
    """ws= entries are not callable over HTTP RPC and must stay out of the spec."""

    class Svc:
        http_exposed = ["ws=live", "get=stats"]

        async def ws_live(self, websocket): ...
        async def get_stats(self): ...

    methods = RPCRegistry()._introspect_methods(Svc())
    assert "get_stats" in methods
    assert "ws_live" not in methods


def test_malformed_http_exposed_is_skipped():
    class Svc:
        http_exposed = ["broken", "get=ok"]

        async def get_ok(self): ...

    assert set(RPCRegistry()._introspect_methods(Svc())) == {"get_ok"}


def test_join_path():
    assert join_path("/api", ["v1", "users"]) == "/api/v1/users"
    assert join_path("api/", ["users"]) == "/api/users"
    assert join_path("", ["users"]) == "/users"


# ── Local dispatch ──


async def test_local_call_runs_hooks():
    """A local RPC call must run the same hook chain an HTTP request would."""
    seen: list[str] = []

    async def record(ctx: HookContext) -> None:
        seen.append(ctx.method)

    class Svc:
        hooks = {"before": {"all": [record]}}

        async def get(self):
            return {"ok": True}

    svc = Svc()
    svc._service_name = "svc"
    from singularity.core.hooks import _wrap_with_hooks

    registry = RPCRegistry()
    registry.register("svc", svc, ["svc"], callables={"get": _wrap_with_hooks(svc, "get", svc.get)})

    result = await RPCProxy("caller", registry).svc.get()
    assert result == {"ok": True}
    assert seen == ["get"], "before-hook did not run on the local RPC path"


async def test_local_call_without_callables_falls_back_to_instance():
    class Svc:
        async def get(self):
            return {"ok": True}

    registry = RPCRegistry()
    _register(registry, "svc", Svc())
    assert await RPCProxy("caller", registry).svc.get() == {"ok": True}


def test_blacklist_denies_caller():
    class Svc:
        blacklist = ["public"]

        async def get(self): ...

    registry = RPCRegistry()
    _register(registry, "svc", Svc())

    with pytest.raises(RPCAccessDenied):
        RPCProxy("public", registry).svc.get  # noqa: B018
    assert RPCProxy("orders", registry).svc.get is not None


def test_unexposed_method_raises():
    class Svc:
        async def get(self): ...
        async def charge(self, amount: float): ...

    registry = RPCRegistry()
    _register(registry, "svc", Svc())

    with pytest.raises(RPCMethodNotFound):
        RPCProxy("orders", registry).svc.charge  # noqa: B018


def test_bracket_access_for_hyphenated_names():
    class Svc:
        async def get(self): ...

    registry = RPCRegistry()
    _register(registry, "my-svc", Svc())
    assert RPCProxy("caller", registry)["my-svc"].get is not None


# ── Argument encoding ──


def test_scalars_become_query_params():
    params, body = transport.encode_arguments({"user_id": "u1", "amount": 9.99, "live": True})
    assert params == {"user_id": "u1", "amount": 9.99, "live": True}
    assert body is None


def test_single_complex_argument_is_the_body():
    """FastAPI unwraps a lone body parameter, so the dict must be sent bare."""
    params, body = transport.encode_arguments({"data": {"title": "x"}})
    assert params == {}
    assert body == {"title": "x"}


def test_multiple_complex_arguments_are_keyed():
    params, body = transport.encode_arguments({"data": {"a": 1}, "meta": {"b": 2}})
    assert body == {"data": {"a": 1}, "meta": {"b": 2}}


def test_mixed_arguments_split():
    params, body = transport.encode_arguments({"user_id": "u1", "data": {"title": "x"}})
    assert params == {"user_id": "u1"}
    assert body == {"title": "x"}


def test_none_arguments_are_omitted():
    params, body = transport.encode_arguments({"cursor": None, "limit": 10})
    assert params == {"limit": 10}
    assert body is None


def test_pydantic_models_are_serialized():
    from pydantic import BaseModel

    class Payload(BaseModel):
        title: str

    _, body = transport.encode_arguments({"data": Payload(title="x")})
    assert body == {"title": "x"}


# ── Remote dispatch over a real ASGI app ──


def _remote_registry(endpoint: str, http_method: str = "POST", blacklist=None) -> RPCRegistry:
    registry = RPCRegistry()
    registry._remote["billing"] = RemoteServiceEntry(
        base_url="http://testserver",
        blacklist=blacklist or [],
        methods={"post": {"endpoint": endpoint, "http_method": http_method}},
    )
    return registry


async def test_remote_call_with_complex_payload(route_to):
    """The end-to-end shape that used to fail: a dict argument over remote RPC."""
    app = FastAPI()

    @app.post("/api/billing")
    async def charge(data: dict):
        return {"received": data}

    route_to(app)
    registry = _remote_registry("http://testserver/api/billing")

    result = await RPCProxy("orders", registry).billing.post(data={"amount": 10})
    assert result == {"received": {"amount": 10}}


async def test_remote_call_with_scalar_params(route_to):
    app = FastAPI()

    @app.post("/api/billing")
    async def charge(user_id: str, amount: float):
        return {"user": user_id, "amount": amount}

    route_to(app)
    registry = _remote_registry("http://testserver/api/billing")

    assert await RPCProxy("orders", registry).billing.post(user_id="u1", amount=9.99) == {"user": "u1", "amount": 9.99}


async def test_remote_error_status_becomes_rpc_error(route_to):
    app = FastAPI()

    @app.post("/api/billing")
    async def charge():
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=500, content={"detail": "boom"})

    route_to(app)
    registry = _remote_registry("http://testserver/api/billing")

    with pytest.raises(RPCRemoteError) as exc:
        await RPCProxy("orders", registry).billing.post()
    assert exc.value.status_code == 500
    assert exc.value.payload == {"detail": "boom"}


async def test_connection_failure_becomes_service_unavailable(monkeypatch):
    class _Failing:
        async def request(self, *args, **kwargs):
            raise httpx.ConnectError("nope")

    monkeypatch.setattr(transport, "_clients", _StubPool(_Failing()))
    registry = _remote_registry("http://dead/api/billing")

    with pytest.raises(RPCServiceUnavailable):
        await RPCProxy("orders", registry).billing.post()


async def test_remote_blacklist_is_checked_before_dispatch():
    registry = _remote_registry("http://testserver/api/billing", blacklist=["orders"])
    with pytest.raises(RPCAccessDenied):
        RPCProxy("orders", registry).billing.post  # noqa: B018


async def test_outbound_calls_carry_caller_and_key(route_to):
    app = FastAPI()
    captured: dict[str, str] = {}

    @app.post("/api/billing")
    async def charge(request_caller: str = ""):
        return {}

    @app.middleware("http")
    async def capture(request, call_next):
        captured.update(request.headers)
        return await call_next(request)

    route_to(app)
    from singularity.config import Settings, configure, get_settings

    original = get_settings()
    configure(Settings(rpc_api_key="secret-key"))
    try:
        await RPCProxy("orders", _remote_registry("http://testserver/api/billing")).billing.post()
    finally:
        configure(original)

    assert captured["x-rpc-caller"] == "orders"
    assert captured["x-api-key"] == "secret-key"


# ── Microservice URL convention ──


def test_method_convention():
    assert _resolve_method_convention("get", "invoice", "http://b:1") == ("GET", "http://b:1/api/invoice")
    assert _resolve_method_convention("post_order_payment", "invoice", "http://b:1") == ("POST", "http://b:1/api/invoice/order_payment")
    assert _resolve_method_convention("get", "invoice", "http://b:1/", "/v2") == ("GET", "http://b:1/v2/invoice")
    assert _resolve_method_convention("get", "invoice", "http://b:1", "") == ("GET", "http://b:1/invoice")

    with pytest.raises(RPCMethodNotFound):
        _resolve_method_convention("charge", "invoice", "http://b:1")


async def test_microservice_descriptor_calls_remote(route_to):
    from singularity import Microservice

    app = FastAPI()

    @app.post("/api/invoice/order_payment")
    async def order_payment(order_id: int):
        return {"invoice": order_id}

    route_to(app)

    class BillingMS(Microservice):
        host_url = "http://testserver"

    class OrdersService:
        billing = BillingMS()

        def __init__(self):
            self._service_name = "orders"

    assert await OrdersService().billing.invoice.post_order_payment(order_id=7) == {"invoice": 7}


async def test_microservice_without_host_url_fails_clearly():
    from singularity import Microservice

    class BrokenMS(Microservice):
        service_name = "billing"

    class Svc:
        billing = BrokenMS()

        def __init__(self):
            self._service_name = "svc"

    with pytest.raises(RPCServiceUnavailable):
        Svc().billing.get  # noqa: B018


# ── Inbound guard ──


def _guarded_app(registry: RPCRegistry, **guard_kwargs) -> FastAPI:
    app = FastAPI()

    @app.get("/api/payments")
    async def payments():
        return {"ok": True}

    @app.get("/api/open")
    async def open_route():
        return {"ok": True}

    app.add_middleware(RPCGuardMiddleware, registry=registry, **guard_kwargs)
    return app


def _blacklisted_registry() -> RPCRegistry:
    class Svc:
        blacklist = ["analytics"]

        async def get(self): ...

    registry = RPCRegistry()
    _register(registry, "payments", Svc())
    return registry


async def test_guard_rejects_blacklisted_caller(route_to):
    client = route_to(_guarded_app(_blacklisted_registry()))
    response = await client.get("http://testserver/api/payments", headers={"X-RPC-Caller": "analytics"})
    assert response.status_code == 403


async def test_guard_allows_permitted_caller(route_to):
    client = route_to(_guarded_app(_blacklisted_registry()))
    response = await client.get("http://testserver/api/payments", headers={"X-RPC-Caller": "orders"})
    assert response.status_code == 200


async def test_guard_ignores_non_rpc_paths(route_to):
    client = route_to(_guarded_app(_blacklisted_registry()))
    response = await client.get("http://testserver/api/open", headers={"X-RPC-Caller": "analytics"})
    assert response.status_code == 200


async def test_guard_requires_api_key_when_enabled(route_to):
    app = _guarded_app(_blacklisted_registry(), require_api_key=True, api_keys=frozenset({"good"}))
    client = route_to(app)

    assert (await client.get("http://testserver/api/payments")).status_code == 401
    assert (await client.get("http://testserver/api/payments", headers={"X-API-Key": "bad"})).status_code == 401
    assert (await client.get("http://testserver/api/payments", headers={"X-API-Key": "good"})).status_code == 200


def test_resolve_service_for_path_prefers_longest_match():
    class Svc:
        async def get(self): ...

    registry = RPCRegistry()
    _register(registry, "v1", Svc(), ["v1"])
    _register(registry, "payments", Svc(), ["v1", "payments"])

    assert registry.resolve_service_for_path("/api/v1/payments/refund").path_segments == ["v1", "payments"]
    assert registry.resolve_service_for_path("/api/v1/other").path_segments == ["v1"]
    assert registry.resolve_service_for_path("/health") is None


# ── Manager integration ──


def test_manager_wires_prefix_routes_and_spec(tmp_path, monkeypatch):
    """Routes, the RPC spec, and the guard must all agree on one prefix."""
    services = tmp_path / "services" / "widgets"
    services.mkdir(parents=True)
    (tmp_path / "services" / "__init__.py").write_text("")
    (services / "__init__.py").write_text("")
    (services / "service.py").write_text(
        "class WidgetsService:\n"
        '  """Widgets."""\n'
        "  rpc_exposed = True\n"
        '  http_exposed = ["ws=live", "get=stats"]\n'
        '  visibility = {"get_stats": "protected"}\n'
        "  async def get(self): return {}\n"
        "  async def patch(self, data: dict): return {}\n"
        "  async def get_stats(self): return {}\n"
        "  async def ws_live(self, websocket): pass\n"
    )
    (tmp_path / "middlewares").mkdir()
    monkeypatch.syspath_prepend(str(tmp_path))

    from singularity.rpc.client import get_registry

    registry = get_registry()
    registry._local.clear()

    app = FastAPI()
    manager = Manager(app, prefix="/v2", services_dir=str(tmp_path / "services"), middlewares_dir=str(tmp_path / "middlewares"))
    manager.register_services()

    routes = {(r.path, tuple(sorted(getattr(r, "methods", None) or ()))) for r in app.routes}
    assert ("/v2/widgets", ("GET",)) in routes
    assert ("/v2/widgets", ("PATCH",)) in routes, "patch was advertised over RPC but never routed"
    assert ("/v2/widgets/stats", ("GET",)) not in routes, "protected method must not be an HTTP route"
    assert sum(1 for r in app.routes if r.path == "/v2/widgets/live") == 1, "websocket route registered more than once"

    methods = registry.generate_spec()["services"]["widgets"]["methods"]
    assert set(methods) == {"get", "patch", "get_stats"}
    assert methods["get"]["endpoint"].endswith("/v2/widgets")
    assert "ws_live" not in methods

    registry._local.clear()


# ── Testing harness ──


async def test_microservice_mock_records_multi_service_calls():
    """Sub-proxy calls must reach the parent's log — dunder lookup skips instance attributes."""
    from singularity import Microservice
    from singularity.testing import ServiceTestClient

    class BillingMS(Microservice):
        host_url = "http://billing:8001"

    class OrdersService:
        billing = BillingMS()

        def __init__(self, acquire):
            self.acquire = acquire

        async def get(self):
            return await self.billing.invoice.post_order_payment(order_id=1)

    client = ServiceTestClient(OrdersService, microservices={"billing": {"invoice": {"post_order_payment": {"id": "inv_1"}}}})

    assert await client.get() == {"id": "inv_1"}
    assert client.ms_mocks["billing"].calls == [{"service": "invoice", "method": "post_order_payment", "args": (), "kwargs": {"order_id": 1}}]


async def test_microservice_mock_single_service_mode():
    from singularity.testing import MockMicroservice

    mock = MockMicroservice({"create_invoice": {"id": "inv_1"}})
    assert await mock.create_invoice(amount=100) == {"id": "inv_1"}
    assert mock.calls == [{"method": "create_invoice", "args": (), "kwargs": {"amount": 100}}]


async def test_mock_responses_may_be_callables():
    from singularity.testing import MockRPCService

    mock = MockRPCService({"double": lambda amount: amount * 2})
    assert await mock.double(amount=21) == 42
