"""
Base class for webhook receiver services.

Handles raw body extraction, signature verification, event type
extraction, and dispatch to user-defined handler methods. The user
implements verify(), get_event_type(), and the individual event handlers.

No built-in idempotency — the user handles dedup themselves.

Usage::

    from .webhook import BaseWebhook
    from .acquire import Acquire

    class StripeWebhookService(BaseWebhook):
        events = {
            "invoice.paid": "handle_invoice_paid",
            "customer.created": "handle_customer_created",
        }

        def __init__(self, acquire: Acquire):
            super().__init__(acquire)

        def verify(self, headers: dict, raw_body: bytes) -> bool:
            secret = self.acquire.settings.stripe_webhook_secret
            signature = headers.get("stripe-signature", "")
            # ... verify HMAC ...
            return True

        def get_event_type(self, headers: dict, payload: dict) -> str:
            return payload.get("type", "unknown")

        async def handle_invoice_paid(self, payload: dict, headers: dict):
            return {"status": "processed"}

        async def handle_customer_created(self, payload: dict, headers: dict):
            return {"status": "processed"}
"""

from fastapi import Request
from fastapi.responses import JSONResponse

from singularity.common.logger import log as logger
from .acquire import Acquire


class BaseWebhook:
    """
    Base class for webhook receiver services.

    Subclass this, define an ``events`` dict mapping event type strings
    to handler method names, and override ``verify()`` and ``get_event_type()``.

    The Manager auto-registers the ``post`` method as a POST endpoint.
    Handler methods receive ``(payload: dict, headers: dict)`` and return
    a JSON-serializable dict or a ``JSONResponse``.
    """

    rpc_exposed = False
    events: dict[str, str] = {}

    def __init__(self, acquire: Acquire):
        self.acquire = acquire

    async def post(self, request: Request) -> JSONResponse:
        """
        Webhook entry point. Registered by Manager as POST.

        Flow: raw body → verify → parse JSON → extract event → dispatch handler.
        """
        headers = dict(request.headers)
        raw_body = await request.body()

        # Signature verification
        if not self.verify(headers, raw_body):
            logger.warning(f"Webhook verification failed for {self.__class__.__name__}")
            return JSONResponse(status_code=401, content={"error": "Verification failed"})

        # Parse JSON
        try:
            payload = await request.json()
        except Exception:
            logger.warning(f"Webhook JSON parse failed for {self.__class__.__name__}")
            return JSONResponse(status_code=400, content={"error": "Invalid JSON payload"})

        # Extract event type
        event_type = self.get_event_type(headers, payload)

        # Look up handler
        handler_name = self.events.get(event_type)
        if handler_name is None:
            return await self.on_unhandled_event(event_type, payload, headers)

        handler = getattr(self, handler_name, None)
        if handler is None:
            logger.error(f"Webhook {self.__class__.__name__}: event '{event_type}' maps to '{handler_name}' but method does not exist")
            return JSONResponse(status_code=500, content={"error": "Handler misconfigured"})

        # Call handler with error boundary
        try:
            result = await handler(payload, headers)
            if isinstance(result, JSONResponse):
                return result
            return JSONResponse(status_code=200, content=result)
        except Exception:
            logger.exception(f"Webhook handler {self.__class__.__name__}.{handler_name} raised an exception for event '{event_type}'")
            return JSONResponse(status_code=500, content={"error": "Internal handler error"})

    def verify(self, headers: dict, raw_body: bytes) -> bool:
        """
        Verify the webhook signature/authenticity.

        Override this to implement platform-specific verification
        (e.g. HMAC-SHA256 for Stripe, SHA-1 for GitHub).

        Returns True by default (pass-through for development).
        """
        return True

    def get_event_type(self, headers: dict, payload: dict) -> str:
        """
        Extract the event type string from the webhook.

        Override this to implement platform-specific extraction.
        Common patterns:

        - Stripe: ``payload["type"]``
        - GitHub: ``headers["x-github-event"]``
        - Slack:  ``payload["event"]["type"]``

        Returns ``payload.get("type", "unknown")`` by default.
        """
        return payload.get("type", "unknown")

    async def on_unhandled_event(
        self,
        event_type: str,
        payload: dict,
        headers: dict,
    ) -> JSONResponse:
        """
        Called when an event type has no mapping in ``self.events``.

        Default: log and return 200 (acknowledge but ignore).
        Override for custom behaviour (e.g. store for replay, return 400).
        """
        logger.info(f"Webhook {self.__class__.__name__}: unhandled event '{event_type}'")
        return JSONResponse(status_code=200, content={"status": "ignored", "event": event_type})
