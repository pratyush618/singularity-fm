"""Dependency graph widget — ASCII rendering of service relationships."""

from rich.text import Text

from textual.widgets import Static

from singularity.core.discovery import ServiceDiscovery


class DependencyGraph(Static):
    """Renders the service dependency graph as ASCII text."""

    def __init__(self, **kwargs) -> None:
        super().__init__("Loading graph...", **kwargs)

    def refresh_graph(self) -> None:
        """Rebuild the graph from current discovery data."""
        discovery = ServiceDiscovery()
        data = discovery.build_dependency_graph(include_core=True)

        edges = data["edges"]
        remote_edges = data["remote_edges"]
        blocked = data["blocked"]
        nodes = data["nodes"]

        lines = Text()

        if not edges and not remote_edges and not blocked:
            lines.append("  No dependencies found.", style="dim")
            if nodes:
                lines.append(f"  {len(nodes)} service(s), all isolated.\n", style="dim")
            self.update(lines)
            return

        if edges:
            for e in edges:
                lines.append(f"  {e['from']}", style="cyan")
                lines.append(" ──▸ ", style="dim")
                lines.append(f"{e['to']}\n", style="cyan")

        if remote_edges:
            if edges:
                lines.append("\n")
            for e in remote_edges:
                host = f" ({e['host_url']})" if e.get("host_url") else ""
                lines.append(f"  {e['from']}", style="yellow")
                lines.append(" ──▸ ", style="dim")
                lines.append(f"{e['to']}", style="yellow")
                lines.append(f"{host}\n", style="dim")

        if blocked:
            lines.append("\n")
            for b in blocked:
                lines.append(f"  {b['from']}", style="red")
                lines.append(" ✕── ", style="red dim")
                lines.append(f"{b['blocked']}\n", style="red")

        # Isolated nodes
        connected: set[str] = set()
        for e in edges:
            connected.add(e["from"])
            connected.add(e["to"])
        for e in remote_edges:
            connected.add(e["from"])
            connected.add(e["to"])

        isolated = [n["name"] for n in nodes if n["name"] not in connected]
        if isolated:
            lines.append("\n")
            for name in isolated:
                lines.append(f"  {name}", style="dim")
                lines.append(" (isolated)\n", style="dim")

        self.update(lines)
