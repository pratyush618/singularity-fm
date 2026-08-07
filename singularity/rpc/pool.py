"""
Loop-bound pool for async resources.

HTTP clients and Redis connections bind to the event loop that created them, so
a naive cache works in a server (one long-lived loop) but breaks under
pytest-asyncio (a fresh loop per test). This keeps one resource per
``(event loop, key)`` instead.
"""

import asyncio
from typing import Callable, Generic, Hashable, Optional, Protocol, TypeVar

from singularity.common.logger import log as logger


class AsyncClosable(Protocol):
    """Anything that releases its resources via ``await x.aclose()``."""

    async def aclose(self) -> None: ...


T = TypeVar("T", bound=AsyncClosable)


class LoopBoundPool(Generic[T]):
    """Cache of async resources, partitioned by the event loop that created them."""

    __slots__ = ("_factory", "_entries", "_label")

    def __init__(self, factory: Callable[[Hashable], T], label: str = "resource"):
        self._factory = factory
        self._label = label
        self._entries: dict[tuple[int, Hashable], tuple[asyncio.AbstractEventLoop, T]] = {}

    def get(self, key: Hashable = None) -> T:
        """Return the resource for ``key`` on the running loop, creating it if needed.

        No lock needed: the factory is synchronous, so no other task can interleave
        between the cache miss and the write.
        """
        loop = asyncio.get_running_loop()
        self._discard_dead_loops()

        slot = (id(loop), key)
        cached = self._entries.get(slot)
        if cached is not None:
            return cached[1]

        resource = self._factory(key)
        self._entries[slot] = (loop, resource)
        return resource

    def _discard_dead_loops(self) -> None:
        """Drop entries whose loop has closed — their sockets died with it."""
        dead = [slot for slot, (loop, _) in self._entries.items() if loop.is_closed()]
        for slot in dead:
            del self._entries[slot]

    async def aclose(self) -> None:
        """Close every resource belonging to the running loop and forget the rest."""
        current: Optional[asyncio.AbstractEventLoop]
        try:
            current = asyncio.get_running_loop()
        except RuntimeError:
            current = None

        entries, self._entries = self._entries, {}
        for loop, resource in entries.values():
            if loop.is_closed() or loop is not current:
                continue
            try:
                await resource.aclose()
            except Exception as e:
                logger.warning(f"Failed to close pooled {self._label}: {e}")
