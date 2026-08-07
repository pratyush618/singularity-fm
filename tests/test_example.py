"""
Example tests demonstrating the testing harness.

Uses inline service classes so the examples work standalone
without requiring specific services to exist in src/services/.
"""

from singularity.testing import ServiceTestClient, TestAcquire


# ── Inline test services ──


class SimpleService:
    """A minimal service with acquire."""

    def __init__(self, acquire):
        self.acquire = acquire

    async def get(self):
        return {"status": "ok"}

    async def post(self, data: dict):
        return {"status": "created", "data": data}

    async def delete(self):
        return {"status": "deleted"}


class ServiceWithRPC:
    """A service that calls another via RPC."""

    def __init__(self, acquire):
        self.acquire = acquire

    async def post(self, data: dict):
        account = await self.billing.get_account(user_id=data.get("user_id"))
        return {"status": "created", "data": data, "account": account}


class NoAcquireService:
    """A service that doesn't use acquire."""

    async def get(self):
        return {"status": "ok"}


# ── Simple service tests ──


async def test_simple_get():
    """Test a basic get() call."""
    client = ServiceTestClient(SimpleService)
    result = await client.get()
    assert result["status"] == "ok"


async def test_simple_post():
    """Test a basic post() call."""
    client = ServiceTestClient(SimpleService)
    result = await client.post({"name": "test"})
    assert result["status"] == "created"
    assert result["data"]["name"] == "test"


async def test_delete():
    """Test a basic delete() call."""
    client = ServiceTestClient(SimpleService)
    result = await client.delete()
    assert result["status"] == "deleted"


async def test_no_acquire_service():
    """Test a service that doesn't accept acquire."""
    client = ServiceTestClient(NoAcquireService)
    result = await client.get()
    assert result["status"] == "ok"


# ── RPC mock tests ──


async def test_rpc_mock():
    """Test that RPC calls are intercepted and return mock responses."""
    client = ServiceTestClient(
        ServiceWithRPC,
        rpc={
            "billing": {"get_account": {"account_id": "abc123", "balance": 100}},
        },
    )

    result = await client.post({"user_id": "user1"})
    assert result["status"] == "created"
    assert result["account"]["account_id"] == "abc123"


async def test_rpc_call_recording():
    """Test that RPC calls are recorded for assertion."""
    client = ServiceTestClient(
        ServiceWithRPC,
        rpc={
            "billing": {"get_account": {"account_id": "abc123"}},
        },
    )

    await client.post({"user_id": "user1"})

    calls = client.rpc_mocks["billing"].calls
    assert len(calls) == 1
    assert calls[0]["method"] == "get_account"
    assert calls[0]["kwargs"]["user_id"] == "user1"


# ── Custom settings test ──


async def test_custom_settings():
    """Test that custom settings are accessible via acquire.settings."""
    client = ServiceTestClient(
        SimpleService,
        settings={
            "environment": "test",
            "api_key": "test_key_123",
        },
    )

    assert client.acquire.settings.environment == "test"
    assert client.acquire.settings.api_key == "test_key_123"


async def test_custom_acquire():
    """Test providing a pre-built TestAcquire."""
    acquire = TestAcquire(settings={"debug": True})
    client = ServiceTestClient(SimpleService, acquire=acquire)

    assert client.acquire is acquire
    assert client.acquire.settings.debug is True


# ── Webhook tests ──


async def test_webhook_event():
    """Test webhook event dispatch."""
    from singularity.core.webhook import BaseWebhook

    class TestWebhook(BaseWebhook):
        events = {"order.created": "handle_order_created"}

        async def handle_order_created(self, payload, headers):
            return {"status": "processed", "order": payload.get("data")}

    client = ServiceTestClient(TestWebhook)
    response = await client.webhook(
        payload={"type": "order.created", "data": {"id": "ord_1"}},
    )
    assert response.status_code == 200


async def test_webhook_unhandled_event():
    """Test webhook with unhandled event type."""
    from singularity.core.webhook import BaseWebhook

    class TestWebhook(BaseWebhook):
        events = {}

    client = ServiceTestClient(TestWebhook)
    response = await client.webhook(payload={"type": "unknown.event"})
    assert response.status_code == 200


async def test_webhook_verification_failure():
    """Test webhook with failed verification."""
    from singularity.core.webhook import BaseWebhook

    class TestWebhook(BaseWebhook):
        events = {"test": "handle_test"}

        def verify(self, headers, raw_body):
            return False

    client = ServiceTestClient(TestWebhook)
    response = await client.webhook(payload={"type": "test"})
    assert response.status_code == 401


# ── call() helper test ──


async def test_call_by_name():
    """Test calling a method by name using call()."""
    client = ServiceTestClient(SimpleService)
    result = await client.call("get")
    assert result["status"] == "ok"
