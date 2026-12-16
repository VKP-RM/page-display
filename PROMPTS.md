# Rebuild prompts

Prompts for Claude Code, Cursor or any coding agent to rebuild this dashboard in an empty repo. Paste the **Shared spec** first, then **either** publishing block (A: GitHub Actions deploy, B: gh-pages branch), in one message.

Verified during the original build: GitHub, LaunchDarkly and Claude publish Atlassian Statuspage feeds. Cursor's status moved to status.x.ai and its JSON format is not verified, so the spec tells the agent to check first.

## Shared spec

```
Build a unified service health dashboard for GitHub Pages. Search the official docs first (GitHub Pages, Atlassian Statuspage API, any GitHub Action you use) before designing; do not rely on memory for versions or limits.

Constraints: no iframes, no screenshots, no secrets in client code. Python 3.9+ stdlib only for ingestion; vanilla HTML/CSS/JS for the page; no build step.

1. Data: scripts/ingest.py reads config/services.json and writes docs/status.json:
   {schemaVersion:1, lastUpdated:<UTC ISO>, services:[{id,name,status,summary,components:[{name,status}],updatedAt,url,incidents:[{kind,name,status,impact,updatedAt,url,latest}],error?}]}
   status is operational|degraded|outage|unknown. Worst-of order: outage > degraded > unknown > operational.
2. Modular providers in scripts/providers/ (base.py, http.py, statuspage.py, registry in __init__.py). The Statuspage provider reads <url>/api/v2/summary.json. Map degraded_performance/partial_outage/under_maintenance -> degraded and major_outage -> outage; page indicator none -> operational, minor/major -> degraded, critical -> outage. Components are tracked as {label, match-regex}; a pattern that matches nothing shows unknown and logs a ::warning:: without changing the service status. Support scope "page" (default) or "tracked". Secrets for future sources are read from os.environ in the ingest step only.
3. Failure handling: isolate every upstream in its own try/except; timeout 10 s, 2 retries, https only, 5 MB cap. On failure the service becomes unknown with an error note and the run still exits 0 (--strict exits 1). Write status.json atomically. Add --list-components <id>.
4. Services: GitHub https://www.githubstatus.com (Git Operations, API Requests, Webhooks, Issues, Pull Requests, Actions, Packages, Pages, Codespaces, Copilot); LaunchDarkly https://status.launchdarkly.com (Flag Delivery Network, Server-side streaming API, Client-side streaming API, Query API, Web app); Claude https://status.claude.com (claude.ai, Claude Console, Claude API, Claude Code, Claude Cowork). Cursor: its status moved to https://status.x.ai (RSS at /feed.xml); check the real feed format before adding it, and if it is not Statuspage write a small provider for it.
5. Frontend docs/index.html + style.css + app.js: overall summary bar, last-checked time, a card per service with a status badge (icon + text, not colour alone), collapsible component list (open when something is affected), incident notes, stale-data warning (more than 30 min old), refresh every 60 s, light/dark, mobile. Render ALL data with textContent (never innerHTML) and only open https links.
6. Tests (unittest, offline, synthetic Statuspage fixtures): normalization, worst-of, duplicate component names, failure fallback, malformed payload, unmatched pattern, atomic write.
7. README: setup, local run, adding a service, caveats. docs/status.json is gitignored (generated).
8. Verify before finishing: run the tests and the ingest, render the page in headless Chrome (light, dark, mobile), and test hostile input for XSS.
```

## A. Publishing with GitHub Actions

```
PUBLISHING (GitHub Actions deploy):
Workflow .github/workflows/update-status.yml. Triggers: workflow_dispatch only (add a schedule such as cron "3-59/5 * * * *" and a push trigger only when I ask). Job "build" on ubuntu-latest (GitHub-hosted, not self-hosted): checkout, setup-python, unit tests, run ingest, sanity-check status.json, actions/upload-pages-artifact@v3 with path docs. Job "deploy": needs build, permissions pages: write and id-token: write, environment github-pages, actions/deploy-pages@v4. No commits to the repo. Setup afterwards: Settings -> Pages -> Source: GitHub Actions. Confirm current action versions in their docs.
```

## B. Publishing from a branch

```
PUBLISHING (from a gh-pages branch):
Workflow .github/workflows/update-status.yml. Triggers: workflow_dispatch only. If I later ask for a schedule, use no more often than every 10 minutes (branch-based Pages has a soft limit of 10 builds per hour), e.g. "3-59/10 * * * *". permissions: contents: write. One job on ubuntu-latest (GitHub-hosted): checkout with persist-credentials: false, setup-python, unit tests, run ingest, sanity-check status.json, then publish: copy docs/ to a temp dir, add an empty .nojekyll, `git init -b gh-pages`, make ONE commit as github-actions[bot], and `git push --force` to the gh-pages branch of this repo with the GITHUB_TOKEN. Force-pushing a single orphan commit each run keeps history from growing and keeps main clean. Add a concurrency group so publishes never overlap.
Setup afterwards: run the workflow once (it creates gh-pages), then Settings -> Pages -> Source: Deploy from a branch -> gh-pages -> / (root). A free plan needs a public repo.
Verify, do not assume: GitHub's docs say pushes made with GITHUB_TOKEN do not trigger a Pages build. In the original build they did (a "pages build and deployment" run started seconds after each publish). Check this still holds; if not, push with a PAT stored as a repo secret, or switch to the Actions deploy.
Also test the publish step twice against a local bare repo and confirm exactly one commit on gh-pages.
```

## Later, if wanted

- Alerts: compare the new status.json with the last published one and post to a Teams/Slack webhook (secret in repo secrets) only on a change, plus a "recovered" message.
- Self-hosted sources (for example an internal Liquibase server) cannot be reached from GitHub-hosted runners. Run the ingest from Jenkins or an internal cron and push the result to gh-pages.
