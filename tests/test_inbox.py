"""Operator inbox: requests are taken once, metered calls never repeat, results land in done/."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from groundseg.control.inbox import Inbox
from groundseg.db import DB


class FakeClient:
    def __init__(self):
        self.calls = []

    def telemetry(self, full=False):
        self.calls.append(("telemetry", full))
        return {"tick": 4400, "team": {"name": "ARC", "team_hash": "sr-secret", "members": ["x"]}}

    def test_stand_flight(self, **body):
        self.calls.append(("stand_flight", body))
        return {"ok": True, "tick": 4400}


class FakeDaemon:
    def __init__(self, db):
        self.db, self.client, self.queued, self.camps = db, FakeClient(), [], []

    def new_campaign(self, **over):
        self.camps.append(over)
        return dict(over, id=f"c{len(self.camps)}-test")

    def enqueue(self, key, actions, cb=None, ctx=None):
        if any(q[0] == key for q in self.queued):
            return False
        self.queued.append((key, actions, cb, ctx))
        return True


class TestInbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.d = FakeDaemon(DB(str(root / "t.db")))
        self.box = Inbox(self.d, root / "inbox")
        self.box.dir.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def drop(self, name, req):
        (self.box.dir / name).write_text(json.dumps(req))

    def result(self, name):
        return json.loads((self.box.done / name).read_text())["result"]

    def test_campaign_and_moved_to_done(self):
        self.drop("a.json", {"kind": "campaign", "params": {"cargo_only": True}})
        self.box.poll(10)
        self.assertEqual(self.d.camps, [{"cargo_only": True}])
        self.assertFalse((self.box.dir / "a.json").exists())
        self.assertEqual(self.result("a.json")["campaign_id"], "c1-test")

    def test_snapshot_taken_once_and_redacted(self):
        self.drop("s.json", {"kind": "snapshot"})
        self.box.poll(10)
        # the same name dropped again (e.g. a re-upload) must not buy a second snapshot
        self.drop("s.json", {"kind": "snapshot"})
        self.box.poll(11)
        self.assertEqual(self.d.client.calls, [("telemetry", False)])
        snap = (self.box.done / "s.snapshot.json").read_text()
        self.assertNotIn("sr-secret", snap)
        self.assertNotIn("sr-secret", json.dumps([dict(r) for r in self.d.db.q("SELECT data FROM snapshots")]))

    def test_actions_queued_then_settled(self):
        self.drop("b.json", {"kind": "actions", "actions": [{"kind": "noop"}]})
        self.box.poll(10)
        key, acts, cb, ctx = self.d.queued[0]
        self.assertEqual((key, cb), ("inbox-b", "cb_inbox"))
        self.assertEqual(self.result("b.json")["status"], "queued")
        self.box.settle(ctx["file"], [{"ok": True, "summary": "noop"}], None)
        r = self.result("b.json")
        self.assertTrue(r["ok"])
        self.assertEqual(r["status"], "settled")

    def test_stand_not_repeated_after_crash(self):
        self.drop("t.json", {"kind": "stand_flight", "body": {"blueprint_id": "bp-1"}})
        self.box._finish = lambda f, req, result: None   # crash before the file is moved
        self.box.poll(10)
        del self.box._finish
        self.box.poll(11)
        self.assertEqual(len(self.d.client.calls), 1)
        self.assertFalse((self.box.dir / "t.json").exists())

    def test_partial_upload_waits_then_fails(self):
        p = self.box.dir / "p.json"
        p.write_text('{"kind": "snap')
        self.box.poll(10)
        self.assertTrue(p.exists())
        old = time.time() - 120
        os.utime(p, (old, old))
        self.box.poll(11)
        self.assertFalse(self.result("p.json")["ok"])
        self.assertEqual(self.d.client.calls, [])

    def test_clear_hold_needs_evidence(self):
        self.d.db.kv_set("launch_hold", "stream epoch reset")
        self.drop("h1.json", {"kind": "clear_hold"})
        self.box.poll(10)
        self.assertFalse(self.result("h1.json")["ok"])
        self.assertEqual(self.d.db.kv_get("launch_hold"), "stream epoch reset")
        self.drop("h2.json", {"kind": "clear_hold", "evidence": "stand run at tick 5000 passed on v18.5"})
        self.box.poll(11)
        self.assertEqual(self.result("h2.json")["cleared"], "stream epoch reset")
        self.assertIsNone(self.d.db.kv_get("launch_hold"))

    def test_unknown_kind_rejected(self):
        self.drop("u.json", {"kind": "launch_everything"})
        self.box.poll(10)
        self.assertFalse(self.result("u.json")["ok"])


if __name__ == "__main__":
    unittest.main()
