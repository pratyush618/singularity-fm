"""
CLI for managing Singularity services.
List, create, delete, enable, and inspect services.
"""

import importlib
import inspect
import json
import os
import sys
from typing import Any

import click

from singularity.common.errors import format_error
from singularity.core.discovery import ServiceDiscovery


@click.group(invoke_without_command=True)
@click.option("--list", "-l", "show_list", is_flag=True, help="List all services")
@click.pass_context
def cli(ctx, show_list):
    """
    Service Management Utility.
    Discover, create, and manage Singularity services.
    """
    # Discovery imports services as "services.<path>.service", so the project
    # root has to be importable.
    cwd = os.getcwd()
    if cwd not in sys.path:
        sys.path.insert(0, cwd)

    if show_list:
        ctx.invoke(list_services)
    elif ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())


# ── Helpers ───────────────────────────────────────────────────────────

INDENT = "  "
METHOD_INDENT = "      "


def _echo_methods(svc) -> None:
    """Print methods and http_exposed routes as indented lines under a service."""
    if svc.methods:
        click.echo(f"{METHOD_INDENT}Methods:  {', '.join(svc.methods)}")
    if svc.http_exposed:
        for route in svc.http_exposed:
            if "=" in route:
                http_method, sub_path = route.split("=", 1)
                click.echo(f"{METHOD_INDENT}Exposed:  {http_method.upper()} {svc.api_endpoint}/{sub_path}")
            else:
                click.echo(f"{METHOD_INDENT}Exposed:  {route}")


# ── List Command ──────────────────────────────────────────────────────


@cli.command(name="list")
@click.option("--detailed", "-d", is_flag=True, help="Show detailed information")
@click.option("--json", "-j", "as_json", is_flag=True, help="Output as JSON")
@click.option("--all", "-a", "show_all", is_flag=True, help="Include disabled and core services")
def list_services(detailed, as_json, show_all):
    """List all discovered services."""
    discovery = ServiceDiscovery()
    services = discovery.discover_all(include_core=show_all)

    active = [s for s in services if not s.is_disabled]
    disabled = [s for s in services if s.is_disabled]

    if not services:
        click.echo("No services found.")
        return

    if as_json:
        data = []
        for svc in (active + disabled) if show_all else active:
            data.append({
                "name": svc.name,
                "path": str(svc.path),
                "path_segments": svc.path_segments,
                "api_endpoint": svc.api_endpoint,
                "class_name": svc.class_name,
                "methods": svc.methods,
                "http_exposed": svc.http_exposed,
                "rpc_exposed": svc.rpc_exposed,
                "is_webhook": svc.is_webhook,
                "webhook_events": svc.webhook_events,
                "disabled": svc.is_disabled,
                "docstring": svc.docstring,
            })
        click.echo(json.dumps(data, indent=2))
        return

    # Table output
    click.echo(f"\nFound {len(active)} active service(s):")

    if detailed:
        click.echo(f"  {'Name':<16} | {'Path':<20} | {'Endpoint':<20} | {'Type':<10} | {'RPC'}")
        click.echo("  " + "-" * 80)
        for svc in active:
            rpc_str = "Yes" if svc.rpc_exposed else "No"
            path_str = "/".join(svc.path_segments)
            type_str = "webhook" if svc.is_webhook else "service"
            click.echo(f"  {svc.name:<16} | {path_str:<20} | {svc.api_endpoint:<20} | {type_str:<10} | {rpc_str}")
            _echo_methods(svc)
    else:
        click.echo(f"  {'Name':<16} | {'Endpoint':<22} | {'RPC'}")
        click.echo("  " + "-" * 48)
        for svc in active:
            rpc_str = "Yes" if svc.rpc_exposed else "No"
            name_str = f"{svc.name} [wh]" if svc.is_webhook else svc.name
            click.echo(f"  {name_str:<16} | {svc.api_endpoint:<22} | {rpc_str}")
            _echo_methods(svc)

    if show_all and disabled:
        click.echo()
        click.echo(f"  Disabled ({len(disabled)}):")
        for svc in disabled:
            click.echo(f"    {svc.name:<18} (disabled)")

    click.echo()


