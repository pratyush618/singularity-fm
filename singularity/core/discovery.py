"""
Service discovery utilities for CLI.

Discovers and inspects services by scanning the services directory,
introspecting service classes, and managing the disabled services list.
"""

import importlib
import inspect
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


DISABLED_FILE = ".services_disabled"
RESERVED_DIRS = {"__base", "__pycache__", "__init__"}
CORE_SERVICES = {"ws"}


@dataclass
class ServiceInfo:
    """Information about a discovered service."""

    name: str
    path: Path
    path_segments: list[str]
    module_path: str
    api_endpoint: str
    class_name: str
    methods: list[str] = field(default_factory=list)
    http_exposed: list[str] = field(default_factory=list)
    rpc_exposed: bool = False
    blacklist: list[str] = field(default_factory=list)
    docstring: Optional[str] = None
    is_disabled: bool = False
    is_core: bool = False
    is_webhook: bool = False
    webhook_events: list[str] = field(default_factory=list)
    visibility: dict[str, str] = field(default_factory=dict)
    rpc_dependencies: list[str] = field(default_factory=list)
    remote_dependencies: list[dict[str, Any]] = field(default_factory=list)


def _is_webhook_subclass(cls: type) -> bool:
    """Check if a class inherits from BaseWebhook without importing it."""
    for parent in cls.__mro__:
        if parent.__name__ == "BaseWebhook" and parent.__module__ == "services.__base.webhook":
            return True
    return False


def _is_rpc_descriptor(obj) -> bool:
    """Check if an object is a RemoteServiceDescriptor without importing it."""
    return type(obj).__name__ == "RemoteServiceDescriptor"


def _is_microservice_instance(obj) -> bool:
    """Check if an object is a Microservice descriptor without importing it."""
    for parent in type(obj).__mro__:
        if parent.__name__ == "Microservice" and "microservices" in getattr(parent, "__module__", ""):
            return True
    return False


