"""GROUNDSEG_POLICY and GROUNDSEG_DB_JOURNAL, used by the Azure deployment to keep the
database and the policy on a mounted file share."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(code, **env):
    e = dict(os.environ, PYTHONPATH=str(ROOT), **env)
    return subprocess.run([sys.executable, "-c", code], env=e, capture_output=True, text=True)


class TestDeployConfig(unittest.TestCase):
    def test_policy_path_override(self):
        r = run("from groundseg import config; print(config.POLICY_PATH)", GROUNDSEG_POLICY="/mnt/arc/policy.json")
        self.assertEqual(r.stdout.strip(), "/mnt/arc/policy.json", r.stderr)

    def test_policy_path_default(self):
        e = {k: v for k, v in os.environ.items() if k != "GROUNDSEG_POLICY"}
        r = subprocess.run([sys.executable, "-c", "from groundseg import config; print(config.POLICY_PATH)"],
                           env=dict(e, PYTHONPATH=str(ROOT)), capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), str(ROOT / "data" / "policy.json"), r.stderr)

    def test_journal_mode(self):
        code = ("import sys; from groundseg.db import DB; "
                "print(DB(sys.argv[1]).q('PRAGMA journal_mode')[0][0])")
        with tempfile.TemporaryDirectory() as d:
            for mode, want in (("DELETE", "delete"), (None, "wal")):
                db = str(Path(d) / f"{mode}.db")
                e = {k: v for k, v in os.environ.items() if k != "GROUNDSEG_DB_JOURNAL"}
                e.update(PYTHONPATH=str(ROOT), **({"GROUNDSEG_DB_JOURNAL": mode} if mode else {}))
                r = subprocess.run([sys.executable, "-c", code, db], env=e, capture_output=True, text=True)
                self.assertEqual(r.stdout.strip(), want, r.stderr)

    def test_bad_journal_mode_refused(self):
        r = run("from groundseg.db import DB; DB(':memory:')", GROUNDSEG_DB_JOURNAL="OFF")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("GROUNDSEG_DB_JOURNAL", r.stderr)


if __name__ == "__main__":
    unittest.main()
