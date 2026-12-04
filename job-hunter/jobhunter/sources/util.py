from __future__ import annotations

from bs4 import BeautifulSoup


def html_to_text(html: str) -> str:
    if not html:
        return ""
    text = BeautifulSoup(html, "html.parser").get_text("\n")
    lines = [ln.strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def location_ok(location: str, text: str, search: dict) -> bool:
    words = [w.lower() for w in search.get("location", {}).get("must_contain_any", ["riyadh"])]
    hay = f"{location}".lower()
    if any(w in hay for w in words):
        return True
    if search.get("location", {}).get("allow_remote_in_ksa") and "remote" in hay:
        return "saudi" in (location + " " + text[:2000]).lower()
    return False
