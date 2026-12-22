"""Database wiring.

Production and normal local installs use AsyncSession + aiosqlite/asyncpg.
A sync-backed compatibility session is enabled only when aiosqlite is absent,
so this source bundle remains testable in restricted/offline build sandboxes.
"""
from __future__ import annotations
from typing import AsyncGenerator, Generator, Any
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import settings
from app.models import Base

sync_url = settings.sync_database_url
if settings.async_database_url.startswith('postgresql+asyncpg://') and sync_url.startswith('sqlite'):
    sync_url = settings.async_database_url.replace('postgresql+asyncpg://', 'postgresql+psycopg://')
sync_engine = create_engine(sync_url, future=True, pool_pre_ping=True, connect_args={'check_same_thread': False} if sync_url.startswith('sqlite') else {})
SyncSessionLocal = sessionmaker(bind=sync_engine, autoflush=False, expire_on_commit=False, class_=Session)

try:
    import aiosqlite  # noqa: F401
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
    async_engine = create_async_engine(settings.async_database_url, future=True, pool_pre_ping=True)
    AsyncSessionLocal = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)
    ASYNC_DRIVER_AVAILABLE = True
except ImportError:
    async_engine = None
    AsyncSessionLocal = None
    ASYNC_DRIVER_AVAILABLE = False

class AsyncSessionCompat:
    """Async-shaped wrapper around sync SQLAlchemy for dependency-free smoke tests only."""
    def __init__(self, session: Session): self._session = session
    def add(self, obj): return self._session.add(obj)
    async def execute(self, *a, **kw): return self._session.execute(*a, **kw)
    async def scalars(self, *a, **kw): return self._session.scalars(*a, **kw)
    async def scalar(self, *a, **kw): return self._session.scalar(*a, **kw)
    async def get(self, *a, **kw): return self._session.get(*a, **kw)
    async def commit(self): return self._session.commit()
    async def rollback(self): return self._session.rollback()
    async def refresh(self, *a, **kw): return self._session.refresh(*a, **kw)
    async def delete(self, *a, **kw): return self._session.delete(*a, **kw)
    async def flush(self): return self._session.flush()
    async def close(self): return self._session.close()
    def __getattr__(self, name): return getattr(self._session, name)

async def get_db() -> AsyncGenerator[Any, None]:
    if ASYNC_DRIVER_AVAILABLE:
        async with AsyncSessionLocal() as session:
            yield session
    else:
        session = SyncSessionLocal()
        try:
            yield AsyncSessionCompat(session)
        finally:
            session.close()

def get_sync_db() -> Generator[Session, None, None]:
    db = SyncSessionLocal()
    try:
        yield db
    finally:
        db.close()

async def create_schema() -> None:
    if ASYNC_DRIVER_AVAILABLE:
        async with async_engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    else:
        Base.metadata.create_all(bind=sync_engine)
