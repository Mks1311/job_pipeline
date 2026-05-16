"""
telegram_bot.py — Posts ranked job matches to a Telegram channel.

Job cards now include a skills match line using the Jaccard keyword overlap.
LLM reason line removed (no Gemini dependency).
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError

from config_loader import AppConfig
from database import get_unposted_qualifying_jobs, mark_posted
from models import Job

logger = logging.getLogger(__name__)


# ─── Formatting helpers ───────────────────────────────────────────────────────

def _time_ago(iso_string: str) -> str:
    """Convert ISO datetime string to human-readable 'X ago' string."""
    if not iso_string:
        return "Unknown"
    try:
        dt = datetime.fromisoformat(iso_string.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta: timedelta = datetime.now(timezone.utc) - dt
        days, secs = delta.days, delta.seconds
        if days == 0:
            hours = secs // 3600
            return "just now" if hours == 0 else f"{hours}h ago"
        if days == 1:
            return "1 day ago"
        if days < 30:
            return f"{days} days ago"
        months = days // 30
        return f"{months} month{'s' if months > 1 else ''} ago"
    except (ValueError, TypeError):
        return iso_string[:10] if len(iso_string) >= 10 else "Unknown"


def _source_label(source: str) -> str:
    return {
        "greenhouse": "Greenhouse", "lever": "Lever", "hn": "Hacker News",
        "remoteok": "RemoteOK", "waaas": "YC WaaS",
    }.get(source, source.capitalize())


def _format_skills_line(matched_skills: str) -> str:
    """
    Return a formatted skills line from the comma-separated matched_skills field.

    Args:
        matched_skills: Comma-separated string of matched skill keywords.

    Returns:
        Display string, e.g. 'python, django, postgres' or '—' if empty.
    """
    if not matched_skills:
        return "—"
    skills = [s.strip() for s in matched_skills.split(",") if s.strip()]
    return ", ".join(skills[:5]) if skills else "—"


def _format_separator(n: int, total_checked: int) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return (
        f"━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔍 *Job Scan* — {now}\n"
        f"📊 {n} new matches | {total_checked} checked\n"
        f"━━━━━━━━━━━━━━━━━━━━━"
    )


def _format_job(job: Job) -> str:
    """
    Format a single job as a Telegram Markdown message.

    Args:
        job: Job dataclass instance with score and matched_skills populated.

    Returns:
        Formatted Markdown string.
    """
    score_pct = job.score_pct()
    company = (job.company or "Unknown").title()
    location = job.location or "Location not specified"
    skills_display = _format_skills_line(job.matched_skills)
    time_ago = _time_ago(job.posted_at)
    source = _source_label(job.source)

    lines = [
        f"🎯 *{score_pct}% match*",
        f"*{job.title}*",
        f"🏢 {company} · {location}",
    ]
    if job.department:
        lines.append(f"📂 {job.department}")

    lines.append(f"🛠 Skills: {skills_display}")

    if job.apply_url:
        lines.append(f"🔗 [Apply Here]({job.apply_url})")
    else:
        lines.append("🔗 No direct link available")

    lines.append(f"📅 {source} · {time_ago}")

    return "\n".join(lines)


# ─── Async posting ────────────────────────────────────────────────────────────

async def _post_batch_async(jobs: list[Job], cfg: AppConfig, total_checked: int) -> int:
    """Send separator + job cards to Telegram. Returns number posted."""
    bot = Bot(token=cfg.telegram_bot_token)
    posted = 0

    try:
        await bot.send_message(
            chat_id=cfg.telegram_channel_id,
            text=_format_separator(len(jobs), total_checked),
            parse_mode=ParseMode.MARKDOWN,
        )
    except TelegramError as exc:
        logger.error("Failed to send Telegram header: %s", exc)
        return 0

    for job in jobs:
        try:
            await bot.send_message(
                chat_id=cfg.telegram_channel_id,
                text=_format_job(job),
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=True,
            )
            mark_posted(job.id)
            posted += 1
        except TelegramError as exc:
            logger.error("Failed to post '%s': %s", job.title[:40], exc)

    return posted


async def _send_test_message_async(cfg: AppConfig) -> None:
    bot = Bot(token=cfg.telegram_bot_token)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    await bot.send_message(
        chat_id=cfg.telegram_channel_id,
        text=f"✅ *Job Pipeline connected!* — {now}",
        parse_mode=ParseMode.MARKDOWN,
    )


# ─── Public API ───────────────────────────────────────────────────────────────

def post_jobs(cfg: AppConfig, total_checked: int = 0, dry_run: bool = False) -> int:
    """
    Fetch qualifying unposted jobs and post to Telegram (or print in dry-run).

    Args:
        cfg:           App config.
        total_checked: Total jobs evaluated this run (for separator message).
        dry_run:       If True, prints to console instead of posting.

    Returns:
        Number of jobs posted (or that would have been posted).
    """
    jobs = get_unposted_qualifying_jobs(
        threshold=cfg.telegram_min_score_to_post,
        limit=cfg.telegram_max_jobs_per_batch,
    )

    if not jobs:
        logger.info("No new qualifying jobs to post (threshold=%.2f).", cfg.telegram_min_score_to_post)
        return 0

    logger.info("%d qualifying job(s) ready to post.", len(jobs))

    if dry_run:
        _print_dry_run(jobs, cfg)
        return len(jobs)

    if not cfg.telegram_enabled:
        logger.info("Telegram posting disabled in config.")
        return 0

    if not cfg.telegram_bot_token or not cfg.telegram_channel_id:
        logger.warning("Telegram credentials missing — skipping posting.")
        return 0

    try:
        posted = asyncio.run(_post_batch_async(jobs, cfg, total_checked))
        logger.info("Telegram batch complete: %d/%d posted.", posted, len(jobs))
        return posted
    except Exception as exc:
        logger.error("Telegram posting failed: %s", exc)
        return 0


def send_test_message(cfg: AppConfig) -> bool:
    """Send a test message to verify bot configuration."""
    if not cfg.telegram_bot_token or not cfg.telegram_channel_id:
        logger.error("Telegram credentials not set.")
        return False
    try:
        asyncio.run(_send_test_message_async(cfg))
        return True
    except TelegramError as exc:
        logger.error("Test message failed: %s", exc)
        return False


def _print_dry_run(jobs: list[Job], cfg: AppConfig) -> None:
    print(f"\n{'=' * 58}")
    print(f"  DRY RUN — Top {len(jobs)} matches (threshold={cfg.telegram_min_score_to_post})")
    print(f"{'=' * 58}\n")
    for i, job in enumerate(jobs, 1):
        skills = _format_skills_line(job.matched_skills)
        print(
            f"  {i:>2}. [{job.score_pct()}%] {job.title[:55]}\n"
            f"       {(job.company or 'N/A').title()} · {job.location or 'N/A'}\n"
            f"       🛠 Skills: {skills}\n"
            f"       {job.apply_url or 'No URL'}\n"
            f"       {_source_label(job.source)}"
        )
        print()
