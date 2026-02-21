#!/usr/bin/env python3
"""
CLI for managing Singularity services.
List, create, delete, enable, and inspect services.
"""

import json
import sys

import click


@click.group(invoke_without_command=True)
@click.option("--list", "-l", "show_list", is_flag=True, help="List all services")
@click.pass_context
def cli(ctx, show_list):
  """
  Service Management Utility.
  Discover, create, and manage Singularity services.
  """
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
  from services.__base.discovery import ServiceDiscovery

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
  from services.__base.discovery import ServiceDiscovery

  discovery = ServiceDiscovery()
  svc = discovery.get_service_info(service_name)

  if not svc:
    click.echo(f"Service '{service_name}' not found.", err=True)
    # Show available services
    all_services = discovery.discover_all()
    if all_services:
      names = [s.name for s in all_services]
      click.echo(f"Available: {', '.join(names)}", err=True)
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
  from services.__base.generator import ServiceGenerator

  # Parse methods
  method_list = None
  if methods:
    method_list = [m.strip().lower() for m in methods.split(",")]
    valid_methods = {"get", "post", "put", "delete", "patch"}
    for m in method_list:
      if m not in valid_methods:
        click.echo(f"Invalid method '{m}'. Valid: {', '.join(sorted(valid_methods))}", err=True)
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

  except (ValueError, FileExistsError) as e:
    click.echo(f"Error: {e}", err=True)
    sys.exit(1)
  except Exception as e:
    click.echo(f"Unexpected error: {e}", err=True)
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
    click.echo("Error: specify --soft or --hard", err=True)
    click.echo("  --soft  Disable service (keeps files)")
    click.echo("  --hard  Delete service files permanently")
    sys.exit(1)

  if soft and hard:
    click.echo("Error: cannot use both --soft and --hard", err=True)
    sys.exit(1)

  from services.__base.discovery import ServiceDiscovery
  from services.__base.generator import ServiceGenerator

  discovery = ServiceDiscovery()
  generator = ServiceGenerator()

  service_name = service_name.strip().strip("/")

  # Protect __base
  if service_name == "__base" or service_name.startswith("__"):
    click.echo("Error: cannot delete reserved directories", err=True)
    sys.exit(1)

  if not discovery.service_exists(service_name):
    click.echo(f"Error: service '{service_name}' not found", err=True)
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
    import os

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
    click.echo(f"Error: {e}", err=True)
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
  from services.__base.discovery import ServiceDiscovery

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
  from services.__base.generator import BASES, ServiceGenerator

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
  from services.__base.discovery import ServiceDiscovery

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


def main():
  cli()


if __name__ == "__main__":
  main()
