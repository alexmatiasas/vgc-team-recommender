"""Database connection manager — PostgreSQL via psycopg2.

Usage:
    from pipeline.utils.db import get_connection, query_df

    # Direct query as list of dicts
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")

    # Query directly to pandas DataFrame (auto-converts Decimal to float)
    df = query_df("SELECT * FROM gold_composite_score")
"""

from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal

import pandas as pd
import psycopg2
from psycopg2.extras import RealDictCursor

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.config.settings import settings

logger = get_logger(__name__)


@contextmanager  # type: ignore[type-var]
def get_connection() -> psycopg2.extensions.connection:  # type: ignore[type-var]
    """Context manager that yields a connection and handles commit/rollback."""
    conn = psycopg2.connect(settings.database_url, cursor_factory=RealDictCursor)
    try:
        yield conn  # type: ignore
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
        logger.debug("db_connection_closed")


def execute_query(
    sql: str,
    params: tuple[object, ...] | None = None,  # type: ignore[type-var]
) -> list[dict[str, object]]:  # type: ignore[type-var]
    """Execute a SELECT query and return results as list of dicts."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()  # type: ignore[return-value]


def execute_write(sql: str, params: tuple[object, ...] | None = None) -> int:
    """Execute an INSERT/UPDATE/DELETE and return affected row count."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.rowcount


def query_df(
    sql: str,
    params: tuple[object, ...] | None = None,  # type: ignore[type-var]
) -> pd.DataFrame:
    """Execute a SELECT query and return results as a pandas DataFrame.

    Automatically converts Decimal columns to float64 (psycopg2 returns
    Decimal for PostgreSQL NUMERIC, which pandas treats as object dtype).
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    df = pd.DataFrame(rows)

    # Convert Decimal columns to float
    for col in df.columns:
        if df[col].dtype == object and len(df) > 0:
            non_null = df[col].dropna()
            first_valid = non_null.iloc[0] if not non_null.empty else None
            if isinstance(first_valid, Decimal):
                df[col] = df[col].apply(
                    lambda x: float(x) if isinstance(x, Decimal) else x
                )

    return df
