"""
filter.py — Pre-scoring job filtering logic.

Filters by: title relevance (fuzzy), location, company blacklist,
keyword blacklist, URL deduplication, and experience level signals.
Applied before embedding to save compute on irrelevant postings.
"""

import logging
import re

from rapidfuzz import fuzz

from config_loader import AppConfig
from database import url_exists
from models import Job

logger = logging.getLogger(__name__)

TITLE_MATCH_THRESHOLD = 60
LOCATION_MATCH_THRESHOLD = 70

# ─── Experience level signal lists ───────────────────────────────────────────

_JUNIOR_SIGNALS = [
    "0-2 years", "0-1 years", "1 year", "1+ year",
    "junior", "entry level", "entry-level", "new grad",
    "fresher", "graduate", "intern", "0 years",
]
_MID_SIGNALS = [
    "2-5 years", "2+ years", "3 years", "3+ years", "4 years",
    "mid level", "mid-level", "intermediate",
]
_SENIOR_SIGNALS = [
    "5+ years", "5-10 years", "7+ years", "8+ years", "10+ years",
    "senior", "staff", "principal", "lead", "architect",
    "director", "vp of engineering", "head of",
]


# ─── Main filter ─────────────────────────────────────────────────────────────

def should_include(job: Job, cfg: AppConfig) -> tuple[bool, str]:
    """
    Decide whether a job should be scored and potentially posted.

    Checks are ordered cheapest-first (string → DB → fuzzy).

    Args:
        job: Job dataclass to evaluate.
        cfg: Application config with user preferences.

    Returns:
        Tuple of (include: bool, reason: str).
        reason is empty string when include=True.
    """
    # 1. URL deduplication
    if job.apply_url and url_exists(job.apply_url):
        return False, "duplicate_url"

    # 2. Company blacklist
    if job.company and job.company.lower() in cfg.blacklist_companies:
        return False, f"blacklisted_company:{job.company}"

    # 3. Keyword blacklist in title + description
    combined = f"{job.title} {job.description}".lower()
    for kw in cfg.blacklist_keywords:
        if kw in combined:
            return False, f"blacklisted_keyword:{kw}"

    # 4. Title relevance (fuzzy match against target_titles)
    if cfg.target_titles and not _title_matches(job.title, cfg.target_titles):
        return False, f"title_mismatch:{job.title[:60]}"

    # 5. Location filter (only if target_locations is not empty)
    if cfg.target_locations and not _location_matches(job.location, cfg.target_locations):
        return False, f"location_mismatch:{job.location}"

    # 6. Experience level filter
    if cfg.experience_level_filter:
        levels = [l.lower() for l in cfg.experience_level]
        if "any" not in levels and levels:
            ok, reason = _experience_ok(combined, levels)
            if not ok:
                return False, reason

    return True, ""


def filter_jobs(jobs: list[Job], cfg: AppConfig) -> tuple[list[Job], int]:
    """
    Run should_include() over a list of jobs.

    Args:
        jobs: Raw list of Job instances.
        cfg:  Application config.

    Returns:
        Tuple of (passing_jobs, filtered_count).
    """
    passing: list[Job] = []
    filtered = 0
    reason_counts: dict[str, int] = {}

    for job in jobs:
        include, reason = should_include(job, cfg)
        if include:
            passing.append(job)
        else:
            filtered += 1
            key = reason.split(":")[0]
            reason_counts[key] = reason_counts.get(key, 0) + 1

    if filtered:
        summary = ", ".join(f"{k}={v}" for k, v in reason_counts.items())
        logger.debug("Filtered %d jobs. Breakdown: %s", filtered, summary)

    return passing, filtered


# ─── Private helpers ─────────────────────────────────────────────────────────

def _title_matches(job_title: str, target_titles: list[str]) -> bool:
    """
    Return True if the job title fuzzy-matches any target title.

    Uses token_set_ratio so word order doesn't matter.

    Args:
        job_title:     Title string from the job posting.
        target_titles: List of titles the user is targeting.

    Returns:
        True if best match score >= TITLE_MATCH_THRESHOLD.
    """
    if not job_title:
        return True  # unknown title — let through
    lower = job_title.lower()
    for target in target_titles:
        if fuzz.token_set_ratio(lower, target.lower()) >= TITLE_MATCH_THRESHOLD:
            return True
    return False


def _location_matches(job_location: str, target_locations: list[str]) -> bool:
    """
    Return True if the job location matches any target location.

    Remote jobs always match when 'Remote' is in target_locations.

    Args:
        job_location:     Location string from the job posting.
        target_locations: List of acceptable locations from config.

    Returns:
        True if the location is acceptable.
    """
    if not job_location:
        return True  # unknown — let through

    loc_lower = job_location.lower()
    is_remote = any(kw in loc_lower for kw in ("remote", "anywhere", "worldwide"))

    if is_remote:
        for t in target_locations:
            if "remote" in t.lower():
                return True

    for target in target_locations:
        if fuzz.partial_ratio(loc_lower, target.lower()) >= LOCATION_MATCH_THRESHOLD:
            return True

    return False


def _experience_ok(text: str, target_levels: list[str]) -> tuple[bool, str]:
    """
    Check if the job's required experience level is compatible with what the
    user is targeting.

    A job is filtered out only if it contains EXCLUSIVELY junior signals with
    NO mid or senior signals, AND the user is not targeting junior roles.

    Args:
        text:          Combined job title + description (lowercase).
        target_levels: User's experience level list (lowercase).

    Returns:
        Tuple (ok: bool, reason: str).
    """
    has_junior = any(sig in text for sig in _JUNIOR_SIGNALS)
    has_mid = any(sig in text for sig in _MID_SIGNALS)
    has_senior = any(sig in text for sig in _SENIOR_SIGNALS)

    wants_junior = "junior" in target_levels
    wants_mid = "mid" in target_levels or "intermediate" in target_levels
    wants_senior = "senior" in target_levels

    # Only reject if the job is *purely* junior and user doesn't want junior
    if has_junior and not has_mid and not has_senior and not wants_junior:
        return False, "junior_only_job"

    # If user only wants senior but job is mid only, let through
    # (mid often acceptable for senior-seeking candidates)
    return True, ""
