"""
Fake Starlette Request builder for testing BaseWebhook services.
"""

import json as json_mod

from starlette.requests import Request


def build_webhook_request(
    payload: dict,
    headers: dict[str, str] | None = None,
) -> Request:
    """
    Build a fake Starlette Request for webhook testing.

    Creates a Request with the given JSON payload and headers,
    suitable for passing to BaseWebhook.post(request).

    Usage::

        request = build_webhook_request(
            payload={"type": "invoice.paid", "data": {"amount": 100}},
            headers={"stripe-signature": "whsec_..."},
        )
        response = await webhook_service.post(request)
    """
    body = json_mod.dumps(payload).encode("utf-8")
    headers = dict(headers) if headers else {}
    headers.setdefault("content-type", "application/json")

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/",
        "query_string": b"",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    }

    async def receive():
        return {"type": "http.request", "body": body}

    return Request(scope, receive)
