"""
Inter-service RPC module.

Provides auto-discoverable, blacklist-enforced RPC for both
local (in-process) and remote (HTTP) service calls.

Usage:
    from services.__base.rpc import rpc

    # caller identifies itself for blacklist enforcement
    result = await rpc("users").payments.charge(user_id="abc", amount=9.99)
"""

import asyncio
from contextlib import asynccontextmanager
import inspect
import json
from typing import Any, Optional

import httpx

from common.logger import log as logger
from config.settings import settings


# ── Exceptions ────────────────────────────────────────────────────────


class RPCError(Exception):
  """Base RPC error."""


class RPCAccessDenied(RPCError):
  """Caller is blacklisted from accessing the target service."""

  def __init__(self, caller: str, target: str):
    super().__init__(f"RPC access denied: '{caller}' is blacklisted from '{target}'")
    self.caller = caller
    self.target = target


class RPCServiceNotFound(RPCError):
  """Target service not found in registry."""

  def __init__(self, service: str):
    super().__init__(f"RPC service not found: '{service}'")
    self.service = service


class RPCServiceUnavailable(RPCError):
  """Target service is reachable but returned an error or connection failed."""

  def __init__(self, service: str, url: str, detail: str = ""):
    msg = f"RPC service '{service}' unavailable at '{url}'"
    if detail:
      msg += f": {detail}"
    super().__init__(msg)
    self.service = service


class RPCMethodNotFound(RPCError):
  """Method not found on target service."""

  def __init__(self, service: str, method: str):
    super().__init__(f"RPC method not found: '{service}.{method}'")
    self.service = service
    self.method = method


# ── Registry ──────────────────────────────────────────────────────────