# ── Info Command ──────────────────────────────────────────────────────


@cli.command()
@click.argument("service_name")
def info(service_name: str):
    """Show detailed information about a specific service."""
    discovery = ServiceDiscovery()
    svc = discovery.get_service_info(service_name)

    if not svc:
        all_services = discovery.discover_all()
        available = ", ".join(s.name for s in all_services) if all_services else "(none)"
        format_error(
            "Service Not Found",
            f"Service '{service_name}' does not exist.",
            hint=f"Available services: {available}\n\nRun: singularity services list",
        )
        return

    click.echo()
    click.echo(f"  Service: {svc.name}")
    click.echo(f"  Path: {svc.path}")
    click.echo(f"  Module: {svc.module_path}")
    click.echo(f"  API Endpoint: {svc.api_endpoint}")
    click.echo(f"  Class: {svc.class_name}")
    click.echo(f"  Status: {'DISABLED' if svc.is_disabled else 'Active'}")

    if svc.docstring:
        click.echo(f"  Description: {svc.docstring}")

    click.echo()
    click.echo("  Methods:")
    if svc.methods:
        for method in svc.methods:
            click.echo(f"    - {method:<8} {svc.api_endpoint}")
    else:
        click.echo("    (none)")

    if svc.http_exposed:
        click.echo()
        click.echo("  HTTP Exposed:")
        for route in svc.http_exposed:
            if "=" in route:
                http_method, sub_path = route.split("=", 1)
                endpoint_name = f"{http_method}_{sub_path}"
                click.echo(f"    - {http_method.upper():<8} {svc.api_endpoint}/{sub_path}  ({endpoint_name})")
            else:
                click.echo(f"    - {route}")

    click.echo()
    click.echo("  Attributes:")
    click.echo(f"    rpc_exposed: {svc.rpc_exposed}")
    if svc.blacklist:
        click.echo(f"    blacklist: {svc.blacklist}")
    if svc.is_webhook:
        click.echo("    webhook: Yes")
        if svc.webhook_events:
            click.echo(f"    webhook_events: {', '.join(svc.webhook_events)}")
        else:
            click.echo("    webhook_events: (none defined)")
    click.echo()


# ── Create Command ────────────────────────────────────────────────────


