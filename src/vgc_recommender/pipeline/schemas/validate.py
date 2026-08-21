"""Silver layer validation — reads from DB, validates with Pandera,
sends failures to quarantine_raw. Returns validation report."""

from __future__ import annotations

import contextlib
import json
import math
from datetime import date
from typing import Any

import pandas as pd  # type: ignore[reportMissingTypeStubs]
import pandera.pandas as pa  # type: ignore[reportMissingTypeStubs]
import psycopg2

from vgc_recommender.pipeline.config.logging import get_logger
from vgc_recommender.pipeline.schemas.dimensions import (
    DIMENSION_SCHEMAS,  # type: ignore[reportUnknownVariableType]
)

logger = get_logger(__name__)


def _read_table(conn: psycopg2.extensions.connection, table: str) -> pd.DataFrame:
    """Read a table using cursor, casting types for Pandera compatibility."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT * FROM {table}")
        col_names = [desc[0] for desc in cur.description]  # type: ignore
        rows = cur.fetchall()

    df: pd.DataFrame = pd.DataFrame(rows, columns=col_names)  # type: ignore

    # psycopg2 returns Decimal for NUMERIC — cast to float
    for col in df.columns:  # type: ignore
        if df[col].dtype == object:  # type: ignore
            with contextlib.suppress(ValueError, TypeError):
                df[col] = pd.to_numeric(df[col])  # type: ignore

    return df


def validate_dimensions(
    conn: psycopg2.extensions.connection,
) -> dict[str, dict[str, Any]]:
    """Validate all dimension tables against their Pandera schemas.

    Returns a report dict: {table_name: {passed: int, failed: int, errors: [...]}}
    """
    report: dict[str, dict[str, Any]] = {}

    for table_name, schema in DIMENSION_SCHEMAS.items():  # type: ignore[assignment]
        logger.info("validating_table table=%s", table_name)

        df = _read_table(conn, table_name)

        try:
            schema.validate(df, lazy=True)  # type: ignore[union-attr]
            report[table_name] = {"passed": len(df), "failed": 0, "errors": []}
            logger.info("validation_passed table=%s rows=%d", table_name, len(df))
        except pa.errors.SchemaErrors as exc:  # type: ignore[union-attr]
            failures = exc.failure_cases  # type: ignore
            n_failures = len(failures)  # type: ignore

            for _, row in failures.iterrows():  # type: ignore
                logger.warning(
                    "validation_failure table=%s column=%s check=%s "
                    "failed_value=%s index=%s",
                    table_name,
                    row.get("column", "N/A"),  # type: ignore
                    row.get("check", "N/A"),  # type: ignore
                    row.get("failure_case", "N/A"),  # type: ignore
                    row.get("index", "N/A"),  # type: ignore
                )

            _quarantine_rows(conn, table_name, df, failures)  # type: ignore

            report[table_name] = {
                "passed": len(df) - n_failures,
                "failed": n_failures,
                "errors": failures.to_dict("records"),  # type: ignore
            }
            logger.warning(
                "validation_failed table=%s failed_rows=%d",
                table_name,
                n_failures,
            )

    return report  # type: ignore


def _quarantine_rows(
    conn: psycopg2.extensions.connection,
    table_name: str,
    df: pd.DataFrame,
    failures: pd.DataFrame,
) -> None:
    """Insert failing rows into quarantine_raw."""

    failed_indices = set()  # type: ignore
    for _, row in failures.iterrows():
        idx = row.get("index")  # type: ignore
        if idx is not None and not (isinstance(idx, float) and math.isnan(idx)):
            failed_indices.add(int(idx))  # type: ignore

    if not failed_indices:
        return

    failing_df = df.iloc[list(failed_indices)]  # type: ignore

    with conn.cursor() as cur:
        for _, data_row in failing_df.iterrows():  # type: ignore
            row_dict = data_row.to_dict()  # type: ignore
            # Replace NaN with None for JSON serialization
            clean_dict = {  # type: ignore
                k: (None if isinstance(v, float) and math.isnan(v) else v)
                for k, v in row_dict.items()  # type: ignore
            }
            raw_payload = json.dumps(clean_dict, default=str)
            cur.execute(
                "INSERT INTO quarantine_raw "
                "(source, snapshot_date, raw_payload, validation_errors) "
                "VALUES (%s, %s, %s::jsonb, %s)",
                (
                    table_name,
                    date.today().isoformat(),
                    raw_payload,
                    [f"pandera_validation_failure_{table_name}"],
                ),
            )
    conn.commit()
