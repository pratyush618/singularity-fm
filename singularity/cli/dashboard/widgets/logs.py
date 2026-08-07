"""Log stream widget — captures discovery and introspection output."""

from textual.widgets import RichLog


class LogPanel(RichLog):
    """Live log panel that captures discovery and dashboard events."""

    def __init__(self, **kwargs) -> None:
        super().__init__(highlight=True, markup=True, **kwargs)

    def info(self, message: str) -> None:
        self.write(f"[dim]{_timestamp()}[/] [green]INFO[/]  {message}")

    def warn(self, message: str) -> None:
        self.write(f"[dim]{_timestamp()}[/] [yellow]WARN[/]  {message}")

    def error(self, message: str) -> None:
        self.write(f"[dim]{_timestamp()}[/] [red]ERROR[/] {message}")


def _timestamp() -> str:
    from datetime import datetime

    return datetime.now().strftime("%H:%M:%S")
