"""
pipeline.py — Orchestrates a full job intelligence pipeline run.

Execution order:
  1. Company discovery (if mode is auto/both)
  2. Scrape all enabled sources
  3. Filter jobs (title, location, blacklist, experience level, dedup)
  4. Insert new jobs into DB
  5. Score all new jobs: title cosine + description cosine + Jaccard skills
  6. Post qualifying jobs to Telegram (or print in dry-run)
  7. Log run stats
"""

import logging
from datetime import datetime, timezone

import database
import matcher
from company_discovery import CompanyDiscovery
from config_loader import AppConfig
from filter import filter_jobs
from models import Job
from resume_parser import load_resume, get_resume_summary, print_resume_summary
from scrapers.greenhouse import GreenhouseScraper
from scrapers.hackernews import HackerNewsScraper
from scrapers.lever import LeverScraper
from scrapers.remoteok import RemoteOKScraper
from scrapers.workatastartup import WorkAtAStartupScraper
from telegram_bot import post_jobs

logger = logging.getLogger(__name__)


# ─── One-time startup ────────────────────────────────────────────────────────

def initialise(cfg: AppConfig) -> str:
    """
    Perform one-time startup tasks: DB init, resume load, model load.
    Call this once before any pipeline runs.

    Args:
        cfg: Application config.

    Returns:
        Resume text string.
    """
    database.init_db()

    resume_text = load_resume(cfg.resume_path)
    summary = get_resume_summary(resume_text)
    print_resume_summary(summary)

    matcher.load_model(resume_text)
    return resume_text


# ─── Main pipeline run ────────────────────────────────────────────────────────

def run(cfg: AppConfig, dry_run: bool = False) -> dict:
    """
    Execute a full pipeline run: discover → scrape → filter → score → post.

    Args:
        cfg:     Application config.
        dry_run: If True, prints results to console instead of posting.

    Returns:
        Dict with run statistics.
    """
    run_id = database.log_run_start()
    start = datetime.now(timezone.utc)
    stats = {
        "jobs_scraped": 0, "jobs_new": 0, "jobs_posted": 0,
        "companies_checked": 0, "error": "",
    }

    try:
        # ── 1. Resolve slugs ─────────────────────────────────────────────────
        gh_slugs, lv_slugs = _resolve_slugs(cfg)
        stats["companies_checked"] = len(gh_slugs) + len(lv_slugs)

        # ── 2. Scrape ────────────────────────────────────────────────────────
        raw_jobs = _scrape_all(cfg, gh_slugs, lv_slugs)
        stats["jobs_scraped"] = len(raw_jobs)
        logger.info("Total raw jobs scraped: %d", len(raw_jobs))

        # ── 3. Filter ────────────────────────────────────────────────────────
        passing_jobs, filtered_count = filter_jobs(raw_jobs, cfg)
        logger.info("%d passed filter, %d filtered out.", len(passing_jobs), filtered_count)

        # ── 4. Insert new jobs ───────────────────────────────────────────────
        new_jobs: list[Job] = []
        for job in passing_jobs:
            if database.upsert_job(job):
                new_jobs.append(job)
        stats["jobs_new"] = len(new_jobs)
        logger.info("New jobs inserted: %d", len(new_jobs))

        # ── 5. Score ─────────────────────────────────────────────────────────
        if new_jobs:
            _score_and_store(new_jobs, cfg)

        # ── 6. Post ──────────────────────────────────────────────────────────
        posted = post_jobs(cfg, total_checked=stats["jobs_scraped"], dry_run=dry_run)
        stats["jobs_posted"] = posted

    except Exception as exc:
        logger.exception("Unexpected pipeline error: %s", exc)
        stats["error"] = str(exc)

    elapsed = (datetime.now(timezone.utc) - start).total_seconds()
    logger.info(
        "Run complete in %.1fs — scraped=%d new=%d posted=%d",
        elapsed, stats["jobs_scraped"], stats["jobs_new"], stats["jobs_posted"],
    )
    database.log_run_end(run_id, **stats)
    return stats


# ─── Backfill ─────────────────────────────────────────────────────────────────

