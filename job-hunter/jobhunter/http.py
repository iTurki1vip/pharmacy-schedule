"""Shared HTTP session with polite defaults and retries."""
from __future__ import annotations

import time

import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept-Language": "en,ar;q=0.8"})


def request(method: str, url: str, *, retries: int = 3, timeout: int = 30, **kw) -> requests.Response:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            r = _session.request(method, url, timeout=timeout, **kw)
            if r.status_code in (429, 502, 503, 504):
                time.sleep(2 ** attempt * 2)
                continue
            return r
        except requests.RequestException as e:
            last = e
            time.sleep(2 ** attempt)
    if last:
        raise last
    return r  # the last throttled response


def get(url: str, **kw) -> requests.Response:
    return request("GET", url, **kw)


def post(url: str, **kw) -> requests.Response:
    return request("POST", url, **kw)
