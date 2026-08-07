"""
Microservice base class for declaring remote repo dependencies.

Class-based interface for calling services on remote deployments, with per-repo
URL, API key, and timeout.

Unlike :mod:`singularity.rpc`, which discovers peers running *this* codebase via
Redis, ``Microservice`` targets a codebase you do not control: there is no shared
registry, so endpoints come from the URL convention and connection details are
declared up front.

Usage:
    # Multi-service repo (no service_name → repo proxy, then pick service)
    class BillingMS(Microservice):
        host_url = settings.billing_host_url
        api_key = settings.billing_api_key

    class UserService:
        billing = BillingMS()
        async def get(self):
            result = await self.billing.invoice.post_order_payment(order_id=123)

    # Single-service shortcut (service_name set → direct service proxy)
    class TestMS(Microservice):
        host_url = settings.service_test_base_url
        service_name = "test"

    class ExampleService:
        test = TestMS()
        async def get(self):
            result = await self.test.get()  # calls GET /api/test
"""

from typing import Any, Union

from singularity.rpc.proxy import MicroserviceProxy, MicroserviceServiceProxy


class Microservice:
    """
    Base class for remote microservice dependencies.

    Subclass this and set class attributes for connection details.
    Acts as a descriptor — when accessed on a service instance,
    returns a proxy bound to the caller identity.

    Attributes:
      host_url: Base URL of the remote repo (e.g., "http://localhost:8001").
      api_key: API key sent as X-API-Key header (optional).
      timeout: Request timeout in seconds (default: 30).
      prefix: API prefix mounted on the remote repo (default: "/api").
      service_name: If set, binds directly to this service (skips repo proxy).
    """

    host_url: str = ""
    api_key: str = ""
    timeout: float = 30.0
    prefix: str = "/api"
    service_name: str = ""

    def __get__(self, instance: Any, owner: Any) -> Union["Microservice", MicroserviceProxy, MicroserviceServiceProxy]:
        if instance is None:
            return self

        caller = getattr(instance, "_service_name", "unknown")

        if self.service_name:
            return MicroserviceServiceProxy(
                service_name=self.service_name,
                host_url=self.host_url,
                api_key=self.api_key,
                timeout=self.timeout,
                caller=caller,
                prefix=self.prefix,
            )

        return MicroserviceProxy(
            host_url=self.host_url,
            api_key=self.api_key,
            timeout=self.timeout,
            caller=caller,
            prefix=self.prefix,
        )
