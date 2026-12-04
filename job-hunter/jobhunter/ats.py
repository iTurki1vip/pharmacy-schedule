"""Recognise which applicant-tracking system an apply link belongs to."""
from __future__ import annotations

from urllib.parse import urlparse

ATS_HOSTS = {
    "greenhouse": ("greenhouse.io",),
    "lever": ("lever.co",),
    "workday": ("myworkdayjobs.com", "myworkdaysite.com"),
    "smartrecruiters": ("smartrecruiters.com",),
    "ashby": ("ashbyhq.com",),
    "successfactors": ("successfactors.com", "successfactors.eu", "sapsf.com"),
    "taleo": ("taleo.net",),
    "oracle": ("oraclecloud.com",),
    "workable": ("workable.com",),
    "bayt": ("bayt.com",),
    "linkedin": ("linkedin.com",),
    "indeed": ("indeed.com",),
    "gulftalent": ("gulftalent.com",),
    "naukrigulf": ("naukrigulf.com",),
    "jadarat": ("jadarat.sa",),
    "glassdoor": ("glassdoor.com",),
}

# Systems where a fully automatic submission is realistic: a public form, no account.
AUTO_APPLY_ATS = {"greenhouse", "lever", "smartrecruiters", "ashby", "workable"}

# Sites whose terms forbid automated applying or that need your personal login.
# The tool prepares everything for these, and you click submit yourself.
MANUAL_ONLY = {"linkedin", "indeed", "bayt", "glassdoor", "jadarat", "gulftalent",
               "naukrigulf", "workday", "successfactors", "taleo", "oracle"}


def detect(url: str) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    for name, suffixes in ATS_HOSTS.items():
        if any(host == s or host.endswith("." + s) for s in suffixes):
            return name
    return "other"


def host_of(url: str) -> str:
    return (urlparse(url or "").hostname or "").lower().removeprefix("www.")
