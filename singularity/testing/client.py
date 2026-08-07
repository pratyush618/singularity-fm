"""
ServiceTestClient — the main testing utility for Singularity services.

Instantiates a service with a mock Acquire, shadows RPC and Microservice
descriptors on the instance, and provides call helpers.
"""

import inspect
from typing import Any

from .acquire import TestAcquire
from .mocks import MockMicroservice, MockRPCService
from .webhook import build_webhook_request


class ServiceTestClient:
    """
    Test client for unit-testing services in isolation.

    Handles the same setup that Manager does at runtime:
    1. Creates a TestAcquire (or uses the one you provide)
    2. Instantiates the service class with acquire (if it accepts it)
    3. Injects _service_name (for RPC caller identity)
    4. Shadows RPC descriptors with mocks (non-data descriptor override)
    5. Shadows Microservice descriptors with mocks

    Usage::

        client = ServiceTestClient(UsersService, rpc={
            "billing": {"get_balance": {"balance": 100}},
        })
        result = await client.get()
        assert result["status"] == "ok"
        assert client.rpc_mocks["billing"].calls[0]["method"] == "get_balance"
    """

    def __init__(
        self,
        service_class: type,
        *,
        settings: dict[str, Any] | None = None,
        rpc: dict[str, dict[str, Any]] | None = None,
        microservices: dict[str, dict[str, Any]] | None = None,
        acquire: TestAcquire | None = None,
        service_name: str = "test",
    ):
        # 1. Build or use provided TestAcquire
        self.acquire = acquire or TestAcquire(settings=settings)

        # 2. Instantiate service (same as Manager: check __init__ signature)
        init_params = inspect.signature(service_class).parameters
        if "acquire" in init_params:
            self.instance = service_class(acquire=self.acquire)
        else:
            self.instance = service_class()

        # 3. Inject _service_name (same as Manager)
        self.instance._service_name = service_name

        # 4. Shadow RPC descriptors on the instance
        self.rpc_mocks: dict[str, MockRPCService] = {}
        if rpc:
            for attr_name, responses in rpc.items():
                mock = MockRPCService(responses)
                self.rpc_mocks[attr_name] = mock
                setattr(self.instance, attr_name, mock)

        # 5. Shadow Microservice descriptors on the instance
        self.ms_mocks: dict[str, MockMicroservice] = {}
        if microservices:
            for attr_name, responses in microservices.items():
                ms_mock = MockMicroservice(responses)
                self.ms_mocks[attr_name] = ms_mock
                setattr(self.instance, attr_name, ms_mock)

    # ── Call helpers ──

    async def get(self, *args: Any, **kwargs: Any) -> Any:
        """Call the service's get() method."""
        return await self.instance.get(*args, **kwargs)

    async def post(self, *args: Any, **kwargs: Any) -> Any:
        """Call the service's post() method."""
        return await self.instance.post(*args, **kwargs)

    async def put(self, *args: Any, **kwargs: Any) -> Any:
        """Call the service's put() method."""
        return await self.instance.put(*args, **kwargs)

    async def delete(self, *args: Any, **kwargs: Any) -> Any:
        """Call the service's delete() method."""
        return await self.instance.delete(*args, **kwargs)

    async def patch(self, *args: Any, **kwargs: Any) -> Any:
        """Call the service's patch() method."""
        return await self.instance.patch(*args, **kwargs)

    async def call(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        """Call any method on the service by name."""
        method = getattr(self.instance, method_name)
        return await method(*args, **kwargs)

    async def webhook(self, payload: dict, headers: dict[str, str] | None = None) -> Any:
        """
        Call post() with a fake webhook Request.

        For services that inherit from BaseWebhook.
        """
        request = build_webhook_request(payload, headers)
        return await self.instance.post(request)
