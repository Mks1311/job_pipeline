"""
scrapers/lever.py — Lever ATS scraper.

Fetches job listings from https://api.lever.co/v0/postings/{slug}?mode=json
descriptionPlain provides clean text for embedding, no HTML parsing needed.
"""

import logging
from datetime import datetime, timezone

from database import make_job_id
from models import Job
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

LIST_URL = "https://api.lever.co/v0/postings/{slug}?mode=json"


class LeverScraper(BaseScraper):
    """Scrapes job listings for a list of Lever company slugs."""

    def __init__(self, slugs: list[str]) -> None:
        """
        Args:
            slugs: List of Lever company slugs to scrape.
        """
        super().__init__("Lever")
        self.slugs = slugs

    def scrape(self) -> list[Job]:
        """
        Scrape all configured Lever companies.

        Returns:
            List of Job instances.
        """
        all_jobs: list[Job] = []

        for slug in self.slugs:
            url = LIST_URL.format(slug=slug)
            self.logger.info("Fetching Lever [%s] …", slug)

            data = self.get_json(url)
            if data is None:
                self.logger.warning(
                    "[Lever] Slug '%s' returned no data (404?) "
                    "— consider removing it from config.yaml", slug
                )
                continue

            # Lever may return a list directly or {"data": [...]}
            if isinstance(data, dict):
                raw_jobs = data.get("data", []) or []
            elif isinstance(data, list):
                raw_jobs = data
            else:
                raw_jobs = []

            slug_jobs = [self._parse_job(raw, slug) for raw in raw_jobs]
            self.logger.info("Lever [%s]: %d jobs found.", slug, len(slug_jobs))
            all_jobs.extend(slug_jobs)

        self.logger.info("Lever scrape complete: %d total jobs.", len(all_jobs))
        return all_jobs

    # ─── Private helpers ──────────────────────────────────────────────────────

    def _parse_job(self, raw: dict, company: str) -> Job:
        """Map a raw Lever posting dict to a Job dataclass."""
        raw_id = raw.get("id", "")
        title = raw.get("text", "")

        categories: dict = raw.get("categories", {}) or {}
        location = categories.get("location", "") or raw.get("workplaceType", "")
        team = categories.get("team", "") or categories.get("department", "")
        commitment = categories.get("commitment", "")
        department = team or commitment

        apply_url = raw.get("hostedUrl", "") or f"https://jobs.lever.co/{company}/{raw_id}"

        # createdAt is Unix timestamp in milliseconds
        created_ms: int = raw.get("createdAt", 0) or 0
        if created_ms:
            posted_at = datetime.fromtimestamp(created_ms / 1000, tz=timezone.utc).isoformat()
        else:
            posted_at = datetime.now(timezone.utc).isoformat()

        # Lever provides descriptionPlain — clean text, use directly
        description = raw.get("descriptionPlain", "") or raw.get("description", "") or ""
        # Also append any list sections (requirements, etc.)
        for section in raw.get("lists", []) or []:
            section_text = section.get("content", "") or ""
            if section_text:
                description += f"\n{section_text}"

        return Job(
            id=make_job_id("lever", raw_id),
            source="lever",
            company=company,
            title=title,
            location=str(location),
            department=str(department),
            description=description.strip()[:4000],
            apply_url=apply_url,
            posted_at=posted_at,
        )
