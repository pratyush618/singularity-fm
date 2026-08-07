"""User management service.

Demonstrates:
  - Hooks (before/after/error)
  - Exception filters
  - Method-level caching
  - Action visibility control
"""

from singularity.core.acquire import Acquire
from singularity.core.hooks import HookContext


# ── Hooks ──


async def log_request(ctx: HookContext):
    """Log every incoming request."""
    ctx.acquire.logger.info(f"{ctx.service_name}.{ctx.method} called", kwargs=ctx.kwargs)


async def require_user_id(ctx: HookContext):
    """Validate that user_id is present for mutations."""
    if not ctx.kwargs.get("data", {}).get("user_id"):
        raise ValueError("user_id is required")


# ── Service ──

# In-memory store for the example
_users: dict[str, dict] = {
    "1": {"id": "1", "name": "Alice", "email": "alice@example.com"},
    "2": {"id": "2", "name": "Bob", "email": "bob@example.com"},
}


class UsersService:
    """User management — CRUD with hooks, caching, and exception filters."""

    # Only core verbs and http_exposed entries are reachable over RPC, so a
    # method has to be declared here even when it is RPC-only.
    http_exposed = ["get=by_email"]

    hooks = {
        "before": {
            "all": [log_request],
            "post": [require_user_id],
        },
    }

    cache = {
        "get": {"ttl": 30, "key": "users:list"},
        "post": {"invalidates": ["get"]},
        "delete": {"invalidates": ["get"]},
    }

    exception_filters = {
        ValueError: {"status": 400, "message": "Invalid input"},
        KeyError: {"status": 404, "message": "User not found"},
    }

    visibility = {
        "_sync_external": "private",  # internal only, not exposed anywhere
        "get_by_email": "protected",  # RPC only, not an HTTP route
    }

    rpc_exposed = True

    def __init__(self, acquire: Acquire):
        self.acquire = acquire

    async def get(self):
        """List all users."""
        return {"users": list(_users.values())}

    async def post(self, data: dict):
        """Create a new user."""
        user_id = data["user_id"]
        user = {"id": user_id, "name": data.get("name", ""), "email": data.get("email", "")}
        _users[user_id] = user
        return {"created": user}

    async def delete(self, user_id: str):
        """Delete a user by ID."""
        return {"deleted": _users.pop(user_id)}  # raises KeyError if not found → 404

    # Protected: accessible via RPC but not HTTP
    async def get_by_email(self, email: str):
        """Find user by email (RPC only)."""
        for user in _users.values():
            if user["email"] == email:
                return user
        raise KeyError(f"No user with email {email}")

    # Private: internal utility, never exposed
    def _sync_external(self):
        """Sync with external system — internal only."""
        pass
