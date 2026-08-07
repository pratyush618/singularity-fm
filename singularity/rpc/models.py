"""
Internal data classes for RPC.
"""

from typing import Any, Callable


class MethodMeta:
    """Metadata about an RPC-exposed method."""

    __slots__ = ("params", "return_type", "description", "is_async", "http_method", "sub_path")

    def __init__(
        self,
        params: dict,
        return_type: str,
        description: str,
        is_async: bool,
        http_method: str = "POST",
        sub_path: str = "",
    ):
        self.params = params
        self.return_type = return_type
        self.description = description
        self.is_async = is_async
        self.http_method = http_method
        self.sub_path = sub_path


class LocalServiceEntry:
    """A locally registered RPC service."""

    __slots__ = ("instance", "methods", "blacklist", "endpoint_prefix", "route_prefix", "path_segments", "callables")

    def __init__(
        self,
        instance: Any,
        methods: dict[str, MethodMeta],
        blacklist: list[str],
        endpoint_prefix: str,
        route_prefix: str,
        path_segments: list[str],
        callables: dict[str, Callable] | None = None,
    ):
        self.instance = instance
        self.methods = methods
        self.blacklist = blacklist
        self.endpoint_prefix = endpoint_prefix
        """Absolute URL prefix advertised to remote callers."""
        self.route_prefix = route_prefix
        """Local path this service is mounted at (e.g. ``/api/v1/payments``)."""
        self.path_segments = path_segments
        self.callables = callables or {}
        """Hook-wrapped endpoints by method name, so local RPC runs the same
    hook, cache, and event chain an HTTP request would."""


class RemoteServiceEntry:
    """A remotely discovered RPC service."""

    __slots__ = ("base_url", "blacklist", "methods")

    def __init__(self, base_url: str, blacklist: list[str], methods: dict[str, Any]):
        self.base_url = base_url
        self.blacklist = blacklist
        self.methods = methods
