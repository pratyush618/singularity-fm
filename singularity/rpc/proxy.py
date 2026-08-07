"""
RPC Proxy classes for service communication.
"""

from typing import Any, Callable, TYPE_CHECKING

from singularity.common.logger import log as logger
from singularity.config import get_settings
from . import transport
from .exceptions import RPCAccessDenied, RPCMethodNotFound, RPCServiceNotFound, RPCServiceUnavailable

if TYPE_CHECKING:
    from .models import RemoteServiceEntry
    from .registry import RPCRegistry


class RPCProxy:
    """
    Proxy bound to a caller identity.

    Attribute access returns a ServiceProxy for the target service.
    Example: rpc("users").payments  ->  ServiceProxy("payments", caller="users")
    Use bracket access for names with hyphens: rpc("users")["example-for-test"]
    """

    __slots__ = ("_caller", "_registry")

    def __init__(self, caller: str, registry: "RPCRegistry"):
        self._caller = caller
        self._registry = registry

    def __getattr__(self, service_name: str) -> "ServiceProxy":
        if service_name.startswith("_"):
            raise AttributeError(service_name)
        return self[service_name]

    def __getitem__(self, service_name: str) -> "ServiceProxy":
        """Bracket access for service names with hyphens or special chars."""
        return ServiceProxy(
            service_name=service_name,
            caller=self._caller,
            registry=self._registry,
        )


class ServiceProxy:
    """
    Proxy for a specific target service.

    Method calls are dispatched locally (in-process) or remotely (HTTP)
    with blacklist enforcement.
    """

    __slots__ = ("_service_name", "_caller", "_registry")

    def __init__(self, service_name: str, caller: str, registry: "RPCRegistry"):
        self._service_name = service_name
        self._caller = caller
        self._registry = registry

    def __getattr__(self, method_name: str) -> Any:
        if method_name.startswith("_"):
            raise AttributeError(method_name)

        # 1. Local — dispatch in-process through the hook-wrapped endpoint.
        local = self._registry._local.get(self._service_name)
        if local is not None:
            self._check_blacklist(local.blacklist)
            if method_name not in local.methods:
                raise RPCMethodNotFound(self._service_name, method_name)
            return local.callables.get(method_name) or getattr(local.instance, method_name)

        # 2. Remote, already discovered — resolve the endpoint now.
        remote = self._registry._remote.get(self._service_name)
        if remote is not None:
            self._check_blacklist(remote.blacklist)
            return self._build_remote_call(remote, method_name)

        # 3. Unknown — try Redis discovery at call time, in case the peer
        #    registered after this instance last refreshed.
        async def _lazy_remote_call(**kwargs: Any) -> Any:
            if not await self._registry.discover_single_service(self._service_name):
                raise RPCServiceNotFound(self._service_name)

            entry = self._registry._remote.get(self._service_name)
            if entry is None:
                # Discovery resolved it as a local service registered in the meantime.
                return await getattr(self, method_name)(**kwargs)

            self._check_blacklist(entry.blacklist)
            return await self._build_remote_call(entry, method_name)(**kwargs)

        return _lazy_remote_call

    def _build_remote_call(self, entry: "RemoteServiceEntry", method_name: str) -> Callable:
        """Build an async callable that issues the HTTP request for a remote method."""
        spec = entry.methods.get(method_name)
        if spec is None:
            raise RPCMethodNotFound(self._service_name, method_name)

        endpoint = spec.get("endpoint", "")
        http_method = spec.get("http_method", "POST")
        settings = get_settings()
        caller = self._caller
        service_name = self._service_name

        async def _remote_call(**kwargs: Any) -> Any:
            logger.debug(f"RPC: {caller} -> {service_name}.{method_name} ({http_method} {endpoint})")
            return await transport.request(
                method=http_method,
                url=endpoint,
                service=service_name,
                kwargs=kwargs,
                headers=transport.build_headers(caller, settings.rpc_api_key),
                timeout=settings.rpc_timeout,
            )

        return _remote_call

    def _check_blacklist(self, blacklist: list[str]) -> None:
        """Raise RPCAccessDenied if caller is blacklisted."""
        if self._caller in blacklist:
            raise RPCAccessDenied(self._caller, self._service_name)


