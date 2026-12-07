"""SQLAlchemy sessions for the pilot Postgres. Queries stay parameterized."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Connection, Engine, create_engine

from app.settings import get_settings


@lru_cache
def get_engine(database_url: str) -> Engine:
    """One pool per URL. The URL is not logged."""
    # pool_pre_ping זורק חיבור שמת אחרי שהקונטיינר עלה מחדש
    return create_engine(database_url, pool_pre_ping=True)


@contextmanager
def connection(database_url: str | None = None) -> Iterator[Connection]:
    """Borrow a connection and commit when the block finishes cleanly."""
    # בלי כתובת מפורשת משתמשים ב-DATABASE_URL מההגדרות
    url = database_url if database_url is not None else get_settings().database_url
    engine = get_engine(url)
    with engine.begin() as conn:
        yield conn
