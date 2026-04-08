"""
RPC Proxy classes for service communication.
"""

from typing import Any, TYPE_CHECKING

import httpx

from singularity.common.logger import log as logger
from .exceptions import RPCAccessDenied, RPCMethodNotFound, RPCServiceNotFound, RPCServiceUnavailable

if TYPE_CHECKING:
  from .registry import RPCRegistry


class RPCProxy:
  """
  Proxy bound to a caller identity.

  Attribute access returns a ServiceProxy for the target service.
  Example: rpc("users").payments  ->  ServiceProxy("payments", caller="users")
  Use bracket access for names with hyphens: rpc("users")["example-for-test"]
  """

  def __init__(self, caller: str, registry: "RPCRegistry"):
    self._caller = caller
    self._registry = registry

  def __getattr__(self, service_name: str) -> "ServiceProxy":
    if service_name.startswith("_"):
      raise AttributeError(service_name)
    return ServiceProxy(
      service_name=service_name,
      caller=self._caller,
      registry=self._registry,
    )

  def __getitem__(self, service_name: str) -> "ServiceProxy":
    """Bracket access for service names with hyphens or special chars."""
    return ServiceProxy(
      service_name=service_name,
      caller=self._caller,
      registry=self._registry,
    )


class ServiceProxy:
  """
  Proxy for a specific target service.

  Method calls are dispatched locally (in-process) or remotely (HTTP)
  with blacklist enforcement.
  """

  def __init__(self, service_name: str, caller: str, registry: "RPCRegistry"):
    self._service_name = service_name
    self._caller = caller
    self._registry = registry

  def __getattr__(self, method_name: str) -> Any:
    if method_name.startswith("_"):
      raise AttributeError(method_name)

    # Check if service exists locally
    if self._service_name in self._registry._local:
      entry = self._registry._local[self._service_name]
      self._check_blacklist(entry.blacklist)

      if method_name not in entry.methods:
        raise RPCMethodNotFound(self._service_name, method_name)

      method = getattr(entry.instance, method_name)
      return method

    # Check if service exists remotely
    if self._service_name in self._registry._remote:
      remote_entry = self._registry._remote[self._service_name]
      self._check_blacklist(remote_entry.blacklist)

      if method_name not in remote_entry.methods:
        raise RPCMethodNotFound(self._service_name, method_name)

      method_spec = remote_entry.methods[method_name]
      endpoint = method_spec.get("endpoint", "")

      http_method = method_spec.get("http_method", "POST")

      # Return an async callable that makes the HTTP request
      async def _remote_call(**kwargs: Any) -> Any:
        async with httpx.AsyncClient(timeout=30.0) as client:
          headers = {"X-RPC-Caller": self._caller}
          try:
            logger.info(f"RPC: DEBUG: calling {http_method} {endpoint} params={kwargs}")
            response = await client.request(http_method, endpoint, params=kwargs, headers=headers)
            response.raise_for_status()
            return response.json()
          except httpx.ConnectError as e:
            raise RPCServiceUnavailable(self._service_name, endpoint, detail="Connection failed") from e
          except httpx.HTTPStatusError as e:
            raise e

      return _remote_call

    # Service not in local or cached remote - try on-demand Redis discovery
    service_name = self._service_name
    caller = self._caller
    registry = self._registry

    async def _lazy_remote_call(**kwargs: Any) -> Any:
      found = await registry.discover_single_service(service_name)
      if not found:
        raise RPCServiceNotFound(service_name)

      remote_entry = registry._remote[service_name]
      if caller in remote_entry.blacklist:
        raise RPCAccessDenied(caller, service_name)

      if method_name not in remote_entry.methods:
        raise RPCMethodNotFound(service_name, method_name)

      method_spec = remote_entry.methods[method_name]
      endpoint = method_spec.get("endpoint", "")
      http_method = method_spec.get("http_method", "POST")

      async with httpx.AsyncClient(timeout=30.0) as client:
        headers = {"X-RPC-Caller": caller}
        try:
          logger.info(f"RPC: calling {http_method} {endpoint} params={kwargs}")
          response = await client.request(http_method, endpoint, params=kwargs, headers=headers)
          response.raise_for_status()
          return response.json()
        except httpx.ConnectError as e:
          raise RPCServiceUnavailable(service_name, endpoint, detail="Connection failed") from e
        except httpx.HTTPStatusError as e:
          raise e

    return _lazy_remote_call

  def _check_blacklist(self, blacklist: list[str]) -> None:
    """Raise RPCAccessDenied if caller is blacklisted."""
    if self._caller in blacklist:
      raise RPCAccessDenied(self._caller, self._service_name)


