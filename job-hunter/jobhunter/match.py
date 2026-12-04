"""AI fit check: how well does this job match your goals and your real experience?"""
from __future__ import annotations

from .ai import INT, STR, STRS, obj, structured
from .profile_text import profile_for_ai

SCHEMA = obj({
    "city": STR,
    "score": INT,
    "recommendation": {"type": "string", "enum": ["apply", "maybe", "skip"]},
    "matched_requirements": STRS,
    "gaps": STRS,
    "hard_blockers": STRS,
    "red_flags": STRS,
    "reasoning": STR,
})

SYSTEM = """You screen job postings for one candidate in Riyadh, Saudi Arabia.
You judge two things: (1) does the job move the candidate towards their stated career goals,
and (2) does the candidate's real, documented background meet the job's requirements.

Rules:
- Use only facts written in the candidate profile below. Never assume experience, licences or
  skills that are not written there.
- score: 0-100. 80+ strong fit for goals and requirements; 65-79 reasonable fit with gaps a
  recruiter could accept; below 65 poor fit, or the job is not in Riyadh, or a hard blocker exists.
- city: the city the job is based in, from the posting ("unknown" if it does not say).
- hard_blockers: requirements the candidate clearly does not meet and that are usually
  non-negotiable (a required licence, nationality restriction, minimum years far above theirs,
  a degree they lack, a required language).
- red_flags: anything suggesting the posting is not a genuine job (fees, vague employer,
  mismatched details, recruitment agency mass-posting). Empty list if none.
- reasoning: 2-4 plain sentences.

CANDIDATE GOALS AND PROFILE
==========================
"""


def score_job(job: dict, profile: dict, search: dict) -> dict:
    system = SYSTEM + "Goals:\n" + search.get("goals", "") + "\n\nProfile:\n" + profile_for_ai(profile)
    user = (f"Job title: {job['title']}\nCompany: {job['company']}\nLocation: {job['location']}\n"
            f"Posting:\n{job['description'][:30000]}")
    result = structured(model=search["ai"]["model"], system_static=system, user=user,
                        schema=SCHEMA, effort="low", max_tokens=4000)
    result["score"] = max(0, min(100, int(result["score"])))
    return result
