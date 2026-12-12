"""Request files (CLAUDE.md format) convert to inbox requests the daemon accepts."""
import unittest

from groundseg.control.inbox import KINDS
from groundseg.remote import INBOX_KINDS, to_inbox


class TestToInbox(unittest.TestCase):
    def test_kinds_match_daemon(self):
        self.assertEqual(INBOX_KINDS, KINDS)

    def test_actions_request(self):
        req = {"requested_by": "gnc", "why": "w", "est_cost_usd": 0, "urgency_ticks": 5,
               "actions": [{"kind": "scrap_assembly", "assembly_id": "asm-1"}]}
        out = to_inbox(req)
        self.assertEqual(out["kind"], "actions")
        self.assertEqual(out["actions"], req["actions"])

    def test_inbox_kind_passes_through_without_bookkeeping(self):
        out = to_inbox({"kind": "snapshot", "why": "w", "result": {}, "forwarded": {}})
        self.assertEqual(out, {"kind": "snapshot", "why": "w"})

    def test_empty_request_refused(self):
        with self.assertRaises(SystemExit):
            to_inbox({"why": "nothing to do"})


if __name__ == "__main__":
    unittest.main()