class RPCRegistry:
  """
  Singleton registry for RPC-exposed services.

  Stores local service instances and remote service specs.
  Publishes specs to shared Redis for cross-deployment discovery.
  """

  def __init__(self):
    self._local: dict[str, _LocalServiceEntry] = {}
    self._remote: dict[str, _RemoteServiceEntry] = {}

  # ── Registration ──

  def register(self, name: str, instance: Any, path_segments: list[str]) -> None:
    """Register a local service for RPC."""
    blacklist: list[str] = getattr(instance, "blacklist", [])
    methods = self._introspect_methods(instance)
    endpoint_prefix = settings.rpc_base_url.rstrip("/") + "/api/" + "/".join(path_segments)

    self._local[name] = _LocalServiceEntry(
      instance=instance,
      methods=methods,
      blacklist=blacklist,
      endpoint_prefix=endpoint_prefix,
      path_segments=path_segments,
    )
    logger.info(
      f"RPC: Registered '{name}' with methods: {list(methods.keys())}",
      blacklist=blacklist,
      endpoint=endpoint_prefix,
    )

  def _introspect_methods(self, instance: Any) -> dict[str, "_MethodMeta"]:
    """Extract only HTTP endpoint methods (core + http_exposed)."""
    methods: dict[str, _MethodMeta] = {}

    _CORE_METHODS = {"get", "post", "put", "delete", "patch"}

    # Build list of (method_name, http_method, sub_path)
    exposed: list[tuple[str, str, str]] = []

    # 1. Core HTTP methods → endpoint at base path (sub_path = "")
    for http_method in _CORE_METHODS:
      if hasattr(instance, http_method):
        exposed.append((http_method, http_method.upper(), ""))

    # 2. http_exposed → "get=example" maps to get_example at /example
    if hasattr(instance, "http_exposed"):
      for route in instance.http_exposed:
        if "=" not in route:
          continue
        http_method, sub_path = route.split("=", 1)
        endpoint_name = f"{http_method}_{sub_path}"
        if hasattr(instance, endpoint_name):
          exposed.append((endpoint_name, http_method.upper(), sub_path))

    for name, http_method, sub_path in exposed:
      method = getattr(instance, name, None)
      if method is None or not callable(method):
        continue

      sig = inspect.signature(method)

      params: dict[str, dict[str, Any]] = {}
      for param_name, param in sig.parameters.items():
        if param_name == "self":
          continue
        annotation = param.annotation
        param_type = "Any"
        if annotation != inspect.Parameter.empty:
          param_type = annotation.__name__ if isinstance(annotation, type) else str(annotation)
        params[param_name] = {
          "type": param_type,
          "required": param.default is inspect.Parameter.empty,
        }

      return_annotation = sig.return_annotation
      return_type = "Any"
      if return_annotation != inspect.Signature.empty:
        return_type = return_annotation.__name__ if isinstance(return_annotation, type) else str(return_annotation)

      description = (method.__doc__ or "").strip().split("\n")[0] if method.__doc__ else ""

      methods[name] = _MethodMeta(
        params=params,
        return_type=return_type,
        description=description,
        is_async=asyncio.iscoroutinefunction(method),
        http_method=http_method,
        sub_path=sub_path,
      )

    return methods

  # ── Spec Generation ──

  def generate_spec(self) -> dict[str, Any]:
    """Generate an OpenAPI-like spec for all local RPC services."""
    spec: dict[str, Any] = {"rpc_version": "1.0", "base_url": settings.rpc_base_url, "services": {}}

    for name, entry in self._local.items():
      service_spec: dict[str, Any] = {
        "blacklist": entry.blacklist,
        "methods": {},
      }
      for method_name, meta in entry.methods.items():
        # Core methods (get/post/etc) → base path; http_exposed → sub-path
        endpoint = entry.endpoint_prefix
        if meta.sub_path:
          endpoint = f"{endpoint}/{meta.sub_path}"
        service_spec["methods"][method_name] = {
          "endpoint": endpoint,
          "http_method": meta.http_method,
          "description": meta.description,
          "parameters": meta.params,
          "returns": meta.return_type,
        }
      spec["services"][name] = service_spec

    return spec

  def generate_spec_for(self, name: str) -> Optional[dict[str, Any]]:
    """Generate spec for a single service."""
    full_spec = self.generate_spec()
    return full_spec["services"].get(name)

  # ── Redis Publishing / Discovery ──

  @asynccontextmanager
  async def _connect_redis(self):
    """Async context manager for Redis connection handling."""
    try:
      import redis.asyncio as aioredis
    except ImportError:
      logger.warning("RPC: redis package not available")
      yield None
      return

    client = aioredis.from_url(settings.celery_broker_url, decode_responses=True)
    try:
      yield client
    finally:
      await client.aclose()

  async def publish_to_redis(self, ttl: int = 60) -> None:
    """Publish local RPC specs to shared Redis with TTL."""
    async with self._connect_redis() as client:
      if not client:
        return

      try:
        spec = self.generate_spec()

        # Publish each service individually for targeted discovery
        for service_name, service_spec in spec["services"].items():
          key = f"singularity:rpc:services:{service_name}"
          payload = {
            "base_url": settings.rpc_base_url,
            **service_spec,
          }
          await client.set(key, json.dumps(payload), ex=ttl)

        # Publish the full spec
        await client.set("singularity:rpc:spec", json.dumps(spec), ex=ttl)
        logger.info(f"RPC: Published {len(spec['services'])} service(s) to Redis (TTL={ttl}s)")
      except Exception as e:
        logger.warning(f"RPC: Failed to publish to Redis: {e}")

  async def remove_from_redis(self) -> None:
    """Remove local RPC specs from shared Redis."""
    async with self._connect_redis() as client:
      if not client:
        return

      try:
        spec = self.generate_spec()

        for service_name in spec["services"]:
          key = f"singularity:rpc:services:{service_name}"
          await client.delete(key)

        await client.delete("singularity:rpc:spec")

        logger.info(f"RPC: Removed {len(spec['services'])} service(s) from Redis")
      except Exception as e:
        logger.warning(f"RPC: Failed to remove from Redis: {e}")

  async def discover_remote(self) -> None:
    """Discover remote RPC services from shared Redis."""
    async with self._connect_redis() as client:
      if not client:
        return

      try:
        cursor = 0
        while True:
          cursor, keys = await client.scan(cursor, match="singularity:rpc:services:*", count=100)
          for key in keys:
            service_name = key.split(":")[-1]
            if service_name in self._local:
              continue
            data = await client.get(key)
            if data:
              spec = json.loads(data)
              self._remote[service_name] = _RemoteServiceEntry(
                base_url=spec.get("base_url", ""),
                blacklist=spec.get("blacklist", []),
                methods=spec.get("methods", {}),
              )
              logger.info(
                f"RPC: Discovered remote service '{service_name}'",
                base_url=spec.get("base_url"),
                methods=list(spec.get("methods", {}).keys()),
              )
          if cursor == 0:
            break
      except Exception as e:
        logger.warning(f"RPC: Failed to discover remote services: {e}")

  async def discover_single_service(self, service_name: str) -> bool:
    """Discover a single remote service from Redis on-demand. Returns True if found."""
    if service_name in self._local:
      return True
    async with self._connect_redis() as client:
      if not client:
        return False
      try:
        key = f"singularity:rpc:services:{service_name}"
        data = await client.get(key)
        if data:
          spec = json.loads(data)
          self._remote[service_name] = _RemoteServiceEntry(
            base_url=spec.get("base_url", ""),
            blacklist=spec.get("blacklist", []),
            methods=spec.get("methods", {}),
          )
          logger.info(
            f"RPC: Discovered remote service '{service_name}' (on-demand)",
            base_url=spec.get("base_url"),
            methods=list(spec.get("methods", {}).keys()),
          )
          return True
      except Exception as e:
        logger.warning(f"RPC: Failed to discover service '{service_name}': {e}")
    return False

  # ── Proxy ──

  def get_proxy(self, caller: str) -> "RPCProxy":
    """Get an RPC proxy bound to a caller identity."""
    return RPCProxy(caller=caller, registry=self)


