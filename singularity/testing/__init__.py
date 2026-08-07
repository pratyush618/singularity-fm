"""
Singularity testing harness.

Provides utilities for unit-testing services in isolation
without spinning up the full server.
"""

from .acquire import TestAcquire
from .client import ServiceTestClient
from .mocks import MockMicroservice, MockRPCService
from .webhook import build_webhook_request

__all__ = [
    "ServiceTestClient",
    "TestAcquire",
    "MockRPCService",
    "MockMicroservice",
    "build_webhook_request",
]
