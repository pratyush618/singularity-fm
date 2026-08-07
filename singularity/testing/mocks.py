"""
Mock proxies for RPC and Microservice descriptors.

These replace class-level descriptors on service instances via the
non-data descriptor override pattern (setting on instance.__dict__
shadows the class attribute).
"""

import inspect
from typing import Any


async def _resolve(response: Any, args: tuple, kwargs: dict) -> Any:
    """Return a preset response, calling it first if it is a function."""
    if not callable(response):
        return response
    if inspect.iscoroutinefunction(response):
        return await response(*args, **kwargs)
    return response(*args, **kwargs)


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
            return await _resolve(self._responses.get(method_name), args, kwargs)

        return _mock_call


class _MockMicroserviceNode:
    """
    A dict response is ambiguous: it can be a sub-service's methods or a payload.

    This node resolves that by supporting both — call it to get the payload
    (single-service mode), or access an attribute to pick a method
    (multi-service mode).
    """

    def __init__(self, name: str, responses: dict[str, Any], calls: list[dict]):
        self._name = name
        self._responses = responses
        self._calls = calls

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Single-service mode: ``await mock.create_invoice(amount=100)``."""
        self._calls.append({"method": self._name, "args": args, "kwargs": kwargs})
        return self._responses

    def __getattr__(self, method_name: str):
        """Multi-service mode: ``await mock.invoice.create(amount=100)``."""
        if method_name.startswith("_"):
            raise AttributeError(method_name)

        async def _mock_call(*args: Any, **kwargs: Any) -> Any:
            self._calls.append({"service": self._name, "method": method_name, "args": args, "kwargs": kwargs})
            return await _resolve(self._responses.get(method_name), args, kwargs)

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

    Either way, every call lands in ``mock.calls``.
    """

    def __init__(self, responses: dict[str, Any] | None = None):
        self._responses = responses or {}
        self.calls: list[dict] = []

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        value = self._responses.get(name)

        # A dict is ambiguous — the node handles both readings.
        if isinstance(value, dict):
            return _MockMicroserviceNode(name, value, self.calls)

        async def _mock_call(*args: Any, **kwargs: Any) -> Any:
            self.calls.append({"method": name, "args": args, "kwargs": kwargs})
            return await _resolve(value, args, kwargs)

        return _mock_call
