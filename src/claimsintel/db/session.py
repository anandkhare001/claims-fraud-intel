"""Engine and session factory."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from claimsintel.db.models import CORE, TRUTH
from claimsintel.settings import get_settings


def make_engine(url: str) -> Engine:
    """Create an engine. SQLite (used in unit tests) has no schemas, so the
    ``core`` and ``truth`` schema names are mapped away there."""
    if url.startswith("sqlite"):
        # In-memory SQLite: share one connection so every session sees the same data.
        in_memory = url.rstrip("/").endswith(("sqlite://", ":memory:", "pysqlite:"))
        extra = {"poolclass": StaticPool} if in_memory else {}
        engine = create_engine(url, future=True, connect_args={"check_same_thread": False}, **extra)
        return engine.execution_options(schema_translate_map={CORE: None, TRUTH: None})
    return create_engine(url, future=True, pool_pre_ping=True)


@lru_cache
def get_engine() -> Engine:
    return make_engine(get_settings().database_url)


def get_session() -> Iterator[Session]:
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    with factory() as session:
        yield session
