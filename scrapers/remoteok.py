"""
scrapers/remoteok.py — RemoteOK API scraper.

Endpoint: https://remoteok.com/api
Returns JSON array. First element is a metadata object (skipped).
Requires a realistic User-Agent to avoid 403 responses.
"""

import logging
from datetime import datetime, timezone

from database import make_job_id
from models import Job
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

API_URL = "https://remoteok.com/api"


class RemoteOKScraper(BaseScraper):
    """Scrapes open remote jobs from remoteok.com public API."""

    def __init__(self) -> None:
        super().__init__("RemoteOK")

    def scrape(self) -> list[Job]:
        """
        Fetch the RemoteOK API and return all job listings.

        Returns:
            List of Job instances.
        """
        self.logger.info("Fetching RemoteOK API …")
        data = self.get_json(API_URL)

        if data is None:
            self.logger.warning("RemoteOK returned no data.")
            return []

        if not isinstance(data, list):
            self.logger.warning("Unexpected RemoteOK response type: %s", type(data))
            return []

        jobs: list[Job] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            # First element is a legal/metadata notice object with a 'legal' key
            if "legal" in item:
                continue
            job = self._parse_job(item)
            if job:
                jobs.append(job)

        self.logger.info("RemoteOK scrape complete: %d jobs.", len(jobs))
        return jobs

    # ─── Private helpers ──────────────────────────────────────────────────────

    def _parse_job(self, raw: dict) -> Job:
        """
        Map a raw RemoteOK job dict to a Job dataclass.

        Args:
            raw: Single job dict from the RemoteOK API array.

        Returns:
            Populated Job dataclass.
        """
        raw_id = str(raw.get("id", raw.get("slug", "")))
        company = raw.get("company", "")
        title = raw.get("position", "")
        location = raw.get("location", "Remote")
        apply_url = raw.get("url", "") or raw.get("apply_url", "")

        # Tags become part of the description for better keyword matching
        tags: list[str] = raw.get("tags", []) or []
        tag_str = ", ".join(tags) if tags else ""
        description = raw.get("description", "") or ""
        if tag_str:
            description = f"Skills: {tag_str}\n\n{description}"

        # date field is ISO string or Unix timestamp
        date_raw = raw.get("date", "")
        if isinstance(date_raw, (int, float)) and date_raw > 0:
            posted_at = datetime.fromtimestamp(date_raw, tz=timezone.utc).isoformat()
        elif isinstance(date_raw, str) and date_raw:
            posted_at = date_raw
        else:
            posted_at = datetime.now(timezone.utc).isoformat()

        return Job(
            id=make_job_id("remoteok", raw_id),
            source="remoteok",
            company=company,
            title=title,
            location=location,
            department="",
            description=description.strip()[:4000],
            apply_url=apply_url,
            posted_at=posted_at,
        )
