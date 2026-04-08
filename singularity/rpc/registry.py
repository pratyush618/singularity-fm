"""
RPC Registry for service discovery.
"""

import asyncio
from contextlib import asynccontextmanager
import inspect
import json
from typing import Any, Optional, TYPE_CHECKING

from singularity.common.logger import log as logger
from singularity.config import get_settings
from .models import MethodMeta, LocalServiceEntry, RemoteServiceEntry

if TYPE_CHECKING:
  from .proxy import RPCProxy


class RPCRegistry:
  """
  Singleton registry for RPC-exposed services.

  Stores local service instances and remote service specs.
  Publishes specs to shared Redis for cross-deployment discovery.
  """

  def __init__(self):
    self._local: dict[str, LocalServiceEntry] = {}
    self._remote: dict[str, RemoteServiceEntry] = {}

  # ── Registration ──

  def register(self, name: str, instance: Any, path_segments: list[str]) -> None:
    """Register a local service for RPC."""
    blacklist: list[str] = getattr(instance, "blacklist", [])
    methods = self._introspect_methods(instance)
    endpoint_prefix = get_settings().rpc_base_url.rstrip("/") + "/api/" + "/".join(path_segments)

    self._local[name] = LocalServiceEntry(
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

  def _introspect_methods(self, instance: Any) -> dict[str, MethodMeta]:
    """Extract only HTTP endpoint methods (core + http_exposed)."""
    methods: dict[str, MethodMeta] = {}

    _CORE_METHODS = {"get", "post", "put", "delete", "patch"}

    # Build list of (method_name, http_method, sub_path)
    exposed: list[tuple[str, str, str]] = []

    # 1. Core HTTP methods -> endpoint at base path (sub_path = "")
    for http_method in _CORE_METHODS:
      if hasattr(instance, http_method):
        exposed.append((http_method, http_method.upper(), ""))

    # 2. http_exposed -> "get=example" maps to get_example at /example
    if hasattr(instance, "http_exposed"):
      for route in instance.http_exposed:
        if "=" not in route:
          continue
        http_method, sub_path = route.split("=", 1)
        endpoint_name = f"{http_method}_{sub_path}"
        if hasattr(instance, endpoint_name):
          exposed.append((endpoint_name, http_method.upper(), sub_path))

    from singularity.core.hooks import _get_visibility

    for name, http_method, sub_path in exposed:
      if _get_visibility(instance, name) == "private":
        continue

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

      methods[name] = MethodMeta(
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
    spec: dict[str, Any] = {"rpc_version": "1.0", "base_url": get_settings().rpc_base_url, "services": {}}

    for name, entry in self._local.items():
      service_spec: dict[str, Any] = {
        "blacklist": entry.blacklist,
        "methods": {},
      }
      for method_name, meta in entry.methods.items():
        # Core methods (get/post/etc) -> base path; http_exposed -> sub-path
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

    client = aioredis.from_url(get_settings().celery_broker_url, decode_responses=True)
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
            "base_url": get_settings().rpc_base_url,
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
              self._remote[service_name] = RemoteServiceEntry(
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
          self._remote[service_name] = RemoteServiceEntry(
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
    from .proxy import RPCProxy

    return RPCProxy(caller=caller, registry=self)
