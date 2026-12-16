"""Tiny stdlib HTTP helper: timeout, retries, size cap, https only."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

MAX_BYTES = 5_000_000
UA = "service-health-dashboard/1.0"


class FetchError(RuntimeError):
    pass


def get_json(url: str, timeout: float = 10, retries: int = 2,
             backoff: float = 1.5):
    if urlparse(url).scheme != "https":
        raise FetchError(f"refusing non-https URL: {url}")
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": "application/json"})
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read(MAX_BYTES).decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = exc
            # 4xx (except 429) will not fix itself on retry.
            if 400 <= exc.code < 500 and exc.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError,
                ValueError) as exc:  # ValueError covers bad JSON/UTF-8
            last = exc
        if attempt < retries:
            time.sleep(backoff * (attempt + 1))
    raise FetchError(f"{url}: {type(last).__name__}: {last}")
