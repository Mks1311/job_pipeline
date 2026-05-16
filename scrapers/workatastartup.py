"""
scrapers/workatastartup.py — YC Work at a Startup (WaaS) scraper.

WaaS is a React SPA. This scraper tries the internal REST endpoints
that the site uses. Falls back gracefully if the API shape changes.
Rate-limit: add delays between requests to avoid being blocked.
"""

import logging
import time
from datetime import datetime, timezone
from typing import Optional

from database import make_job_id
from models import Job
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

# WaaS internal API used by the frontend
JOBS_API = "https://www.workatastartup.com/jobs?&jobType=any&remote=any&limit=100"
# Backup: company list JSON
COMPANIES_API = "https://www.workatastartup.com/companies?batch=all"


class WorkAtAStartupScraper(BaseScraper):
    """
    Scrapes job listings from YC's Work at a Startup board.

    Note: WaaS is a React SPA. This scraper uses the site's internal
    API endpoints. If those endpoints change, it degrades gracefully to
    an empty result rather than crashing the pipeline.
    """

    def __init__(self) -> None:
        super().__init__("WorkAtAStartup")

    def scrape(self) -> list[Job]:
        """
        Fetch YC WaaS jobs via the internal API.

        Returns:
            List of Job instances, or empty list if the site is unreachable.
        """
        self.logger.info("Fetching Work at a Startup (YC) …")

        jobs = self._try_jobs_api()
        if jobs:
            return jobs

        self.logger.warning(
            "WaaS jobs API did not return usable data. "
            "This source may need updating if the site changed."
        )
        return []

    # ─── Private helpers ──────────────────────────────────────────────────────

    def _try_jobs_api(self) -> list[Job]:
        """
        Attempt to scrape jobs from the WaaS jobs endpoint.

        Returns:
            List of Job instances.
        """
        from bs4 import BeautifulSoup

        html = self.get_html(JOBS_API)
        if not html:
            return []

        soup = BeautifulSoup(html, "html.parser")
        jobs: list[Job] = []

        # WaaS renders job cards with a specific structure.
        # Try to find job cards by common class names.
        for card in soup.select("[class*='job']"):
            job = self._parse_card(card)
            if job:
                jobs.append(job)

        # Fallback: look for any <a> tags with /jobs/ in href
        if not jobs:
            seen_urls: set[str] = set()
            for link in soup.find_all("a", href=True):
                href: str = link["href"]
                if "/jobs/" in href:
                    full_url = (
                        href if href.startswith("http")
                        else f"https://www.workatastartup.com{href}"
                    )
                    if full_url in seen_urls:
                        continue
                    seen_urls.add(full_url)
                    title = link.get_text(strip=True)[:300]
                    if not title:
                        continue
                    raw_id = href.split("/")[-1]
                    jobs.append(Job(
                        id=make_job_id("waaas", raw_id),
                        source="waaas",
                        company="YC Company",
                        title=title,
                        location="",
                        department="",
                        description="",
                        apply_url=full_url,
                        posted_at=datetime.now(timezone.utc).isoformat(),
                    ))

        self.logger.info("WaaS: %d jobs found.", len(jobs))
        return jobs

    def _parse_card(self, card) -> Optional[Job]:
        """
        Extract job fields from a BeautifulSoup element.

        Args:
            card: BeautifulSoup Tag representing a job card.

        Returns:
            Job instance, or None if required fields are missing.
        """
        try:
            # Extract text elements from the card
            texts = [t.strip() for t in card.stripped_strings if t.strip()]
            if len(texts) < 2:
                return None

            title = texts[0][:300]
            company = texts[1][:200] if len(texts) > 1 else "YC Company"
            location = texts[2][:200] if len(texts) > 2 else ""

            link = card.find("a", href=True)
            if link:
                href = link["href"]
                apply_url = (
                    href if href.startswith("http")
                    else f"https://www.workatastartup.com{href}"
                )
            else:
                return None

            raw_id = apply_url.split("/")[-1]

            return Job(
                id=make_job_id("waaas", raw_id),
                source="waaas",
                company=company,
                title=title,
                location=location,
                department="",
                description=" ".join(texts[3:])[:2000] if len(texts) > 3 else "",
                apply_url=apply_url,
                posted_at=datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            self.logger.debug("Failed to parse WaaS card: %s", exc)
            return None
