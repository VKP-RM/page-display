"""Shared types and helpers for status providers.

A provider turns one upstream source into one normalized service dict:

    {id, name, status, summary, components[{name,status}], updatedAt,
     url, incidents[...], error?}

To add a source: subclass Provider, implement fetch(), register it in
providers/__init__.py. Secrets (e.g. a Datadog API key) must be read from
os.environ inside fetch() -- they exist only in the Actions runner and never
reach status.json or the browser.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

STATUSES = ("operational", "degraded", "outage", "unknown")
# Higher = worse. "unknown" outranks "operational" so a blind spot is never
# shown as green, but never outranks a confirmed problem.
_RANK = {"operational": 0, "unknown": 1, "degraded": 2, "outage": 3}

GetJson = Callable[[str], object]


def worst(statuses, default: str = "unknown") -> str:
    statuses = list(statuses)
    if not statuses:
        return default
    return max(statuses, key=lambda s: _RANK.get(s, 1))


def iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clip(text, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def make_service(cfg: dict, status: str, summary: str, components: list,
                 updated_at: str | None = None, incidents: list | None = None,
                 error: str | None = None) -> dict:
    svc = {
        "id": cfg["id"],
        "name": cfg["name"],
        "status": status if status in STATUSES else "unknown",
        "summary": clip(summary, 240),
        "components": components,
        "updatedAt": updated_at or iso_now(),
        "url": cfg.get("url", ""),
        "incidents": incidents or [],
    }
    if error:
        svc["error"] = clip(error, 200)
    return svc


def unknown_service(cfg: dict, error: str) -> dict:
    """Fallback used when an upstream fails: everything becomes 'unknown'."""
    comps = [{"name": c["label"], "status": "unknown"}
             for c in cfg.get("components", [])]
    return make_service(cfg, "unknown",
                        "Status unavailable: could not read upstream source.",
                        comps, error=error)


class Provider:
    type = "base"

    def __init__(self, cfg: dict, get_json: GetJson):
        self.cfg = cfg
        self.get_json = get_json

    def fetch(self) -> dict:  # pragma: no cover - interface
        raise NotImplementedError

    def list_components(self) -> list[str]:
        raise NotImplementedError
