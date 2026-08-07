"""Singularity — convention-based FastAPI microservices framework."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("singularity-fm")
except PackageNotFoundError:  # source checkout / not installed
    __version__ = "0.0.0+unknown"

# App
from singularity.app import Singularity

# Config
from singularity.config import Settings as SingularitySettings, get_settings, configure

# Core
from singularity.core.acquire import Acquire
from singularity.core.hooks import HookContext
from singularity.core.webhook import BaseWebhook

# RPC
from singularity.rpc import get_registry
from singularity.rpc.client import rpc
from singularity.rpc.exceptions import (
    RPCError,
    RPCAccessDenied,
    RPCRemoteError,
    RPCServiceNotFound,
    RPCServiceUnavailable,
    RPCMethodNotFound,
)

# Cross-repo dependencies
from singularity.microservices import Microservice

# Common
from singularity.common.logger import log, logger
from singularity.common.cache import Cache, CacheInterface
from singularity.common.event_bus import EventBus
from singularity.common.error import (
    BaseCustomError,
    DatabaseError,
    MongoError,
    NotFoundError,
    AuthenticationError,
    ValidationCustomError,
)

__all__ = [
    # App
    "Singularity",
    # Config
    "SingularitySettings",
    "get_settings",
    "configure",
    # Core
    "Acquire",
    "HookContext",
    "BaseWebhook",
    # RPC
    "get_registry",
    "rpc",
    "RPCError",
    "RPCAccessDenied",
    "RPCRemoteError",
    "RPCServiceNotFound",
    "RPCServiceUnavailable",
    "RPCMethodNotFound",
    "Microservice",
    # Common
    "log",
    "logger",
    "Cache",
    "CacheInterface",
    "EventBus",
    "BaseCustomError",
    "DatabaseError",
    "MongoError",
    "NotFoundError",
    "AuthenticationError",
    "ValidationCustomError",
]

# Optional imports — available only when extras are installed


def __getattr__(name: str):
    """Lazy imports for optional extras."""
    if name in ("Base", "CRUD", "get_async_session", "get_db"):
        from singularity.db.postgres import engine as _e, models as _m

        _map = {"Base": _m.Base, "CRUD": _m.CRUD, "get_async_session": _e.get_async_session, "get_db": _e.get_db}
        return _map[name]
    if name in (
        "Document",
        "TimestampedDocument",
        "TimestampMixin",
        "get_mongo_client",
        "get_mongo_database",
        "init_mongo",
        "close_mongo",
    ):
        from singularity.db import mongo as _mongo

        return getattr(_mongo, name)
    if name == "task":
        from singularity.tasks.base_task import task

        return task
    if name == "TaskRunner":
        from singularity.tasks.runner import TaskRunner

        return TaskRunner
    if name == "BaseScript":
        from singularity.scripts.base_script import BaseScript

        return BaseScript
    if name == "JWTBearer":
        from singularity.security.jwt import JWTBearer

        return JWTBearer
    raise AttributeError(f"module 'singularity' has no attribute {name!r}")
