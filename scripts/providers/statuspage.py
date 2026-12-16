"""Atlassian Statuspage provider (githubstatus.com, status.launchdarkly.com, ...).

Uses the public, unauthenticated v2 API documented at <status-page>/api:
  GET /api/v2/summary.json -> page, status{indicator,description},
                              components[], incidents[], scheduled_maintenances[]
"""
from __future__ import annotations

import re

from .base import Provider, clip, make_service, worst

COMPONENT_MAP = {
    "operational": "operational",
    "degraded_performance": "degraded",
    "partial_outage": "degraded",
    "major_outage": "outage",
    "under_maintenance": "degraded",
}
# Page-level rollup. Statuspage describes "major" as a partial outage and
# "critical" as a major outage; adjust here if you want a stricter view.
INDICATOR_MAP = {
    "none": "operational",
    "minor": "degraded",
    "major": "degraded",
    "critical": "outage",
    "maintenance": "degraded",
}
IMPACT_RANK = {"none": 0, "minor": 1, "major": 2, "critical": 3}
ACTIVE_MAINTENANCE = {"in_progress", "verifying"}
CLOSED_INCIDENT = {"resolved", "postmortem"}


def _norm(value) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


class StatuspageProvider(Provider):
    type = "statuspage"

    def _summary(self) -> dict:
        url = self.cfg["url"].rstrip("/") + "/api/v2/summary.json"
        data = self.get_json(url)
        if (not isinstance(data, dict)
                or not isinstance(data.get("status"), dict)
                or not isinstance(data.get("components"), list)):
            raise ValueError("unexpected Statuspage payload shape")
        return data

    def list_components(self) -> list[str]:
        return [c.get("name", "?") for c in self._summary()["components"]]

    def fetch(self) -> dict:
        data = self._summary()
        upstream = [c for c in data["components"] if isinstance(c, dict)]

        # --- tracked components -------------------------------------------
        components, matched_statuses = [], []
        for spec in self.cfg.get("components", []):
            pattern = re.compile(spec["match"], re.IGNORECASE)
            hits = [COMPONENT_MAP.get(_norm(c.get("status")), "unknown")
                    for c in upstream if pattern.search(str(c.get("name", "")))]
            if hits:
                status = worst(hits)
                matched_statuses.append(status)
            else:
                # Renamed/removed upstream: show unknown, but don't let a
                # config problem colour the whole service.
                status = "unknown"
                print(f"::warning::{self.cfg['id']}: no component matches "
                      f"{spec['match']!r}")
            components.append({"name": spec["label"], "status": status})

        # --- incidents & maintenance --------------------------------------
        incidents = []
        for inc in data.get("incidents") or []:
            if _norm(inc.get("status")) in CLOSED_INCIDENT:
                continue
            updates = inc.get("incident_updates") or []
            incidents.append({
                "kind": "incident",
                "name": clip(inc.get("name"), 160),
                "status": _norm(inc.get("status")),
                "impact": _norm(inc.get("impact")) or "none",
                "updatedAt": inc.get("updated_at") or inc.get("created_at"),
                "url": inc.get("shortlink") or "",
                "latest": clip(updates[0].get("body") if updates else "", 300),
            })
        # Newest first, then most severe first (sort is stable).
        incidents.sort(key=lambda i: str(i["updatedAt"] or ""), reverse=True)
        incidents.sort(key=lambda i: -IMPACT_RANK.get(i["impact"], 0))
        for m in data.get("scheduled_maintenances") or []:
            if _norm(m.get("status")) not in ACTIVE_MAINTENANCE:
                continue
            updates = m.get("incident_updates") or []
            incidents.append({
                "kind": "maintenance",
                "name": clip(m.get("name"), 160),
                "status": _norm(m.get("status")),
                "impact": _norm(m.get("impact")) or "none",
                "updatedAt": m.get("updated_at"),
                "url": m.get("shortlink") or "",
                "latest": clip(updates[0].get("body") if updates else "", 300),
            })

        # --- overall status ------------------------------------------------
        page_status = INDICATOR_MAP.get(
            _norm(data["status"].get("indicator")), "unknown")
        if self.cfg.get("scope") == "tracked":
            status = worst(matched_statuses)
        else:
            status = worst([page_status, *matched_statuses])

        # --- summary -------------------------------------------------------
        real = [i for i in incidents if i["kind"] == "incident"]
        maint = [i for i in incidents if i["kind"] == "maintenance"]
        if real:
            summary = real[0]["name"]
            if len(real) > 1:
                summary += f" (+{len(real) - 1} more)"
        elif maint:
            summary = f"Maintenance in progress: {maint[0]['name']}"
        else:
            affected = [c["name"] for c in components
                        if c["status"] in ("degraded", "outage")]
            if affected:  # tracked component is bad but the vendor rollup isn't
                summary = "Affected: " + ", ".join(affected)
            else:
                summary = (data["status"].get("description")
                           or "No details provided")

        updated = (data.get("page") or {}).get("updated_at")
        return make_service(self.cfg, status, summary, components,
                            updated_at=updated, incidents=incidents)
