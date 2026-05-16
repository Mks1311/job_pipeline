"""
resume_parser.py — Loads resume from PDF or plain text, extracts clean text
and a skills summary using the curated skills_vocab vocabulary.
"""

import logging
import re
from pathlib import Path
from typing import Optional

from skills_vocab import extract_skills_from_text

logger = logging.getLogger(__name__)


def load_resume(resume_path: Optional[Path]) -> str:
    """
    Load resume text from a PDF or plain-text file.

    Args:
        resume_path: Path to resume.pdf or resume.txt (or None if not found).

    Returns:
        Extracted text as a single string. Empty string if no file found.
    """
    if resume_path is None:
        logger.warning("No resume file found. Drop resume.txt or resume.pdf in the project root.")
        return ""

    if resume_path.suffix.lower() == ".pdf":
        text = _extract_pdf(resume_path)
        if text:
            logger.info("Resume loaded from PDF (%d chars).", len(text))
            return text
        logger.warning("PDF extraction returned empty text; trying plain text read.")

    try:
        text = resume_path.read_text(encoding="utf-8").strip()
        logger.info("Resume loaded from text file (%d chars).", len(text))
        return text
    except Exception as exc:
        logger.error("Failed to read resume file %s: %s", resume_path, exc)
        return ""


def get_resume_summary(text: str) -> dict:
    """
    Extract a summary from resume text for startup display.

    Args:
        text: Raw resume text.

    Returns:
        Dict with keys: skills (set[str]), years_experience (int),
        detected_titles (list[str]).
    """
    return {
        "skills": extract_skills_from_text(text),
        "years_experience": _extract_years_experience(text),
        "detected_titles": _extract_job_titles(text),
    }


def print_resume_summary(summary: dict) -> None:
    """Print a formatted resume analysis to stdout at startup."""
    skills = sorted(summary["skills"])
    print("\n" + "=" * 55)
    print("  📄 RESUME ANALYSIS")
    print("=" * 55)
    print(f"  🔧 Skills detected ({len(skills)}):")
    for i in range(0, len(skills), 8):
        print("     " + ", ".join(skills[i:i + 8]))
    print(f"  📅 Experience: ~{summary['years_experience']} year(s)")
    if summary["detected_titles"]:
        print(f"  💼 Titles: {', '.join(list(summary['detected_titles'])[:5])}")
    print("=" * 55 + "\n")


# ─── Private helpers ──────────────────────────────────────────────────────────

def _extract_pdf(path: Path) -> str:
    """Extract all text from a PDF using pdfplumber."""
    try:
        import pdfplumber
    except ImportError:
        logger.warning("pdfplumber not installed. Run: pip install pdfplumber")
        return ""
    try:
        pages = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                pages.append(page.extract_text() or "")
        return "\n".join(pages).strip()
    except Exception as exc:
        logger.error("pdfplumber failed on %s: %s", path, exc)
        return ""


def _extract_years_experience(text: str) -> int:
    """Heuristic: find earliest work year and return years elapsed."""
    year_matches = re.findall(r"\b(20\d{2})\b", text)
    if not year_matches:
        return 0
    import datetime
    earliest = min(int(y) for y in year_matches)
    return max(0, datetime.datetime.now().year - earliest)


def _extract_job_titles(text: str) -> set[str]:
    """Extract likely job titles from resume text via regex patterns."""
    patterns = [
        r"(?i)(software\s+(?:engineer|developer|architect))",
        r"(?i)(backend\s+(?:engineer|developer))",
        r"(?i)(frontend\s+(?:engineer|developer))",
        r"(?i)(full[\s-]?stack\s+(?:engineer|developer))",
        r"(?i)(ml\s+engineer|machine\s+learning\s+engineer)",
        r"(?i)(data\s+(?:engineer|scientist|analyst))",
        r"(?i)(devops\s+engineer|platform\s+engineer|sre)",
        r"(?i)(product\s+manager|engineering\s+manager)",
    ]
    found: set[str] = set()
    for p in patterns:
        for m in re.findall(p, text):
            found.add(m.strip())
    return found
