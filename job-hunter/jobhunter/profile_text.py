"""Turns profile.yaml into the text block the AI reads."""
from __future__ import annotations

import yaml


def profile_for_ai(profile: dict) -> str:
    safe = {
        "eligibility": {k: v for k, v in profile.get("eligibility", {}).items()
                        if "salary" not in k},
        "licenses": [{"name": l.get("name"), "expiry": l.get("expiry")} for l in profile.get("licenses", [])],
        "cv": profile.get("cv", {}),
    }
    return yaml.safe_dump(safe, allow_unicode=True, sort_keys=False)
