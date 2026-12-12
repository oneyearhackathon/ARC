"""Strategy agent: state parsing and the request bounds. No network, no Claude calls."""
import json
import tempfile
import unittest
from pathlib import Path

from groundseg.strategy import requests as rq
from groundseg.strategy import state

BRIEF = """# Sim state at tick 1182

- Cash: $3,235,250  ·  credit debt: $0

## Assemblies

- `asm-37205` Lifter-2 at `earth_azores` — link high_gain_pass, health 0.98, fuel 0.0 t, fault True

## Last 15 receipts

- t709 OK scrapped 'ComputeSat-1' (asm-37158) at leo_return
- t700 FAIL launch_transit rejected: weather scrub

## Last 10 events

- t975 [warning] TELEMETRY ANOMALY [solar_array] on Lifter-2
- t664 [info] Conjunction avoided at leo_return
"""

GOOD = {"slug": "dust sweep", "why": "clear the dust fault", "est_cost_usd": 0, "urgency_ticks": 50,
        "evidence": "t975 warning: 35% obscuration on Lifter-2",
        "actions_json": json.dumps([{"kind": "set_policy", "assembly_id": "asm-37205", "duty_cycle": 0.5}])}


class StateTest(unittest.TestCase):
    def test_parse_brief(self):
        s = state.parse_state_md(BRIEF)
        self.assertEqual(s["tick"], 1182)
        self.assertEqual(s["cash"], 3235250.0)
        self.assertEqual(len(s["assemblies"]), 1)
        self.assertEqual([r["ok"] for r in s["receipts"]], [True, False])
        self.assertEqual(s["events"][0]["severity"], "warning")

    def test_trigger_signature_tracks_failures_and_alerts_only(self):
        s = state.parse_state_md(BRIEF)
        sig = state.trigger_signature(s)
        self.assertIn("weather scrub", sig)
        self.assertIn("solar_array", sig)
        self.assertNotIn("Conjunction avoided", sig)
        s["receipts"].append({"tick": 1200, "ok": False, "summary": "refuel failed"})
        self.assertNotEqual(sig, state.trigger_signature(s))


class RequestBoundsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = rq.REQUESTS_DIR
        rq.REQUESTS_DIR = Path(self.tmp.name)

    def tearDown(self):
        rq.REQUESTS_DIR = self.old
        self.tmp.cleanup()

    def test_good_proposal_is_filed_in_claude_md_format(self):
        r = rq.RequestWriter(cost_cap_usd=50000).file(GOOD, tick=1182, now=1_000_000)
        self.assertIn("filed", r)
        body = json.loads(next(Path(self.tmp.name).glob("*.json")).read_text())
        for k in ("requested_by", "why", "actions", "est_cost_usd", "evidence", "urgency_ticks"):
            self.assertIn(k, body)
        self.assertEqual(body["actions"][0]["kind"], "set_policy")

    def test_rejects_out_of_bounds(self):
        w = rq.RequestWriter(cost_cap_usd=50000)
        cases = {
            "above cap": dict(GOOD, est_cost_usd=60000),
            "needs a human": dict(GOOD, actions_json=json.dumps([{"kind": "draw_credit", "amount": 1}])),
            "unknown action kind": dict(GOOD, actions_json=json.dumps([{"kind": "warp_drive"}])),
            "missing": dict(GOOD, actions_json=json.dumps([{"kind": "set_policy"}])),
            "evidence missing": dict(GOOD, evidence=" "),
            "not valid JSON": dict(GOOD, actions_json="[{"),
            "max": dict(GOOD, actions_json=json.dumps([json.loads(GOOD["actions_json"])[0]] * 5)),
        }
        for expect, prop in cases.items():
            r = w.file(prop, tick=1, now=1_000_000)
            self.assertIn(expect, r.get("skipped", ""), prop)
        self.assertEqual(list(Path(self.tmp.name).glob("*.json")), [])

    def test_no_duplicates_and_rate_limit(self):
        w = rq.RequestWriter()
        self.assertIn("filed", w.file(GOOD, 1, now=1_000_000))
        self.assertIn("already filed", w.file(GOOD, 2, now=1_000_000 + 3600)["skipped"])
        other = dict(GOOD, actions_json=json.dumps([{"kind": "set_policy", "assembly_id": "asm-1", "enabled": False}]))
        self.assertIn("rate limit", w.file(other, 3, now=1_000_000 + 60)["skipped"])
        self.assertIn("filed", w.file(other, 4, now=1_000_000 + 700))
        # a restarted agent sees what is already on disk
        self.assertIn("already filed", rq.RequestWriter().file(GOOD, 5, now=2_000_000)["skipped"])

    def test_dry_run_writes_nothing(self):
        r = rq.RequestWriter(dry_run=True).file(GOOD, 1, now=1_000_000)
        self.assertEqual(r["skipped"], "dry run")
        self.assertEqual(list(Path(self.tmp.name).glob("*.json")), [])


if __name__ == "__main__":
    unittest.main()