# ── Internal Data Classes ─────────────────────────────────────────────


class _MethodMeta:
  """Metadata about an RPC-exposed method."""

  __slots__ = ("params", "return_type", "description", "is_async", "http_method", "sub_path")

  def __init__(self, params: dict, return_type: str, description: str, is_async: bool, http_method: str = "POST", sub_path: str = ""):
    self.params = params
    self.return_type = return_type
    self.description = description
    self.is_async = is_async
    self.http_method = http_method
    self.sub_path = sub_path


class _LocalServiceEntry:
  """A locally registered RPC service."""

  __slots__ = ("instance", "methods", "blacklist", "endpoint_prefix", "path_segments")

  def __init__(
    self,
    instance: Any,
    methods: dict[str, _MethodMeta],
    blacklist: list[str],
    endpoint_prefix: str,
    path_segments: list[str],
  ):
    self.instance = instance
    self.methods = methods
    self.blacklist = blacklist
    self.endpoint_prefix = endpoint_prefix
    self.path_segments = path_segments


class _RemoteServiceEntry:
  """A remotely discovered RPC service."""

  __slots__ = ("base_url", "blacklist", "methods")

  def __init__(self, base_url: str, blacklist: list[str], methods: dict[str, Any]):
    self.base_url = base_url
    self.blacklist = blacklist
    self.methods = methods


# ── Convention-based URL Helper ────────────────────────────────────────

_HTTP_VERBS = frozenset({"get", "post", "put", "delete", "patch"})


def _resolve_method_convention(method_name: str, service_name: str, base_url: str) -> tuple[str, str]:
  """
  Derive (http_method, full_endpoint_url) from a method name using the naming convention.

  Convention (matches Manager route registration):
    "get"                → GET  {base_url}/api/{service_name}
    "post"               → POST {base_url}/api/{service_name}
    "get_example"        → GET  {base_url}/api/{service_name}/example
    "post_order_payment" → POST {base_url}/api/{service_name}/order_payment
  """
  if method_name in _HTTP_VERBS:
    return method_name.upper(), f"{base_url}/api/{service_name}"

  for verb in _HTTP_VERBS:
    prefix = f"{verb}_"
    if method_name.startswith(prefix):
      sub_path = method_name[len(prefix):]
      return verb.upper(), f"{base_url}/api/{service_name}/{sub_path}"

  raise RPCMethodNotFound(service_name, method_name)


# ── Proxy Classes ─────────────────────────────────────────────────────


