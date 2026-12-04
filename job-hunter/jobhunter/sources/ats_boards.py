"""Official public job-board APIs of Greenhouse, Lever and SmartRecruiters."""
from __future__ import annotations

from datetime import datetime, timezone

from ..http import get
from ..store import Job
from .util import html_to_text, location_ok


def greenhouse(search: dict) -> list[Job]:
    out = []
    for token in search["sources"].get("greenhouse", []) or []:
        r = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})
        r.raise_for_status()
        for it in r.json().get("jobs", []):
            loc = (it.get("location") or {}).get("name", "")
            desc = html_to_text(_unescape(it.get("content", "")))
            if not location_ok(loc, desc, search):
                continue
            out.append(Job(source="greenhouse", external_id=f"{token}/{it['id']}", company=token,
                           title=it["title"], location=loc, url=it["absolute_url"],
                           apply_url=it["absolute_url"], ats="greenhouse", description=desc,
                           posted_at=it.get("updated_at", "")))
    return out


def lever(search: dict) -> list[Job]:
    out = []
    for slug in search["sources"].get("lever", []) or []:
        r = get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
        r.raise_for_status()
        for it in r.json():
            loc = (it.get("categories") or {}).get("location", "")
            desc = "\n".join(filter(None, [it.get("descriptionPlain"), *[
                f"{l.get('text')}\n{html_to_text(l.get('content', ''))}" for l in it.get("lists", [])
            ], it.get("additionalPlain")]))
            if not location_ok(loc, desc, search):
                continue
            created = it.get("createdAt")
            posted = datetime.fromtimestamp(created / 1000, timezone.utc).isoformat() if created else ""
            out.append(Job(source="lever", external_id=it["id"], company=slug, title=it["text"],
                           location=loc, url=it["hostedUrl"], apply_url=it.get("applyUrl") or it["hostedUrl"],
                           ats="lever", description=desc, posted_at=posted))
    return out


def smartrecruiters(search: dict) -> list[Job]:
    out = []
    for cid in search["sources"].get("smartrecruiters", []) or []:
        r = get(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings",
                params={"country": "sa", "limit": 100})
        r.raise_for_status()
        for it in r.json().get("content", []):
            l = it.get("location") or {}
            loc = ", ".join(x for x in (l.get("city"), l.get("region"), l.get("country")) if x)
            if not location_ok(loc, "", search):
                continue
            d = get(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings/{it['id']}").json()
            secs = (d.get("jobAd") or {}).get("sections") or {}
            desc = "\n\n".join(html_to_text((secs.get(k) or {}).get("text", ""))
                               for k in ("jobDescription", "qualifications", "additionalInformation"))
            url = d.get("postingUrl") or f"https://jobs.smartrecruiters.com/{cid}/{it['id']}"
            out.append(Job(source="smartrecruiters", external_id=f"{cid}/{it['id']}",
                           company=(it.get("company") or {}).get("name", cid), title=it["name"],
                           location=loc, url=url, apply_url=d.get("applyUrl") or url,
                           ats="smartrecruiters", description=desc, posted_at=it.get("releasedDate", "")))
    return out


def _unescape(s: str) -> str:
    import html
    return html.unescape(s)
