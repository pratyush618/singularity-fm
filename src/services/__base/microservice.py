"""
Microservice base class for declaring remote repo dependencies.

Provides a clean, class-based interface for calling services on remote
deployments with per-repo URL, API key, and timeout configuration.

Usage:
    # Define a microservice interface (one per remote repo)
    class BillingMS(Microservice):
        host_url = settings.billing_host_url
        api_key = settings.billing_api_key

    # Use in a service
    class UserService:
        billing = BillingMS()

        async def get(self):
            result = await self.billing.invoice.post_order_payment(order_id=123)
            return result
"""

from typing import Any

import httpx

from common.logger import log as logger
from .rpc import RPCServiceUnavailable, _resolve_method_convention


class Microservice:
  """
  Base class for remote microservice dependencies.

  Subclass this and set class attributes for connection details.
  Acts as a descriptor — when accessed on a service instance,
  returns a MicroserviceProxy bound to the caller identity.

  Attributes:
    host_url: Base URL of the remote repo (e.g., "http://localhost:8001").
    api_key: API key sent as X-API-Key header (optional).
    timeout: Request timeout in seconds (default: 30).
  """

  host_url: str = ""
  api_key: str = ""
  timeout: float = 30.0

  def __get__(self, instance: Any, owner: Any) -> Any:
    if instance is None:
      return self
    caller = getattr(instance, "_service_name", "unknown")
    return _MicroserviceProxy(
      host_url=self.host_url,
      api_key=self.api_key,
      timeout=self.timeout,
      caller=caller,
    )


class _MicroserviceProxy:
  """
  Proxy representing a remote repo, bound to a caller identity.

  Attribute access returns a _ConfigServiceProxy for the named service.
  Example: self.billing.invoice → _ConfigServiceProxy("invoice", ...)
  """

  __slots__ = ("_host_url", "_api_key", "_timeout", "_caller")

  def __init__(self, host_url: str, api_key: str, timeout: float, caller: str):
    self._host_url = host_url
    self._api_key = api_key
    self._timeout = timeout
    self._caller = caller

  def __getattr__(self, service_name: str) -> "_ConfigServiceProxy":
    if service_name.startswith("_"):
      raise AttributeError(service_name)
    return _ConfigServiceProxy(
      service_name=service_name,
      host_url=self._host_url,
      api_key=self._api_key,
      timeout=self._timeout,
      caller=self._caller,
    )

  def __getitem__(self, service_name: str) -> "_ConfigServiceProxy":
    """Bracket access for service names with hyphens."""
    return _ConfigServiceProxy(
      service_name=service_name,
      host_url=self._host_url,
      api_key=self._api_key,
      timeout=self._timeout,
      caller=self._caller,
    )


class _ConfigServiceProxy:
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
