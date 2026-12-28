"""PostgreSQL connection pool. All rows are returned as dictionaries."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from pgvector.psycopg import register_vector
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import get_settings

Conn = Connection[dict[str, Any]]
_pool: ConnectionPool[Conn] | None = None


def pool() -> ConnectionPool[Conn]:
    global _pool
    if _pool is None:
        s = get_settings()
        _pool = ConnectionPool(
            s.database_url,
            min_size=1,
            max_size=s.db_pool_max,
            timeout=10,
            kwargs={"row_factory": dict_row, "options": "-c statement_timeout=30000"},
            configure=register_vector,
            open=True,
        )
    return _pool


@contextmanager
def connect() -> Iterator[Conn]:
    """One transaction: commits on success, rolls back on error."""
    with pool().connection() as conn:
        yield conn


def close() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
