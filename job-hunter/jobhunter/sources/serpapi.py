"""SerpApi Google Jobs engine (alternative aggregator)."""
from __future__ import annotations

from ..ats import detect
from ..config import env
from ..http import get
from ..store import Job
from .util import location_ok

API = "https://serpapi.com/search.json"


def fetch(search: dict) -> list[Job]:
    key = env("SERPAPI_KEY")
    if not key:
        raise RuntimeError("SERPAPI_KEY is not set in .env")
    jobs: dict[str, Job] = {}
    for q in search["queries"]:
        token = None
        for _ in range(2):
            params = {"engine": "google_jobs", "q": q, "location": "Riyadh, Saudi Arabia",
                      "gl": "sa", "hl": "en", "api_key": key}
            if token:
                params["next_page_token"] = token
            r = get(API, params=params)
            r.raise_for_status()
            data = r.json()
            for it in data.get("jobs_results", []):
                loc = it.get("location") or ""
                desc = it.get("description") or ""
                if not location_ok(loc, desc, search):
                    continue
                opts = it.get("apply_options") or []
                link = next((o["link"] for o in opts if detect(o["link"]) not in ("linkedin", "indeed")),
                            opts[0]["link"] if opts else it.get("share_link", ""))
                j = Job(source="serpapi", external_id=it.get("job_id", link), company=it.get("company_name", ""),
                        title=it.get("title", ""), location=loc, url=link, apply_url=link, ats=detect(link),
                        description=desc,
                        posted_at=(it.get("detected_extensions") or {}).get("posted_at", ""))
                jobs[j.id] = j
            token = (data.get("serpapi_pagination") or {}).get("next_page_token")
            if not token:
                break
    return list(jobs.values())
