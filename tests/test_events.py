"""Tests for the event bus."""

from unittest.mock import AsyncMock, MagicMock

from singularity.common.event_bus import EventBus
from singularity.core.hooks import _wrap_with_hooks


async def test_publish_dispatches_to_subscriber():
    """Published event reaches the subscriber handler."""
    bus = EventBus()
    received = []

    async def handler(data):
        received.append(data)

    bus.subscribe("orders.created", handler)
    await bus.publish("orders.created", {"id": 1})

    assert received == [{"id": 1}]


async def test_multiple_subscribers():
    """Multiple handlers on the same event all get called."""
    bus = EventBus()
    log = []

    async def handler_a(data):
        log.append("a")

    async def handler_b(data):
        log.append("b")

    bus.subscribe("users.created", handler_a)
    bus.subscribe("users.created", handler_b)
    await bus.publish("users.created", {})

    assert sorted(log) == ["a", "b"]


async def test_subscriber_error_does_not_crash_others():
    """A failing handler doesn't prevent other handlers from running."""
    bus = EventBus()
    log = []

    async def bad_handler(data):
        raise RuntimeError("boom")

    async def good_handler(data):
        log.append("ok")

    bus.subscribe("x.event", bad_handler)
    bus.subscribe("x.event", good_handler)
    await bus.publish("x.event", {})

    assert log == ["ok"]


async def test_publish_no_subscribers():
    """Publishing with no subscribers is a silent no-op."""
    bus = EventBus()
    await bus.publish("nobody.listening", {"data": 1})  # should not raise


async def test_sync_handler_works():
    """Sync handlers are called correctly."""
    bus = EventBus()
    received = []

    def handler(data):
        received.append(data)

    bus.subscribe("sync.event", handler)
    await bus.publish("sync.event", {"val": 42})

    assert received == [{"val": 42}]


async def test_service_events_publish_to_event_bus():
    """service_events hook publishes to the event bus."""
    mock_event_bus = AsyncMock()

    class EventService:
        service_events = ["created"]

        def __init__(self):
            self.acquire = MagicMock()
            self.acquire.event_bus = mock_event_bus
            self.acquire.ws_manager = None

        async def post(self, data: dict):
            return {"id": "new_1", "data": data}

    svc = EventService()
    svc._service_name = "items"
    original = svc.post
    wrapped = _wrap_with_hooks(svc, "post", original)
    await wrapped(data={"name": "test"})

    mock_event_bus.publish.assert_awaited_once()
    call_args = mock_event_bus.publish.call_args
    assert call_args[0][0] == "items.created"
    assert call_args[0][1]["data"]["id"] == "new_1"


async def test_subscribe_attribute_pattern():
    """Verify the subscribe dict pattern works with EventBus."""
    bus = EventBus()
    log = []

    class NotificationsService:
        subscribe = {
            "orders.created": "on_order_created",
        }

        async def on_order_created(self, event):
            log.append(event)

    svc = NotificationsService()

    # Simulate what Manager does: register handlers from subscribe dict
    for event_name, method_name in svc.subscribe.items():
        handler = getattr(svc, method_name)
        bus.subscribe(event_name, handler)

    await bus.publish("orders.created", {"order_id": 123})
    assert log == [{"order_id": 123}]
