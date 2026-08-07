"""
Service generator with composable templates.

Supports base templates (crud, minimal, empty, webhook) with composable
mixins (--rpc, --websocket, --auth, --db).
"""

import keyword
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .discovery import RESERVED_DIRS


# ── Base Templates ──────────────────────────────────────────────────


@dataclass
class BaseTemplate:
    methods: list[str]
    acquire: bool


BASES: dict[str, BaseTemplate] = {
    "crud": BaseTemplate(methods=["get", "post", "put", "delete"], acquire=True),
    "minimal": BaseTemplate(methods=["get"], acquire=False),
    "empty": BaseTemplate(methods=[], acquire=False),
    "webhook": BaseTemplate(methods=[], acquire=True),
}

# ── Method Templates ────────────────────────────────────────────────

METHOD_TEMPLATES = {
    "get": '''
    async def get(self):
        """Get resource."""
        return {"status": "ok"}
''',
    "post": '''
    async def post(self, data: dict):
        """Create resource."""
        return {"status": "created", "data": data}
''',
    "put": '''
    async def put(self, data: dict):
        """Update resource."""
        return {"status": "updated", "data": data}
''',
    "delete": '''
    async def delete(self):
        """Delete resource."""
        return {"status": "deleted"}
''',
    "patch": '''
    async def patch(self, data: dict):
        """Patch resource."""
        return {"status": "patched", "data": data}
''',
}

# ── Mixin Fragments ─────────────────────────────────────────────────

WS_IMPORT = "from fastapi import WebSocket"
WS_METHOD = '''
    async def ws_connect(self, websocket: WebSocket):
        """WebSocket connection handler."""
        await websocket.accept()
        # TODO: Implement WebSocket logic
'''

AUTH_IMPORT = "from fastapi import Depends\nfrom singularity.security import JWTBearer"
AUTH_METHOD = '''
    async def get(self, payload: dict = Depends(JWTBearer())):
        """Get resource (authenticated)."""
        return {"status": "ok", "user": payload.get("id")}
'''

DB_IMPORT = "from sqlalchemy.ext.asyncio import AsyncSession\nfrom singularity.db import async_session"

# ── Webhook Fragments ────────────────────────────────────────────────

WEBHOOK_IMPORT = "from singularity.core.webhook import BaseWebhook"

WEBHOOK_EVENTS = '    events = {\n        "example.event": "handle_example_event",\n        # TODO: Add your event mappings\n    }'

WEBHOOK_VERIFY = '''
    def verify(self, headers: dict, raw_body: bytes) -> bool:
        """Verify webhook signature. Return False to reject."""
        # TODO: Implement platform-specific signature verification
        # Example (Stripe):
        #   import hmac, hashlib
        #   secret = self.acquire.settings.webhook_secret
        #   signature = headers.get("stripe-signature", "")
        #   expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
        #   return hmac.compare_digest(signature, expected)
        return True
'''

WEBHOOK_GET_EVENT_TYPE = '''
    def get_event_type(self, headers: dict, payload: dict) -> str:
        """Extract event type from the webhook payload or headers."""
        # TODO: Implement platform-specific event type extraction
        # Examples:
        #   Stripe: return payload.get("type", "unknown")
        #   GitHub: return headers.get("x-github-event", "unknown")
        return payload.get("type", "unknown")
'''

WEBHOOK_HANDLER = '''
    async def handle_example_event(self, payload: dict, headers: dict):
        """Handle the example.event webhook event."""
        # TODO: Implement your handler logic
        return {"status": "processed"}
'''


