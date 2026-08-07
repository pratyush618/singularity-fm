"""Service list widget — shows discovered services with status indicators."""

from textual.message import Message
from textual.widgets import ListView, ListItem, Label

from singularity.core.discovery import ServiceDiscovery, ServiceInfo


class ServiceSelected(Message):
    """Fired when a service is selected in the list."""

    def __init__(self, service: ServiceInfo) -> None:
        super().__init__()
        self.service = service


class ServiceListView(ListView):
    """Scrollable service list with status indicators."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._services: list[ServiceInfo] = []

    def load_services(self) -> list[ServiceInfo]:
        """Discover and populate the service list."""
        discovery = ServiceDiscovery()
        self._services = discovery.discover_all(include_core=True)

        self.clear()
        for svc in self._services:
            label = _format_service_label(svc)
            self.append(ListItem(Label(label), name=svc.name))

        return self._services

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        """Forward selection as a ServiceSelected message."""
        idx = self.index
        if idx is not None and 0 <= idx < len(self._services):
            self.post_message(ServiceSelected(self._services[idx]))


def _format_service_label(svc: ServiceInfo) -> str:
    """Build a label string like '● users     [RPC]'."""
    if svc.is_disabled:
        icon = "○"
    elif svc.is_webhook:
        icon = "◆"
    else:
        icon = "●"

    tags: list[str] = []
    if svc.rpc_exposed:
        tags.append("RPC")
    if svc.is_webhook:
        tags.append("webhook")
    if svc.is_disabled:
        tags.append("disabled")

    tag_str = f" [{', '.join(tags)}]" if tags else ""
    return f"{icon} {svc.name}{tag_str}"
