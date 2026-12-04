"""Builds a job-specific CV (and cover letter) from your master CV, with every line fact-checked."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .ai import STR, STRS, obj, structured
from .config import OUTPUT_DIR
from .factguard import check_paragraph, check_rewrite
from .profile_text import profile_for_ai
from .render import render_cover_letter, render_cv

SCHEMA = obj({
    "summary_id": STR,
    "bullets": {"type": "array", "items": obj({"source_id": STR, "text": STR})},
    "skills": STRS,
    "cover_letter_paragraphs": {"type": "array", "items": obj({"text": STR, "source_ids": STRS})},
    "job_keywords_not_in_profile": STRS,
})

SYSTEM = """You tailor one candidate's CV to one job posting. Honesty is the top rule:
the candidate will be interviewed on everything you write.

What you may do:
- summary_id: choose the id of the ONE summary (from cv.summaries) that best fits the job.
- bullets: choose, for each experience, the bullets most relevant to the job, ordered by relevance
  (most relevant first; drop weak ones, but keep at least one per experience). For each, give its
  source_id and its text. You may lightly reword a bullet to use the job ad's vocabulary for the
  SAME thing (e.g. "patient education" -> "patient counselling") but you must not add any number,
  name, tool, system, responsibility, result or scope that is not in that exact bullet. When in
  doubt, copy the bullet unchanged.
- skills: pick and order skills ONLY from cv.skills, copied character for character. Do not add any.
- cover_letter_paragraphs: 3-4 short paragraphs (opening, 1-2 evidence paragraphs, closing),
  first person, professional, in English. Every factual statement about the candidate must come
  from the bullets/licences/education in the profile; list the ids it relies on in source_ids.
  Do not mention salary. Do not claim enthusiasm for specifics of the company that are not in the
  job posting.
- job_keywords_not_in_profile: important requirements from the ad that the profile does not show.
  These are reported to the candidate; never insert them into the CV.

CANDIDATE PROFILE
=================
"""


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:50] or "job"


def tailor(job: dict, profile: dict, search: dict, cover_letter: bool = True) -> dict:
    cv = profile["cv"]
    result = structured(
        model=search["ai"]["model"],
        system_static=SYSTEM + profile_for_ai(profile),
        user=f"Job title: {job['title']}\nCompany: {job['company']}\n\nPosting:\n{job['description'][:30000]}",
        schema=SCHEMA, effort="medium",
    )
    report: list[str] = []

    # Summary: must be one of yours, never new text.
    summaries = {s["id"]: s["text"] for s in cv.get("summaries", [])}
    summary_id = result["summary_id"] if result["summary_id"] in summaries else next(iter(summaries), None)
    summary = summaries.get(summary_id, "")

    # Bullets: verify every one against its source.
    source = {b["id"]: (exp["id"], b["text"]) for exp in cv.get("experience", []) for b in exp.get("bullets", [])}
    chosen: dict[str, list[str]] = {exp["id"]: [] for exp in cv.get("experience", [])}
    used: set[str] = set()
    for b in result["bullets"]:
        sid = b["source_id"]
        if sid not in source or sid in used:
            report.append(f"ignored bullet with unknown or repeated id '{sid}'")
            continue
        exp_id, original = source[sid]
        text = b["text"].strip()
        problems = check_rewrite(text, original) if text != original else []
        if problems:
            report.append(f"{sid}: reworded text rejected ({'; '.join(problems)}); original kept")
            text = original
        chosen[exp_id].append(text)
        used.add(sid)
    for exp in cv.get("experience", []):  # never leave a job with no bullet
        if not chosen[exp["id"]] and exp.get("bullets"):
            chosen[exp["id"]].append(exp["bullets"][0]["text"])

    # Skills: exact subset of yours.
    canon = {s.lower(): s for s in cv.get("skills", [])}
    skills = []
    for s in result["skills"]:
        if s.lower() in canon and canon[s.lower()] not in skills:
            skills.append(canon[s.lower()])
        else:
            report.append(f"skill '{s}' is not in your profile; not added")
    if not skills:
        skills = list(cv.get("skills", []))

    # Cover letter: every paragraph checked against your profile + the ad.
    allowed = profile_for_ai(profile) + "\n" + job["title"] + "\n" + job["company"] + "\n" + job["description"]
    paragraphs = []
    if cover_letter:
        for p in result["cover_letter_paragraphs"]:
            problems = check_paragraph(p["text"], allowed)
            if problems:
                report.append(f"cover letter paragraph dropped ({'; '.join(problems)})")
            else:
                paragraphs.append(p["text"].strip())
        if len(paragraphs) < 2:
            report.append("cover letter skipped: not enough paragraphs passed the fact check")
            paragraphs = []

    out_dir = OUTPUT_DIR / "applications" / f"{_slug(job['company'])}_{_slug(job['title'])}_{job['id'][:6]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{profile['personal']['first_name']}_{profile['personal']['last_name']}"
    cv_path = render_cv(out_dir / f"{name}_CV.docx", profile, summary, chosen, skills)
    cover_path = None
    if paragraphs:
        cover_path = render_cover_letter(out_dir / f"{name}_Cover_Letter.docx", profile, job, paragraphs)
        (out_dir / "cover_letter.txt").write_text("Dear Hiring Manager,\n\n" + "\n\n".join(paragraphs)
            + f"\n\nSincerely,\n{profile['personal']['first_name']} {profile['personal']['last_name']}",
            encoding="utf-8")

    gaps = result["job_keywords_not_in_profile"]
    (out_dir / "tailoring_report.json").write_text(json.dumps({
        "job": {k: job[k] for k in ("title", "company", "location", "apply_url")},
        "summary_used": summary_id,
        "fact_check": report or ["all AI wording passed the fact check"],
        "job_requirements_not_shown_in_your_profile": gaps,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "job_posting.txt").write_text(
        f"{job['title']}\n{job['company']}\n{job['location']}\n{job['apply_url']}\n\n{job['description']}",
        encoding="utf-8")
    return {"cv_path": str(cv_path), "cover_path": str(cover_path) if cover_path else None,
            "packet_dir": str(out_dir), "report": report, "gaps": gaps}


def packet_rel(path: str | None) -> str:
    return str(Path(path).relative_to(OUTPUT_DIR)) if path else ""