@cli.command()
@click.argument("service_name")
@click.option("--description", "-d", default="", help="Description of the service")
@click.option("--template", "-t", type=click.Choice(["crud", "minimal", "empty", "webhook"]), default="crud", help="Base template")
@click.option("--methods", "-m", default=None, help="Comma-separated methods (overrides template default)")
@click.option("--rpc", is_flag=True, help="Enable RPC exposure")
@click.option("--websocket", "--ws", is_flag=True, help="Add WebSocket support")
@click.option("--auth", is_flag=True, help="Add JWT authentication")
@click.option("--db", is_flag=True, help="Add database session dependency")
@click.option("--overwrite", "-i", is_flag=True, help="Overwrite existing service")
def create(service_name, description, template, methods, rpc, websocket, auth, db, overwrite):
    """
    Create a new service with boilerplate code.

    SERVICE_NAME can be a simple name (users) or a nested path (v1/users).

    Examples:
        services create users
        services create users -d "User management"
        services create v1/auth --template minimal --auth
        services create billing --rpc --methods get,post
        services create chat --websocket
        services create stripe_hooks --template webhook
        services create v1/github_hooks --template webhook --db
    """
    from singularity.core.generator import ServiceGenerator

    # Parse methods
    method_list = None
    if methods:
        method_list = [m.strip().lower() for m in methods.split(",")]
        valid_methods = {"get", "post", "put", "delete", "patch"}
        for m in method_list:
            if m not in valid_methods:
                format_error(
                    "Invalid Method",
                    f"'{m}' is not a valid HTTP method.",
                    hint=f"Valid methods: {', '.join(sorted(valid_methods))}\n\nExample: services create myservice --methods get,post",
                )
                return

    try:
        generator = ServiceGenerator()
        service_file = generator.create_service(
            name=service_name,
            description=description,
            base=template,
            methods=method_list,
            rpc=rpc,
            websocket=websocket,
            auth=auth,
            db=db,
            overwrite=overwrite,
        )

        click.echo(f"Created service: {service_file}")
        click.echo()
        click.echo("Configuration:")
        click.echo(f"  Template: {template}")
        if method_list:
            click.echo(f"  Methods: {', '.join(m.upper() for m in method_list)}")
        if template == "webhook":
            click.echo("  Webhook: enabled")
        if rpc and template != "webhook":
            click.echo("  RPC: enabled")
        elif rpc and template == "webhook":
            click.echo("  RPC: ignored (webhook services are internal by default)")
            click.echo("        Set rpc_exposed = True in your service class to override")
        if websocket:
            click.echo("  WebSocket: enabled")
        if auth:
            click.echo("  Auth: JWT")
        click.echo()
        click.echo("Next steps:")
        click.echo(f"  1. Edit {service_file}")
        if template == "webhook":
            click.echo("  2. Implement verify() with your platform's signature check")
            click.echo("  3. Add event mappings and handler methods")
            click.echo("  4. Restart the server to register the service")
            click.echo(f"  5. Check: services info {service_name}")
        else:
            click.echo("  2. Restart the server to register the service")
            click.echo(f"  3. Check: services info {service_name}")

    except FileExistsError as e:
        format_error(
            "Service Exists",
            str(e),
            hint=f"Use --overwrite to replace the existing service:\n  services create {service_name} --overwrite",
        )
        sys.exit(1)
    except ValueError as e:
        format_error("Invalid Service", str(e))
        sys.exit(1)
    except Exception as e:
        format_error("Unexpected Error", str(e))
        sys.exit(1)


# ── Delete Command ────────────────────────────────────────────────────


@cli.command()
@click.argument("service_name")
@click.option("--soft", is_flag=True, help="Disable service without deleting files")
@click.option("--hard", is_flag=True, help="Permanently delete service files")
@click.option("--force", "-f", is_flag=True, help="Skip confirmation prompt")
def delete(service_name, soft, hard, force):
    """
    Delete or disable a service.

    Requires either --soft or --hard flag.

    --soft: Adds to disabled list, manager skips it. Files remain intact.
    --hard: Permanently removes the service directory.

    Examples:
        services delete my_service --soft
        services delete my_service --hard
        services delete my_service --hard --force
    """
    if not soft and not hard:
        format_error(
            "Missing Flag",
            "Specify --soft or --hard.",
            hint="--soft  Disable service (keeps files on disk)\n--hard  Permanently delete the service directory",
        )
        sys.exit(1)

    if soft and hard:
        format_error("Conflicting Flags", "Cannot use both --soft and --hard.")
        sys.exit(1)

    from singularity.core.generator import ServiceGenerator

    discovery = ServiceDiscovery()
    generator = ServiceGenerator()

    service_name = service_name.strip().strip("/")

    # Protect __base
    if service_name == "__base" or service_name.startswith("__"):
        format_error(
            "Protected Directory",
            f"'{service_name}' is a reserved framework directory and cannot be deleted.",
            hint="Directories starting with '__' contain framework internals.",
        )
        sys.exit(1)

    if not discovery.service_exists(service_name):
        format_error(
            "Service Not Found",
            f"Service '{service_name}' does not exist.",
            hint="Run: singularity services list  (to see available services)",
        )
        sys.exit(1)

    if soft:
        if discovery.is_disabled(service_name):
            click.echo(f"Service '{service_name}' is already disabled.")
            return

        discovery.disable_service(service_name)
        click.echo(f"Service '{service_name}' disabled (soft delete).")
        click.echo(f"Files preserved at: {discovery.services_dir / service_name}")
        click.echo(f"Re-enable with: services enable {service_name}")
        return

    # Hard delete
    service_dir = discovery.services_dir / service_name

    if not force:
        click.echo(f"This will permanently delete: {service_dir}")

        # List files that will be deleted
        for root, dirs, files in os.walk(service_dir):
            for f in files:
                filepath = os.path.join(root, f)
                click.echo(f"  - {filepath}")

        if not click.confirm("Proceed?"):
            click.echo("Aborted.")
            return

    try:
        generator.delete_service(service_name, hard=True)
        # Also remove from disabled list if it was there
        if discovery.is_disabled(service_name):
            discovery.enable_service(service_name)
        click.echo(f"Service '{service_name}' deleted permanently.")
    except FileNotFoundError as e:
        format_error("Delete Failed", str(e))
        sys.exit(1)


