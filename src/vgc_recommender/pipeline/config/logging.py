"""Unified logging setup — adaptive format based on environment.

Local development: human-readable output.
Production: structured JSON for log aggregators.

Usage:
    from pipeline.config.logging import get_logger
    logger = get_logger(__name__)
    logger.info("scrape_started pokemon_count=%d", 100)
"""

import logging
import os
import sys


def setup_logging() -> None:
    """Configure root logger based on ENVIRONMENT env var."""
    env = os.getenv("ENVIRONMENT", "local")
    log_level = os.getenv("LOG_LEVEL", "INFO")

    if env == "production":
        fmt = (
            '{"ts":"%(asctime)s","level":"%(levelname)s",'
            '"logger":"%(name)s","msg":"%(message)s"}'
        )
    else:
        fmt = "%(asctime)s | %(name)-30s | %(levelname)-7s | %(message)s"

    datefmt = "%H:%M:%S" if env != "production" else None

    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format=fmt,
        datefmt=datefmt,
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )


def get_logger(name: str) -> logging.Logger:
    """Get a named logger. Calls setup_logging() on first use."""
    setup_logging()
    return logging.getLogger(name)
