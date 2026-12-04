"""Job sources. Each module exposes fetch(search_cfg) -> list[Job]."""
from __future__ import annotations

import logging

from . import ats_boards, jsearch, serpapi, workday

log = logging.getLogger(__name__)


def discover_all(search: dict):
    srcs = search.get("sources", {})
    fetchers = [
        ("jsearch", lambda: jsearch.fetch(search) if srcs.get("jsearch", {}).get("enabled") else []),
        ("serpapi", lambda: serpapi.fetch(search) if srcs.get("serpapi", {}).get("enabled") else []),
        ("workday", lambda: workday.fetch(search)),
        ("greenhouse", lambda: ats_boards.greenhouse(search)),
        ("lever", lambda: ats_boards.lever(search)),
        ("smartrecruiters", lambda: ats_boards.smartrecruiters(search)),
    ]
    for name, fn in fetchers:
        try:
            jobs = fn()
            log.info("%s: %d jobs", name, len(jobs))
            yield name, jobs, None
        except Exception as e:  # one broken source must not stop the others
            log.warning("%s failed: %s", name, e)
            yield name, [], str(e)