# ── Enable Command ────────────────────────────────────────────────────


@cli.command()
@click.argument("service_name")
def enable(service_name):
    """
    Re-enable a previously soft-deleted (disabled) service.

    Example:
        services enable my_service
    """
    discovery = ServiceDiscovery()
    service_name = service_name.strip().strip("/")

    if not discovery.is_disabled(service_name):
        click.echo(f"Service '{service_name}' is not disabled.")
        return

    if not discovery.service_exists(service_name):
        click.echo(f"Warning: service files for '{service_name}' not found.", err=True)
        click.echo("Removing from disabled list anyway.", err=True)

    discovery.enable_service(service_name)
    click.echo(f"Service '{service_name}' enabled.")
    click.echo("Restart the server to load it.")


# ── Validate Command ──────────────────────────────────────────────────


@cli.command()
@click.argument("service_name")
@click.option("--template", "-t", type=click.Choice(["crud", "minimal", "empty", "webhook"]), default="crud", help="Base template")
@click.option("--rpc", is_flag=True, help="Enable RPC exposure")
@click.option("--websocket", "--ws", is_flag=True, help="Add WebSocket support")
@click.option("--auth", is_flag=True, help="Add JWT authentication")
def validate(service_name, template, rpc, websocket, auth):
    """
    Validate a service name and preview what would be created.

    Example:
        services validate my_new_service
        services validate v1/auth --template minimal --auth
        services validate stripe_hooks --template webhook
    """
    from singularity.core.generator import BASES, ServiceGenerator

    generator = ServiceGenerator()

    is_valid, error = generator.validate_service_name(service_name)
    if not is_valid:
        click.echo(f"Invalid: {error}", err=True)
        sys.exit(1)

    class_name = generator.generate_class_name(service_name)
    base_config = BASES[template]
    service_dir = generator.services_dir / service_name

    click.echo()
    click.echo(f"  Name: {service_name}")
    click.echo(f"  Class: {class_name}")
    click.echo(f"  Directory: {service_dir}")
    click.echo(f"  Service file: {service_dir / 'service.py'}")
    click.echo(f"  API Endpoint: /api/{service_name}")
    click.echo()
    click.echo("  Configuration:")
    click.echo(f"    Template: {template}")
    if template == "webhook":
        click.echo("    Type: webhook (inherits BaseWebhook)")
        click.echo("    POST handler: provided by BaseWebhook")
        click.echo("    RPC: No (internal by default, overridable)")
    else:
        click.echo(f"    Methods: {', '.join(m.upper() for m in base_config.methods) or '(none)'}")
        click.echo(f"    RPC: {'Yes' if rpc else 'No'}")
    click.echo(f"    Acquire: {'Yes' if base_config.acquire else 'No'}")
    click.echo(f"    WebSocket: {'Yes' if websocket else 'No'}")
    click.echo(f"    Auth: {'Yes' if auth else 'No'}")
    click.echo()
    click.echo("  Ready to create. Run:")
    cmd_parts = [f"services create {service_name}"]
    if template != "crud":
        cmd_parts.append(f"--template {template}")
    if rpc:
        cmd_parts.append("--rpc")
    if websocket:
        cmd_parts.append("--websocket")
    if auth:
        cmd_parts.append("--auth")
    click.echo(f"    {' '.join(cmd_parts)}")
    click.echo()


# ── Graph Command ──────────────────────────────────────────────────


