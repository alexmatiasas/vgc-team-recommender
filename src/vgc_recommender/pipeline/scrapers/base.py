"""Base scraper utilities — retry logic, rate limiting, error hierarchy.

All scrapers inherit from BaseScraper which provides:
- Exponential backoff retry on transient errors
- Configurable rate limiting between requests
- Structured error hierarchy
"""

import random
import time
from collections.abc import Callable
from typing import Any

import requests

from vgc_recommender.pipeline.config.logging import get_logger

logger = get_logger(__name__)


# ── Error Hierarchy ────────────────────────────────────────────────────


class ScraperError(Exception):
    """Base exception for all scraper errors."""


class RateLimitError(ScraperError):
    """Raised when the API returns 429 Too Many Requests."""


class APIError(ScraperError):
    """Raised for non-2xx responses (non-retryable)."""


class DataExtractionError(ScraperError):
    """Raised when API response structure is unexpected."""


# ── Retry Decorator ────────────────────────────────────────────────────


def retry(
    max_attempts: int = 3,
    backoff_base: float = 2.0,
    retryable_exceptions: tuple[type[Exception], ...] = (
        requests.ConnectionError,
        RateLimitError,
    ),
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator that retries a function with exponential backoff.

    Args:
        max_attempts: Maximum number of attempts (including first).
        backoff_base: Base multiplier for backoff (actual = base * 2^attempt).
        retryable_exceptions: Tuple of exceptions that trigger a retry.
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exc: Exception | None = None
            for attempt in range(max_attempts):
                try:
                    return func(*args, **kwargs)
                except retryable_exceptions as exc:
                    last_exc = exc
                    if attempt < max_attempts - 1:
                        wait = backoff_base * (2**attempt) + random.uniform(0, 1)
                        logger.warning(
                            "retry func=%s attempt=%d/%d wait=%.2fs error=%s",
                            func.__name__,
                            attempt + 1,
                            max_attempts,
                            round(wait, 2),
                            str(exc),
                        )
                        time.sleep(wait)
            raise ScraperError(f"Failed after {max_attempts} attempts") from last_exc

        return wrapper

    return decorator


# ── Rate Limiter ───────────────────────────────────────────────────────


class RateLimiter:
    """Simple token-bucket-style rate limiter using time.sleep."""

    def __init__(self, delay: float = 0.5) -> None:
        self.delay = delay
        self._last_call: float = 0.0

    def wait(self) -> None:
        """Sleep if needed to respect the rate limit."""
        now = time.monotonic()
        elapsed = now - self._last_call
        if elapsed < self.delay:
            time.sleep(self.delay - elapsed)
        self._last_call = time.monotonic()


# ── HTTP Client ────────────────────────────────────────────────────────


def fetch_json(
    url: str,
    *,
    timeout: int = 30,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fetch JSON from a URL with standard error handling.

    Raises:
        RateLimitError: On HTTP 429.
        APIError: On other non-2xx responses.
    """
    resp = requests.get(url, timeout=timeout, headers=headers)
    if resp.status_code == 429:
        raise RateLimitError(f"Rate limited: {resp.status_code}")
    if not resp.ok:
        raise APIError(f"HTTP {resp.status_code}: {url}")
    return resp.json()
