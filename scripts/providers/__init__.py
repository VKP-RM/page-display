"""Provider registry. Add new source types here."""
from __future__ import annotations

from .base import GetJson, Provider
from .statuspage import StatuspageProvider

REGISTRY: dict[str, type[Provider]] = {
    StatuspageProvider.type: StatuspageProvider,
    # "datadog": DatadogProvider,   # read DD keys from os.environ inside fetch()
    # "webhook": WebhookProvider,   # e.g. read events committed/stored by a receiver
}


def build_provider(cfg: dict, get_json: GetJson) -> Provider:
    try:
        cls = REGISTRY[cfg["type"]]
    except KeyError:
        raise ValueError(f"unknown provider type {cfg.get('type')!r} "
                         f"for service {cfg.get('id')!r}") from None
    return cls(cfg, get_json)
