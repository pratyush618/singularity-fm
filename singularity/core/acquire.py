"""Module for acquiring services — DI container."""

from singularity import utils
from singularity.common.cache import Cache, get_deps_cache
from singularity.common.event_bus import EventBus
from singularity.common.logger import logger
from singularity.common.websocket import WebSocketManager
from singularity.config import Settings, get_settings


class Acquire:
  """Dependency injection container passed to services.

  Provides access to settings, logger, cache, db, tasks, etc.
  """

  def __init__(self, *, services_dir: str | None = None, tasks_dir: str | None = None):
    self.settings: Settings = get_settings()
    self.logger = logger
    self.cache = Cache()
    self.deps_cache = get_deps_cache()
    self.ws_manager = WebSocketManager()
    self.event_bus = EventBus()

    # Optional: database (requires [db] extra)
    try:
      from singularity.db.engine import get_async_session

      self.db_session = get_async_session()
    except Exception:
      self.db_session = None

    # Optional: tasks (requires [tasks] extra)
    try:
      from singularity.tasks import TaskRunner

      self.tasks = TaskRunner(tasks_dir=tasks_dir)
      self.tasks.discover_tasks()
    except Exception:
      self.tasks = None

    # Auto-discover schemas and services from the project
    self.schemas = self._register_schemas(services_dir)
    self.services = self._register_services(services_dir)
    self.utils = utils

  def _register_services(self, services_dir: str | None = None):
    """Register services."""
    try:
      return utils.ModuleLoader.load_modules_from_services(self, file_name="service.py", class_suffix="Service", base_dir=services_dir)
    except FileNotFoundError:
      return {}

  def _register_schemas(self, services_dir: str | None = None):
    """Register schemas."""
    try:
      return utils.ModuleLoader.load_modules_from_services(self, file_name="schema.py", class_suffix="Schema", base_dir=services_dir)
    except FileNotFoundError:
      return {}
