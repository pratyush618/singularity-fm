"""
Mock proxies for RPC and Microservice descriptors.

These replace class-level descriptors on service instances via the
non-data descriptor override pattern (setting on instance.__dict__
shadows the class attribute).
"""

import asyncio
from typing import Any


class MockRPCService:
  """
  Mock for rpc.remote() descriptors.

  Records all calls and returns preset responses.

  Usage::

      mock = MockRPCService({"get_balance": {"balance": 100}})
      result = await mock.get_balance(user_id="abc")
      # result == {"balance": 100}
      # mock.calls == [{"method": "get_balance", "args": (), "kwargs": {"user_id": "abc"}}]
  """

  def __init__(self, responses: dict[str, Any] | None = None):
    self._responses = responses or {}
    self.calls: list[dict] = []

  def __getattr__(self, method_name: str):
    if method_name.startswith("_"):
      raise AttributeError(method_name)

    async def _mock_call(*args: Any, **kwargs: Any) -> Any:
      self.calls.append({"method": method_name, "args": args, "kwargs": kwargs})
      response = self._responses.get(method_name)
      if callable(response):
        if asyncio.iscoroutinefunction(response):
          return await response(*args, **kwargs)
        return response(*args, **kwargs)
      return response

    return _mock_call


class MockMicroservice:
  """
  Mock for Microservice descriptors.

  Supports both single-service and multi-service modes:

  Single-service (direct method calls)::

      mock = MockMicroservice({"create_invoice": {"id": "inv_1"}})
      result = await mock.create_invoice(amount=100)

  Multi-service (chained access)::

      mock = MockMicroservice({
          "invoice": {"create": {"id": "inv_1"}},
          "customer": {"get": {"name": "John"}},
      })
      result = await mock.invoice.create(amount=100)
  """

  def __init__(self, responses: dict[str, Any] | None = None):
    self._responses = responses or {}
    self.calls: list[dict] = []

  def __getattr__(self, name: str) -> Any:
    if name.startswith("_"):
      raise AttributeError(name)

    value = self._responses.get(name)

    # If the value is a dict, treat as sub-service (multi-service mode)
    if isinstance(value, dict):
      sub = MockRPCService(value)
      # Share the call log
      original_getattr = sub.__getattr__

      def _tracking_getattr(method_name: str):
        call_fn = original_getattr(method_name)

        async def _tracked(*args: Any, **kwargs: Any) -> Any:
          self.calls.append({
            "service": name,
            "method": method_name,
            "args": args,
            "kwargs": kwargs,
          })
          return await call_fn(*args, **kwargs)

        return _tracked

      sub.__getattr__ = _tracking_getattr  # type: ignore[method-assign]
      return sub

    # Single-service mode: treat as direct method call
    async def _mock_call(*args: Any, **kwargs: Any) -> Any:
      self.calls.append({"method": name, "args": args, "kwargs": kwargs})
      if callable(value):
        if asyncio.iscoroutinefunction(value):
          return await value(*args, **kwargs)
        return value(*args, **kwargs)
      return value

    return _mock_call
