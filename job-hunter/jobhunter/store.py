"""SQLite store for every job seen, and where it is in the pipeline.

Status flow:
  new -> verified | rejected
  verified -> matched | skipped
  matched -> tailored
  tailored -> applied | needs_input | manual | apply_failed
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  dedupe_key TEXT,
  source TEXT, external_id TEXT,
  company TEXT, title TEXT, location TEXT,
  url TEXT, apply_url TEXT, apply_email TEXT, ats TEXT,
  description TEXT, posted_at TEXT,
  first_seen TEXT, last_seen TEXT,
  status TEXT DEFAULT 'new',
  notes TEXT DEFAULT '[]',
  score INTEGER, match_json TEXT,
  cv_path TEXT, cover_path TEXT, packet_dir TEXT,
  applied_at TEXT, apply_log TEXT
);
CREATE INDEX IF NOT EXISTS idx_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_dedupe ON jobs(dedupe_key);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9؀-ۿ]+", " ", (s or "").lower()).strip()


@dataclass
class Job:
    source: str
    external_id: str
    company: str
    title: str
    location: str
    url: str
    description: str = ""
    apply_url: str = ""
    apply_email: str = ""
    ats: str = ""
    posted_at: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return hashlib.sha1(f"{self.source}|{self.external_id}".encode()).hexdigest()[:16]

    @property
    def dedupe_key(self) -> str:
        return f"{_norm(self.company)}|{_norm(self.title)}"


class Store:
    def __init__(self, path=None):
        DATA_DIR.mkdir(exist_ok=True)
        self.db = sqlite3.connect(path or DATA_DIR / "jobs.db")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(jobs)")}
        for col in ("drive_url", "apply_method"):  # added after the first version
            if col not in cols:
                self.db.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
        self.db.commit()

    def upsert(self, job: Job) -> bool:
        """Insert a newly found job. Returns True if it is new (and not a duplicate)."""
        row = self.db.execute("SELECT id FROM jobs WHERE id=?", (job.id,)).fetchone()
        if row:
            self.db.execute("UPDATE jobs SET last_seen=? WHERE id=?", (now(), job.id))
            self.db.commit()
            return False
        dup = self.db.execute(
            "SELECT id, source FROM jobs WHERE dedupe_key=?", (job.dedupe_key,)
        ).fetchone()
        status = "duplicate" if dup else "new"
        notes = [f"same job as {dup['id']} ({dup['source']})"] if dup else []
        self.db.execute(
            """INSERT INTO jobs (id, dedupe_key, source, external_id, company, title, location,
                 url, apply_url, apply_email, ats, description, posted_at, first_seen, last_seen,
                 status, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (job.id, job.dedupe_key, job.source, job.external_id, job.company, job.title,
             job.location, job.url, job.apply_url or job.url, job.apply_email, job.ats,
             job.description, job.posted_at, now(), now(), status, json.dumps(notes)),
        )
        self.db.commit()
        return not dup

    def by_status(self, *statuses: str) -> list[sqlite3.Row]:
        q = ",".join("?" * len(statuses))
        return self.db.execute(
            f"SELECT * FROM jobs WHERE status IN ({q}) ORDER BY COALESCE(score,0) DESC, first_seen DESC",
            statuses,
        ).fetchall()

    def get(self, job_id: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()

    def all(self) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM jobs ORDER BY COALESCE(score,-1) DESC, first_seen DESC"
        ).fetchall()

    def update(self, job_id: str, note: str | None = None, **fields) -> None:
        if note:
            row = self.get(job_id)
            notes = json.loads(row["notes"] or "[]")
            notes.append(f"{now()[:16]} {note}")
            fields["notes"] = json.dumps(notes, ensure_ascii=False)
        if not fields:
            return
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE jobs SET {sets} WHERE id=?", (*fields.values(), job_id))
        self.db.commit()

    def applied_today(self) -> int:
        today = now()[:10]
        return self.db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status='applied' AND applied_at LIKE ?", (today + "%",)
        ).fetchone()[0]

    def already_applied_to(self, dedupe_key: str) -> bool:
        return bool(self.db.execute(
            "SELECT 1 FROM jobs WHERE dedupe_key=? AND status='applied'", (dedupe_key,)
        ).fetchone())

    def counts(self) -> dict[str, int]:
        return {r[0]: r[1] for r in self.db.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")}


def iter_rows(rows: Iterable[sqlite3.Row]):
    for r in rows:
        yield dict(r)