def run_backfill(cfg: AppConfig, dry_run: bool = False) -> None:
    """
    Re-score every job in the DB against the current resume without re-scraping.

    Args:
        cfg:     Application config.
        dry_run: If True, print results instead of posting.
    """
    logger.info("Backfill: re-scoring all jobs in DB …")
    all_jobs = database.get_all_jobs_for_scoring()
    if not all_jobs:
        logger.info("No jobs in database to backfill.")
        return

    logger.info("Backfilling %d jobs …", len(all_jobs))
    _score_and_store(all_jobs, cfg)

    above = sum(1 for j in all_jobs if j.score >= cfg.telegram_min_score_to_post)
    logger.info(
        "Backfill complete. %d/%d jobs above post threshold (%.2f).",
        above, len(all_jobs), cfg.telegram_min_score_to_post,
    )
    post_jobs(cfg, total_checked=len(all_jobs), dry_run=dry_run)


# ─── Private helpers ──────────────────────────────────────────────────────────

def _score_and_store(jobs: list[Job], cfg: AppConfig) -> None:
    """
    Compute weighted scores for *jobs* and persist to DB.

    Args:
        jobs: Job list to score (score field modified in-place).
        cfg:  App config (contains weights and threshold).
    """
    results = matcher.score_jobs_batch_detailed(
        jobs,
        title_weight=cfg.title_weight,
        desc_weight=cfg.description_weight,
        skills_weight=cfg.skills_weight,
    )

    for job, result in zip(jobs, results):
        job.score = result["score"]
        job.matched_skills = result["matched_skills"]
        database.update_score(job.id, result["score"], result["matched_skills"])

    above = sum(1 for r in results if r["score"] >= cfg.similarity_threshold)
    logger.info(
        "Scoring done: %d/%d jobs above threshold (%.2f).",
        above, len(jobs), cfg.similarity_threshold,
    )


def _resolve_slugs(cfg: AppConfig) -> tuple[list[str], list[str]]:
    """
    Determine Greenhouse and Lever slugs based on companies.mode.

    Returns:
        Tuple of (greenhouse_slugs, lever_slugs).
    """
    custom = cfg.companies_custom_list

    if cfg.companies_mode == "manual":
        return custom, custom

    discovery = CompanyDiscovery(target_titles=cfg.target_titles)
    discovered = discovery.run_discovery()
    auto_gh = discovered.get("greenhouse", [])
    auto_lv = discovered.get("lever", [])

    if cfg.companies_mode == "auto":
        return auto_gh, auto_lv

    # both
    gh = list(dict.fromkeys(auto_gh + custom))
    lv = list(dict.fromkeys(auto_lv + custom))
    return gh, lv


def _scrape_all(cfg: AppConfig, gh_slugs: list[str], lv_slugs: list[str]) -> list[Job]:
    """
    Run all enabled scrapers and return combined raw Job list.
    Each scraper failure is caught individually so others still run.
    """
    all_jobs: list[Job] = []

    if cfg.src_greenhouse and gh_slugs:
        try:
            all_jobs.extend(GreenhouseScraper(gh_slugs, fetch_descriptions=False).scrape())
        except Exception as exc:
            logger.exception("Greenhouse scraper failed: %s", exc)

    if cfg.src_lever and lv_slugs:
        try:
            all_jobs.extend(LeverScraper(lv_slugs).scrape())
        except Exception as exc:
            logger.exception("Lever scraper failed: %s", exc)

    if cfg.src_hackernews:
        try:
            all_jobs.extend(HackerNewsScraper().scrape())
        except Exception as exc:
            logger.exception("HN scraper failed: %s", exc)

    if cfg.src_remoteok:
        try:
            all_jobs.extend(RemoteOKScraper().scrape())
        except Exception as exc:
            logger.exception("RemoteOK scraper failed: %s", exc)

    if cfg.src_workatastartup:
        try:
            all_jobs.extend(WorkAtAStartupScraper().scrape())
        except Exception as exc:
            logger.exception("WaaS scraper failed: %s", exc)

    return all_jobs