@cli.command()
@click.option("--json", "-j", "as_json", is_flag=True, help="Output as JSON")
@click.option("--dot", is_flag=True, help="Output as DOT (Graphviz) format")
@click.option("--all", "-a", "show_all", is_flag=True, help="Include disabled and core services")
def graph(as_json, dot, show_all):
    """
    Show the service dependency graph.

    Detects RPC descriptors, remote Microservice descriptors, and blacklist
    declarations from class-level attributes.

    Examples:
        services graph
        services graph --json
        services graph --dot
        services graph --dot | dot -Tpng -o deps.png
    """
    discovery = ServiceDiscovery()
    data = discovery.build_dependency_graph(include_core=show_all)

    edges = data["edges"]
    remote_edges = data["remote_edges"]
    blocked = data["blocked"]
    nodes = data["nodes"]

    if as_json:
        click.echo(json.dumps(data, indent=2))
        return

    if dot:
        _render_dot(nodes, edges, remote_edges, blocked)
        return

    _render_ascii(nodes, edges, remote_edges, blocked)


def _render_ascii(nodes, edges, remote_edges, blocked):
    """Render the dependency graph as ASCII."""
    has_content = edges or remote_edges or blocked

    if not has_content:
        click.echo("\nNo dependencies found.")
        if nodes:
            click.echo(f"  {len(nodes)} service(s) discovered, all isolated.")
        click.echo()
        return

    click.echo("\nService Dependencies:\n")

    if edges:
        click.echo("  Local RPC:")
        for e in edges:
            click.echo(f"    {e['from']} ──▸ {e['to']}")
        click.echo()

    if remote_edges:
        click.echo("  Remote (cross-deployment):")
        for e in remote_edges:
            url_part = f" ({e['host_url']})" if e.get("host_url") else ""
            click.echo(f"    {e['from']} ──▸ {e['to']}{url_part}")
        click.echo()

    if blocked:
        click.echo("  Blacklisted:")
        for b in blocked:
            click.echo(f"    {b['from']} ✕── {b['blocked']}")
        click.echo()

    # Find isolated nodes
    connected = set()
    for e in edges:
        connected.add(e["from"])
        connected.add(e["to"])
    for e in remote_edges:
        connected.add(e["from"])
        connected.add(e["to"])
    for b in blocked:
        connected.add(b["from"])

    isolated = [n["name"] for n in nodes if n["name"] not in connected]
    if isolated:
        click.echo("  Isolated (no dependencies, not depended on):")
        for name in isolated:
            click.echo(f"    {name}")
        click.echo()


def _render_dot(nodes, edges, remote_edges, blocked):
    """Render the dependency graph in DOT (Graphviz) format."""
    lines = [
        "digraph services {",
        "  rankdir=LR;",
        '  node [shape=box, style=filled, fillcolor="#e8e8e8"];',
    ]

    # Mark webhook nodes differently
    for n in nodes:
        if n["is_webhook"]:
            lines.append(f'  "{n["name"]}" [fillcolor="#ffe0b2", label="{n["name"]} (wh)"];')

    for e in edges:
        lines.append(f'  "{e["from"]}" -> "{e["to"]}" [label="rpc"];')

    for e in remote_edges:
        label = "remote"
        if e.get("host_url"):
            label = e["host_url"]
        lines.append(f'  "{e["from"]}" -> "{e["to"]}" [label="{label}", style=dashed];')

    for b in blocked:
        lines.append(f'  "{b["from"]}" -> "{b["blocked"]}" [label="blocked", style=dotted, color=red];')

    lines.append("}")
    click.echo("\n".join(lines))


# ── Play Command (Service Playground) ─────────────────────────────