class ServiceDiscovery:
    """Utility for discovering and inspecting services without FastAPI."""

    def __init__(self, services_dir: str | Path | None = None):
        # Defaults to the invoking project's services/ directory — the framework
        # package itself never contains services.
        self.services_dir = Path(services_dir) if services_dir else Path.cwd() / "services"
        self.disabled_file = self.services_dir / DISABLED_FILE

    def discover_all(self, include_core: bool = False) -> list[ServiceInfo]:
        """Discover all services by scanning the services directory."""
        disabled = self.get_disabled_services()
        services: list[ServiceInfo] = []
        self._scan_recursive(self.services_dir, [], services, disabled)
        if not include_core:
            services = [s for s in services if not s.is_core]
        return services

    def _scan_recursive(
        self,
        current_dir: Path,
        path_segments: list[str],
        results: list[ServiceInfo],
        disabled: set[str],
    ) -> None:
        """Recursively scan directories for service.py files."""
        try:
            entries = sorted(os.listdir(current_dir))
        except OSError:
            return

        for item in entries:
            if item.startswith("__"):
                continue

            item_path = current_dir / item

            if item_path.is_dir():
                self._scan_recursive(item_path, path_segments + [item], results, disabled)
            elif item == "service.py" and path_segments:
                info = self._introspect_service(path_segments, disabled)
                if info:
                    results.append(info)

    def _introspect_service(self, path_segments: list[str], disabled: set[str]) -> Optional[ServiceInfo]:
        """Introspect a service module to extract metadata."""
        module_path = "services." + ".".join(path_segments) + ".service"
        api_endpoint = "/api/" + "/".join(path_segments)
        service_file = self.services_dir / "/".join(path_segments) / "service.py"
        service_key = "/".join(path_segments)
        core = path_segments[-1] in CORE_SERVICES or service_key in CORE_SERVICES

        try:
            module = importlib.import_module(module_path)
        except Exception:
            # Can't import - return basic info from filesystem
            return ServiceInfo(
                name=path_segments[-1],
                path=service_file,
                path_segments=list(path_segments),
                module_path=module_path,
                api_endpoint=api_endpoint,
                class_name="(import error)",
                is_disabled=service_key in disabled or path_segments[-1] in disabled,
                is_core=core,
            )

        # Find the service class
        service_class = None
        for cls_name, cls in inspect.getmembers(module, inspect.isclass):
            if cls_name.endswith("Service"):
                service_class = cls
                break

        if not service_class:
            return None

        # Extract methods
        methods: list[str] = []
        for method in ["get", "post", "put", "delete", "patch"]:
            if hasattr(service_class, method):
                methods.append(method.upper())

        # Extract class attributes
        http_exposed: list[str] = getattr(service_class, "http_exposed", [])
        rpc_exposed: bool = getattr(service_class, "rpc_exposed", False)
        blacklist: list[str] = getattr(service_class, "blacklist", [])
        visibility: dict[str, str] = getattr(service_class, "visibility", {})

        # Detect webhook services
        events_dict: dict = getattr(service_class, "events", {})
        is_webhook = bool(events_dict) or _is_webhook_subclass(service_class)
        webhook_events = list(events_dict.keys()) if events_dict else []

        # Detect dependencies
        rpc_dependencies: list[str] = []
        remote_dependencies: list[dict] = []
        for attr_name in vars(service_class):
            if attr_name.startswith("_"):
                continue
            val = getattr(service_class, attr_name, None)
            if _is_rpc_descriptor(val):
                rpc_dependencies.append(getattr(val, "_service_name", attr_name))
            elif _is_microservice_instance(val):
                remote_dependencies.append({
                    "attr": attr_name,
                    "host_url": getattr(val, "host_url", None),
                    "service_name": getattr(val, "service_name", None),
                })

        # Extract docstring
        docstring = None
        if service_class.__doc__:
            docstring = service_class.__doc__.strip().split("\n")[0].strip()

        return ServiceInfo(
            name=path_segments[-1],
            path=service_file,
            path_segments=list(path_segments),
            module_path=module_path,
            api_endpoint=api_endpoint,
            class_name=service_class.__name__,
            methods=methods,
            http_exposed=list(http_exposed),
            rpc_exposed=rpc_exposed,
            blacklist=list(blacklist),
            visibility=dict(visibility),
            docstring=docstring,
            is_disabled=service_key in disabled or path_segments[-1] in disabled,
            is_core=core,
            is_webhook=is_webhook,
            webhook_events=webhook_events,
            rpc_dependencies=rpc_dependencies,
            remote_dependencies=remote_dependencies,
        )

    def get_service_info(self, name: str) -> Optional[ServiceInfo]:
        """Get info for a specific service by name or path (includes core)."""
        all_services = self.discover_all(include_core=True)
        for svc in all_services:
            if svc.name == name or "/".join(svc.path_segments) == name:
                return svc
        return None

    # ── Dependency Graph ──

    def build_dependency_graph(self, include_core: bool = False) -> dict:
        """Build a dependency graph from all discovered services."""
        services = self.discover_all(include_core=include_core)

        nodes = []
        edges = []
        remote_edges = []
        blocked = []

        for svc in services:
            nodes.append({
                "name": svc.name,
                "path": "/".join(svc.path_segments),
                "rpc_exposed": svc.rpc_exposed,
                "is_webhook": svc.is_webhook,
            })
            for dep in svc.rpc_dependencies:
                edges.append({"from": svc.name, "to": dep, "type": "rpc"})
            for rdep in svc.remote_dependencies:
                remote_edges.append({
                    "from": svc.name,
                    "to": rdep["attr"],
                    "host_url": rdep.get("host_url"),
                    "service_name": rdep.get("service_name"),
                    "type": "remote",
                })
            for blocked_name in svc.blacklist:
                blocked.append({"from": svc.name, "blocked": blocked_name, "type": "blacklist"})

        return {
            "nodes": nodes,
            "edges": edges,
            "remote_edges": remote_edges,
            "blocked": blocked,
        }

    # ── Disabled Services Management ──

    def get_disabled_services(self) -> set[str]:
        """Read the set of disabled service paths from the disabled file."""
        if not self.disabled_file.exists():
            return set()

        lines = self.disabled_file.read_text().strip().splitlines()
        return {line.strip() for line in lines if line.strip() and not line.startswith("#")}

    def disable_service(self, name: str) -> None:
        """Add a service to the disabled list."""
        disabled = self.get_disabled_services()
        disabled.add(name)
        self._write_disabled(disabled)

    def enable_service(self, name: str) -> None:
        """Remove a service from the disabled list."""
        disabled = self.get_disabled_services()
        # Remove both the full path and simple name forms
        disabled.discard(name)
        self._write_disabled(disabled)

    def is_disabled(self, name: str) -> bool:
        """Check if a service is disabled."""
        return name in self.get_disabled_services()

    def _write_disabled(self, disabled: set[str]) -> None:
        """Write the disabled services set to file."""
        content = "# Disabled services (managed by services CLI)\n"
        for name in sorted(disabled):
            content += f"{name}\n"
        self.disabled_file.write_text(content)

    def service_exists(self, name: str) -> bool:
        """Check if a service directory with service.py exists."""
        service_path = self.services_dir / name / "service.py"
        return service_path.exists()
