from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import AsyncAdaptedQueuePool, QueuePool

_async_engine = None
_async_session = None
_sync_engine = None
_sync_session = None


def get_async_engine():
    global _async_engine
    if _async_engine is None:
        from singularity.config import get_settings

        _async_engine = create_async_engine(
            get_settings().database_url,
            echo=False,
            poolclass=AsyncAdaptedQueuePool,
            pool_size=20,
            pool_timeout=3600,
            pool_pre_ping=True,
        )
    return _async_engine


def get_async_session():
    global _async_session
    if _async_session is None:
        _async_session = async_sessionmaker[AsyncSession](get_async_engine(), class_=AsyncSession, expire_on_commit=False)
    return _async_session


def get_sync_engine():
    global _sync_engine
    if _sync_engine is None:
        from singularity.config import get_settings

        sync_url = get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://")
        _sync_engine = create_engine(
            sync_url,
            echo=False,
            poolclass=QueuePool,
            pool_size=100,
            max_overflow=200,
            pool_timeout=30,
            pool_pre_ping=True,
        )
    return _sync_engine


def get_sync_session():
    global _sync_session
    if _sync_session is None:
        _sync_session = sessionmaker[Session](get_sync_engine(), class_=Session, expire_on_commit=False)
    return _sync_session


# Backward compat — lazy properties that resolve on first access
class _LazyProxy:
    def __init__(self, factory):
        self._factory = factory
        self._obj = None

    def __call__(self, *args, **kwargs):
        if self._obj is None:
            self._obj = self._factory()
        return self._obj(*args, **kwargs)

    def __getattr__(self, name):
        if self._obj is None:
            self._obj = self._factory()
        return getattr(self._obj, name)


async_session = _LazyProxy(get_async_session)
sync_session = _LazyProxy(get_sync_session)


async def get_db():
    session_factory = get_async_session()
    async with session_factory() as session:
        yield session
