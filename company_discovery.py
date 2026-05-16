"""
company_discovery.py — Automatic Greenhouse/Lever company discovery engine.

Discovers company slugs from 5 sources, filters for relevance using the
user's target_titles, and caches results in SQLite (refreshed weekly).

Sources:
  1. Greenhouse public company directory
  2. Lever public company directory  
  3. YC Work at a Startup company JSON
  4. GitHub community-maintained Greenhouse slug list
  5. RemoteOK live job listings (extract unique companies)
"""

import json
import logging
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup
from rapidfuzz import fuzz

from database import (
    upsert_company, update_company_relevance,
    get_companies_needing_relevance_check, get_relevant_companies,
)
from models import Company
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

CACHE_FILE = Path(__file__).parent / "discovered_companies.json"
CACHE_MAX_AGE_DAYS = 7
RELEVANCE_TITLE_THRESHOLD = 60   # rapidfuzz score (0-100)

# Discovery source URLs
GH_DIRECTORY = "https://boards.greenhouse.io/"
LEVER_DIRECTORY = "https://jobs.lever.co/"
YC_COMPANIES = "https://www.workatastartup.com/companies.json"
GH_COMMUNITY_LIST = "https://raw.githubusercontent.com/nicholasgasior/greenhouse-jobs/master/data/companies.json"
REMOTEOK_API = "https://remoteok.com/api"


