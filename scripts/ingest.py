#!/usr/bin/env python3
"""Collect service health from every configured source into docs/status.json.

    python scripts/ingest.py                       # normal run
    python scripts/ingest.py --list-components github   # print upstream names
    python scripts/ingest.py --strict              # exit 1 if any service failed

A failing/timed-out upstream never aborts the run: that service is emitted as
"unknown" and the others are still written. Exit code 2 = bad config.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from providers import build_provider  # noqa: E402
from providers.base import GetJson, iso_now, unknown_service  # noqa: E402
from providers.http import get_json as http_get_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_VERSION = 1


def load_config(path: Path) -> list[dict]:
    services = json.loads(path.read_text(encoding="utf-8")).get("services", [])
    seen = set()
    for s in services:
        for key in ("id", "name", "type"):
            if not s.get(key):
                raise ValueError(f"service missing {key!r}: {s}")
        if s["id"] in seen:
            raise ValueError(f"duplicate service id {s['id']!r}")
        seen.add(s["id"])
    return services


def collect_one(cfg: dict, http: GetJson) -> dict:
    try:
        return build_provider(cfg, http).fetch()
    except Exception as exc:  # noqa: BLE001 - isolate every upstream failure
        return unknown_service(cfg, f"{type(exc).__name__}: {exc}")


def collect(services: list[dict], http: GetJson = http_get_json) -> dict:
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(services)))) as pool:
        results = list(pool.map(lambda c: collect_one(c, http), services))
    return {"schemaVersion": SCHEMA_VERSION, "lastUpdated": iso_now(),
            "services": results}


def write_atomic(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", type=Path, default=ROOT / "config" / "services.json")
    ap.add_argument("--output", type=Path, default=ROOT / "docs" / "status.json")
    ap.add_argument("--list-components", metavar="SERVICE_ID")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)

    try:
        services = load_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2

    if args.list_components:
        cfg = next((s for s in services if s["id"] == args.list_components), None)
        if not cfg:
            print(f"no such service: {args.list_components}", file=sys.stderr)
            return 2
        for name in build_provider(cfg, http_get_json).list_components():
            print(name)
        return 0

    doc = collect(services)
    write_atomic(args.output, doc)

    failed = [s for s in doc["services"] if s.get("error")]
    for s in doc["services"]:
        print(f"{s['id']:<14} {s['status']:<12} {s['summary']}")
    for s in failed:
        print(f"::warning::{s['id']} fell back to unknown: {s['error']}")
    print(f"wrote {args.output} ({doc['lastUpdated']})")
    return 1 if (failed and args.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