@cli.command()
@click.argument("service_name")
def play(service_name: str):
    """
    Interactive playground for a service.

    Instantiates the service with mocked dependencies (TestAcquire)
    and drops into a REPL where you can call methods directly.

    Examples:
        services play users
        services play v1/billing
    """
    # Add tests/ to path so we can import the testing harness
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    tests_path = os.path.join(project_root, "tests")
    if tests_path not in sys.path:
        sys.path.insert(0, tests_path)

    from testing import ServiceTestClient, MockRPCService, MockMicroservice

    discovery = ServiceDiscovery()
    svc_info = discovery.get_service_info(service_name)

    if not svc_info:
        all_services = discovery.discover_all()
        available = ", ".join(s.name for s in all_services) if all_services else "(none)"
        format_error(
            "Service Not Found",
            f"Service '{service_name}' not found.",
            hint=f"Available services: {available}\n\nRun: singularity services list",
        )
        return

    # Import the service module and find the class
    try:
        service_module = importlib.import_module(svc_info.module_path)
    except ModuleNotFoundError as e:
        format_error(
            "Import Failed",
            f"Could not import module '{svc_info.module_path}'.",
            hint=(
                f"Original error: {e}\n\n"
                f"1. Check that {svc_info.module_path.replace('.', '/')}/__init__.py exists\n"
                f"2. Check for syntax errors in the module\n"
                f'3. Run: uv run python -c "import {svc_info.module_path}"'
            ),
        )
        return

    service_class = None
    for name, cls in inspect.getmembers(service_module, inspect.isclass):
        if name.endswith("Service") and cls.__module__ == service_module.__name__:
            service_class = cls
            break

    if not service_class:
        format_error(
            "No Service Class",
            f"No class ending in 'Service' found in {svc_info.module_path}.",
            hint="The module must export a class whose name ends with 'Service'.\nExample: class UsersService:",
        )
        return

    # Auto-detect RPC descriptors and build mock dict
    rpc_mocks: dict = {}
    ms_mocks: dict = {}
    for attr_name in vars(service_class):
        if attr_name.startswith("_"):
            continue
        val = getattr(service_class, attr_name, None)
        if type(val).__name__ == "RemoteServiceDescriptor":
            rpc_mocks[attr_name] = {}
        elif any(p.__name__ == "Microservice" and "microservices" in getattr(p, "__module__", "") for p in type(val).__mro__):
            ms_mocks[attr_name] = {}

    # Instantiate via ServiceTestClient
    client = ServiceTestClient(
        service_class,
        rpc=rpc_mocks or None,
        microservices=ms_mocks or None,
        service_name=svc_info.name,
    )

    # Discover available methods
    available_methods = []
    for m in ["get", "post", "put", "delete", "patch"]:
        if hasattr(client.instance, m):
            available_methods.append(m)
    if hasattr(client.instance, "http_exposed"):
        for route in client.instance.http_exposed:
            if "=" in route:
                http_method, sub_path = route.split("=", 1)
                endpoint_name = f"{http_method}_{sub_path}"
                if hasattr(client.instance, endpoint_name):
                    available_methods.append(endpoint_name)

    # Header
    click.echo()
    click.echo(f"  Singularity Playground -- {svc_info.name} ({svc_info.class_name})")
    click.echo(f"  Available methods: {', '.join(available_methods)}")
    if rpc_mocks:
        click.echo(f"  RPC dependencies: {', '.join(rpc_mocks.keys())} (auto-mocked)")
    if ms_mocks:
        click.echo(f"  Microservice deps: {', '.join(ms_mocks.keys())} (auto-mocked)")
    click.echo()
    click.echo("  Commands: .help  .rpc  .ms  .calls  .quit")
    click.echo()

    def _show_help():
        click.echo()
        click.echo("  Method calls:")
        for m in available_methods:
            method_obj = getattr(client.instance, m, None)
            if method_obj:
                sig = inspect.signature(method_obj)
                click.echo(f"    {m}{sig}")
        click.echo()
        click.echo("  Dot commands:")
        click.echo("    .rpc <name> <method> <json>  -- set RPC mock response")
        click.echo("    .ms <name> <method> <json>   -- set Microservice mock response")
        click.echo("    .calls                       -- show recorded RPC/MS calls")
        click.echo("    .help                        -- show this help")
        click.echo("    .quit                        -- exit playground")
        click.echo()

    # REPL loop
    while True:
        try:
            raw = input(f"  > {svc_info.name}> ").strip()
        except (EOFError, KeyboardInterrupt):
            click.echo()
            break

        if not raw:
            continue

        # Dot commands
        if raw == ".quit" or raw == ".exit":
            break

        if raw == ".help":
            _show_help()
            continue

        if raw == ".calls":
            click.echo()
            if client.rpc_mocks:
                for rpc_name, mock in client.rpc_mocks.items():
                    if mock.calls:
                        for c in mock.calls:
                            click.echo(f"    RPC {rpc_name}.{c['method']}({c['kwargs']})")
                    else:
                        click.echo(f"    RPC {rpc_name}: (no calls)")
            if client.ms_mocks:
                for ms_name, mock in client.ms_mocks.items():
                    if mock.calls:
                        for c in mock.calls:
                            click.echo(f"    MS {ms_name}.{c.get('service', '')}.{c['method']}({c['kwargs']})")
                    else:
                        click.echo(f"    MS {ms_name}: (no calls)")
            if not client.rpc_mocks and not client.ms_mocks:
                click.echo("    (no RPC/MS dependencies)")
            click.echo()
            continue

        if raw.startswith(".rpc "):
            _handle_mock_command(raw[5:], client.rpc_mocks, "RPC", MockRPCService)
            continue

        if raw.startswith(".ms "):
            _handle_mock_command(raw[4:], client.ms_mocks, "MS", MockMicroservice)
            continue

        # Method call
        _execute_method_call(raw, client, available_methods)