class RemoteServiceDescriptor:
  """Descriptor for class-level remote service declaration."""

  def __init__(self, service_name: str):
    self._service_name = service_name

  def __get__(self, instance: Any, owner: Any) -> Any:
    if instance is None:
      return self

    # Get caller identity from the instance (injected by Manager)
    caller = getattr(instance, "_service_name", "unknown")

    # Import here to avoid circular import
    from .client import rpc

    # Use bracket access to handle hyphens in service names
    return rpc(caller)[self._service_name]


# ── Microservice-specific Proxy Classes ──


_HTTP_VERBS = frozenset({"get", "post", "put", "delete", "patch"})


def _resolve_method_convention(method_name: str, service_name: str, base_url: str) -> tuple[str, str]:
  """
  Derive (http_method, full_endpoint_url) from a method name using the naming convention.

  Convention (matches Manager route registration):
    "get"                -> GET  {base_url}/api/{service_name}
    "post"               -> POST {base_url}/api/{service_name}
    "get_example"        -> GET  {base_url}/api/{service_name}/example
    "post_order_payment" -> POST {base_url}/api/{service_name}/order_payment
  """
  if method_name in _HTTP_VERBS:
    return method_name.upper(), f"{base_url}/api/{service_name}"

  for verb in _HTTP_VERBS:
    prefix = f"{verb}_"
    if method_name.startswith(prefix):
      sub_path = method_name[len(prefix) :]
      return verb.upper(), f"{base_url}/api/{service_name}/{sub_path}"

  raise RPCMethodNotFound(service_name, method_name)


class MicroserviceProxy:
  """
  Proxy representing a remote repo, bound to a caller identity.

  Attribute access returns a MicroserviceServiceProxy for the named service.
  Example: self.billing.invoice -> MicroserviceServiceProxy("invoice", ...)
  """

  __slots__ = ("_host_url", "_api_key", "_timeout", "_caller")

  def __init__(self, host_url: str, api_key: str, timeout: float, caller: str):
    self._host_url = host_url
    self._api_key = api_key
    self._timeout = timeout
    self._caller = caller

  def __getattr__(self, service_name: str) -> "MicroserviceServiceProxy":
    if service_name.startswith("_"):
      raise AttributeError(service_name)
    return MicroserviceServiceProxy(
      service_name=service_name,
      host_url=self._host_url,
      api_key=self._api_key,
      timeout=self._timeout,
      caller=self._caller,
    )

  def __getitem__(self, service_name: str) -> "MicroserviceServiceProxy":
    """Bracket access for service names with hyphens."""
    return MicroserviceServiceProxy(
      service_name=service_name,
      host_url=self._host_url,
      api_key=self._api_key,
      timeout=self._timeout,
      caller=self._caller,
    )


class MicroserviceServiceProxy:
  """
  Proxy for a specific service on a remote repo.

  Method calls are dispatched via convention-based URL construction.
  """

  __slots__ = ("_service_name", "_host_url", "_api_key", "_timeout", "_caller")

  def __init__(self, service_name: str, host_url: str, api_key: str, timeout: float, caller: str):
    self._service_name = service_name
    self._host_url = host_url
    self._api_key = api_key
    self._timeout = timeout
    self._caller = caller

  def __getattr__(self, method_name: str) -> Any:
    if method_name.startswith("_"):
      raise AttributeError(method_name)

    http_method, endpoint = _resolve_method_convention(method_name, self._service_name, self._host_url)

    api_key = self._api_key
    timeout = self._timeout
    caller = self._caller
    service_name = self._service_name

    async def _call(**kwargs: Any) -> Any:
      async with httpx.AsyncClient(timeout=timeout) as client:
        headers: dict[str, str] = {"X-RPC-Caller": caller}
        if api_key:
          headers["X-API-Key"] = api_key
        try:
          logger.info(f"RPC: config-based call {http_method} {endpoint} params={kwargs}")
          response = await client.request(http_method, endpoint, params=kwargs, headers=headers)
          response.raise_for_status()
          return response.json()
        except httpx.ConnectError as e:
          raise RPCServiceUnavailable(service_name, endpoint, detail="Connection failed") from e
        except httpx.HTTPStatusError as e:
          raise e

    return _call
