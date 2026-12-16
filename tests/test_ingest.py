import json, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import ingest  # noqa: E402
from providers.base import worst  # noqa: E402

CFG = ingest.load_config(HERE.parent / "config" / "services.json")
FIX = {
    "github": json.loads((HERE / "fixtures/github_summary.json").read_text()),
    "launchdarkly": json.loads((HERE / "fixtures/launchdarkly_summary.json").read_text()),
    "claude": json.loads((HERE / "fixtures/claude_summary.json").read_text()),
}

def fake_http(url):
    if "githubstatus" in url:
        return FIX["github"]
    if "launchdarkly" in url:
        return FIX["launchdarkly"]
    if "status.claude.com" in url:
        return FIX["claude"]
    raise AssertionError(url)

def by_id(doc):
    return {s["id"]: s for s in doc["services"]}

class IngestTests(unittest.TestCase):
    def test_worst_ordering(self):
        self.assertEqual(worst(["operational", "unknown"]), "unknown")
        self.assertEqual(worst(["unknown", "degraded"]), "degraded")
        self.assertEqual(worst(["degraded", "outage", "operational"]), "outage")
        self.assertEqual(worst([]), "unknown")

    def test_github_normalization(self):
        s = by_id(ingest.collect(CFG, fake_http))["github"]
        self.assertEqual(s["status"], "degraded")
        comps = {c["name"]: c["status"] for c in s["components"]}
        self.assertEqual(comps["Actions"], "degraded")
        self.assertEqual(comps["Copilot"], "degraded")  # partial_outage
        self.assertEqual(comps["Git Operations"], "operational")
        self.assertEqual(len(s["incidents"]), 1)          # resolved one dropped
        self.assertTrue(s["summary"].startswith("Disruption"))
        self.assertEqual(s["updatedAt"], "2026-12-16T16:40:00.000Z")

    def test_launchdarkly_duplicate_component_takes_worst(self):
        s = by_id(ingest.collect(CFG, fake_http))["launchdarkly"]
        comps = {c["name"]: c["status"] for c in s["components"]}
        self.assertEqual(comps["Query API"], "outage")
        self.assertEqual(comps["Flag Delivery Network"], "operational")
        self.assertEqual(comps["Server-side Streaming API"], "operational")
        # page indicator is "none" but a tracked component is down -> outage
        self.assertEqual(s["status"], "outage")
        self.assertEqual(s["summary"], "Affected: Query API")

    def test_claude_patterns_match_every_tracked_component(self):
        s = by_id(ingest.collect(CFG, fake_http))["claude"]
        self.assertEqual(s["status"], "operational")
        self.assertEqual([c["name"] for c in s["components"]],
                         ["claude.ai", "Console", "API", "Claude Code", "Cowork"])
        self.assertTrue(all(c["status"] == "operational" for c in s["components"]))

    def test_upstream_failure_falls_back_to_unknown(self):
        def flaky(url):
            if "launchdarkly" in url:
                raise TimeoutError("timed out")
            return fake_http(url)
        doc = ingest.collect(CFG, flaky)
        s = by_id(doc)
        self.assertEqual(s["launchdarkly"]["status"], "unknown")
        self.assertIn("TimeoutError", s["launchdarkly"]["error"])
        self.assertTrue(all(c["status"] == "unknown" for c in s["launchdarkly"]["components"]))
        self.assertEqual(s["github"]["status"], "degraded")  # unaffected

    def test_malformed_payload_is_unknown(self):
        doc = ingest.collect(CFG, lambda url: {"hello": "world"})
        self.assertTrue(all(s["status"] == "unknown" for s in doc["services"]))

    def test_unmatched_component_is_unknown_but_not_service_status(self):
        cfg = json.loads(json.dumps(CFG[1]))
        cfg["components"].append({"label": "Gone", "match": "^does not exist$"})
        s = ingest.collect_one(cfg, fake_http)
        self.assertEqual({c["name"]: c["status"] for c in s["components"]}["Gone"], "unknown")
        self.assertEqual(s["status"], "outage")

    def test_tracked_scope_ignores_page_indicator(self):
        cfg = json.loads(json.dumps(CFG[0])); cfg["scope"] = "tracked"
        payload = json.loads(json.dumps(FIX["github"]))
        for c in payload["components"]:
            c["status"] = "operational"
        s = ingest.collect_one(cfg, lambda u: payload)
        self.assertEqual(s["status"], "operational")  # page says minor, tracked all fine

    def test_schema_and_output_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "nested" / "status.json"
            ingest.write_atomic(out, ingest.collect(CFG, fake_http))
            doc = json.loads(out.read_text())
            self.assertRegex(doc["lastUpdated"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            for s in doc["services"]:
                self.assertIn(s["status"], ("operational", "degraded", "outage", "unknown"))
                for key in ("id", "name", "summary", "components", "updatedAt"):
                    self.assertIn(key, s)
                for c in s["components"]:
                    self.assertEqual(set(c), {"name", "status"})
            self.assertEqual(list(Path(d, "nested").iterdir()), [out])  # no temp left

    def test_bad_config(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"; p.write_text('{"services":[{"id":"x"}]}')
            self.assertEqual(ingest.main(["--config", str(p), "--output", str(Path(d)/"o.json")]), 2)

if __name__ == "__main__":
    unittest.main()
