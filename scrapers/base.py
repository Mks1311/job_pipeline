"""
scrapers/base.py — Base class for all scrapers.

Provides:
  - Exponential backoff with random jitter (max 3 retries)
  - Consistent User-Agent header
  - 15-second request timeout
  - Graceful 404 / timeout handling
  - JSON and HTML fetch helpers
  - Abstract scrape() method that subclasses implement
"""

import abc
import logging
import random
import time
from typing import Optional, Union

import httpx

logger = logging.getLogger(__name__)

# Browser-like User-Agent avoids most bot-detection rejections
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = 15.0      # seconds
MAX_RETRIES = 3
BASE_DELAY = 1.0            # seconds; doubles each retry
JITTER_MAX = 0.5            # seconds; random offset added to each delay


class BaseScraper(abc.ABC):
    """
    Abstract base class that every scraper must extend.

    Subclasses must implement the scrape() method which returns a list[Job].
    All HTTP traffic should go through get_json() or get_html() so that
    retry/backoff behaviour is consistent across all scrapers.
    """

    def __init__(self, name: str) -> None:
        """
        Initialise the scraper with a display name for logging.

        Args:
            name: Human-readable scraper name (e.g. 'Greenhouse').
        """
        self.name = name
        self.logger = logging.getLogger(f"scrapers.{name.lower()}")
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=DEFAULT_TIMEOUT,
            follow_redirects=True,
        )

    def __del__(self) -> None:
        """Close the underlying httpx client when the scraper is garbage-collected."""
        try:
            self._client.close()
        except Exception:
            pass

    # ─── HTTP helpers ─────────────────────────────────────────────────────────

    def get_json(self, url: str) -> Optional[Union[dict, list]]:
        """
        GET *url* and return parsed JSON, with retry on transient errors.

        Args:
            url: Full URL to fetch.

        Returns:
            Parsed JSON (dict or list), or None on permanent failure.
        """
        raw = self._fetch(url, accept="application/json")
        if raw is None:
            return None
        try:
            return raw.json()
        except Exception as exc:
            self.logger.warning("JSON decode error for %s: %s", url, exc)
            return None

    def get_html(self, url: str) -> Optional[str]:
        """
        GET *url* and return the response body as text, with retry.

        Args:
            url: Full URL to fetch.

        Returns:
            Response text, or None on permanent failure.
        """
        raw = self._fetch(url, accept="text/html")
        return raw.text if raw is not None else None

    def _fetch(self, url: str, accept: str = "*/*") -> Optional[httpx.Response]:
        """
        Internal fetch with exponential backoff + random jitter.

        Args:
            url:    Target URL.
            accept: Value for the Accept header.

        Returns:
            httpx.Response on success, None on permanent failure.
        """
        delay = BASE_DELAY
        headers = {"Accept": accept}

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = self._client.get(url, headers=headers)

                if resp.status_code == 200:
                    return resp

                if resp.status_code == 404:
                    self.logger.warning("404 Not Found: %s — skipping.", url)
                    return None  # permanent; don't retry

                if resp.status_code in (429, 500, 502, 503, 504):
                    jitter = random.uniform(0, JITTER_MAX)
                    wait = delay + jitter
                    self.logger.warning(
                        "HTTP %d for %s (attempt %d/%d) — retrying in %.1fs …",
                        resp.status_code, url, attempt, MAX_RETRIES, wait,
                    )
                    time.sleep(wait)
                    delay *= 2
                    continue

                self.logger.warning(
                    "Unexpected HTTP %d for %s — skipping.", resp.status_code, url
                )
                return None

            except httpx.TimeoutException:
                jitter = random.uniform(0, JITTER_MAX)
                wait = delay + jitter
                self.logger.warning(
                    "Timeout fetching %s (attempt %d/%d) — retrying in %.1fs …",
                    url, attempt, MAX_RETRIES, wait,
                )
                time.sleep(wait)
                delay *= 2

            except httpx.RequestError as exc:
                self.logger.warning(
                    "Request error for %s (attempt %d/%d): %s",
                    url, attempt, MAX_RETRIES, exc,
                )
                time.sleep(delay + random.uniform(0, JITTER_MAX))
                delay *= 2

        self.logger.error("Giving up on %s after %d attempts.", url, MAX_RETRIES)
        return None

    # ─── Abstract interface ───────────────────────────────────────────────────

    @abc.abstractmethod
    def scrape(self) -> list:
        """
        Run the scraper and return a list of Job instances.

        Returns:
            List of Job dataclass instances (may be empty).
        """
        ...
