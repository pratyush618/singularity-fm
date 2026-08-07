import asyncio
from contextlib import suppress
import importlib
import inspect
import os
from typing import Any, Dict, Optional, Type

from fastapi import APIRouter, FastAPI, WebSocket
from starlette.websockets import WebSocketState

from singularity.common.logger import log as logger
from singularity.config import get_settings
from singularity.rpc import get_registry
from singularity.rpc.guard import RPCGuardMiddleware
from singularity.rpc.registry import CORE_METHODS
from singularity.rpc.transport import close_clients
from .acquire import Acquire
from .discovery import DISABLED_FILE
from .hooks import _get_visibility, _wrap_with_hooks


class Manager:
    """
    Manager class for registering services and middlewares.

    Args:
      app (FastAPI): The FastAPI application instance.
      prefix (str): The base URL prefix for all services.

    Attributes:
      app (FastAPI): The FastAPI application instance.
      prefix (str): The base URL prefix for all services.
      services_dir (str): The directory containing service modules.
      mws_dir (str): The directory containing middleware modules.
    """

    def __init__(
        self,
        app: FastAPI,
        prefix: str = "/api",
        *,
        services_dir: str | None = None,
        middlewares_dir: str | None = None,
        acquire: Acquire | None = None,
    ):
        self.app = app
        self.prefix = prefix
        self.services_dir = services_dir or os.path.join(os.path.dirname(__file__), "..")
        if not os.path.exists(self.services_dir):
            raise FileNotFoundError(f"Services directory not found: {self.services_dir}")
        self.mws_dir = middlewares_dir or os.path.join(os.path.dirname(__file__), "..", "..", "middlewares")
        if not os.path.exists(self.mws_dir):
            raise FileNotFoundError(f"Middlewares directory not found: {self.mws_dir}")
        self.acquire = acquire or Acquire(services_dir=self.services_dir)
        self.ws_routes: Dict[str, Type] = {}
        self._rpc_pending: list[tuple[str, Any, list[str], dict[str, Any]]] = []  # (name, instance, path_segments, callables)
        self._lifecycle_services: list[Any] = []  # services with setup()/teardown()
        self._heartbeat_task: Optional[asyncio.Task] = None

    def register_services(self) -> None:
        """
        Register services with the FastAPI application.
        Recursively scans all directories under services_dir and registers any service.py files found.
        """
        self._disabled_services = self._load_disabled_services()
        self._register_services_recursive(self.services_dir, [])
        self._init_rpc()

    def _load_disabled_services(self) -> set[str]:
        """Load the set of disabled services from .services_disabled."""
        disabled_path = os.path.join(self.services_dir, DISABLED_FILE)
        if not os.path.exists(disabled_path):
            return set()
        try:
            with open(disabled_path) as f:
                return {line.strip() for line in f if line.strip() and not line.startswith("#")}
        except OSError:
            return set()

    def _register_services_recursive(self, current_dir: str, path_segments: list[str]) -> None:
        """
        Recursively register services from directories.

        Args:
            current_dir (str): Current directory being scanned
            path_segments (list[str]): List of path segments built up through recursion
        """
        for item in os.listdir(current_dir):
            if item.startswith("__") or item.startswith("."):
                continue

            item_path = os.path.join(current_dir, item)

            if os.path.isdir(item_path):
                # Skip disabled services (check both full path and leaf name)
                service_path = "/".join(path_segments + [item])
                if service_path in self._disabled_services or item in self._disabled_services:
                    logger.info(f"Skipping disabled service: {service_path}")
                    continue

                # Add this directory to the path segments and recurse
                self._register_services_recursive(item_path, path_segments + [item])
            elif item == "service.py":
                # Check if this service path is disabled
                service_path = "/".join(path_segments)
                if service_path in self._disabled_services or (path_segments and path_segments[-1] in self._disabled_services):
                    logger.info(f"Skipping disabled service: {service_path}")
                    continue

                # Found a service.py file, register it with the accumulated path
                self._register_service_from_path(path_segments)

    def _register_service_from_path(self, path_segments: list[str]) -> None:
        """
        Register a service from a path sequence.

        Args:
            path_segments (list[str]): List of path segments (directories) leading to the service
        """
        if not path_segments:
            return

        # Create module path like "services.v1.kb.service"
        module_path = "services." + ".".join(path_segments) + ".service"

        # Create API path like "/api/v1/kb"
        api_path = f"{self.prefix}/" + "/".join(path_segments)

        try:
            service_module = importlib.import_module(module_path)
            service_class = next((cls for name, cls in inspect.getmembers(service_module, inspect.isclass) if name.endswith("Service")), None)

            if service_class:
                # Check if '__init__' accepts 'acquire' parameter
                init_params = inspect.signature(service_class.__init__).parameters
                if "acquire" in init_params:
                    service_instance = service_class(acquire=self.acquire)
                else:
                    service_instance = service_class()

                # Inject service name to enable rpc.remote() usage
                service_instance._service_name = path_segments[-1]

                # Register event bus subscribers
                subscribe_map: dict = getattr(service_instance, "subscribe", {})
                if subscribe_map:
                    event_bus = self.acquire.event_bus
                    for event_name, method_name_str in subscribe_map.items():
                        handler = getattr(service_instance, method_name_str, None)
                        if handler and callable(handler):
                            event_bus.subscribe(event_name, handler)
                            logger.info(f"EventBus: {path_segments[-1]}.{method_name_str} subscribed to '{event_name}'")

                # Create tag name from the service name (last path segment, capitalized)
                tag_name = path_segments[-1].replace("_", " ").title()

                # Extract description from class docstring if it exists
                tag_description = None
                if service_class.__doc__:
                    # Get the first line of the docstring and clean it up
                    docstring_lines = service_class.__doc__.strip().split("\n")
                    if docstring_lines:
                        tag_description = docstring_lines[0].strip().rstrip(".")

                # Create router with tags for Swagger documentation
                router = APIRouter(prefix=api_path, tags=[tag_name])

                # Add tag description to OpenAPI metadata if docstring exists
                if tag_description:
                    if not hasattr(self.app, "openapi_tags") or self.app.openapi_tags is None:
                        self.app.openapi_tags = []
                    # Only add if tag doesn't already exist
                    if not any(tag.get("name") == tag_name for tag in self.app.openapi_tags):
                        self.app.openapi_tags.append({"name": tag_name, "description": tag_description})

                # Collect lifecycle services (setup/teardown)
                if hasattr(service_instance, "setup") or hasattr(service_instance, "teardown"):
                    self._lifecycle_services.append(service_instance)

                # Wrap every non-private endpoint once. Public ones also become HTTP
                # routes; protected ones stay RPC-only but still run their hooks.
                rpc_callables: dict[str, Any] = {}

                def expose(method_name: str, http_method: str, sub_path: str) -> None:
                    visibility = _get_visibility(service_instance, method_name)
                    if visibility == "private":
                        return
                    wrapped = _wrap_with_hooks(service_instance, method_name, getattr(service_instance, method_name))
                    rpc_callables[method_name] = wrapped
                    if visibility == "public":
                        router.add_api_route(path=f"/{sub_path}" if sub_path else "", endpoint=wrapped, methods=[http_method.upper()])

                # Core methods (GET, POST, PUT, DELETE, PATCH) at the service base path
                for method in CORE_METHODS:
                    if hasattr(service_instance, method):
                        expose(method, method, "")

                # Methods declared in http_exposed, plus any WebSocket routes
                self.register_ws_routes(router, service_instance, path_segments[-1])
                for route in getattr(service_instance, "http_exposed", []):
                    if "=" not in route:
                        logger.warning(f"Malformed http_exposed entry '{route}' on {service_class.__name__} — expected 'method=path'")
                        continue
                    http_method, sub_path = route.split("=", 1)
                    if http_method.lower() == "ws":
                        continue  # already handled by register_ws_routes
                    endpoint_name = f"{http_method}_{sub_path}"
                    if hasattr(service_instance, endpoint_name):
                        expose(endpoint_name, http_method, sub_path)

                # Collect RPC-exposed services for registration after all are loaded
                if getattr(service_class, "rpc_exposed", False):
                    self._rpc_pending.append((path_segments[-1], service_instance, list(path_segments), rpc_callables))

                self.app.include_router(router)
        except ModuleNotFoundError as e:
            logger.warning(
                f"Service import failed: {module_path} — {e}",
                module=module_path,
                path_segments=path_segments,
            )

    def register_middlewares(self) -> None:
        """
        Register middlewares with the FastAPI application.
        """
        # ignore files starting with __
        for mw_name in os.listdir(self.mws_dir):
            if mw_name.startswith("__"):
                continue
            mw_path = os.path.join(self.mws_dir, mw_name)
            if os.path.isfile(mw_path) and mw_name.endswith(".py"):
                mw_module_name = mw_name[:-3]
                mw_module_path = f"middlewares.{mw_module_name}"
                mw_module = importlib.import_module(mw_module_path)
                mw_class = getattr(mw_module, "Middleware", None)
                if mw_class:
                    init_params = inspect.signature(mw_class.__init__).parameters
                    if "acquire" in init_params:
                        self.app.add_middleware(mw_class, acquire=self.acquire)
                    else:
                        self.app.add_middleware(mw_class)
                else:
                    logger.info(f"Middleware class not found: {mw_name}")
            else:
                logger.info(f"Not a valid middleware: {mw_path}")

    def _init_rpc(self) -> None:
        """Initialize the RPC registry with all collected rpc_exposed services."""
        settings = get_settings()
        registry = get_registry()

        for name, instance, path_segments, callables in self._rpc_pending:
            registry.register(name, instance, path_segments, prefix=self.prefix, callables=callables)

        # Enforces the blacklist at the receiving end, and API keys when enabled.
        if self._rpc_pending or settings.rpc_require_api_key:
            self.app.add_middleware(
                RPCGuardMiddleware,
                registry=registry,
                require_api_key=settings.rpc_require_api_key,
                api_keys=settings.accepted_rpc_api_keys,
            )

        if self._rpc_pending:
            spec = registry.generate_spec()
            logger.info(f"RPC: Spec generated for {len(spec['services'])} service(s). Publishing on startup.")

    async def _heartbeat_loop(self) -> None:
        """Periodically refresh this node's Redis registration and re-scan for peers."""
        settings = get_settings()
        registry = get_registry()
        while True:
            await asyncio.sleep(settings.rpc_heartbeat_interval)
            try:
                await registry.publish_to_redis(ttl=settings.rpc_spec_ttl)
                # Re-scan so peers that started or died since the last beat are picked
                # up or dropped, rather than the cache going stale until restart.
                await registry.discover_remote()
            except Exception as e:
                logger.warning(f"RPC heartbeat failed: {e}")

    async def startup(self) -> None:
        """Run async startup tasks (lifecycle setup, RPC publish, discovery, heartbeat)."""
        logger.info("Manager: Starting up...")

        # Call setup() on services that define it
        for svc in self._lifecycle_services:
            if hasattr(svc, "setup"):
                try:
                    await svc.setup()
                    logger.info(f"Lifecycle: {type(svc).__name__}.setup() completed")
                except Exception as e:
                    logger.error(
                        f"Lifecycle: {type(svc).__name__}.setup() failed: {e}",
                        service=type(svc).__name__,
                        phase="setup",
                        hint="Check the setup() method for missing dependencies or async issues.",
                    )

        # Start event bus
        try:
            await self.acquire.event_bus.start()
        except Exception as e:
            logger.warning(f"EventBus startup failed: {e}")

        # Optional: MongoDB — ping the server + register Beanie documents
        await self._init_mongo_if_configured()

        settings = get_settings()
        registry = get_registry()
        try:
            await registry.publish_to_redis(ttl=settings.rpc_spec_ttl)
            await registry.discover_remote()

            heartbeat_disabled = os.environ.get("SINGULARITY_NO_HEARTBEAT", "").strip() == "1"
            if heartbeat_disabled:
                logger.info("RPC: Heartbeat disabled via --no-heartbeat")
            elif not self._rpc_pending:
                logger.info("RPC: Heartbeat skipped (no RPC services registered)")
            else:
                self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
                logger.info(f"RPC: Heartbeat loop started ({settings.rpc_heartbeat_interval}s interval, {settings.rpc_spec_ttl}s TTL)")
        except Exception as e:
            logger.error(f"Manager startup failed: {e}")

    async def _init_mongo_if_configured(self) -> None:
        """Initialize MongoDB + Beanie iff the [mongo] extra is installed and configured."""
        try:
            from singularity.db.mongo.engine import init_mongo
        except ImportError:
            return  # [mongo] extra not installed — silently skip

        settings = self.acquire.settings
        if not (getattr(settings, "mongo_url", None) and getattr(settings, "mongo_db_name", None)):
            logger.info("Mongo: skipped (MONGO_URL / MONGO_DB_NAME not configured)")
            return

        try:
            documents = self._discover_beanie_documents()
            await init_mongo(document_models=documents)
            logger.info(f"Mongo: initialized with {len(documents)} document model(s)")
        except Exception as e:
            logger.error(
                f"Mongo startup failed: {e}",
                phase="mongo_init",
                hint="Verify MONGO_URL is reachable and MONGO_DB_NAME is set.",
            )
            raise

    def _discover_beanie_documents(self) -> list[type]:
        """Find Beanie ``Document`` subclasses under the user's models/ directory.

        Returns an empty list if the directory does not exist or Beanie is not
        installed — both are valid configurations.
        """
        try:
            from beanie import Document as _BeanieDocument
        except ImportError:
            return []

        models_dir = os.path.join(self.services_dir, "..", "models")
        if not os.path.isdir(models_dir):
            return []

        discovered: list[type] = []
        for filename in sorted(os.listdir(models_dir)):
            if filename.startswith("__") or not filename.endswith(".py"):
                continue
            module_name = f"models.{filename[:-3]}"
            try:
                module = importlib.import_module(module_name)
            except ImportError as exc:
                logger.debug(f"Mongo: skipped {module_name} ({exc})")
                continue
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if (
                    isinstance(attr, type)
                    and issubclass(attr, _BeanieDocument)
                    and attr is not _BeanieDocument
                    and attr.__module__ == module.__name__
                ):
                    discovered.append(attr)
        return discovered

    async def shutdown(self) -> None:
        """Run async shutdown tasks (lifecycle teardown, RPC cleanup)."""
        logger.info("Manager: Shutting down...")

        # Call teardown() on services that define it (reverse order)
        for svc in reversed(self._lifecycle_services):
            if hasattr(svc, "teardown"):
                try:
                    await svc.teardown()
                    logger.info(f"Lifecycle: {type(svc).__name__}.teardown() completed")
                except Exception as e:
                    logger.error(
                        f"Lifecycle: {type(svc).__name__}.teardown() failed: {e}",
                        service=type(svc).__name__,
                        phase="teardown",
                        hint="Check the teardown() method for cleanup issues.",
                    )

        # Stop event bus
        try:
            await self.acquire.event_bus.stop()
        except Exception as e:
            logger.warning(f"EventBus shutdown failed: {e}")

        # Optional: MongoDB — close the client pool
        try:
            from singularity.db.mongo.engine import close_mongo
        except ImportError:
            pass
        else:
            try:
                await close_mongo()
                logger.info("Mongo: client closed")
            except Exception as e:
                logger.warning(f"Mongo shutdown failed: {e}")

        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._heartbeat_task
        registry = get_registry()
        try:
            await registry.remove_from_redis()
            await registry.close()
        except Exception as e:
            logger.error(f"Manager shutdown failed: {e}")

        # Release pooled HTTP connections used by outbound RPC.
        try:
            await close_clients()
        except Exception as e:
            logger.warning(f"RPC transport shutdown failed: {e}")

    def register_ws_routes(self, router: APIRouter, service_instance: Any, service_name: str) -> None:
        """Register WebSocket routes declared as ``ws=<path>`` in http_exposed."""
        for route in getattr(service_instance, "http_exposed", []):
            if not route.startswith("ws="):
                continue

            _, sub_path = route.split("=", 1)
            endpoint_name = f"ws_{sub_path}"
            endpoint = getattr(service_instance, endpoint_name, None)
            if endpoint is None:
                logger.warning(f"WebSocket route '{route}' declared on '{service_name}' but {endpoint_name}() is not defined")
                continue

            router.add_api_websocket_route(path=f"/{sub_path}", endpoint=self._wrap_ws_endpoint(endpoint, service_name))
            self.ws_routes[f"{service_name}.{sub_path}"] = endpoint

    @staticmethod
    def _wrap_ws_endpoint(endpoint: Any, service_name: str) -> Any:
        """Wrap a WebSocket handler so unhandled errors close the socket cleanly."""

        async def ws_endpoint(websocket: WebSocket) -> None:
            try:
                await endpoint(websocket)
            except Exception as e:
                logger.debug(f"WebSocket error in {service_name}: {e}")
                if websocket.client_state == WebSocketState.CONNECTED:
                    await websocket.close(code=4000, reason=str(e)[:120])

        return ws_endpoint
