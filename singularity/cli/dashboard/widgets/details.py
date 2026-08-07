"""Service detail panel — shows metadata for the selected service."""

import importlib
import inspect

from rich.text import Text

from textual.widgets import Static

from singularity.core.discovery import ServiceInfo


class ServiceDetail(Static):
    """Panel showing full details of the currently selected service."""

    def __init__(self, **kwargs) -> None:
        super().__init__("Select a service to view details.", **kwargs)

    def show_service(self, svc: ServiceInfo) -> None:
        """Render detail text for the given service."""
        lines = Text()

        lines.append(f"  {svc.name}", style="bold cyan")
        if svc.is_disabled:
            lines.append("  (disabled)", style="dim red")
        lines.append("\n\n")

        lines.append("  Endpoint  ", style="dim")
        lines.append(f"{svc.api_endpoint}\n")

        lines.append("  Class     ", style="dim")
        lines.append(f"{svc.class_name}\n")

        lines.append("  Module    ", style="dim")
        lines.append(f"{svc.module_path}\n")

        if svc.methods:
            lines.append("  Methods   ", style="dim")
            lines.append(f"{', '.join(svc.methods)}\n")

        lines.append("  RPC       ", style="dim")
        lines.append(f"{'Yes' if svc.rpc_exposed else 'No'}\n")

        if svc.is_webhook and svc.webhook_events:
            lines.append("  Events    ", style="dim")
            lines.append(f"{', '.join(svc.webhook_events)}\n")

        if svc.blacklist:
            lines.append("  Blacklist ", style="dim")
            lines.append(f"{', '.join(svc.blacklist)}\n")

        # Hooks introspection
        hooks_info = _introspect_hooks(svc)
        if hooks_info:
            lines.append("\n")
            lines.append("  Hooks\n", style="bold")
            for phase, targets in hooks_info.items():
                lines.append(f"    {phase}: ", style="dim")
                lines.append(f"{', '.join(targets)}\n")

        # Lifecycle introspection
        lifecycle = _introspect_lifecycle(svc)
        if lifecycle:
            lines.append("\n")
            lines.append("  Lifecycle\n", style="bold")
            lines.append(f"    {', '.join(lifecycle)}\n", style="dim")

        # Dependencies
        if svc.rpc_dependencies or svc.remote_dependencies:
            lines.append("\n")
            lines.append("  Dependencies\n", style="bold")
            for dep in svc.rpc_dependencies:
                lines.append(f"    → {dep}", style="cyan")
                lines.append(" (rpc)\n", style="dim")
            for rdep in svc.remote_dependencies:
                host = rdep.get("host_url") or "?"
                lines.append(f"    → {rdep['attr']}", style="yellow")
                lines.append(f" (remote: {host})\n", style="dim")

        if svc.docstring:
            lines.append("\n")
            lines.append(f"  {svc.docstring}\n", style="italic dim")

        self.update(lines)


def _introspect_hooks(svc: ServiceInfo) -> dict[str, list[str]]:
    """Try to introspect the hooks dict on the service class."""
    try:
        module = importlib.import_module(svc.module_path)
    except Exception:
        return {}

    for _, cls in inspect.getmembers(module, inspect.isclass):
        if cls.__name__ == svc.class_name:
            hooks = getattr(cls, "hooks", {})
            if not hooks:
                return {}

            result: dict[str, list[str]] = {}
            for phase in ("before", "after", "error"):
                phase_hooks = hooks.get(phase, {})
                targets = []
                for key, fns in phase_hooks.items():
                    fn_names = [getattr(f, "__name__", "?") for f in fns]
                    targets.append(f"{key}({', '.join(fn_names)})")
                if targets:
                    result[phase] = targets
            return result

    return {}


def _introspect_lifecycle(svc: ServiceInfo) -> list[str]:
    """Check if the service class defines setup/teardown."""
    try:
        module = importlib.import_module(svc.module_path)
    except Exception:
        return []

    for _, cls in inspect.getmembers(module, inspect.isclass):
        if cls.__name__ == svc.class_name:
            methods = []
            if "setup" in vars(cls):
                methods.append("setup()")
            if "teardown" in vars(cls):
                methods.append("teardown()")
            return methods

    return []
