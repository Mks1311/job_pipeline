"""
config_loader.py — Load config.yaml and .env into an AppConfig dataclass.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

import config as env_config

CONFIG_PATH = Path(__file__).parent / "config.yaml"
PROJECT_ROOT = Path(__file__).parent


@dataclass
class CompaniesConfig:
    """Curated slug lists loaded from config.yaml."""
    greenhouse: list[str] = field(default_factory=list)
    lever: list[str] = field(default_factory=list)


@dataclass
class AppConfig:
    """Runtime configuration for the job pipeline."""

    target_titles: list[str]
    target_locations: list[str]
    experience_level: list[str]
    blacklist_companies: set[str]
    blacklist_keywords: list[str]

    src_greenhouse: bool
    src_lever: bool
    src_hackernews: bool
    src_remoteok: bool
    src_workatastartup: bool

    similarity_threshold: float
    title_weight: float
    description_weight: float
    skills_weight: float
    experience_level_filter: bool

    companies: CompaniesConfig

    telegram_enabled: bool
    telegram_max_jobs_per_batch: int
    telegram_min_score_to_post: float
    telegram_bot_token: str
    telegram_channel_id: str

    run_every_hours: int
    dry_run: bool
    log_level: str

    resume_path: Optional[Path]


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    """
    Load config.yaml and merge with environment variables from .env.

    Args:
        path: Path to config.yaml (defaults to project config.yaml).

    Returns:
        Populated AppConfig instance.
    """
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    user = raw.get("user", {})
    sources = raw.get("sources", {})
    scoring = raw.get("scoring", {})
    companies_raw = raw.get("companies", {})
    telegram = raw.get("telegram", {})
    pipeline = raw.get("pipeline", {})

    blacklist = {
        c.lower().strip()
        for c in user.get("blacklist_companies", [])
        if c and str(c).strip()
    }

    # Deduplicate slugs while preserving order
    gh_slugs = list(dict.fromkeys(companies_raw.get("greenhouse", [])))
    lv_slugs = list(dict.fromkeys(companies_raw.get("lever", [])))

    return AppConfig(
        target_titles=list(user.get("target_titles", [])),
        target_locations=list(user.get("target_locations", [])),
        experience_level=list(user.get("experience_level", ["any"])),
        blacklist_companies=blacklist,
        blacklist_keywords=[
            k.lower() for k in user.get("blacklist_keywords", []) if k
        ],
        src_greenhouse=bool(sources.get("greenhouse", True)),
        src_lever=bool(sources.get("lever", True)),
        src_hackernews=bool(sources.get("hackernews", True)),
        src_remoteok=bool(sources.get("remoteok", True)),
        src_workatastartup=bool(sources.get("workatastartup", True)),
        similarity_threshold=float(scoring.get("similarity_threshold", 0.45)),
        title_weight=float(scoring.get("title_weight", 0.40)),
        description_weight=float(scoring.get("description_weight", 0.45)),
        skills_weight=float(scoring.get("skills_weight", 0.15)),
        experience_level_filter=bool(scoring.get("experience_level_filter", True)),
        companies=CompaniesConfig(greenhouse=gh_slugs, lever=lv_slugs),
        telegram_enabled=bool(telegram.get("enabled", True)),
        telegram_max_jobs_per_batch=int(telegram.get("max_jobs_per_batch", 25)),
        telegram_min_score_to_post=float(telegram.get("min_score_to_post", 0.50)),
        telegram_bot_token=env_config.TELEGRAM_BOT_TOKEN,
        telegram_channel_id=env_config.TELEGRAM_CHANNEL_ID,
        run_every_hours=int(pipeline.get("run_every_hours", env_config.RUN_INTERVAL_HOURS)),
        dry_run=bool(pipeline.get("dry_run", False)),
        log_level=str(pipeline.get("log_level", "INFO")),
        resume_path=_find_resume_path(),
    )


def _find_resume_path() -> Optional[Path]:
    """Return the first existing resume file in the project root."""
    for name in ("resume.txt", "resume.pdf"):
        path = PROJECT_ROOT / name
        if path.exists():
            return path
    return None
