"""
Rich-formatted error, warning, and success output for CLI and runtime.

Usage:
    from singularity.common.errors import format_error, format_warning, format_success

    format_error(
        "Service Not Found",
        "Service 'payments' does not exist.",
        hint="1. Check services/payments/ exists\\n2. Run: services list",
    )
"""

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

_console = Console(stderr=True)


def format_error(
    title: str,
    message: str,
    *,
    hint: str | None = None,
    context: dict[str, str] | None = None,
    source: str | None = None,
    source_line: str | None = None,
    highlight: str | None = None,
) -> None:
    """Print a Rich-formatted error panel to stderr."""
    body = Text()
    body.append(message, style="bold")
    body.append("\n")

    if source:
        body.append("\n")
        body.append("  → ", style="dim")
        body.append(source, style="cyan")
        body.append("\n")
        if source_line:
            body.append(f"    {source_line}\n", style="dim")
            if highlight and highlight in source_line:
                idx = source_line.index(highlight)
                body.append(f"    {' ' * idx}", style="dim")
                body.append("^" * len(highlight), style="bold red")
                body.append("\n")

    if context:
        body.append("\n")
        for key, val in context.items():
            body.append(f"  {key}: ", style="dim")
            body.append(f"{val}\n")

    if hint:
        body.append("\n")
        for line in hint.split("\n"):
            body.append(f"  {line}\n", style="dim italic")

    _console.print(Panel(body, title=f"[bold red]{title}[/]", border_style="red", padding=(0, 1)))


def format_warning(
    title: str,
    message: str,
    *,
    hint: str | None = None,
) -> None:
    """Print a Rich-formatted warning panel to stderr."""
    body = Text()
    body.append(message)
    if hint:
        body.append("\n\n")
        for line in hint.split("\n"):
            body.append(f"  {line}\n", style="dim italic")

    _console.print(Panel(body, title=f"[bold yellow]{title}[/]", border_style="yellow", padding=(0, 1)))


def format_success(
    title: str,
    message: str,
) -> None:
    """Print a Rich-formatted success panel to stderr."""
    body = Text()
    body.append(message)
    _console.print(Panel(body, title=f"[bold green]{title}[/]", border_style="green", padding=(0, 1)))
