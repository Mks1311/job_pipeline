"""
matcher.py — Resume embedding and weighted job scoring.

Stage 1 (always on, no API key):
  score = title_weight  * cosine(embed(title),        resume_embedding)
        + desc_weight   * cosine(embed(description),  resume_embedding)
        + skills_weight * jaccard(resume_skills, job_skills)

All weights come from config.yaml. Default: 0.40 / 0.45 / 0.15.
"""

import logging
from typing import Optional

import numpy as np
from sentence_transformers import SentenceTransformer

from skills_vocab import extract_skills_from_text, jaccard_similarity, matched_skills_str

logger = logging.getLogger(__name__)

MODEL_NAME = "all-MiniLM-L6-v2"

_model: Optional[SentenceTransformer] = None
_resume_embedding: Optional[np.ndarray] = None
_resume_skills: set[str] = set()


# ─── Initialisation ──────────────────────────────────────────────────────────

def load_model(resume_text: str) -> None:
    """
    Load the sentence-transformer model and embed the resume text.
    Also pre-extracts resume skills for Jaccard scoring.
    Must be called once at startup before any scoring.

    Args:
        resume_text: Plain text content of the user's resume.
    """
    global _model, _resume_embedding, _resume_skills

    logger.info("Loading embedding model '%s' …", MODEL_NAME)
    _model = SentenceTransformer(MODEL_NAME)

    if resume_text.strip():
        _resume_embedding = _model.encode(
            resume_text, convert_to_numpy=True, normalize_embeddings=True
        )
        _resume_skills = extract_skills_from_text(resume_text)
        logger.info(
            "Resume embedded. Vector dim: %d, Skills found: %d",
            _resume_embedding.shape[0], len(_resume_skills),
        )
    else:
        _resume_embedding = None
        _resume_skills = set()
        logger.warning("Resume text is empty — all scores will be 0.0.")


# ─── Scoring ─────────────────────────────────────────────────────────────────

def score_job_detailed(
    job,
    title_weight: float = 0.40,
    desc_weight: float = 0.45,
    skills_weight: float = 0.15,
) -> dict:
    """
    Score a single job using the 3-component weighted formula.

    Args:
        job:           Job dataclass instance.
        title_weight:  Weight for title cosine score.
        desc_weight:   Weight for description cosine score.
        skills_weight: Weight for Jaccard skill overlap score.

    Returns:
        Dict with keys: score (float), matched_skills (str).
    """
    if _model is None or _resume_embedding is None:
        return {"score": 0.0, "matched_skills": ""}

    # Normalise weights in case they don't sum to exactly 1.0
    total = title_weight + desc_weight + skills_weight
    if total > 0:
        title_weight /= total
        desc_weight /= total
        skills_weight /= total

    title_text = (getattr(job, "title", "") or "").strip()
    desc_text = (getattr(job, "description", "") or "")[:1000].strip()

    title_score = _cosine_with_resume(title_text) if title_text else 0.0
    desc_score = _cosine_with_resume(desc_text) if desc_text else 0.0

    job_skills = extract_skills_from_text(
        f"{title_text} {getattr(job, 'description', '') or ''}"
    )
    jac = jaccard_similarity(_resume_skills, job_skills)
    top_skills = matched_skills_str(_resume_skills, job_skills, max_n=5)

    final = title_score * title_weight + desc_score * desc_weight + jac * skills_weight
    return {
        "score": max(0.0, min(1.0, final)),
        "matched_skills": top_skills,
    }


def score_jobs_batch_detailed(
    jobs: list,
    title_weight: float = 0.40,
    desc_weight: float = 0.45,
    skills_weight: float = 0.15,
) -> list[dict]:
    """
    Score a list of jobs efficiently using batch title + description encoding.

    Args:
        jobs:          List of Job dataclass instances.
        title_weight:  Weight for title cosine score.
        desc_weight:   Weight for description cosine score.
        skills_weight: Weight for Jaccard skill overlap score.

    Returns:
        List of dicts with keys: score (float), matched_skills (str).
        Aligned 1-to-1 with input list.
    """
    if _model is None or _resume_embedding is None or not jobs:
        return [{"score": 0.0, "matched_skills": ""} for _ in jobs]

    # Normalise weights
    total = title_weight + desc_weight + skills_weight
    if total > 0:
        tw, dw, sw = title_weight / total, desc_weight / total, skills_weight / total
    else:
        tw, dw, sw = 0.40, 0.45, 0.15

    titles = [(getattr(j, "title", "") or "").strip() for j in jobs]
    descs = [(getattr(j, "description", "") or "")[:1000].strip() for j in jobs]

    # Batch encode titles and descriptions together to minimise model calls
    all_texts = titles + descs
    all_embs: np.ndarray = _model.encode(
        all_texts,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=len(jobs) > 30,
    )
    title_embs = all_embs[:len(jobs)]
    desc_embs = all_embs[len(jobs):]

    title_scores = title_embs @ _resume_embedding  # shape (N,)
    desc_scores = desc_embs @ _resume_embedding    # shape (N,)

    results = []
    for i, job in enumerate(jobs):
        full_text = f"{titles[i]} {getattr(job, 'description', '') or ''}"
        job_skills = extract_skills_from_text(full_text)
        jac = jaccard_similarity(_resume_skills, job_skills)
        top_skills = matched_skills_str(_resume_skills, job_skills, max_n=5)

        ts = max(0.0, min(1.0, float(title_scores[i])))
        ds = max(0.0, min(1.0, float(desc_scores[i])))
        final = ts * tw + ds * dw + jac * sw

        results.append({
            "score": max(0.0, min(1.0, final)),
            "matched_skills": top_skills,
        })

    return results


# ─── Private helper ───────────────────────────────────────────────────────────

def _cosine_with_resume(text: str) -> float:
    """Embed *text* and return cosine similarity with the resume embedding."""
    emb = _model.encode(text, convert_to_numpy=True, normalize_embeddings=True)
    return float(np.dot(_resume_embedding, emb))
