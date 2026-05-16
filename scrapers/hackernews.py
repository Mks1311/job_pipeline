"""
scrapers/hackernews.py — Hacker News "Who's Hiring?" scraper.

Flow:
  1. Algolia HN API → find latest "Ask HN: Who is Hiring?" thread ID.
  2. Firebase HN REST API → fetch story to get top-level comment IDs.
  3. For each comment ID → fetch item, parse HTML text, extract URLs.
  4. Return each comment as a Job (company from first line, full text as description).
"""

import logging
import re
import time
from datetime import datetime, timezone
from typing import Optional

from bs4 import BeautifulSoup

from database import make_job_id
from models import Job
from scrapers.base import BaseScraper

logger = logging.getLogger(__name__)

ALGOLIA_URL = (
    "https://hn.algolia.com/api/v1/search"
    "?query=Ask+HN+Who+is+Hiring&tags=ask_hn&hitsPerPage=5"
)
ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{id}.json"
MAX_COMMENTS = 500
MIN_TEXT_LEN = 80   # ignore comments shorter than this


class HackerNewsScraper(BaseScraper):
    """Scrapes the monthly HN 'Who is Hiring?' thread for job posts."""

    def __init__(self) -> None:
        super().__init__("HackerNews")

    def scrape(self) -> list[Job]:
        """
        Find the latest HN hiring thread and parse all top-level comments.

        Returns:
            List of Job instances, one per comment.
        """
        story_id = self._find_latest_thread()
        if story_id is None:
            self.logger.error("Could not find HN hiring thread. Skipping.")
            return []

        self.logger.info("Fetching HN story %d …", story_id)
        story = self.get_json(ITEM_URL.format(id=story_id))
        if not story or not isinstance(story, dict):
            self.logger.error("Failed to fetch HN story %d.", story_id)
            return []

        comment_ids: list[int] = story.get("kids", []) or []
        self.logger.info("HN thread has %d top-level comments.", len(comment_ids))

        jobs: list[Job] = []
        for i, cid in enumerate(comment_ids[:MAX_COMMENTS]):
            item = self.get_json(ITEM_URL.format(id=cid))
            if not item or not isinstance(item, dict):
                continue
            job = self._parse_comment(item)
            if job:
                jobs.append(job)
            # Small polite delay every 50 requests
            if i > 0 and i % 50 == 0:
                time.sleep(0.5)

        self.logger.info("HN scrape complete: %d job posts parsed.", len(jobs))
        return jobs

    # ─── Private helpers ──────────────────────────────────────────────────────

    def _find_latest_thread(self) -> Optional[int]:
        """Query Algolia to find the most recent 'Who is Hiring?' story ID."""
        data = self.get_json(ALGOLIA_URL)
        if not data or not isinstance(data, dict):
            return None

        for hit in data.get("hits", []):
            title: str = (hit.get("title") or "").lower()
            if "who is hiring" in title or "who's hiring" in title:
                oid = hit.get("objectID") or hit.get("story_id")
                if oid:
                    self.logger.info("Found thread: '%s' (id=%s)", hit.get("title"), oid)
                    return int(oid)
        return None

    def _parse_comment(self, item: dict) -> Optional[Job]:
        """
        Convert a HN comment item dict to a Job dataclass.

        Args:
            item: Raw HN item dict.

        Returns:
            Job instance, or None if the comment is deleted/dead/too short.
        """
        if item.get("deleted") or item.get("dead"):
            return None

        raw_html: str = item.get("text", "") or ""
        if len(raw_html) < MIN_TEXT_LEN:
            return None

        plain = _strip_html(raw_html)
        urls = _extract_urls(raw_html)
        apply_url = _pick_apply_url(urls)

        poster: str = item.get("by", "unknown")
        ts: int = item.get("time", 0) or 0
        posted_at = (
            datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
            if ts else datetime.now(timezone.utc).isoformat()
        )

        # HN format: "Company | Role | Location | ..."
        first_line = plain.split("\n")[0].strip()
        parts = [p.strip() for p in re.split(r"\s*\|\s*", first_line) if p.strip()]
        company = parts[0][:200] if parts else poster
        title = parts[1][:300] if len(parts) > 1 else first_line[:120]
        location = parts[2][:200] if len(parts) > 2 else ""

        raw_id = str(item.get("id", ""))

        return Job(
            id=make_job_id("hn", raw_id),
            source="hn",
            company=company,
            title=title,
            location=location,
            department="",
            description=plain[:4000],
            apply_url=apply_url,
            posted_at=posted_at,
        )


# ─── Module-level HTML helpers ────────────────────────────────────────────────

def _strip_html(html: str) -> str:
    return BeautifulSoup(html, "html.parser").get_text(separator=" ").strip()


def _extract_urls(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    return [
        tag["href"].strip()
        for tag in soup.find_all("a", href=True)
        if tag["href"].strip().startswith("http")
    ]


def _pick_apply_url(urls: list[str]) -> str:
    if not urls:
        return ""
    job_kw = ("job", "career", "hire", "apply", "role", "position", "lever", "greenhouse")
    for url in urls:
        if any(k in url.lower() for k in job_kw):
            return url
    return urls[0]