def _handle_mock_command(args_str: str, mocks_dict: dict, label: str, mock_cls: type) -> None:
    """Handle .rpc / .ms commands to set mock responses."""
    parts = args_str.strip().split(None, 2)
    if len(parts) < 3:
        click.echo(f"    Usage: .{label.lower()} <name> <method> <json_response>")
        return

    name, method, response_str = parts
    try:
        response = json.loads(response_str)
    except json.JSONDecodeError as e:
        click.echo(f"    Invalid JSON: {e}")
        return

    if name not in mocks_dict:
        mocks_dict[name] = mock_cls({method: response})
    else:
        mocks_dict[name]._responses[method] = response
    click.echo(f"    OK: {name}.{method} -> {response_str}")


def _execute_method_call(raw: str, client, available_methods: list) -> None:
    """Parse and execute a method call from playground input."""
    import ast
    import asyncio

    try:
        tree = ast.parse(raw, mode="eval")
    except SyntaxError as e:
        click.echo(f"    Syntax error: {e}")
        return

    if not isinstance(tree.body, ast.Call):
        click.echo('    Expected a method call, e.g. get() or post(data={"key": "val"})')
        return

    call_node = tree.body

    # Get method name
    if isinstance(call_node.func, ast.Name):
        method_name = call_node.func.id
    elif isinstance(call_node.func, ast.Attribute):
        method_name = call_node.func.attr
    else:
        click.echo("    Could not parse method name")
        return

    if method_name not in available_methods and method_name != "call":
        click.echo(f"    Unknown method '{method_name}'. Available: {', '.join(available_methods)}")
        return

    # Evaluate arguments
    try:
        args = [ast.literal_eval(arg) for arg in call_node.args]
        kwargs: dict[str, Any] = {}
        for kw in call_node.keywords:
            if kw.arg is None:
                click.echo("    Inline **unpacking is not supported; pass each keyword explicitly.")
                return
            kwargs[kw.arg] = ast.literal_eval(kw.value)
    except (ValueError, TypeError) as e:
        click.echo(f"    Could not parse arguments: {e}")
        return

    # Execute
    method = getattr(client.instance, method_name, None)
    if method is None:
        click.echo(f"    Method '{method_name}' not found on service instance")
        return

    try:
        result = asyncio.run(method(*args, **kwargs))
        click.echo(f"    {json.dumps(result, indent=2, default=str)}")
    except Exception as e:
        click.echo(f"    Error: {type(e).__name__}: {e}")


# ── Stubs Command (RPC Stub Generation) ──────────────────────────


