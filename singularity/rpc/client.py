"""
Public RPC API.
"""

from .proxy import RPCProxy, RemoteServiceDescriptor
from .registry import RPCRegistry

# Module-level singleton registry
_registry = RPCRegistry()


class RPCClient:
    """
    Public RPC interface.

    Call directly to get a proxy:
        rpc("users").payments.charge(...)

    Use .remote() for class-level dependency declaration:
        class MyService:
            payments = rpc.remote("payments")
    """

    def __call__(self, caller: str) -> RPCProxy:
        """Get an RPC proxy bound to a caller identity."""
        return _registry.get_proxy(caller)

    def remote(self, service_name: str) -> RemoteServiceDescriptor:
        """Declare a remote service dependency."""
        return RemoteServiceDescriptor(service_name)


rpc = RPCClient()


def get_registry() -> RPCRegistry:
    """Get the module-level RPC registry (used by Manager during init)."""
    return _registry
