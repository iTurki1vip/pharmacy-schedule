"""JSearch (RapidAPI): Google-for-Jobs aggregate - LinkedIn, Bayt, Indeed, GulfTalent, company sites..."""
from __future__ import annotations

from ..ats import detect
from ..config import env
from ..http import get
from ..store import Job
from .util import location_ok

API = "https://jsearch.p.rapidapi.com/search"


def _date_filter(days: int) -> str:
    return "today" if days <= 1 else "3days" if days <= 3 else "week" if days <= 7 else "month"


def best_apply_link(item: dict) -> str:
    """Prefer the employer's own page over a job board's copy of it."""
    options = item.get("apply_options") or []
    direct = [o for o in options if o.get("is_direct")]
    for o in direct + options:
        if detect(o.get("apply_link", "")) not in ("linkedin", "indeed", "glassdoor"):
            return o["apply_link"]
    return item.get("job_apply_link") or (options[0]["apply_link"] if options else "")


def fetch(search: dict) -> list[Job]:
    key = env("RAPIDAPI_KEY")
    if not key:
        raise RuntimeError("RAPIDAPI_KEY is not set in .env")
    cfg = search["sources"].get("jsearch", {})
    headers = {"X-RapidAPI-Key": key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
    jobs: dict[str, Job] = {}
    for q in search["queries"]:
        for page in range(1, int(cfg.get("pages_per_query", 2)) + 1):
            r = get(API, headers=headers, params={
                "query": f"{q} in Riyadh, Saudi Arabia",
                "page": page, "num_pages": 1, "country": "sa",
                "date_posted": _date_filter(search["max_posting_age_days"]),
            })
            r.raise_for_status()
            data = r.json().get("data") or []
            for it in data:
                loc = ", ".join(x for x in (it.get("job_city"), it.get("job_state"), it.get("job_country")) if x)
                desc = it.get("job_description") or ""
                if not location_ok(loc, desc, search):
                    continue
                link = best_apply_link(it)
                j = Job(
                    source="jsearch", external_id=it["job_id"],
                    company=it.get("employer_name") or "", title=it.get("job_title") or "",
                    location=loc, url=link, apply_url=link, ats=detect(link),
                    description=desc, posted_at=it.get("job_posted_at_datetime_utc") or "",
                    extra={"publisher": it.get("job_publisher"), "employer_website": it.get("employer_website")},
                )
                jobs[j.id] = j
            if len(data) < 10:
                break
    return list(jobs.values())
