# Service Health Dashboard

Unified health page for tools you administer (GitHub and LaunchDarkly to start), hosted on GitHub Pages.

- No iframes, no screenshots: a scheduled GitHub Action polls each vendor's public status API, normalizes the result into `docs/status.json`, and publishes `docs/` to the `gh-pages` branch (one force-pushed commit, so no history growth). Pages serves that branch. The page only reads that one static file.
- No secrets in the browser: ingestion runs in the Actions runner. Any future token lives in repo secrets and never reaches `status.json`.

```
.github/workflows/update-status.yml   manual only (cron commented out for the demo); ingest -> publish to gh-pages
config/services.json                  what to monitor and which components to show
scripts/ingest.py                     entry point; isolates failures, writes status.json atomically
scripts/providers/                    base.py (schema helpers), statuspage.py, http.py, __init__.py (registry)
docs/                                 index.html, style.css, app.js  (status.json is generated)
tests/                                offline unit tests + synthetic Statuspage fixtures
```

## Set up (once)

1. Push this repo to GitHub.
2. **Actions -> Update service status -> Run workflow** (this creates the `gh-pages` branch).
3. **Settings -> Pages -> Build and deployment -> Source: Deploy from a branch -> `gh-pages` / `(root)` -> Save.**

Pages on a private repo needs a paid plan; on the free plan the repo must be public.

## Run locally

```bash
python scripts/ingest.py                       # needs network; Python 3.9+, stdlib only
python -m http.server -d docs 8000             # open http://localhost:8000
python -m unittest discover -s tests -v        # offline tests
python scripts/ingest.py --list-components github    # print the vendor's real component names
```

If an upstream is unreachable, that service becomes `unknown` and the run still succeeds (`--strict` makes it exit 1 instead).

## `status.json`

```jsonc
{
  "schemaVersion": 1,
  "lastUpdated": "2026-12-16T17:26:45Z",          // when the poll ran (UTC)
  "services": [{
    "id": "github", "name": "GitHub",
    "status": "operational | degraded | outage | unknown",
    "summary": "Disruption with some GitHub services",
    "components": [{ "name": "Actions", "status": "degraded" }],
    "updatedAt": "2026-12-16T16:40:00.000Z",       // provider's own last-update time
    // additions beyond the minimum schema:
    "url": "https://www.githubstatus.com",
    "incidents": [{ "kind": "incident|maintenance", "name": "", "status": "", "impact": "", "updatedAt": "", "url": "", "latest": "" }],
    "error": "only present when the fetch failed"
  }]
}
```

Mapping (edit the constants in `providers/statuspage.py`): `degraded_performance`, `partial_outage`, `under_maintenance` -> `degraded`; `major_outage` -> `outage`. Worst-of ordering is outage > degraded > unknown > operational, so a blind spot is never shown green.

`"scope": "page"` (default) uses the vendor's overall rollup together with your tracked components. `"scope": "tracked"` considers only the components you listed, which is useful when you don't use most of a vendor's products.

## Add another tool

- **Another Statuspage-based vendor** (Datadog, Atlassian, Slack, many others): add an entry to `config/services.json` with `"type": "statuspage"`, its `url`, and `components` as `{label, match}` where `match` is a case-insensitive regex on the vendor's component name. A pattern that matches nothing shows `unknown` for that component and logs a workflow warning (typically a vendor rename).
- **A different kind of source** (Datadog monitors API, webhook events): subclass `Provider` in `scripts/providers/`, implement `fetch()` returning `make_service(...)`, and register it in `providers/__init__.py`. Read credentials from `os.environ` and pass them via `env:` on the ingest step in the workflow.

## Things to know

- Branch-based Pages has a soft limit of 10 builds/hour, hence a 10-minute cadence. Docs state that pushes made with the built-in `GITHUB_TOKEN` may not trigger a Pages build; if the site stops updating, either use a PAT secret for the push or switch back to a deploy-pages workflow.
- GitHub's `schedule` trigger is best-effort: runs can be delayed under load, only the default branch is used, and in a **public** repo scheduled workflows are disabled after 60 days without repo activity. The page shows a warning if data is more than 30 minutes old.
- `status.json` is public once deployed. Don't add anything to it you wouldn't publish.
- Test fixtures in `tests/fixtures/` are synthetic, written from the documented Statuspage schema.
