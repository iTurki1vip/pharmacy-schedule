"""Writes output/dashboard.html: every job, its status, score, notes and links."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .config import OUTPUT_DIR, abspath
from .store import Store

ORDER = ["needs_input", "manual", "tailored", "matched", "apply_failed", "applied",
         "verified", "new", "skipped", "rejected", "duplicate"]
LABEL = {
    "needs_input": "Waiting for your answer", "manual": "Ready - submit yourself",
    "tailored": "Ready to apply", "matched": "Good fit", "apply_failed": "Apply failed",
    "applied": "Applied", "verified": "Verified", "new": "New", "skipped": "Not a fit",
    "rejected": "Rejected (closed / fake / filtered)", "duplicate": "Duplicate",
}


def _file_link(p: str | None, text: str) -> str:
    if not p:
        return ""
    return f'<a href="{html.escape(abspath(p).resolve().as_uri())}">{text}</a>'


def build(store: Store) -> Path:
    rows = [dict(r) for r in store.all()]
    counts = store.counts()
    groups = {s: [r for r in rows if r["status"] == s] for s in ORDER}
    parts = []
    for s in ORDER:
        if not groups[s]:
            continue
        parts.append(f"<h2>{LABEL[s]} <small>({len(groups[s])})</small></h2><table>"
                     "<tr><th>Fit</th><th>Job</th><th>Company</th><th>Posted</th><th>Files</th><th>Notes</th></tr>")
        for r in groups[s]:
            notes = json.loads(r["notes"] or "[]")
            log = ""
            if r["status"] == "needs_input" and r["apply_log"]:
                qs = json.loads(r["apply_log"]).get("unanswered_required", [])
                log = "<br><b>Questions:</b> " + "; ".join(html.escape(q) for q in qs)
            files = " ".join(filter(None, [
                _file_link(r["cv_path"], "CV"), _file_link(r["cover_path"], "Letter"),
                _file_link(r["packet_dir"], "Folder")]))
            parts.append(
                f"<tr><td class=score>{r['score'] if r['score'] is not None else ''}</td>"
                f"<td><a href=\"{html.escape(r['apply_url'] or r['url'] or '#')}\" target=_blank>"
                f"{html.escape(r['title'] or '')}</a><br><small>{html.escape(r['location'] or '')} · "
                f"{html.escape(r['ats'] or r['source'])}</small></td>"
                f"<td>{html.escape(r['company'] or '')}</td><td>{html.escape((r['posted_at'] or '')[:10])}</td>"
                f"<td>{files}</td><td><small>{'<br>'.join(html.escape(n) for n in notes[-3:])}{log}</small></td></tr>")
        parts.append("</table>")
    summary = " · ".join(f"{LABEL.get(k, k)}: {v}" for k, v in sorted(counts.items(), key=lambda kv: ORDER.index(kv[0]) if kv[0] in ORDER else 99))
    page = f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>Job hunt - Riyadh</title>
<style>body{{font:14px system-ui,sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse;width:100%;margin-bottom:24px}}
td,th{{border-bottom:1px solid #ddd;padding:6px 8px;vertical-align:top;text-align:left}}th{{background:#f4f4f4}}
.score{{font-weight:600;text-align:center}}small{{color:#555}}h2{{margin-top:28px}}</style></head>
<body><h1>Job hunt - Riyadh</h1><p>{html.escape(summary)}</p>{''.join(parts) or '<p>No jobs yet.</p>'}</body></html>"""
    OUTPUT_DIR.mkdir(exist_ok=True)
    out = OUTPUT_DIR / "dashboard.html"
    out.write_text(page, encoding="utf-8")
    return out
