"""
database.py — SQLite persistence for jobs, companies, and pipeline runs.
"""

import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Generator, Optional

import config as env_config
from models import Company, Job

DB_PATH = env_config.DB_PATH


@contextmanager
def _conn() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if they do not exist."""
    with _conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                company TEXT,
                title TEXT,
                location TEXT,
                department TEXT,
                description TEXT,
                apply_url TEXT UNIQUE,
                posted_at TEXT,
                score REAL DEFAULT 0.0,
                matched_skills TEXT DEFAULT '',
                posted INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS companies (
                slug TEXT PRIMARY KEY,
                ats_type TEXT,
                name TEXT,
                added_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                jobs_scraped INTEGER DEFAULT 0,
                jobs_new INTEGER DEFAULT 0,
                jobs_posted INTEGER DEFAULT 0,
                companies_checked INTEGER DEFAULT 0,
                error TEXT DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_apply_url ON jobs(apply_url);
            CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(score);
            CREATE INDEX IF NOT EXISTS idx_jobs_posted ON jobs(posted);
            """
        )


def sync_companies_from_config(greenhouse_slugs: list[str], lever_slugs: list[str]) -> None:
    """
    Upsert all slugs from config.yaml into the companies table.
    Called at startup to keep the DB in sync with config.
    """
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as conn:
        for slug in greenhouse_slugs:
            conn.execute(
                """
                INSERT INTO companies (slug, ats_type, name, added_at)
                VALUES (?, 'greenhouse', ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    ats_type = 'greenhouse'
                """,
                (slug, slug, now),
            )
        for slug in lever_slugs:
            conn.execute(
                """
                INSERT INTO companies (slug, ats_type, name, added_at)
                VALUES (?, 'lever', ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    ats_type = 'lever'
                """,
                (slug, slug, now),
            )


def make_job_id(source: str, raw_id: str) -> str:
    """Build a stable primary key for a scraped job."""
    return f"{source}:{raw_id}"


def url_exists(apply_url: str) -> bool:
    """Return True if a job with this apply URL is already stored."""
    if not apply_url:
        return False
    with _conn() as conn:
        row = conn.execute(
            "SELECT 1 FROM jobs WHERE apply_url = ? LIMIT 1", (apply_url,)
        ).fetchone()
    return row is not None


def upsert_job(job: Job) -> bool:
    """
    Insert a new job. Returns True if inserted, False if duplicate URL exists.
    """
    if job.apply_url and url_exists(job.apply_url):
        return False

    now = datetime.now(timezone.utc).isoformat()
    with _conn() as conn:
        try:
            conn.execute(
                """
                INSERT INTO jobs (
                    id, source, company, title, location, department,
                    description, apply_url, posted_at, score, matched_skills,
                    posted, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    job.id, job.source, job.company, job.title, job.location,
                    job.department, job.description, job.apply_url, job.posted_at,
                    job.score, job.matched_skills, now,
                ),
            )
            return True
        except sqlite3.IntegrityError:
            return False


def update_score(job_id: str, score: float, matched_skills: str) -> None:
    """Persist computed score and matched skills for a job."""
    with _conn() as conn:
        conn.execute(
            "UPDATE jobs SET score = ?, matched_skills = ? WHERE id = ?",
            (score, matched_skills, job_id),
        )


def _row_to_job(row: sqlite3.Row) -> Job:
    return Job(
        id=row["id"],
        source=row["source"],
        company=row["company"] or "",
        title=row["title"] or "",
        location=row["location"] or "",
        department=row["department"] or "",
        description=row["description"] or "",
        apply_url=row["apply_url"] or "",
        posted_at=row["posted_at"] or "",
        score=float(row["score"] or 0.0),
        matched_skills=row["matched_skills"] or "",
        posted=bool(row["posted"]),
    )


def get_all_jobs_for_scoring() -> list[Job]:
    """Return all jobs for backfill / re-scoring."""
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY score DESC, posted_at DESC"
        ).fetchall()
    return [_row_to_job(r) for r in rows]


def get_unposted_qualifying_jobs(threshold: float, limit: int) -> list[Job]:
    """Return top unposted jobs at or above *threshold*, ordered by score."""
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM jobs
            WHERE posted = 0 AND score >= ?
            ORDER BY score DESC, posted_at DESC
            LIMIT ?
            """,
            (threshold, limit),
        ).fetchall()
    return [_row_to_job(r) for r in rows]


def mark_posted(job_id: str) -> None:
    """Mark a job as posted to Telegram."""
    with _conn() as conn:
        conn.execute("UPDATE jobs SET posted = 1 WHERE id = ?", (job_id,))


def log_run_start() -> int:
    """Record the start of a pipeline run. Returns run id."""
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as conn:
        cur = conn.execute(
            "INSERT INTO runs (started_at) VALUES (?)", (now,)
        )
        return int(cur.lastrowid)


def log_run_end(
    run_id: int,
    jobs_scraped: int = 0,
    jobs_new: int = 0,
    jobs_posted: int = 0,
    companies_checked: int = 0,
    error: str = "",
) -> None:
    """Update a pipeline run record with final stats."""
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as conn:
        conn.execute(
            """
            UPDATE runs SET
                ended_at = ?,
                jobs_scraped = ?,
                jobs_new = ?,
                jobs_posted = ?,
                companies_checked = ?,
                error = ?
            WHERE id = ?
            """,
            (now, jobs_scraped, jobs_new, jobs_posted, companies_checked, error, run_id),
        )


def get_stats() -> dict:
    """Aggregate statistics for the stats CLI command."""
    with _conn() as conn:
        total_jobs = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        posted_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE posted = 1"
        ).fetchone()[0]
        qualified_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE score >= 0.45"
        ).fetchone()[0]
        companies = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
        runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]

        # Last run timestamp
        last_run_row = conn.execute(
            "SELECT ended_at FROM runs WHERE ended_at IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        last_run = last_run_row[0] if last_run_row else "Never"

        bands = [
            ("0-40%", 0.0, 0.40),
            ("40-60%", 0.40, 0.60),
            ("60-80%", 0.60, 0.80),
            ("80-100%", 0.80, 1.01),
        ]
        score_distribution: dict[str, int] = {}
        for label, lo, hi in bands:
            score_distribution[label] = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE score >= ? AND score < ?",
                (lo, hi),
            ).fetchone()[0]

        avg_rows = conn.execute(
            """
            SELECT source, AVG(score) AS avg_score
            FROM jobs WHERE score > 0
            GROUP BY source
            """
        ).fetchall()
        avg_by_source = {r["source"]: float(r["avg_score"]) for r in avg_rows}

        skill_rows = conn.execute(
            "SELECT matched_skills FROM jobs WHERE matched_skills != ''"
        ).fetchall()
        skill_counter: Counter[str] = Counter()
        for row in skill_rows:
            for skill in row["matched_skills"].split(","):
                skill = skill.strip()
                if skill:
                    skill_counter[skill] += 1
        top_skills = skill_counter.most_common(10)

        company_rows = conn.execute(
            """
            SELECT company, COUNT(*) AS cnt FROM jobs
            WHERE company != ''
            GROUP BY company ORDER BY cnt DESC LIMIT 5
            """
        ).fetchall()
        top_companies = [(r["company"], r["cnt"]) for r in company_rows]

    return {
        "total_jobs": total_jobs,
        "posted_jobs": posted_jobs,
        "qualified_jobs": qualified_jobs,
        "companies": companies,
        "runs": runs,
        "last_run": last_run,
        "score_distribution": score_distribution,
        "avg_by_source": avg_by_source,
        "top_skills": top_skills,
        "top_companies": top_companies,
    }