class CompanyDiscovery(BaseScraper):
    """Discovers and caches company slugs for Greenhouse and Lever."""

    def __init__(self, target_titles: list[str]) -> None:
        """
        Args:
            target_titles: User's desired job titles (for relevance filtering).
        """
        super().__init__("CompanyDiscovery")
        self.target_titles = target_titles

    def scrape(self) -> list:
        """Not used — use run_discovery() instead."""
        return []

    def run_discovery(self) -> dict[str, list[str]]:
        """
        Run the full discovery pipeline:
          1. Collect slugs from all 5 sources (with weekly caching).
          2. Check relevance for unchecked / stale companies.
          3. Return relevant slugs grouped by ATS type.

        Returns:
            Dict with keys 'greenhouse' and 'lever', each a list of relevant slugs.
        """
        logger.info("Running company discovery …")
        all_companies = self._load_or_discover()

        # Persist all discovered companies into the DB
        for c in all_companies:
            upsert_company(c)

        # Check relevance for companies not checked in the past 7 days
        self._check_relevance_batch()

        gh = [c.slug for c in get_relevant_companies("greenhouse")]
        lv = [c.slug for c in get_relevant_companies("lever")]
        logger.info("Discovery complete: %d Greenhouse, %d Lever relevant companies.", len(gh), len(lv))
        return {"greenhouse": gh, "lever": lv} 

    # ─── Discovery sources ────────────────────────────────────────────────────

    def _load_or_discover(self) -> list[Company]:
        """
        Load companies from file cache if fresh, otherwise run all sources.

        Returns:
            Combined list of Company instances from all sources.
        """
        if self._cache_is_fresh():
            logger.info("Loading company list from cache (%s) …", CACHE_FILE)
            return self._load_cache()

        logger.info("Cache stale or missing — discovering companies from all sources …")
        companies: list[Company] = []
        companies.extend(self._from_greenhouse_directory())
        companies.extend(self._from_lever_directory())
        companies.extend(self._from_yc_companies())
        companies.extend(self._from_github_community_list())
        companies.extend(self._from_remoteok())

        # Deduplicate by (slug, ats_type)
        seen: set[tuple] = set()
        unique: list[Company] = []
        for c in companies:
            key = (c.slug, c.ats_type)
            if key not in seen:
                seen.add(key)
                unique.append(c)

        logger.info("Total unique companies discovered: %d", len(unique))
        self._save_cache(unique)
        return unique

    def _from_greenhouse_directory(self) -> list[Company]:
        """Scrape the Greenhouse public board directory for company slugs."""
        logger.info("Source 1: Greenhouse directory …")
        html = self.get_html(GH_DIRECTORY)
        if not html:
            return []
        companies = []
        try:
            soup = BeautifulSoup(html, "html.parser")
            for link in soup.find_all("a", href=True):
                href: str = link["href"]
                # Links look like /companyslug or https://boards.greenhouse.io/companyslug
                if href.startswith("/") and href.count("/") == 1:
                    slug = href.strip("/")
                    if slug and slug not in ("", "signin", "privacy", "terms"):
                        companies.append(Company(
                            slug=slug, ats_type="greenhouse",
                            name=link.get_text(strip=True)[:200],
                            source="gh_directory",
                        ))
        except Exception as exc:
            logger.warning("Error parsing Greenhouse directory: %s", exc)
        logger.info("Greenhouse directory: %d slugs.", len(companies))
        return companies

    def _from_lever_directory(self) -> list[Company]:
        """Scrape the Lever public board directory for company slugs."""
        logger.info("Source 2: Lever directory …")
        html = self.get_html(LEVER_DIRECTORY)
        if not html:
            return []
        companies = []
        try:
            soup = BeautifulSoup(html, "html.parser")
            for link in soup.find_all("a", href=True):
                href: str = link["href"]
                if "lever.co/" in href:
                    parts = href.rstrip("/").split("/")
                    if parts:
                        slug = parts[-1]
                        if slug and len(slug) > 1:
                            companies.append(Company(
                                slug=slug, ats_type="lever",
                                name=link.get_text(strip=True)[:200],
                                source="lever_directory",
                            ))
                elif href.startswith("/") and href.count("/") == 1:
                    slug = href.strip("/")
                    if slug:
                        companies.append(Company(
                            slug=slug, ats_type="lever",
                            name=link.get_text(strip=True)[:200],
                            source="lever_directory",
                        ))
        except Exception as exc:
            logger.warning("Error parsing Lever directory: %s", exc)
        logger.info("Lever directory: %d slugs.", len(companies))
        return companies

    def _from_yc_companies(self) -> list[Company]:
        """Fetch YC company list and map to Greenhouse/Lever slugs."""
        logger.info("Source 3: YC Work at a Startup …")
        data = self.get_json(YC_COMPANIES)
        if not data:
            return []
        companies = []
        items = data if isinstance(data, list) else data.get("companies", [])
        for item in items:
            if not isinstance(item, dict):
                continue
            name: str = item.get("name", "") or ""
            slug = _name_to_slug(name)
            if not slug:
                continue
            # Try to determine ATS from item data; default to greenhouse
            ats = "greenhouse"
            if "lever" in str(item.get("jobsUrl", "")).lower():
                ats = "lever"
            companies.append(Company(
                slug=slug, ats_type=ats,
                name=name, source="yc_companies",
            ))
        logger.info("YC companies: %d slugs.", len(companies))
        return companies

    def _from_github_community_list(self) -> list[Company]:
        """Fetch the community-maintained GitHub Greenhouse slug list."""
        logger.info("Source 4: GitHub community Greenhouse list …")
        data = self.get_json(GH_COMMUNITY_LIST)
        if not data:
            logger.info("GitHub community list unavailable (404 or network error).")
            return []
        companies = []
        items = data if isinstance(data, list) else data.get("companies", [])
        for item in items:
            if isinstance(item, str):
                companies.append(Company(
                    slug=item.strip(), ats_type="greenhouse", source="gh_community"
                ))
            elif isinstance(item, dict):
                slug = item.get("slug") or item.get("name") or ""
                if slug:
                    companies.append(Company(
                        slug=slug.strip(), ats_type="greenhouse",
                        name=item.get("name", ""),
                        source="gh_community",
                    ))
        logger.info("GitHub community list: %d slugs.", len(companies))
        return companies

    def _from_remoteok(self) -> list[Company]:
        """Extract unique company names from RemoteOK and map to slugs."""
        logger.info("Source 5: RemoteOK company extraction …")
        data = self.get_json(REMOTEOK_API)
        if not data or not isinstance(data, list):
            return []
        companies = []
        seen_slugs: set[str] = set()
        for item in data:
            if not isinstance(item, dict) or "legal" in item:
                continue
            name: str = item.get("company", "") or ""
            if not name:
                continue
            slug = _name_to_slug(name)
            if not slug or slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            companies.append(Company(
                slug=slug, ats_type="greenhouse",
                name=name, source="remoteok",
            ))
        logger.info("RemoteOK extraction: %d unique companies.", len(companies))
        return companies

    # ─── Relevance checking ───────────────────────────────────────────────────

    def _check_relevance_batch(self, limit: int = 100) -> None:
        """
        Check relevance for up to *limit* stale companies.

        A company is relevant if it has at least one open role whose title
        fuzzy-matches the user's target_titles.

        Args:
            limit: Max number of companies to check in this run.
        """
        stale = get_companies_needing_relevance_check(days=CACHE_MAX_AGE_DAYS)[:limit]
        if not stale:
            return

        logger.info("Checking relevance for %d companies …", len(stale))

        for i, company in enumerate(stale):
            self._check_single_company(company)
            # Polite delay every 10 requests
            if i > 0 and i % 10 == 0:
                time.sleep(0.5)

    def _check_single_company(self, company: Company) -> None:
        """
        Fetch the company's job list and determine if it has matching roles.

        Args:
            company: Company instance to check.
        """
        if company.ats_type == "greenhouse":
            url = f"https://boards.greenhouse.io/{company.slug}/jobs.json"
            data = self.get_json(url)
            if data is None:
                update_company_relevance(company.slug, 0, 0)
                return
            jobs = data.get("jobs", []) if isinstance(data, dict) else []
            titles = [j.get("title", "") for j in jobs if isinstance(j, dict)]

        elif company.ats_type == "lever":
            url = f"https://api.lever.co/v0/postings/{company.slug}?mode=json"
            data = self.get_json(url)
            if data is None:
                update_company_relevance(company.slug, 0, 0)
                return
            jobs = data if isinstance(data, list) else data.get("data", [])
            titles = [j.get("text", "") for j in jobs if isinstance(j, dict)]
        else:
            return

        if not self.target_titles:
            # No filter — everything is relevant
            update_company_relevance(company.slug, 1, len(titles))
            return

        relevant = any(
            fuzz.token_set_ratio(t.lower(), target.lower()) >= RELEVANCE_TITLE_THRESHOLD
            for t in titles
            for target in self.target_titles
        )
        update_company_relevance(company.slug, int(relevant), len(titles))

    # ─── Cache helpers ────────────────────────────────────────────────────────

    def _cache_is_fresh(self) -> bool:
        """Return True if the cache file exists and is less than 7 days old."""
        if not CACHE_FILE.exists():
            return False
        age = datetime.now() - datetime.fromtimestamp(CACHE_FILE.stat().st_mtime)
        return age < timedelta(days=CACHE_MAX_AGE_DAYS)

    def _load_cache(self) -> list[Company]:
        """Load Company list from the JSON cache file."""
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return [Company(**item) for item in data]
        except Exception as exc:
            logger.warning("Failed to load company cache: %s", exc)
            return []

    def _save_cache(self, companies: list[Company]) -> None:
        """Save Company list to the JSON cache file."""
        try:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump([c.to_dict() for c in companies], f, indent=2)
            logger.info("Saved %d companies to cache (%s).", len(companies), CACHE_FILE)
        except Exception as exc:
            logger.warning("Failed to save company cache: %s", exc)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _name_to_slug(name: str) -> str:
    """
    Convert a company name to a likely ATS slug.

    Example: "Stripe Inc." → "stripe"

    Args:
        name: Raw company name string.

    Returns:
        Lowercase, hyphenated, stripped slug.
    """
    import re
    slug = name.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"\s+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    # Remove common suffixes
    for suffix in ("-inc", "-llc", "-ltd", "-corp", "-co", "-technologies", "-tech"):
        if slug.endswith(suffix):
            slug = slug[: -len(suffix)]
    return slug[:60]
