"""
database.py — SQLite persistence for jobs, companies, and pipeline runs.
"""

import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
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
                ats_type TEXT NOT NULL,
                name TEXT DEFAULT '',
                source TEXT DEFAULT '',
                is_relevant INTEGER DEFAULT 0,
                job_count INTEGER DEFAULT 0,
                relevance_checked_at TEXT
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


def upsert_company(company: Company) -> None:
    """Insert or update company metadata (preserves relevance fields)."""
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO companies (slug, ats_type, name, source)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(slug) DO UPDATE SET
                ats_type = excluded.ats_type,
                name = CASE WHEN excluded.name != '' THEN excluded.name ELSE companies.name END,
                source = CASE WHEN excluded.source != '' THEN excluded.source ELSE companies.source END
            """,
            (company.slug, company.ats_type, company.name, company.source),
        )


def update_company_relevance(slug: str, is_relevant: int, job_count: int) -> None:
    """Store relevance check result for a company."""
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as conn:
        conn.execute(
            """
            UPDATE companies SET
                is_relevant = ?,
                job_count = ?,
                relevance_checked_at = ?
            WHERE slug = ?
            """,
            (is_relevant, job_count, now, slug),
        )


def get_companies_needing_relevance_check(days: int = 7) -> list[Company]:
    """Companies never checked or checked more than *days* ago."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM companies
            WHERE relevance_checked_at IS NULL
               OR relevance_checked_at < ?
            ORDER BY COALESCE(relevance_checked_at, '1970-01-01') ASC
            """,
            (cutoff,),
        ).fetchall()
    return [_row_to_company(r) for r in rows]


def get_relevant_companies(ats_type: str) -> list[Company]:
    """Return companies marked relevant for the given ATS type."""
    with _conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM companies
            WHERE ats_type = ? AND is_relevant = 1
            ORDER BY job_count DESC, slug ASC
            """,
            (ats_type,),
        ).fetchall()
    return [_row_to_company(r) for r in rows]


def _row_to_company(row: sqlite3.Row) -> Company:
    return Company(
        slug=row["slug"],
        ats_type=row["ats_type"],
        name=row["name"] or "",
        source=row["source"] or "",
        is_relevant=int(row["is_relevant"] or 0),
        job_count=int(row["job_count"] or 0),
        relevance_checked_at=row["relevance_checked_at"],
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

        bands = [
            ("0-20%", 0.0, 0.20),
            ("20-40%", 0.20, 0.40),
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
            GROUP BY company ORDER BY cnt DESC LIMIT 10
            """
        ).fetchall()
        top_companies = [(r["company"], r["cnt"]) for r in company_rows]

    return {
        "total_jobs": total_jobs,
        "posted_jobs": posted_jobs,
        "qualified_jobs": qualified_jobs,
        "companies": companies,
        "runs": runs,
        "score_distribution": score_distribution,
        "avg_by_source": avg_by_source,
        "top_skills": top_skills,
        "top_companies": top_companies,
    }
