"""
models.py — Job and Company dataclasses used across the pipeline.
"""

from dataclasses import dataclass, field, asdict
from typing import Any, Optional


@dataclass
class Job:
    """A single job posting scraped from any source."""

    id: str
    source: str
    company: str
    title: str
    location: str
    department: str
    description: str
    apply_url: str
    posted_at: str
    score: float = 0.0
    matched_skills: str = ""
    posted: bool = False

    def score_pct(self) -> int:
        """Return score as an integer percentage (0–100) for display."""
        return int(round(max(0.0, min(1.0, self.score)) * 100))


@dataclass
class Company:
    """A company discovered for Greenhouse or Lever scraping."""

    slug: str
    ats_type: str
    name: str = ""
    source: str = ""
    is_relevant: int = 0
    job_count: int = 0
    relevance_checked_at: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize for JSON cache."""
        return asdict(self)
