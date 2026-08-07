"""Singularity Dashboard — live service monitoring TUI."""

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Header, Footer, Static

from .widgets.services import ServiceListView, ServiceSelected
from .widgets.details import ServiceDetail
from .widgets.graph import DependencyGraph
from .widgets.logs import LogPanel


class SingularityDashboard(App):
    """Live terminal dashboard for Singularity services."""

    TITLE = "Singularity Dashboard"

    CSS = """
  #main {
    height: 1fr;
  }

  #service-list {
    width: 30;
    min-width: 24;
    border-right: solid $surface-lighten-2;
  }

  #detail-panel {
    width: 1fr;
    padding: 1 2;
    overflow-y: auto;
  }

  #graph-panel {
    height: auto;
    max-height: 12;
    border-top: solid $surface-lighten-2;
    padding: 0 1;
    overflow-y: auto;
  }

  #log-panel {
    height: 8;
    border-top: solid $surface-lighten-2;
  }

  .section-title {
    dock: top;
    padding: 0 1;
    background: $surface;
    color: $text-muted;
    text-style: bold;
  }
  """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("g", "toggle_graph", "Graph"),
        Binding("l", "toggle_logs", "Logs"),
        Binding("question_mark", "help", "Help"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="main"):
            with Vertical(id="service-list"):
                yield Static("Services", classes="section-title")
                yield ServiceListView(id="services")
            with Vertical(id="detail-panel"):
                yield Static("Detail", classes="section-title")
                yield ServiceDetail(id="detail")
        with Vertical(id="graph-panel"):
            yield Static("Dependency Graph", classes="section-title")
            yield DependencyGraph(id="graph")
        yield LogPanel(id="log-panel")
        yield Footer()

    def on_mount(self) -> None:
        """Load data on startup."""
        log_panel = self.query_one("#log-panel", LogPanel)
        log_panel.info("Dashboard starting...")

        service_list = self.query_one("#services", ServiceListView)
        services = service_list.load_services()
        log_panel.info(f"Discovered {len(services)} service(s)")

        for svc in services:
            tags = []
            if svc.rpc_exposed:
                tags.append("RPC")
            if svc.is_webhook:
                tags.append("webhook")
            if svc.is_disabled:
                tags.append("disabled")
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            log_panel.info(f"  {svc.name}: {', '.join(svc.methods or ['(no methods)'])}{tag_str}")

        graph = self.query_one("#graph", DependencyGraph)
        graph.refresh_graph()
        log_panel.info("Dependency graph rendered")

        # Update title with count
        title = self.query_one("#service-list .section-title", Static)
        title.update(f"Services ({len(services)})")

    def on_service_selected(self, event: ServiceSelected) -> None:
        """Update detail panel when a service is selected."""
        detail = self.query_one("#detail", ServiceDetail)
        detail.show_service(event.service)

        log_panel = self.query_one("#log-panel", LogPanel)
        log_panel.info(f"Selected: {event.service.name}")

    def action_refresh(self) -> None:
        """Re-discover services and refresh all panels."""
        log_panel = self.query_one("#log-panel", LogPanel)
        log_panel.info("Refreshing...")

        service_list = self.query_one("#services", ServiceListView)
        services = service_list.load_services()
        log_panel.info(f"Discovered {len(services)} service(s)")

        title = self.query_one("#service-list .section-title", Static)
        title.update(f"Services ({len(services)})")

        graph = self.query_one("#graph", DependencyGraph)
        graph.refresh_graph()

        detail = self.query_one("#detail", ServiceDetail)
        detail.update("Select a service to view details.")

        log_panel.info("Refresh complete")

    def action_toggle_graph(self) -> None:
        """Show/hide the dependency graph panel."""
        graph_panel = self.query_one("#graph-panel")
        graph_panel.display = not graph_panel.display

    def action_toggle_logs(self) -> None:
        """Show/hide the log panel."""
        log_panel = self.query_one("#log-panel")
        log_panel.display = not log_panel.display

    def action_help(self) -> None:
        """Show help in the log panel."""
        log_panel = self.query_one("#log-panel", LogPanel)
        log_panel.info("[bold]Keyboard shortcuts:[/]")
        log_panel.info("  [cyan]↑/↓[/]  Navigate services")
        log_panel.info("  [cyan]Enter[/] Select service")
        log_panel.info("  [cyan]r[/]     Refresh discovery")
        log_panel.info("  [cyan]g[/]     Toggle graph panel")
        log_panel.info("  [cyan]l[/]     Toggle log panel")
        log_panel.info("  [cyan]q[/]     Quit")
