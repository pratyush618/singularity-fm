"""
Inter-service RPC module.

Provides auto-discoverable, blacklist-enforced RPC for both
local (in-process) and remote (HTTP) service calls.

Usage:
    from singularity.rpc import rpc

    # caller identifies itself for blacklist enforcement
    result = await rpc("users").payments.charge(user_id="abc", amount=9.99)
"""

from .exceptions import (
    RPCError,
    RPCAccessDenied,
    RPCRemoteError,
    RPCServiceNotFound,
    RPCServiceUnavailable,
    RPCMethodNotFound,
)
from .models import MethodMeta, LocalServiceEntry, RemoteServiceEntry
from .registry import RPCRegistry
from .guard import RPCGuardMiddleware
from .proxy import (
    RPCProxy,
    ServiceProxy,
    RemoteServiceDescriptor,
    MicroserviceProxy,
    MicroserviceServiceProxy,
)
from .client import RPCClient, rpc, get_registry

__all__ = [
    # Exceptions
    "RPCError",
    "RPCAccessDenied",
    "RPCRemoteError",
    "RPCServiceNotFound",
    "RPCServiceUnavailable",
    "RPCMethodNotFound",
    # Models
    "MethodMeta",
    "LocalServiceEntry",
    "RemoteServiceEntry",
    # Registry
    "RPCRegistry",
    # Guard
    "RPCGuardMiddleware",
    # Proxies
    "RPCProxy",
    "ServiceProxy",
    "RemoteServiceDescriptor",
    "MicroserviceProxy",
    "MicroserviceServiceProxy",
    # Client
    "RPCClient",
    "rpc",
    "get_registry",
]
