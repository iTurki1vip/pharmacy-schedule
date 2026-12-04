"""Loads config/profile.yaml and config/search.yaml and checks they are usable."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(ROOT / ".env")


_load_env()


class ConfigError(Exception):
    pass


def _load_yaml(name: str) -> dict:
    path = CONFIG_DIR / name
    if not path.exists():
        raise ConfigError(
            f"{path} is missing. Copy {name.replace('.yaml', '.example.yaml')} to {name} and fill it in."
        )
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_profile() -> dict:
    p = _load_yaml("profile.yaml")
    personal = p.get("personal") or {}
    for key in ("first_name", "last_name", "email", "phone"):
        if not str(personal.get(key, "")).strip():
            raise ConfigError(f"profile.yaml: personal.{key} is empty")
    cv = p.get("cv") or {}
    ids: set[str] = set()
    for s in cv.get("summaries", []):
        _unique(ids, s["id"])
    for exp in cv.get("experience", []):
        _unique(ids, exp["id"])
        for b in exp.get("bullets", []):
            _unique(ids, b["id"])
    p.setdefault("answers", [])
    p.setdefault("licenses", [])
    p.setdefault("eligibility", {})
    return p


def _unique(seen: set[str], i: str) -> None:
    if i in seen:
        raise ConfigError(f"profile.yaml: id '{i}' is used twice; every id must be unique")
    seen.add(i)


def load_search() -> dict:
    s = _load_yaml("search.yaml")
    s.setdefault("queries", ["pharmacist"])
    s.setdefault("sources", {})
    s.setdefault("max_posting_age_days", 30)
    s.setdefault("min_match_score", 65)
    s.setdefault("max_applications_per_day", 25)
    s.setdefault("ai", {}).setdefault("model", "claude-opus-5-5")
    return s


def rel(p) -> str | None:
    """Store paths relative to the project so the same database works locally and in the cloud."""
    if not p:
        return None
    p = Path(p)
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


def abspath(p) -> Path | None:
    if not p:
        return None
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def env(name: str) -> str | None:
    v = os.environ.get(name, "").strip()
    return v or None