class ServiceGenerator:
    """Generator for creating new services with composable templates."""

    def __init__(self, services_dir: str | Path | None = None):
        self.services_dir = Path(services_dir) if services_dir else Path(__file__).parent.parent

    # ── Validation ──

    def validate_service_name(self, name: str) -> tuple[bool, Optional[str]]:
        """Validate a service name (supports nested paths like v1/users)."""
        if not name or not name.strip():
            return False, "Service name cannot be empty"

        name = name.strip().strip("/")

        segments = name.split("/")
        for segment in segments:
            if not re.match(r"^[a-z][a-z0-9_]*$", segment):
                return False, f"Segment '{segment}' must be snake_case (lowercase letters, numbers, underscores)"

            if len(segment) < 2:
                return False, f"Segment '{segment}' must be at least 2 characters"

            if keyword.iskeyword(segment):
                return False, f"'{segment}' is a Python keyword"

            if segment in RESERVED_DIRS:
                return False, f"'{segment}' is reserved"

        # Check existence
        service_dir = self.services_dir / name
        if (service_dir / "service.py").exists():
            return False, f"Service '{name}' already exists at {service_dir}/service.py"

        return True, None

    def generate_class_name(self, service_name: str) -> str:
        """Generate PascalCase class name from the last path segment."""
        # Use last segment for the class name
        last_segment = service_name.rstrip("/").split("/")[-1]
        words = last_segment.split("_")
        class_name = "".join(word.capitalize() for word in words)
        if not class_name.endswith("Service"):
            class_name += "Service"
        return class_name

    # ── Template Generation ──

    def generate_template(
        self,
        name: str,
        description: str,
        base: str = "crud",
        methods: Optional[list[str]] = None,
        rpc: bool = False,
        websocket: bool = False,
        auth: bool = False,
        db: bool = False,
    ) -> str:
        """Generate a service file from base template + mixins."""
        if base not in BASES:
            raise ValueError(f"Unknown base template: '{base}'. Available: {', '.join(BASES)}")

        base_config = BASES[base]
        is_webhook = base == "webhook"
        class_name = self.generate_class_name(name)

        if not description:
            description = f"TODO: Add description for {name.split('/')[-1]} service"

        # Determine methods
        if methods is not None:
            # Explicit methods override the base template
            selected_methods = methods
        else:
            selected_methods = list(base_config.methods)

        # If auth mixin, replace get with authenticated version
        use_auth_get = auth and "get" in selected_methods

        needs_acquire = base_config.acquire or db

        # ── Build imports ──
        imports: list[str] = []

        if is_webhook:
            imports.append(WEBHOOK_IMPORT)

        if websocket or auth:
            fastapi_imports: list[str] = []
            if websocket:
                fastapi_imports.append("WebSocket")
            if auth:
                fastapi_imports.append("Depends")
            imports.append(f"from fastapi import {', '.join(fastapi_imports)}")

        if auth:
            imports.append("from singularity.security import JWTBearer")

        if needs_acquire:
            imports.append("from singularity.core.acquire import Acquire")

        if db and not needs_acquire:
            imports.append(DB_IMPORT)

        imports_str = "\n".join(imports)

        # ── Build class attributes ──
        attrs: list[str] = []

        if is_webhook:
            attrs.append(WEBHOOK_EVENTS)

        if not is_webhook:
            attrs.append("    # hooks = {}")

        if rpc and not is_webhook:
            attrs.append("    rpc_exposed = True")

        http_exposed_entries: list[str] = []
        if websocket:
            http_exposed_entries.append("ws=connect")

        if http_exposed_entries:
            formatted = ", ".join(f'"{e}"' for e in http_exposed_entries)
            attrs.append(f"    http_exposed = [{formatted}]")

        attrs_str = "\n".join(attrs)

        # ── Build __init__ ──
        if needs_acquire and is_webhook:
            init_str = """
    def __init__(self, acquire: Acquire):
        super().__init__(acquire)
"""
        elif needs_acquire:
            init_str = """
    def __init__(self, acquire: Acquire):
        self.acquire = acquire
"""
        else:
            init_str = ""

        # ── Build methods ──
        methods_parts: list[str] = []
        for method in selected_methods:
            if use_auth_get and method == "get":
                methods_parts.append(AUTH_METHOD)
            elif method in METHOD_TEMPLATES:
                methods_parts.append(METHOD_TEMPLATES[method])

        if websocket:
            methods_parts.append(WS_METHOD)

        if is_webhook:
            methods_parts.append(WEBHOOK_VERIFY)
            methods_parts.append(WEBHOOK_GET_EVENT_TYPE)
            methods_parts.append(WEBHOOK_HANDLER)

        methods_str = "".join(methods_parts)

        # ── Assemble ──
        sections = [f'"""\n{description}\n"""']

        if imports_str:
            sections.append(imports_str)

        class_header = f"\nclass {class_name}(BaseWebhook):\n" if is_webhook else f"\nclass {class_name}:\n"
        if description:
            class_header += f'    """{description}"""\n'

        if attrs_str:
            class_header += f"\n{attrs_str}\n"

        class_body = ""
        if init_str:
            class_body += init_str
        if methods_str:
            class_body += methods_str
        if not init_str and not methods_str:
            class_body += "    pass\n"

        sections.append(class_header + class_body)

        return "\n\n".join(sections).rstrip() + "\n"

    # ── File Operations ──

    def create_service(
        self,
        name: str,
        description: str,
        base: str = "crud",
        methods: Optional[list[str]] = None,
        rpc: bool = False,
        websocket: bool = False,
        auth: bool = False,
        db: bool = False,
        overwrite: bool = False,
    ) -> Path:
        """Create a new service directory with service.py."""
        name = name.strip().strip("/")

        # Validate (skip existence check if overwriting)
        is_valid, error = self.validate_service_name(name)
        if not is_valid:
            if "already exists" in (error or "") and overwrite:
                pass  # Allow overwrite
            else:
                raise ValueError(error)

        service_dir = self.services_dir / name
        service_file = service_dir / "service.py"

        # Generate content
        content = self.generate_template(
            name=name,
            description=description,
            base=base,
            methods=methods,
            rpc=rpc,
            websocket=websocket,
            auth=auth,
            db=db,
        )

        # Create directories (including intermediates with __init__.py)
        self._ensure_directories(name)

        # Write service file
        service_file.write_text(content, encoding="utf-8")

        return service_file

    def delete_service(self, name: str, hard: bool) -> Path:
        """
        Delete a service.

        Args:
          name: Service path (e.g. 'users' or 'v1/auth')
          hard: If True, delete files. If False, soft-disable.

        Returns:
          Path to the deleted/disabled service directory.
        """
        from .discovery import ServiceDiscovery

        name = name.strip().strip("/")
        service_dir = self.services_dir / name

        if not (service_dir / "service.py").exists():
            raise FileNotFoundError(f"Service '{name}' not found at {service_dir}")

        if hard:
            shutil.rmtree(service_dir)
        else:
            discovery = ServiceDiscovery()
            discovery.disable_service(name)

        return service_dir

    def _ensure_directories(self, name: str) -> None:
        """Create service directory and any intermediate parents with __init__.py."""
        segments = name.split("/")
        current = self.services_dir

        for segment in segments:
            current = current / segment
            current.mkdir(exist_ok=True)

            init_file = current / "__init__.py"
            if not init_file.exists():
                init_file.write_text("", encoding="utf-8")
