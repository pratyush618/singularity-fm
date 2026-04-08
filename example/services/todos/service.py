"""Todo management service.

Demonstrates:
  - Custom http_exposed routes
  - Service events (auto-broadcast via WebSocket)
  - RPC dependency on users service
"""

from singularity.core.acquire import Acquire
from singularity.rpc.proxy import RemoteServiceDescriptor

# In-memory store
_todos: list[dict] = [
  {"id": 1, "title": "Try Singularity", "done": False, "user_id": "1"},
]
_next_id = 2


class TodosService:
  """Todo list with custom routes and service events."""

  http_exposed = ["get=stats", "post=toggle"]

  service_events = ["created", "updated", "removed"]

  # Declare RPC dependency — calls users service for lookups
  users = RemoteServiceDescriptor("users")

  def __init__(self, acquire: Acquire):
    self.acquire = acquire

  async def get(self):
    """List all todos."""
    return {"todos": _todos}

  async def post(self, data: dict):
    """Create a todo."""
    global _next_id
    todo = {"id": _next_id, "title": data["title"], "done": False, "user_id": data.get("user_id")}
    _todos.append(todo)
    _next_id += 1
    return todo

  async def delete(self, todo_id: int):
    """Delete a todo by ID."""
    global _todos
    before = len(_todos)
    _todos = [t for t in _todos if t["id"] != todo_id]
    return {"deleted": before != len(_todos)}

  # Custom routes via http_exposed
  async def get_stats(self):
    """GET /api/todos/stats — todo statistics."""
    total = len(_todos)
    done = sum(1 for t in _todos if t["done"])
    return {"total": total, "done": done, "pending": total - done}

  async def post_toggle(self, todo_id: int):
    """POST /api/todos/toggle — toggle a todo's done status."""
    for todo in _todos:
      if todo["id"] == todo_id:
        todo["done"] = not todo["done"]
        return todo
    return {"error": "not found"}
