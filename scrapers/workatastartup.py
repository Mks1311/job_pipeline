"""
scrapers/workatastartup.py — YC Work at a Startup (WaaS) scraper.

Scrapes job listings directly from https://www.workatastartup.com/jobs
using BeautifulSoup. Does NOT use companies.json (broken endpoint).

If this breaks, check the URL structure at workatastartup.com —
YC occasionally changes their layout.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from bs4 import BeautifulSoup

from database import make_job_id
from models import Job
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

# Primary: jobs listing page
JOBS_URL = "https://www.workatastartup.com/jobs"
# Fallback: more scraping-friendly layout with query params
JOBS_URL_FALLBACK = (
    "https://www.workatastartup.com/jobs"
    "?demographic=any&hasEquity=any&hasSalary=any"
    "&jobType=any&layout=list-compact&remote=any&sortBy=date"
)


class WorkAtAStartupScraper(BaseScraper):
    """
    Scrapes job listings from YC's Work at a Startup board.

    Note: WaaS is a React SPA. This scraper attempts to parse the
    server-rendered HTML. If the page requires full JS rendering,
    it falls back to the list-compact layout URL which is more
    scraping-friendly. Degrades gracefully to empty list.
    """

    def __init__(self) -> None:
        super().__init__("WorkAtAStartup")

    def scrape(self) -> list[Job]:
        """
        Fetch YC WaaS jobs by scraping the jobs listing page.

        Returns:
            List of Job instances, or empty list if the site is unreachable.
        """
        self.logger.info("Fetching Work at a Startup (YC) jobs page ...")

        # Try primary URL first
        jobs = self._scrape_jobs_page(JOBS_URL)
        if jobs:
            return jobs

        # Fallback to list-compact layout
        self.logger.info("Primary URL returned no jobs, trying fallback layout ...")
        jobs = self._scrape_jobs_page(JOBS_URL_FALLBACK)
        if jobs:
            return jobs

        self.logger.warning(
            "WaaS scraper could not extract jobs. "
            "If this breaks, check the URL structure at workatastartup.com "
            "-- YC occasionally changes their layout."
        )
        return []

    def _scrape_jobs_page(self, url: str) -> list[Job]:
        """
        Scrape jobs from a WaaS URL.

        Args:
            url: The WaaS jobs page URL to scrape.

        Returns:
            List of Job instances.
        """
        html = self.get_html(url)
        if not html:
            return []

        soup = BeautifulSoup(html, "html.parser")
        jobs: list[Job] = []

        # Strategy 1: Look for job card elements
        for card in soup.select("[class*='job']"):
            job = self._parse_card(card)
            if job:
                jobs.append(job)

        # Strategy 2: fallback — find <a> tags linking to /jobs/
        if not jobs:
            seen_urls: set[str] = set()
            for link in soup.find_all("a", href=True):
                href: str = link["href"]
                if "/jobs/" not in href:
                    continue
                full_url = (
                    href if href.startswith("http")
                    else f"https://www.workatastartup.com{href}"
                )
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)

                # Try to extract info from parent elements
                parent = link.find_parent(["div", "li", "tr"])
                title = link.get_text(strip=True)[:300]
                company = ""
                location = ""

                if parent:
                    texts = [t.strip() for t in parent.stripped_strings]
                    if len(texts) >= 2:
                        title = texts[0][:300]
                        company = texts[1][:200]
                    if len(texts) >= 3:
                        location = texts[2][:200]

                if not title:
                    continue

                raw_id = href.rstrip("/").split("/")[-1]
                jobs.append(Job(
                    id=make_job_id("yc", raw_id),
                    source="yc",
                    company=company or "YC Company",
                    title=title,
                    location=location,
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

            raw_id = apply_url.rstrip("/").split("/")[-1]

            return Job(
                id=make_job_id("yc", raw_id),
                source="yc",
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
