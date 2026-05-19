"""
main.py — CLI entry point for the Job Intelligence Pipeline.

Commands:
  run           Full pipeline run (scrape -> score -> post), then scheduled.
  run --dry-run Print top matches to console, no Telegram posting.
  run --run-once Run once then exit (no scheduler).
  backfill      Re-score all existing DB jobs, post newly qualifying ones.
  stats         Print DB statistics including skills and score distribution.
  test-telegram Send a test message to verify bot config.
"""

import argparse
import logging
import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger

import pipeline
from config_loader import load_config
from telegram_bot import send_test_message


def setup_logging(log_level: str = "INFO") -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)
    fmt = "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s"
    logging.basicConfig(
        level=level, format=fmt, datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("pipeline.log", encoding="utf-8"),
        ],
    )
    for name in ("httpx", "httpcore", "telegram", "apscheduler",
                  "sentence_transformers", "transformers", "torch"):
        logging.getLogger(name).setLevel(logging.WARNING)


logger = logging.getLogger(__name__)


def cmd_run(args):
    cfg = load_config()
    setup_logging(cfg.log_level)
    dry_run = args.dry_run or cfg.dry_run
    if dry_run:
        logger.info("DRY RUN mode.")
    pipeline.initialise(cfg)
    logger.info("=" * 60)
    pipeline.run(cfg, dry_run=dry_run)
    if args.run_once:
        logger.info("--run-once specified. Exiting.")
        return
    logger.info("Entering scheduler — every %dh. Ctrl+C to stop.", cfg.run_every_hours)
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(
        func=lambda: pipeline.run(cfg, dry_run=dry_run),
        trigger=IntervalTrigger(hours=cfg.run_every_hours),
        id="job_pipeline", replace_existing=True,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


def cmd_backfill(args):
    cfg = load_config()
    setup_logging(cfg.log_level)
    dry_run = args.dry_run or cfg.dry_run
    pipeline.initialise(cfg)
    pipeline.run_backfill(cfg, dry_run=dry_run)


def cmd_stats(args):
    cfg = load_config()
    import database
    database.init_db()
    s = database.get_stats()
    gh = len(cfg.companies.greenhouse)
    lv = len(cfg.companies.lever)
    print(f"\n{'=' * 52}")
    print("  JOB PIPELINE STATS")
    print(f"{'=' * 52}")
    print(f"  Total companies tracked: {gh + lv}")
    print(f"    Greenhouse companies:  {gh}")
    print(f"    Lever companies:       {lv}")
    print(f"  Total jobs in DB:        {s['total_jobs']:,}")
    print(f"  Jobs posted to Telegram: {s['posted_jobs']:,}")
    print(f"  Last run:                {s['last_run']}")
    print(f"  Pipeline runs:           {s['runs']:,}")
    print(f"\n  Score Distribution:")
    for band, count in s["score_distribution"].items():
        bar = "x" * min(count, 30)
        print(f"    {band:>8}  {bar} {count}")
    print(f"\n  Avg Score by Source:")
    if s["avg_by_source"]:
        for src, avg in sorted(s["avg_by_source"].items(), key=lambda x: -x[1]):
            print(f"    {src:<20} {avg:.3f} ({int(avg*100)}%)")
    else:
        print("    No scored jobs yet.")
    print(f"\n  Top 10 Matched Skills:")
    if s["top_skills"]:
        for skill, count in s["top_skills"]:
            print(f"    {skill:<25} {count:>4} jobs")
    else:
        print("    No skill data yet.")
    if s["top_companies"]:
        print(f"\n  Top 5 Companies by Job Count:")
        for company, count in s["top_companies"]:
            print(f"    {company:<30} {count:>4} jobs")
    print()


def cmd_test_telegram(args):
    cfg = load_config()
    setup_logging(cfg.log_level)
    if send_test_message(cfg):
        print("Test message sent! Check your Telegram channel.")
    else:
        print("Failed. Check TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID in .env")
        sys.exit(1)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="job_pipeline",
        description="Job Intelligence Pipeline",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="Full pipeline run.")
    run_p.add_argument("--dry-run", action="store_true")
    run_p.add_argument("--run-once", action="store_true")
    run_p.set_defaults(func=cmd_run)
    bf_p = sub.add_parser("backfill", help="Re-score all existing DB jobs.")
    bf_p.add_argument("--dry-run", action="store_true")
    bf_p.set_defaults(func=cmd_backfill)
    st_p = sub.add_parser("stats", help="Print DB statistics.")
    st_p.set_defaults(func=cmd_stats)
    tg_p = sub.add_parser("test-telegram", help="Send a test Telegram message.")
    tg_p.set_defaults(func=cmd_test_telegram)
    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
