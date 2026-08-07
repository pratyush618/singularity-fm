"""
Shared HTTP transport for remote calls.

Handles what every remote call site needs: pooled connections (one client per
timeout per loop), argument encoding that mirrors FastAPI's query/body split,
and mapping failures onto the RPC exception hierarchy so callers never catch
``httpx`` types.
"""

from typing import Any, Hashable, Optional

import httpx

from .exceptions import RPCRemoteError, RPCServiceUnavailable
from .pool import LoopBoundPool

# Values FastAPI resolves as query parameters. Everything else it treats as a
# body parameter, so that is where the split has to happen.
_SCALARS = (str, int, float, bool)

_LIMITS = httpx.Limits(max_connections=100, max_keepalive_connections=20)


def _new_client(timeout: Hashable) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=float(timeout), limits=_LIMITS)  # type: ignore[arg-type]


_clients: LoopBoundPool[httpx.AsyncClient] = LoopBoundPool(_new_client, label="http client")


async def close_clients() -> None:
    """Close every pooled HTTP client. Called by ``Manager.shutdown()``."""
    await _clients.aclose()


def _jsonable(value: Any) -> Any:
    """Convert Pydantic models to plain JSON-compatible data; pass everything else through."""
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


def encode_arguments(kwargs: dict[str, Any]) -> tuple[dict[str, Any], Any]:
    """
    Split arguments into ``(query_params, json_body)`` the way FastAPI reads them.

    * scalars become query parameters (``None`` is omitted)
    * one complex argument becomes the body verbatim — FastAPI unwraps a lone
      body parameter, so ``post(data: dict)`` wants the dict itself
    * two or more become a body keyed by parameter name
    """
    params: dict[str, Any] = {}
    complex_args: dict[str, Any] = {}

    for name, value in kwargs.items():
        if value is None:
            continue  # omit — the remote side falls back to its own default
        if isinstance(value, _SCALARS):
            params[name] = value
        else:
            complex_args[name] = _jsonable(value)

    if not complex_args:
        return params, None
    if len(complex_args) == 1:
        return params, next(iter(complex_args.values()))
    return params, complex_args


def _decode(response: httpx.Response) -> Any:
    """Decode a response body, tolerating empty and non-JSON payloads."""
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text


async def request(
    *,
    method: str,
    url: str,
    service: str,
    kwargs: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
) -> Any:
    """
    Perform a remote call and return the decoded result.

    Raises:
      RPCServiceUnavailable: the request never produced a response.
      RPCRemoteError: the remote service answered with a non-2xx status.
    """
    params, body = encode_arguments(kwargs)
    client = _clients.get(timeout)

    try:
        response = await client.request(method, url, params=params or None, json=body, headers=headers)
    except httpx.TimeoutException as e:
        raise RPCServiceUnavailable(service, url, detail=f"Timed out after {timeout}s") from e
    except httpx.TransportError as e:
        raise RPCServiceUnavailable(service, url, detail=str(e) or type(e).__name__) from e

    if response.is_error:
        raise RPCRemoteError(service, url, response.status_code, _decode(response))

    return _decode(response)


def build_headers(caller: str, api_key: Optional[str] = None) -> dict[str, str]:
    """Build the standard outbound RPC headers."""
    headers = {"X-RPC-Caller": caller}
    if api_key:
        headers["X-API-Key"] = api_key
    return headers
