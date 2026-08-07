"""Module for acquiring services — DI container."""

from typing import TYPE_CHECKING, Any

from singularity import utils
from singularity.common.cache import Cache, get_deps_cache
from singularity.common.event_bus import EventBus
from singularity.common.logger import logger
from singularity.common.websocket import WebSocketManager
from singularity.config import Settings, get_settings

if TYPE_CHECKING:
    from singularity.tasks import TaskRunner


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

        # Optional: SQL database (requires [sql] extra)
        self.db_session: Any | None
        try:
            from singularity.db.postgres.engine import get_async_session
        except ImportError:
            self.db_session = None
        else:
            self.db_session = get_async_session()

        # Optional: tasks (requires [tasks] extra)
        self.tasks: "TaskRunner | None"
        try:
            from singularity.tasks import TaskRunner
        except ImportError:
            self.tasks = None
        else:
            self.tasks = TaskRunner(tasks_dir=tasks_dir)
            self.tasks.discover_tasks()

        # Optional: MongoDB (requires [mongo] extra + MONGO_URL configured)
        self.mongo: Any | None
        try:
            from singularity.db.mongo.engine import get_mongo_database
        except ImportError:
            self.mongo = None
        else:
            if self.settings.mongo_url and self.settings.mongo_db_name:
                self.mongo = get_mongo_database()
            else:
                self.mongo = None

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