class RemoteServiceDescriptor:
    """Descriptor for class-level remote service declaration."""

    __slots__ = ("_service_name",)

    def __init__(self, service_name: str):
        self._service_name = service_name

    def __get__(self, instance: Any, owner: Any) -> Any:
        if instance is None:
            return self

        # Get caller identity from the instance (injected by Manager)
        caller = getattr(instance, "_service_name", "unknown")

        # Import here to avoid circular import
        from .client import rpc

        # Use bracket access to handle hyphens in service names
        return rpc(caller)[self._service_name]


# ── Microservice-specific Proxy Classes ──


_HTTP_VERBS = frozenset({"get", "post", "put", "delete", "patch"})


def _resolve_method_convention(method_name: str, service_name: str, base_url: str, prefix: str = "/api") -> tuple[str, str]:
    """
    Derive (http_method, full_endpoint_url) from a method name using the naming convention.

    Convention (matches Manager route registration):
      "get"                -> GET  {base_url}{prefix}/{service_name}
      "post"               -> POST {base_url}{prefix}/{service_name}
      "get_example"        -> GET  {base_url}{prefix}/{service_name}/example
      "post_order_payment" -> POST {base_url}{prefix}/{service_name}/order_payment
    """
    root = f"{base_url.rstrip('/')}/{prefix.strip('/')}".rstrip("/") if prefix.strip("/") else base_url.rstrip("/")

    if method_name in _HTTP_VERBS:
        return method_name.upper(), f"{root}/{service_name}"

    for verb in _HTTP_VERBS:
        prefix_str = f"{verb}_"
        if method_name.startswith(prefix_str):
            sub_path = method_name[len(prefix_str) :]
            return verb.upper(), f"{root}/{service_name}/{sub_path}"

    raise RPCMethodNotFound(service_name, method_name)


class MicroserviceProxy:
    """
    Proxy representing a remote repo, bound to a caller identity.

    Attribute access returns a MicroserviceServiceProxy for the named service.
    Example: self.billing.invoice -> MicroserviceServiceProxy("invoice", ...)
    """

    __slots__ = ("_host_url", "_api_key", "_timeout", "_caller", "_prefix")

    def __init__(self, host_url: str, api_key: str, timeout: float, caller: str, prefix: str = "/api"):
        self._host_url = host_url
        self._api_key = api_key
        self._timeout = timeout
        self._caller = caller
        self._prefix = prefix

    def __getattr__(self, service_name: str) -> "MicroserviceServiceProxy":
        if service_name.startswith("_"):
            raise AttributeError(service_name)
        return self[service_name]

    def __getitem__(self, service_name: str) -> "MicroserviceServiceProxy":
        """Bracket access for service names with hyphens."""
        return MicroserviceServiceProxy(
            service_name=service_name,
            host_url=self._host_url,
            api_key=self._api_key,
            timeout=self._timeout,
            caller=self._caller,
            prefix=self._prefix,
        )


class MicroserviceServiceProxy:
    """
    Proxy for a specific service on a remote repo.

    Method calls are dispatched via convention-based URL construction.
    """

    __slots__ = ("_service_name", "_host_url", "_api_key", "_timeout", "_caller", "_prefix")

    def __init__(self, service_name: str, host_url: str, api_key: str, timeout: float, caller: str, prefix: str = "/api"):
        self._service_name = service_name
        self._host_url = host_url
        self._api_key = api_key
        self._timeout = timeout
        self._caller = caller
        self._prefix = prefix

    def __getattr__(self, method_name: str) -> Any:
        if method_name.startswith("_"):
            raise AttributeError(method_name)

        if not self._host_url:
            raise RPCServiceUnavailable(self._service_name, "", detail="host_url is not configured on the Microservice subclass")

        http_method, endpoint = _resolve_method_convention(method_name, self._service_name, self._host_url, self._prefix)

        api_key = self._api_key
        timeout = self._timeout
        caller = self._caller
        service_name = self._service_name

        async def _call(**kwargs: Any) -> Any:
            logger.debug(f"RPC: {caller} -> {service_name}.{method_name} ({http_method} {endpoint})")
            return await transport.request(
                method=http_method,
                url=endpoint,
                service=service_name,
                kwargs=kwargs,
                headers=transport.build_headers(caller, api_key),
                timeout=timeout,
            )

        return _call