class RPCProxy:
  """
  Proxy bound to a caller identity.

  Attribute access returns a ServiceProxy for the target service.
  Example: rpc("users").payments  →  ServiceProxy("payments", caller="users")
  Use bracket access for names with hyphens: rpc("users")["example-for-test"]
  """

  def __init__(self, caller: str, registry: RPCRegistry):
    self._caller = caller
    self._registry = registry

  def __getattr__(self, service_name: str) -> "ServiceProxy":
    if service_name.startswith("_"):
      raise AttributeError(service_name)
    return ServiceProxy(
      service_name=service_name,
      caller=self._caller,
      registry=self._registry,
    )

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

  def __init__(self, service_name: str, caller: str, registry: RPCRegistry):
    self._service_name = service_name
    self._caller = caller
    self._registry = registry

  def __getattr__(self, method_name: str) -> Any:
    if method_name.startswith("_"):
      raise AttributeError(method_name)

    # Check if service exists locally
    if self._service_name in self._registry._local:
      entry = self._registry._local[self._service_name]
      self._check_blacklist(entry.blacklist)

      if method_name not in entry.methods:
        raise RPCMethodNotFound(self._service_name, method_name)

      method = getattr(entry.instance, method_name)
      return method

    # Check if service exists remotely
    if self._service_name in self._registry._remote:
      remote_entry = self._registry._remote[self._service_name]
      self._check_blacklist(remote_entry.blacklist)

      if method_name not in remote_entry.methods:
        raise RPCMethodNotFound(self._service_name, method_name)

      method_spec = remote_entry.methods[method_name]
      endpoint = method_spec.get("endpoint", "")

      http_method = method_spec.get("http_method", "POST")

      # Return an async callable that makes the HTTP request
      async def _remote_call(**kwargs: Any) -> Any:
        async with httpx.AsyncClient(timeout=30.0) as client:
          headers = {"X-RPC-Caller": self._caller}
          try:
            logger.info(f"RPC: DEBUG: calling {http_method} {endpoint} params={kwargs}")
            response = await client.request(http_method, endpoint, params=kwargs, headers=headers)
            response.raise_for_status()
            return response.json()
          except httpx.ConnectError as e:
            raise RPCServiceUnavailable(self._service_name, endpoint, detail="Connection failed") from e
          except httpx.HTTPStatusError as e:
            raise e

      return _remote_call

    # Service not in local or cached remote — try on-demand Redis discovery
    service_name = self._service_name
    caller = self._caller
    registry = self._registry

    async def _lazy_remote_call(**kwargs: Any) -> Any:
      found = await registry.discover_single_service(service_name)
      if not found:
        raise RPCServiceNotFound(service_name)

      remote_entry = registry._remote[service_name]
      if caller in remote_entry.blacklist:
        raise RPCAccessDenied(caller, service_name)

      if method_name not in remote_entry.methods:
        raise RPCMethodNotFound(service_name, method_name)

      method_spec = remote_entry.methods[method_name]
      endpoint = method_spec.get("endpoint", "")
      http_method = method_spec.get("http_method", "POST")

      async with httpx.AsyncClient(timeout=30.0) as client:
        headers = {"X-RPC-Caller": caller}
        try:
          logger.info(f"RPC: calling {http_method} {endpoint} params={kwargs}")
          response = await client.request(http_method, endpoint, params=kwargs, headers=headers)
          response.raise_for_status()
          return response.json()
        except httpx.ConnectError as e:
          raise RPCServiceUnavailable(service_name, endpoint, detail="Connection failed") from e
        except httpx.HTTPStatusError as e:
          raise e

    return _lazy_remote_call

  def _check_blacklist(self, blacklist: list[str]) -> None:
    """Raise RPCAccessDenied if caller is blacklisted."""
    if self._caller in blacklist:
      raise RPCAccessDenied(self._caller, self._service_name)


# ── Descriptors ───────────────────────────────────────────────────────


class _RemoteServiceDescriptor:
  """Descriptor for class-level remote service declaration."""

  def __init__(self, service_name: str):
    self._service_name = service_name

  def __get__(self, instance: Any, owner: Any) -> Any:
    if instance is None:
      return self

    # Get caller identity from the instance (injected by Manager)
    caller = getattr(instance, "_service_name", "unknown")

    # Use bracket access to handle hyphens in service names
    return rpc(caller)[self._service_name]


# ── Module-level Public API ───────────────────────────────────────────


class RPCClient:
  """
  Public RPC interface.

  Call directly to get a proxy:
      rpc("users").payments.charge(...)

  Use .remote() for class-level dependency declaration:
      class MyService:
          payments = rpc.remote("payments")
  """

  def __call__(self, caller: str) -> RPCProxy:
    """Get an RPC proxy bound to a caller identity."""
    return _registry.get_proxy(caller)

  def remote(self, service_name: str) -> _RemoteServiceDescriptor:
    """Declare a remote service dependency."""
    return _RemoteServiceDescriptor(service_name)


_registry = RPCRegistry()
rpc = RPCClient()


def get_registry() -> RPCRegistry:
  """Get the module-level RPC registry (used by Manager during init)."""
  return _registry
