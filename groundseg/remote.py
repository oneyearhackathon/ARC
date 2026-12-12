"""Orchestrator side of the Azure daemon: read its database, hand it requests.

    python -m groundseg remote pull                  # copy the live database to data/remote.db
    python -m groundseg remote submit <request.json> # forward an approved request to the inbox
    python -m groundseg remote results               # copy inbox outcomes back into request files

The daemon on Azure is the only writer to the sim. It reads requests from the inbox folder
on the Azure Files share (`groundseg/control/inbox.py`); this module only moves files and
never calls the sim. Read the copy with `GROUNDSEG_DB=data/remote.db`, e.g.
`GROUNDSEG_DB=data/remote.db python -m groundseg brief`.

Uses the az CLI (log in first). The storage key is the operator credential: whoever holds
it can make the daemon act, so it is fetched per call and never written to disk.
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import config

ACCOUNT = os.environ.get("ARC_STORAGE_ACCOUNT", "astroridgestdafa2e")
SHARE = os.environ.get("ARC_STORAGE_SHARE", "arc-groundseg")
GROUP = os.environ.get("ARC_RESOURCE_GROUP", "hack-rg")
LOCAL_DB = config.ROOT / "data" / "remote.db"
REQUESTS = config.ROOT / "coordination" / "requests"
INBOX_KINDS = ("campaign", "actions", "snapshot", "stand_flight", "stand_autonomy", "clear_hold")


def _az(*args):
    r = subprocess.run(["az", *args, "--only-show-errors"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"az {args[0]} {args[1]} failed: {r.stderr.strip()[:400]}")
    return r.stdout.strip()


def _key():
    return os.environ.get("ARC_STORAGE_KEY") or _az(
        "storage", "account", "keys", "list", "-g", GROUP, "-n", ACCOUNT, "--query", "[0].value", "-o", "tsv")


def _file(op, key, path, local):
    flag = "--source" if op == "upload" else "--dest"
    _az("storage", "file", op, "--account-name", ACCOUNT, "--account-key", key, "--share-name", SHARE,
        "--path", path, flag, str(local), "--no-progress", "-o", "none")


def pull(dest=LOCAL_DB, tries=3):
    """Copy the live database. The daemon may be mid-write, so check integrity and retry."""
    key = _key()
    for i in range(tries):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / "g.db"
            _file("download", key, "groundseg.db", tmp)
            c = sqlite3.connect(tmp)
            ok = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            tick = c.execute("SELECT last_tick FROM cursor WHERE id=1").fetchone() if ok else None
            c.close()
            if ok:
                os.replace(tmp, dest)
                print(f"pulled database at tick {tick[0] if tick else '?'} -> {dest}")
                return dest
        time.sleep(2)
    raise SystemExit("database copy failed its integrity check 3 times; try again")


def to_inbox(req):
    """A coordination/requests file (format in CLAUDE.md) -> one inbox request."""
    if req.get("kind") in INBOX_KINDS:
        return {k: v for k, v in req.items() if k not in ("result", "forwarded")}
    acts = req.get("actions")
    if not acts:
        raise SystemExit("request has neither an inbox kind nor an actions list")
    return {"kind": "actions", "actions": acts, "requested_by": req.get("requested_by"),
            "why": req.get("why"), "est_cost_usd": req.get("est_cost_usd")}


def submit(path):
    p = Path(path)
    req = json.loads(p.read_text())
    if req.get("forwarded"):
        raise SystemExit(f"{p.name} was already forwarded as {req['forwarded']['inbox_file']}")
    name = p.name   # request files already carry a UTC timestamp (CLAUDE.md)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / name
        tmp.write_text(json.dumps(to_inbox(req), indent=1))
        _file("upload", _key(), f"inbox/{name}", tmp)
    req["forwarded"] = {"inbox_file": name, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    p.write_text(json.dumps(req, indent=2) + "\n")
    print(f"forwarded {p.name} -> inbox/{name}")


def results():
    key = _key()
    for p in sorted(REQUESTS.glob("*.json")):
        req = json.loads(p.read_text())
        fwd, res = req.get("forwarded"), req.get("result")
        if not fwd or (res is not None and res.get("status") != "queued"):
            continue
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d) / "r.json"
            try:
                _file("download", key, f"inbox/done/{fwd['inbox_file']}", tmp)
            except SystemExit:
                print(f"{p.name}: not taken yet")
                continue
            req["result"] = json.loads(tmp.read_text()).get("result")
        p.write_text(json.dumps(req, indent=2) + "\n")
        print(f"{p.name}: {json.dumps(req['result'])[:160]}")


def main(args):
    cmd = args[0] if args else ""
    if cmd == "pull":
        pull()
    elif cmd == "submit" and len(args) == 2:
        submit(args[1])
    elif cmd == "results":
        results()
    else:
        sys.exit(__doc__)
