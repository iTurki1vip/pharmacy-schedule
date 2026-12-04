"""Employer Workday career sites (public JSON used by the careers page itself)."""
from __future__ import annotations

from ..http import get, post
from ..store import Job
from .util import html_to_text, location_ok


def fetch(search: dict) -> list[Job]:
    out: dict[str, Job] = {}
    for site in search["sources"].get("workday", []) or []:
        base = f"https://{site['host']}/wday/cxs/{site['tenant']}/{site['site']}"
        for text in ("Riyadh", "Saudi Arabia"):
            offset = 0
            while offset < 200:
                r = post(f"{base}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": text})
                r.raise_for_status()
                data = r.json()
                postings = data.get("jobPostings", [])
                for p in postings:
                    if not location_ok(p.get("locationsText", ""), "", search) and "saudi" not in p.get("locationsText", "").lower():
                        continue
                    path = p["externalPath"]
                    ext_id = f"{site['tenant']}{path}"
                    if any(j.external_id == ext_id for j in out.values()):
                        continue
                    d = get(f"{base}{path}")
                    if d.status_code != 200:
                        continue
                    info = d.json().get("jobPostingInfo", {})
                    loc = info.get("location") or p.get("locationsText", "")
                    desc = html_to_text(info.get("jobDescription", ""))
                    if not location_ok(loc, desc, search):
                        continue
                    url = info.get("externalUrl") or f"https://{site['host']}/{site['site']}{path}"
                    j = Job(source="workday", external_id=ext_id, company=site["company"],
                            title=info.get("title") or p.get("title", ""), location=loc, url=url,
                            apply_url=url, ats="workday", description=desc,
                            posted_at=info.get("startDate") or "")
                    out[j.id] = j
                offset += 20
                if offset >= data.get("total", 0) or not postings:
                    break
    return list(out.values())