@cli.command()
@click.option(
    "--output",
    "-o",
    default=None,
    help="Output file path (default: ./rpc_stubs.py)",
)
def stubs(output: str | None):
    """
    Generate typed RPC stub classes from discovered services.

    Introspects all rpc_exposed services and generates a Python file
    with typed async method stubs for IDE autocomplete.

    Examples:
        services stubs
        services stubs --output ./rpc_stubs.py
    """
    discovery = ServiceDiscovery()
    all_services = discovery.discover_all(include_core=True)
    rpc_services = [s for s in all_services if s.rpc_exposed]

    if not rpc_services:
        click.echo("No RPC-exposed services found.")
        return

    # Default output path — the user's project root, since stubs are for their editor
    if output is None:
        output = os.path.join(os.getcwd(), "rpc_stubs.py")

    # Generate stubs
    lines = [
        '"""',
        "Auto-generated RPC stubs -- do not edit.",
        "Run `singularity services stubs` to regenerate.",
        '"""',
        "",
        "from typing import Any",
        "",
    ]

    for svc in rpc_services:
        try:
            service_module = importlib.import_module(svc.module_path)
        except ModuleNotFoundError:
            continue

        service_class = None
        for name, cls in inspect.getmembers(service_module, inspect.isclass):
            if name.endswith("Service") and cls.__module__ == service_module.__name__:
                service_class = cls
                break

        if not service_class:
            continue

        # Generate class name: billing -> BillingRPC
        stub_name = svc.name.replace("_", " ").title().replace(" ", "") + "RPC"
        lines.append("")
        lines.append(f"class {stub_name}:")
        lines.append(f'  """Stub for \'{svc.name}\' service."""')

        # Collect method names (discovery stores them uppercase, class uses lowercase)
        method_names = [m.lower() for m in svc.methods]
        if svc.http_exposed:
            for route in svc.http_exposed:
                if "=" in route:
                    http_method, sub_path = route.split("=", 1)
                    endpoint_name = f"{http_method}_{sub_path}"
                    if hasattr(service_class, endpoint_name):
                        method_names.append(endpoint_name)

        has_methods = False
        for method_name in method_names:
            method = getattr(service_class, method_name, None)
            if method is None or not callable(method):
                continue

            sig = inspect.signature(method)
            params = []
            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                annotation = param.annotation
                if annotation == inspect.Parameter.empty:
                    type_str = "Any"
                elif isinstance(annotation, type):
                    type_str = annotation.__name__
                else:
                    type_str = str(annotation)

                if param.default is inspect.Parameter.empty:
                    params.append(f"{param_name}: {type_str}")
                else:
                    params.append(f"{param_name}: {type_str} = {param.default!r}")

            return_annotation = sig.return_annotation
            if return_annotation == inspect.Signature.empty:
                return_str = "Any"
            elif isinstance(return_annotation, type):
                return_str = return_annotation.__name__
            else:
                return_str = str(return_annotation)

            params_str = ", ".join(params)
            if params_str:
                params_str = ", " + params_str
            lines.append(f"  async def {method_name}(self{params_str}) -> {return_str}: ...")
            has_methods = True

        if not has_methods:
            lines.append("  ...")

    lines.append("")

    content = "\n".join(lines)

    try:
        os.makedirs(os.path.dirname(output), exist_ok=True)
        with open(output, "w") as f:
            f.write(content)
        click.echo(f"Generated RPC stubs: {output}")
        click.echo(f"  {len(rpc_services)} service(s) stubbed")
    except OSError as e:
        format_error(
            "Write Failed",
            f"Could not write stubs to '{output}'.",
            hint=f"Original error: {e}\n\nCheck file permissions and that the directory exists.",
        )
        sys.exit(1)


# ── Dashboard Command ──────────────────────────────────────────────


@cli.command()
def dashboard():
    """Open the live service dashboard (requires textual)."""
    try:
        from singularity.cli.dashboard.app import SingularityDashboard
    except ImportError:
        format_error(
            "Missing Dependency",
            "The dashboard requires the 'textual' package.",
            hint="Install with:\n  uv add 'singularity[dashboard]'\n  uv pip install textual",
        )
        return
    app = SingularityDashboard()
    app.run()


def main():
    cli()


if __name__ == "__main__":
    main()
