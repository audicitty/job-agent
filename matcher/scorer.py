"""
matcher/scorer.py
Score jobs against the resume using a multi-signal approach:
  - Signal 1 (50 pts): Skill keyword overlap
    How many of the candidate's resume skills appear in the job text?
  - Signal 2 (30 pts): TF-IDF cosine similarity across the whole job corpus
    (fit vectorizer on ALL job texts + resume at once for meaningful IDF weights)
  - Signal 3 (20 pts): Title / seniority alignment
    Does the job title keyword appear in the resume? Is it entry-level friendly?

Returns integer 0–100.  Threshold is settings.MIN_SCORE (default 60).
"""

import re
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config.settings as settings

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    """Lowercase, remove punctuation, collapse whitespace."""
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _build_resume_text(resume: dict) -> str:
    parts = [
        resume.get("name", ""),
        " ".join(resume.get("skills", [])),
        f"{resume.get('experience_years', 0)} years experience",
        resume.get("education", ""),
        resume.get("full_text", ""),
    ]
    return " ".join(p for p in parts if p)


def _build_job_text(job: dict) -> str:
    parts = [
        job.get("title", ""),
        job.get("company", ""),
        job.get("job_description", ""),
        job.get("company_description", ""),
        job.get("location", ""),
    ]
    return " ".join(p for p in parts if p)


# ---------------------------------------------------------------------------
# Signal 1: Skill keyword overlap  (0–50 points)
# ---------------------------------------------------------------------------

def _skill_score(resume: dict, job: dict) -> int:
    skills = [s.lower() for s in resume.get("skills", [])]
    if not skills:
        return 25  # neutral if no skills extracted

    job_text_lower = _clean(_build_job_text(job))
    matched = sum(1 for s in skills if s.lower() in job_text_lower)
    ratio = matched / len(skills)
    # Scale: ≥ 30% skill overlap → full 50 pts; linear below that
    score = min(50, int(ratio * 165))
    return score


# ---------------------------------------------------------------------------
# Signal 3: Title alignment  (0–20 points)
# ---------------------------------------------------------------------------

_ENTRY_LEVEL_WORDS = {
    "intern", "internship", "trainee", "junior", "fresher", "fresher's",
    "graduate", "entry", "associate", "apprentice", "student",
}
_SENIOR_PENALTY_WORDS = {
    "senior", "lead", "principal", "manager", "director", "vp", "head",
    "architect", "chief", "staff", "partner",
}

def _title_score(resume: dict, job: dict) -> int:
    title_words = set(_clean(job.get("title", "")).split())
    resume_lower = _clean(_build_resume_text(resume))

    # Bonus for entry-level titles (experience 0-1 years)
    exp = resume.get("experience_years", 0)
    if exp <= 1 and title_words & _ENTRY_LEVEL_WORDS:
        entry_bonus = 15
    else:
        entry_bonus = 0

    # Penalty for clearly senior roles when candidate has no experience
    if exp <= 1 and title_words & _SENIOR_PENALTY_WORDS:
        return 0

    # Title keyword match against resume text
    resume_words = set(resume_lower.split())
    overlap = len(title_words & resume_words) / max(1, len(title_words))
    title_match = int(overlap * 20)

    return min(20, title_match + entry_bonus)


# ---------------------------------------------------------------------------
# Signal 2: TF-IDF cosine similarity across corpus  (0–30 points)
# Fitted across all job texts at once for meaningful IDF weights.
# ---------------------------------------------------------------------------

def _batch_tfidf_scores(resume: dict, jobs: list[dict]) -> list[int]:
    """
    Compute TF-IDF cosine similarity between the resume and each job.
    Fits the vectorizer on the full corpus (resume + all jobs) at once
    so IDF weights are meaningful.
    Returns a list of ints 0–30.
    """
    resume_text = _build_resume_text(resume)
    job_texts = [_build_job_text(j) for j in jobs]

    corpus = [resume_text] + job_texts
    # Filter out empty strings
    if not any(t.strip() for t in corpus):
        return [0] * len(jobs)

    try:
        vectorizer = TfidfVectorizer(
            analyzer="word",
            stop_words="english",
            ngram_range=(1, 2),
            min_df=1,
            max_features=5000,
        )
        tfidf = vectorizer.fit_transform(corpus)
        resume_vec = tfidf[0:1]
        job_vecs = tfidf[1:]
        similarities = cosine_similarity(resume_vec, job_vecs)[0]  # shape (n_jobs,)
        # Raw similarities for job-resume pairs typically sit in 0.01–0.25 range.
        # Scale 0.20 → 30 pts (linear, capped at 30)
        return [min(30, int(s * 150)) for s in similarities]
    except Exception as e:
        print(f"  [Scorer] TF-IDF error: {e}")
        return [0] * len(jobs)


# ---------------------------------------------------------------------------
# Public: filter_and_score
# ---------------------------------------------------------------------------

def filter_and_score(resume: dict, jobs: list[dict]) -> list[dict]:
    """
    Score every job against the resume and attach 'score' key.
    Returns jobs with score >= settings.MIN_SCORE, sorted descending.
    """
    if not jobs:
        return []

    print(f"  Scoring {len(jobs)} jobs ...")

    # Batch TF-IDF across full corpus
    tfidf_scores = _batch_tfidf_scores(resume, jobs)

    scored = []
    for job, tfidf_s in zip(jobs, tfidf_scores):
        s1 = _skill_score(resume, job)
        s2 = tfidf_s
        s3 = _title_score(resume, job)
        total = s1 + s2 + s3
        job["score"] = min(100, total)
        job["_debug_scores"] = {"skill": s1, "tfidf": s2, "title": s3}
        scored.append(job)

    # Show distribution
    all_scores = sorted([j["score"] for j in scored], reverse=True)
    if all_scores:
        above = sum(1 for s in all_scores if s >= settings.MIN_SCORE)
        print(f"  Score range: {all_scores[-1]}–{all_scores[0]}  |  "
              f"above {settings.MIN_SCORE}: {above}  |  "
              f"top 5: {all_scores[:5]}")

    matched = [j for j in scored if j["score"] >= settings.MIN_SCORE]
    matched.sort(key=lambda j: j["score"], reverse=True)
    return matched


# ---------------------------------------------------------------------------
# Also expose single-job scoring (used by debug scripts)
# ---------------------------------------------------------------------------

def score_job(resume: dict, job: dict) -> int:
    """Score a single job. Less efficient than filter_and_score for batches."""
    s1 = _skill_score(resume, job)
    s2 = _batch_tfidf_scores(resume, [job])[0]
    s3 = _title_score(resume, job)
    return min(100, s1 + s2 + s3)
