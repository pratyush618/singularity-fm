"""
Server-side enforcement for inbound RPC traffic.

The proxies check the blacklist in the *caller's* process, which is a coupling
guard rather than access control. This re-applies it at the receiving end:

* **Blacklist** (always on) — rejects a blacklisted ``X-RPC-Caller`` with 403.
  A caller can omit the header, so this catches mistakes, not attackers.
* **API key** (opt-in via ``rpc_require_api_key``) — requires a valid
  ``X-API-Key`` on every RPC route. This is what keeps untrusted clients out.
"""

from typing import TYPE_CHECKING

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from singularity.common.logger import log as logger

if TYPE_CHECKING:
    from .registry import RPCRegistry


class RPCGuardMiddleware:
    """Pure-ASGI guard for inbound RPC calls."""

    def __init__(self, app: ASGIApp, *, registry: "RPCRegistry", require_api_key: bool = False, api_keys: frozenset[str] = frozenset()):
        self.app = app
        self.registry = registry
        self.require_api_key = require_api_key
        self.api_keys = api_keys

        if require_api_key and not api_keys:
            logger.warning("RPC: rpc_require_api_key is enabled but no keys are configured — all RPC requests will be rejected")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        entry = self.registry.resolve_service_for_path(scope.get("path", ""))
        if entry is None:
            await self.app(scope, receive, send)
            return

        headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key, value in scope.get("headers", [])}

        if self.require_api_key and headers.get("x-api-key", "") not in self.api_keys:
            await self._reject(scope, receive, send, 401, "Missing or invalid X-API-Key")
            return

        caller = headers.get("x-rpc-caller")
        if caller and caller in entry.blacklist:
            service = entry.path_segments[-1] if entry.path_segments else "service"
            logger.warning(f"RPC: Denied '{caller}' -> '{service}' (blacklisted)")
            await self._reject(scope, receive, send, 403, f"Caller '{caller}' is blacklisted from this service")
            return

        await self.app(scope, receive, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, status: int, detail: str) -> None:
        response = JSONResponse(status_code=status, content={"error": "RPC access denied", "detail": detail})
        await response(scope, receive, send)
