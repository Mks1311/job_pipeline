"""
scrapers/greenhouse.py — Greenhouse ATS scraper.

Fetches job lists from https://boards.greenhouse.io/{slug}/jobs.json
and optionally fetches individual job pages to extract full descriptions.
"""

import hashlib
import logging
from datetime import datetime, timezone
from typing import Optional

from bs4 import BeautifulSoup

from database import make_job_id
from models import Job
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

LIST_URL = "https://boards.greenhouse.io/{slug}/jobs.json"
JOB_URL = "https://boards.greenhouse.io/{slug}/jobs/{job_id}"


class GreenhouseScraper(BaseScraper):
    """Scrapes job listings for a list of Greenhouse company slugs."""

    def __init__(self, slugs: list[str], fetch_descriptions: bool = True) -> None:
        """
        Args:
            slugs:              List of Greenhouse company slugs to scrape.
            fetch_descriptions: If True, fetches individual job pages for
                                full description text (better scoring).
        """
        super().__init__("Greenhouse")
        self.slugs = slugs
        self.fetch_descriptions = fetch_descriptions

    def scrape(self) -> list[Job]:
        """
        Scrape all configured Greenhouse companies.

        Returns:
            List of Job instances (all open positions across all slugs).
        """
        all_jobs: list[Job] = []

        for slug in self.slugs:
            url = LIST_URL.format(slug=slug)
            self.logger.info("Fetching Greenhouse [%s] …", slug)

            data = self.get_json(url)
            if data is None:
                self.logger.warning(
                    "[Greenhouse] Slug '%s' returned no data (404?) "
                    "— consider removing it from config.yaml", slug
                )
                continue

            raw_jobs: list[dict] = data.get("jobs", []) if isinstance(data, dict) else []
            slug_jobs: list[Job] = []

            for raw in raw_jobs:
                job = self._parse_job(raw, slug)
                if self.fetch_descriptions and not job.description:
                    job.description = self._fetch_description(slug, str(raw.get("id", "")))
                slug_jobs.append(job)

            self.logger.info("Greenhouse [%s]: %d jobs found.", slug, len(slug_jobs))
            all_jobs.extend(slug_jobs)

        self.logger.info("Greenhouse scrape complete: %d total jobs.", len(all_jobs))
        return all_jobs

    # ─── Private helpers ──────────────────────────────────────────────────────

    def _parse_job(self, raw: dict, company: str) -> Job:
        """Map a raw Greenhouse job dict to a Job dataclass."""
        raw_id = str(raw.get("id", ""))

        # Location — nested object or plain string
        loc_obj = raw.get("location", {})
        if isinstance(loc_obj, dict):
            location = loc_obj.get("name", "")
        else:
            location = str(loc_obj or "")

        departments = raw.get("departments", []) or []
        department = departments[0].get("name", "") if departments else ""

        apply_url = raw.get("absolute_url", "") or JOB_URL.format(slug=company, job_id=raw_id)

        posted_at = (
            raw.get("updated_at")
            or raw.get("created_at")
            or datetime.now(timezone.utc).isoformat()
        )

        description = raw.get("content", "") or ""

        return Job(
            id=make_job_id("greenhouse", raw_id),
            source="greenhouse",
            company=company,
            title=raw.get("title", ""),
            location=location,
            department=department,
            description=description,
            apply_url=apply_url,
            posted_at=str(posted_at),
        )

    def _fetch_description(self, slug: str, raw_id: str) -> str:
        """
        Fetch the individual job page and extract the description div.

        Args:
            slug:   Company slug.
            raw_id: Greenhouse numeric job ID.

        Returns:
            Plain text description, or empty string on failure.
        """
        if not raw_id:
            return ""
        url = JOB_URL.format(slug=slug, job_id=raw_id)
        html = self.get_html(url)
        if not html:
            return ""
        try:
            soup = BeautifulSoup(html, "html.parser")
            content_div = soup.find("div", id="content")
            if content_div:
                return content_div.get_text(separator=" ").strip()[:4000]
        except Exception as exc:
            self.logger.debug("Failed to parse description for %s/%s: %s", slug, raw_id, exc)
        return ""
