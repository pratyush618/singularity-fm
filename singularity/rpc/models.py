"""
Internal data classes for RPC.
"""

from typing import Any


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

  __slots__ = ("instance", "methods", "blacklist", "endpoint_prefix", "path_segments")

  def __init__(
    self,
    instance: Any,
    methods: dict[str, MethodMeta],
    blacklist: list[str],
    endpoint_prefix: str,
    path_segments: list[str],
  ):
    self.instance = instance
    self.methods = methods
    self.blacklist = blacklist
    self.endpoint_prefix = endpoint_prefix
    self.path_segments = path_segments


class RemoteServiceEntry:
  """A remotely discovered RPC service."""

  __slots__ = ("base_url", "blacklist", "methods")

  def __init__(self, base_url: str, blacklist: list[str], methods: dict[str, Any]):
    self.base_url = base_url
    self.blacklist = blacklist
    self.methods = methods
