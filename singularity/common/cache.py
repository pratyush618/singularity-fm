"""Module for caching frequently accessed data."""

import contextlib
import json
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

# Try importing redis, but define dummy for typing if missing (though it should be present)
try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None  # type: ignore


# --- LEGACY SYNC CACHE (For acquire.py compatibility) ---
class Cache:
    """Simple in-memory cache with TTL (Legacy Sync)."""

    def __init__(self):
        self._cache: Dict[str, Dict[str, Any]] = {}

    def get(self, key: str) -> Optional[Any]:
        """Get value from cache if not expired."""
        if key in self._cache:
            item = self._cache[key]
            if datetime.now() < item["expires_at"]:
                return item["value"]
            del self._cache[key]
        return None

    def set(self, key: str, value: Any, ttl_seconds: int = 300):
        """Set value in cache with TTL."""
        self._cache[key] = {"value": value, "expires_at": datetime.now() + timedelta(seconds=ttl_seconds)}

    def delete(self, key: str):
        """Delete value from cache."""
        if key in self._cache:
            del self._cache[key]


# --- NEW ASYNC CACHE ARCHITECTURE ---
class CacheInterface(ABC):
    """Abstract base class for async cache implementations."""

    @abstractmethod
    async def get(self, key: str) -> Optional[Any]:
        """Get value from cache."""
        pass

    @abstractmethod
    async def set(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        """Set value in cache."""
        pass

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete value from cache."""
        pass


class InMemoryAsyncCache(CacheInterface):
    """Async wrapper for in-memory cache."""

    def __init__(self):
        self._cache: Dict[str, Dict[str, Any]] = {}

    async def get(self, key: str) -> Optional[Any]:
        if key in self._cache:
            item = self._cache[key]
            if datetime.now() < item["expires_at"]:
                return item["value"]
            del self._cache[key]
        return None

    async def set(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        self._cache[key] = {"value": value, "expires_at": datetime.now() + timedelta(seconds=ttl_seconds)}

    async def delete(self, key: str) -> None:
        if key in self._cache:
            del self._cache[key]


class RedisCache(CacheInterface):
    """Redis-backed cache implementation."""

    def __init__(self, url: str):
        self.redis = aioredis.from_url(url, decode_responses=False)

    async def get(self, key: str) -> Optional[Any]:
        try:
            value = await self.redis.get(key)
            if value:
                return json.loads(value)
            return None
        except Exception:
            # Fallback or log error? For cache, often better to return None on error to degrade gracefully
            return None

    async def set(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        try:
            json_value = json.dumps(value)
            await self.redis.set(key, json_value, ex=ttl_seconds)
        except Exception:
            pass

    async def delete(self, key: str) -> None:
        with contextlib.suppress(Exception):
            await self.redis.delete(key)


def get_cache_instance(broker_url: str | None = None) -> CacheInterface:
    """Factory to get appropriate cache instance."""
    if broker_url is None:
        from singularity.config import get_settings

        broker_url = get_settings().celery_broker_url
    if broker_url and (broker_url.startswith("redis://") or broker_url.startswith("rediss://")):
        return RedisCache(broker_url)
    return InMemoryAsyncCache()


_deps_cache: CacheInterface | None = None


def get_deps_cache() -> CacheInterface:
    """Get the global async cache instance (lazy)."""
    global _deps_cache
    if _deps_cache is None:
        _deps_cache = get_cache_instance()
    return _deps_cache


# Backward compat
deps_cache = None  # Consumers should use get_deps_cache() instead
