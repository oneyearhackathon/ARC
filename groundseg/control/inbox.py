"""Operator inbox: the only way to hand work to a daemon that runs where nobody can open
its database (Azure). Drop one JSON file per request into GROUNDSEG_INBOX; the daemon
picks it up on the next telemetry pulse, moves it to `done/` and writes the outcome under
"result". The daemon stays the only process that talks to the sim.

    {"kind": "campaign",  "params": {...Daemon.new_campaign overrides...}}
    {"kind": "actions",   "actions": [...]}            # one batch, receipts in the result
    {"kind": "snapshot",  "full": false}               # one METERED telemetry pull
    {"kind": "stand_flight" | "stand_autonomy", "body": {...}}   # METERED, never retried
    {"kind": "clear_hold", "evidence": "stand run / build check that requalifies flight software"}

Campaigns still wait for launch_enabled and launch_hold. A request is recorded as taken
before any metered call, so a crash cannot repeat it.
"""
import json
import logging
import time
from pathlib import Path

from .. import config, hitl
from ..db import redact

log = logging.getLogger("inbox")
KINDS = ("campaign", "actions", "snapshot", "stand_flight", "stand_autonomy", "clear_hold")
PARTIAL_UPLOAD_S = 60     # an unparsable file younger than this may still be uploading


class Inbox:
    def __init__(self, daemon, path=None):
        self.d = daemon
        self.dir = Path(path or config.INBOX_DIR)
        self.done = self.dir / "done"

    def poll(self, tick):
        if not self.dir.is_dir():
            return
        taken = set(self.d.db.kv_get("inbox_taken", []))
        for f in sorted(self.dir.glob("*.json")):
            if f.name in taken:
                f.unlink(missing_ok=True)   # finished earlier; the move did not complete
                continue
            try:
                req = json.loads(f.read_text())
            except ValueError:
                if time.time() - f.stat().st_mtime > PARTIAL_UPLOAD_S:
                    self._finish(f, {}, {"ok": False, "error": "not valid JSON"})
                continue
            taken.add(f.name)
            self.d.db.kv_set("inbox_taken", sorted(taken))
            try:
                result = self._handle(f, req, tick)
            except Exception as e:
                log.exception("inbox %s failed", f.name)
                result = {"ok": False, "error": repr(e)}
            self._finish(f, req, result)

    def _handle(self, f, req, tick):
        kind = req.get("kind")
        log.warning("inbox %s: %s (requested by %s: %s)", f.name, kind,
                    req.get("requested_by", "?"), req.get("why", ""))
        if kind not in KINDS:
            return {"ok": False, "error": f"unknown kind {kind!r}; use one of {KINDS}"}
        if kind == "campaign":
            c = self.d.new_campaign(**req.get("params", {}))
            return {"ok": True, "campaign_id": c["id"], "tick": tick,
                    "note": "runs when launch_enabled is true and launch_hold is clear"}
        if kind == "clear_hold":
            if not str(req.get("evidence") or "").strip():
                return {"ok": False, "error": "clear_hold needs evidence of requalification"}
            was = self.d.db.kv_get("launch_hold")
            self.d.db.kv_set("launch_hold", None)
            log.warning("LAUNCH HOLD cleared (was: %s); evidence: %s", was, req["evidence"])
            return {"ok": True, "cleared": was, "tick": tick}
        if kind == "actions":
            key = req.get("idempotency_key") or f"inbox-{f.stem}"
            if not self.d.enqueue(key, req["actions"], "cb_inbox", {"file": f.name}):
                return {"ok": False, "error": f"idempotency key {key} already used"}
            return {"ok": None, "status": "queued", "idempotency_key": key, "tick": tick}
        if kind == "snapshot":
            snap = self.d.client.telemetry(full=bool(req.get("full")))
            self.d.db.save_snapshot(snap.get("tick"), "full" if req.get("full") else "compact", snap)
            out = self.done / f"{f.stem}.snapshot.json"
            self.done.mkdir(exist_ok=True)
            out.write_text(json.dumps(redact(snap), indent=1))
            return {"ok": True, "tick": snap.get("tick"), "snapshot_file": f"done/{out.name}"}
        run = hitl.flight if kind == "stand_flight" else hitl.autonomy
        return {"ok": True, "response": run(self.d.client, self.d.db, **req.get("body", {}))}

    def _finish(self, f, req, result):
        self.done.mkdir(exist_ok=True)
        (self.done / f.name).write_text(json.dumps(dict(req, result=result), indent=1))
        f.unlink(missing_ok=True)

    def settle(self, name, receipts, err):
        """Batch outcome for an "actions" request: rewrite its done/ file."""
        p = self.done / name
        try:
            req = json.loads(p.read_text())
        except (OSError, ValueError):
            req = {}
        ok = err is None and receipts is not None and all(r.get("ok") for r in receipts)
        req["result"] = dict(req.get("result", {}), ok=ok, status="settled", error=err,
                             receipts=receipts)
        self.done.mkdir(exist_ok=True)
        p.write_text(json.dumps(req, indent=1))
