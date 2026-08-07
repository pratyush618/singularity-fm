"""
RPC Registry for service discovery.
"""

import inspect
import json
from typing import Any, Callable, Hashable, Optional, TYPE_CHECKING

from singularity.common.logger import log as logger
from singularity.config import get_settings
from .models import MethodMeta, LocalServiceEntry, RemoteServiceEntry
from .pool import LoopBoundPool

if TYPE_CHECKING:
    from .proxy import RPCProxy

_KEY_PREFIX = "singularity:rpc:services:"
_SPEC_KEY = "singularity:rpc:spec"

# Methods registered at the service's base path. Kept in sync with the verbs
# Manager mounts — a method advertised here with no route behind it would 404.
CORE_METHODS = ("get", "post", "put", "delete", "patch")


def join_path(prefix: str, segments: list[str]) -> str:
    """Join an API prefix and path segments into a normalised route path."""
    parts = [part for part in [prefix.strip("/"), *segments] if part]
    return "/" + "/".join(parts)


class RPCRegistry:
    """
    Singleton registry for RPC-exposed services.

    Stores local service instances and remote service specs.
    Publishes specs to shared Redis for cross-deployment discovery.
    """

    def __init__(self):
        self._local: dict[str, LocalServiceEntry] = {}
        self._remote: dict[str, RemoteServiceEntry] = {}
        self._redis_pool: LoopBoundPool = LoopBoundPool(self._new_redis, label="redis client")

    # ── Registration ──

    def register(
        self,
        name: str,
        instance: Any,
        path_segments: list[str],
        *,
        prefix: str = "/api",
        callables: dict[str, Callable] | None = None,
    ) -> None:
        """
        Register a local service for RPC.

        Args:
          name: RPC lookup key for the service.
          instance: The service instance.
          path_segments: Directory path segments (e.g. ``["v1", "payments"]``).
          prefix: API prefix the app mounts routes under — it is baked into the
            endpoint URLs remote callers use, so it must match the running app.
          callables: Hook-wrapped endpoints by method name, so local RPC and HTTP
            share one call path.
        """
        blacklist: list[str] = getattr(instance, "blacklist", [])
        methods = self._introspect_methods(instance)
        route_prefix = join_path(prefix, path_segments)
        endpoint_prefix = get_settings().rpc_base_url.rstrip("/") + route_prefix

        self._local[name] = LocalServiceEntry(
            instance=instance,
            methods=methods,
            blacklist=blacklist,
            endpoint_prefix=endpoint_prefix,
            route_prefix=route_prefix,
            path_segments=path_segments,
            callables=callables,
        )
        logger.info(
            f"RPC: Registered '{name}' with methods: {list(methods.keys())}",
            blacklist=blacklist,
            endpoint=endpoint_prefix,
        )

    def _introspect_methods(self, instance: Any) -> dict[str, MethodMeta]:
        """Extract only HTTP endpoint methods (core + http_exposed)."""
        methods: dict[str, MethodMeta] = {}

        # Build list of (method_name, http_method, sub_path)
        exposed: list[tuple[str, str, str]] = []

        # 1. Core HTTP methods -> endpoint at base path (sub_path = "")
        for http_method in CORE_METHODS:
            if hasattr(instance, http_method):
                exposed.append((http_method, http_method.upper(), ""))

        # 2. http_exposed -> "get=example" maps to get_example at /example
        for route in getattr(instance, "http_exposed", []):
            if "=" not in route:
                continue
            http_method, sub_path = route.split("=", 1)
            if http_method.lower() == "ws":
                continue  # WebSocket routes are not callable over RPC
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
                is_async=inspect.iscoroutinefunction(method),
                http_method=http_method,
                sub_path=sub_path,
            )

        return methods

    # ── Lookup ──

    def resolve_service_for_path(self, path: str) -> Optional[LocalServiceEntry]:
        """Find the local service mounted at ``path``, using longest-prefix match."""
        best: Optional[LocalServiceEntry] = None
        for entry in self._local.values():
            prefix = entry.route_prefix
            if path == prefix or path.startswith(prefix + "/"):
                if best is None or len(prefix) > len(best.route_prefix):
                    best = entry
        return best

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

    @staticmethod
    def _new_redis(_key: Hashable = None) -> Any:
        import redis.asyncio as aioredis

        return aioredis.from_url(get_settings().celery_broker_url, decode_responses=True)

    def _redis(self) -> Any:
        """Get the pooled Redis client, or None when redis is unavailable."""
        try:
            return self._redis_pool.get()
        except ImportError:
            logger.warning("RPC: redis package not available")
            return None

    async def close(self) -> None:
        """Release the pooled Redis connection."""
        await self._redis_pool.aclose()

    async def publish_to_redis(self, ttl: int = 60) -> None:
        """Publish local RPC specs to shared Redis with TTL."""
        client = self._redis()
        if client is None:
            return

        try:
            spec = self.generate_spec()

            # Publish each service individually for targeted discovery, in one round trip.
            pipe = client.pipeline()
            for service_name, service_spec in spec["services"].items():
                payload = {"base_url": get_settings().rpc_base_url, **service_spec}
                pipe.set(f"{_KEY_PREFIX}{service_name}", json.dumps(payload), ex=ttl)
            pipe.set(_SPEC_KEY, json.dumps(spec), ex=ttl)
            await pipe.execute()

            logger.debug(f"RPC: Published {len(spec['services'])} service(s) to Redis (TTL={ttl}s)")
        except Exception as e:
            logger.warning(f"RPC: Failed to publish to Redis: {e}")

    async def remove_from_redis(self) -> None:
        """Remove local RPC specs from shared Redis."""
        client = self._redis()
        if client is None:
            return

        try:
            names = list(self._local.keys())
            if not names:
                return
            await client.delete(*[f"{_KEY_PREFIX}{name}" for name in names], _SPEC_KEY)
            logger.info(f"RPC: Removed {len(names)} service(s) from Redis")
        except Exception as e:
            logger.warning(f"RPC: Failed to remove from Redis: {e}")

    async def discover_remote(self) -> None:
        """Refresh the remote cache from Redis, dropping peers whose keys expired."""
        client = self._redis()
        if client is None:
            return

        try:
            discovered: dict[str, RemoteServiceEntry] = {}
            cursor = 0
            while True:
                cursor, keys = await client.scan(cursor, match=f"{_KEY_PREFIX}*", count=100)
                for key in keys:
                    service_name = key.split(":")[-1]
                    if service_name in self._local:
                        continue
                    data = await client.get(key)
                    if data:
                        discovered[service_name] = self._entry_from_spec(json.loads(data))
                if cursor == 0:
                    break

            added = set(discovered) - set(self._remote)
            dropped = set(self._remote) - set(discovered)
            self._remote = discovered

            for name in sorted(added):
                logger.info(
                    f"RPC: Discovered remote service '{name}'",
                    base_url=discovered[name].base_url,
                    methods=list(discovered[name].methods.keys()),
                )
            for name in sorted(dropped):
                logger.info(f"RPC: Remote service '{name}' expired from the registry")
        except Exception as e:
            logger.warning(f"RPC: Failed to discover remote services: {e}")

    async def discover_single_service(self, service_name: str) -> bool:
        """Discover a single remote service from Redis on-demand. Returns True if found."""
        if service_name in self._local:
            return True

        client = self._redis()
        if client is None:
            return False

        try:
            data = await client.get(f"{_KEY_PREFIX}{service_name}")
            if data:
                self._remote[service_name] = self._entry_from_spec(json.loads(data))
                logger.info(
                    f"RPC: Discovered remote service '{service_name}' (on-demand)",
                    base_url=self._remote[service_name].base_url,
                    methods=list(self._remote[service_name].methods.keys()),
                )
                return True
        except Exception as e:
            logger.warning(f"RPC: Failed to discover service '{service_name}': {e}")
        return False

    @staticmethod
    def _entry_from_spec(spec: dict[str, Any]) -> RemoteServiceEntry:
        return RemoteServiceEntry(
            base_url=spec.get("base_url", ""),
            blacklist=spec.get("blacklist", []),
            methods=spec.get("methods", {}),
        )

    # ── Proxy ──

    def get_proxy(self, caller: str) -> "RPCProxy":
        """Get an RPC proxy bound to a caller identity."""
        from .proxy import RPCProxy

        return RPCProxy(caller=caller, registry=self)
