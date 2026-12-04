"""The stages, each safe to re-run: it only picks up jobs waiting for it."""
from __future__ import annotations

import json
import logging
from collections import Counter

from .ai import AIError
from .config import rel
from .match import score_job
from .sources import discover_all
from .store import Store
from .tailor import tailor
from .verify import verify_job

log = logging.getLogger(__name__)


def discover(store: Store, search: dict) -> Counter:
    c: Counter = Counter()
    for name, jobs, err in discover_all(search):
        if err:
            c[f"{name}_error"] += 1
            print(f"  ! {name}: {err}")
        for j in jobs:
            c["new" if store.upsert(j) else "seen"] += 1
    return c


def verify(store: Store, search: dict) -> Counter:
    c: Counter = Counter()
    for row in store.by_status("new"):
        job = dict(row)
        ok, notes, updates = verify_job(job, search)
        store.update(job["id"], status="verified" if ok else "rejected", note=" | ".join(notes), **updates)
        c["verified" if ok else "rejected"] += 1
    return c


def match(store: Store, profile: dict, search: dict, limit: int | None = None) -> Counter:
    c: Counter = Counter()
    rows = store.by_status("verified")[: limit or None]
    for row in rows:
        job = dict(row)
        try:
            m = score_job(job, profile, search)
        except AIError as e:
            c["ai_error"] += 1
            store.update(job["id"], note=f"fit check failed: {e}")
            continue
        good = (m["score"] >= int(search["min_match_score"]) and m["recommendation"] != "skip"
                and not m["red_flags"])
        note = f"fit {m['score']}/100 ({m['recommendation']}): {m['reasoning']}"
        if m["red_flags"]:
            note += f" | red flags: {'; '.join(m['red_flags'])}"
        store.update(job["id"], status="matched" if good else "skipped", score=m["score"],
                     match_json=json.dumps(m, ensure_ascii=False), note=note)
        c["matched" if good else "skipped"] += 1
    return c


def tailor_all(store: Store, profile: dict, search: dict, limit: int | None = None) -> Counter:
    c: Counter = Counter()
    for row in store.by_status("matched")[: limit or None]:
        job = dict(row)
        try:
            t = tailor(job, profile, search, cover_letter=search.get("cover_letters", True))
        except AIError as e:
            c["ai_error"] += 1
            store.update(job["id"], note=f"tailoring failed: {e}")
            continue
        note = "CV tailored"
        if t["report"]:
            note += f"; fact check: {len(t['report'])} AI suggestion(s) rejected/kept original"
        store.update(job["id"], status="tailored", cv_path=rel(t["cv_path"]), cover_path=rel(t["cover_path"]),
                     packet_dir=rel(t["packet_dir"]), note=note)
        c["tailored"] += 1
    return c
