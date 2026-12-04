"""Checks that a job is real, still open and worth looking at, before any AI cost is spent.

A job is rejected (with the reason saved) when:
  * the link does not open, or redirects to a generic careers / search page
  * the page says the job is closed or expired
  * the posting is older than max_posting_age_days
  * the text shows common recruitment-scam signs (fees, WhatsApp-only, ...)
  * your title / exclusion filters rule it out
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from .ats import detect, host_of
from .http import get
from .sources.util import html_to_text

CLOSED_PHRASES = [
    "no longer accepting applications", "no longer available", "position has been filled",
    "this job has expired", "job has been closed", "job is closed", "posting has closed",
    "this position is closed", "the job you are looking for", "page not found", "job not found",
    "no longer open", "this requisition is no longer", "applications are closed",
    "لم تعد متاحة", "لم يعد متاح", "انتهى التقديم", "تم إغلاق", "الوظيفة غير متاحة", "انتهت صلاحية",
]

SCAM_PATTERNS = [
    (r"\b(registration|processing|visa|training|application)\s+fees?\b", "asks for a fee"),
    (r"\bpay(ment)?\b.{0,40}\b(before|to secure|to confirm)\b", "asks for payment before hiring"),
    (r"\b(whats\s?app|telegram)\b.{0,60}\b(only|apply|send)\b", "applications only via WhatsApp/Telegram"),
    (r"\bwestern union\b|\bmoneygram\b|\bbitcoin\b", "unusual payment method"),
    (r"\b(no (experience|interview) (needed|required))\b", "no interview / experience needed"),
    (r"(رسوم|دفع مبلغ).{0,30}(تسجيل|تأشيرة|توظيف)", "asks for a fee (Arabic)"),
]

FREE_MAIL = ("gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "live.com", "icloud.com")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _parse_date(s: str) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    m = re.match(r"(\d+)\+?\s*(hour|day|week|month)s?\s+ago", s.lower())
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = {"hour": 0, "day": 1, "week": 7, "month": 30}[unit] * n
        return datetime.now(timezone.utc) - timedelta(days=days)
    return None


def filter_reasons(job: dict, search: dict) -> list[str]:
    """Cheap rule-based filters from search.yaml."""
    title = (job["title"] or "").lower()
    text = (job["description"] or "").lower()
    reasons = []
    must = [w.lower() for w in search.get("title_must_contain_any", [])]
    if must and not any(w in title for w in must):
        reasons.append("title does not match your target roles")
    for w in search.get("exclude_if_title_contains", []):
        if w.lower() in title:
            reasons.append(f"title contains excluded word '{w}'")
    for w in search.get("exclude_if_text_contains", []):
        if w.lower() in text:
            reasons.append(f"description contains excluded phrase '{w}'")
    return reasons


def scam_reasons(job: dict) -> list[str]:
    text = f"{job['title']}\n{job['description']}".lower()
    reasons = [label for pat, label in SCAM_PATTERNS if re.search(pat, text)]
    emails = EMAIL_RE.findall(job["description"] or "")
    if emails and all(e.split("@")[1].lower() in FREE_MAIL for e in emails) and not job["company"]:
        reasons.append("only contact is a free e-mail address and no company name")
    return reasons


def find_apply_email(job: dict) -> str:
    """An e-mail address the posting explicitly asks you to apply to."""
    text = job["description"] or ""
    for m in EMAIL_RE.finditer(text):
        window = text[max(0, m.start() - 120): m.start()].lower()
        if any(k in window for k in ("send", "apply", "cv", "resume", "أرسل", "السيرة")):
            return m.group(0).rstrip(".")
    return ""


def check_link(url: str) -> tuple[bool, str, str]:
    """Returns (ok, reason, page_text)."""
    if not url or urlparse(url).scheme not in ("http", "https"):
        return False, "no usable link", ""
    try:
        r = get(url, allow_redirects=True, timeout=25)
    except Exception as e:
        return False, f"link does not open ({type(e).__name__})", ""
    if r.status_code in (404, 410):
        return False, f"link returns {r.status_code} (removed)", ""
    if r.status_code >= 500:
        return False, f"site error {r.status_code}", ""
    final = r.url
    path = urlparse(final).path.rstrip("/").lower()
    if final != url and path in ("", "/careers", "/jobs", "/search", "/en/careers", "/job-search"):
        return False, f"redirects to a generic page ({final})", ""
    if r.status_code in (401, 403, 999):
        # Many boards block simple requests (LinkedIn returns 999); not proof of a dead job.
        return True, f"site blocks automatic checks ({r.status_code}); kept, checked again before applying", ""
    text = html_to_text(r.text)[:60000].lower() if "html" in r.headers.get("content-type", "") else ""
    for p in CLOSED_PHRASES:
        if p in text:
            return False, f"page says: '{p}'", text
    return True, "link opens and job looks open", text


def verify_job(job: dict, search: dict) -> tuple[bool, list[str], dict]:
    """Returns (ok, notes, field_updates)."""
    notes: list[str] = []
    updates: dict = {}

    bad = filter_reasons(job, search)
    if bad:
        return False, bad, updates

    posted = _parse_date(job["posted_at"])
    max_age = int(search.get("max_posting_age_days", 30))
    if posted and posted < datetime.now(timezone.utc) - timedelta(days=max_age):
        return False, [f"posted {posted.date()}, older than {max_age} days"], updates

    scam = scam_reasons(job)
    if scam:
        return False, ["possible scam: " + "; ".join(scam)], updates

    ok, reason, page = check_link(job["apply_url"] or job["url"])
    notes.append(reason)
    if not ok and job["url"] and job["url"] != job["apply_url"]:
        ok, reason, page = check_link(job["url"])
        notes.append("main link: " + reason)
    if not ok:
        return False, notes, updates

    if not job["company"]:
        return False, notes + ["no employer name - cannot confirm the job is real"], updates

    email = find_apply_email(job)
    if email:
        updates["apply_email"] = email
        notes.append(f"posting asks for applications by e-mail: {email}")
    updates["ats"] = job["ats"] or detect(job["apply_url"])
    notes.append(f"apply site: {updates['ats']} ({host_of(job['apply_url'])})")
    return True, notes, updates
