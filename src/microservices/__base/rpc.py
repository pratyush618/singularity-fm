"""
Microservice RPC module.

Provides convention-based URL resolution and proxy classes for
calling services on remote deployments via HTTP.
"""

from typing import Any

import httpx

from common.logger import log as logger
from services.__base.rpc import RPCMethodNotFound, RPCServiceUnavailable


# ── Convention-based URL Helper ────────────────────────────────────────

_HTTP_VERBS = frozenset({"get", "post", "put", "delete", "patch"})


def _resolve_method_convention(method_name: str, service_name: str, base_url: str) -> tuple[str, str]:
  """
  Derive (http_method, full_endpoint_url) from a method name using the naming convention.

  Convention (matches Manager route registration):
    "get"                → GET  {base_url}/api/{service_name}
    "post"               → POST {base_url}/api/{service_name}
    "get_example"        → GET  {base_url}/api/{service_name}/example
    "post_order_payment" → POST {base_url}/api/{service_name}/order_payment
  """
  if method_name in _HTTP_VERBS:
    return method_name.upper(), f"{base_url}/api/{service_name}"

  for verb in _HTTP_VERBS:
    prefix = f"{verb}_"
    if method_name.startswith(prefix):
      sub_path = method_name[len(prefix):]
      return verb.upper(), f"{base_url}/api/{service_name}/{sub_path}"

  raise RPCMethodNotFound(service_name, method_name)


# ── Proxy Classes ──────────────────────────────────────────────────────


class MicroserviceProxy:
  """
  Proxy representing a remote repo, bound to a caller identity.

  Attribute access returns a ServiceProxy for the named service.
  Example: self.billing.invoice → ServiceProxy("invoice", ...)
  """

  __slots__ = ("_host_url", "_api_key", "_timeout", "_caller")

  def __init__(self, host_url: str, api_key: str, timeout: float, caller: str):
    self._host_url = host_url
    self._api_key = api_key
    self._timeout = timeout
    self._caller = caller

  def __getattr__(self, service_name: str) -> "ServiceProxy":
    if service_name.startswith("_"):
      raise AttributeError(service_name)
    return ServiceProxy(
      service_name=service_name,
      host_url=self._host_url,
      api_key=self._api_key,
      timeout=self._timeout,
      caller=self._caller,
    )

  def __getitem__(self, service_name: str) -> "ServiceProxy":
    """Bracket access for service names with hyphens."""
    return ServiceProxy(
      service_name=service_name,
      host_url=self._host_url,
      api_key=self._api_key,
      timeout=self._timeout,
      caller=self._caller,
    )


class ServiceProxy:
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
