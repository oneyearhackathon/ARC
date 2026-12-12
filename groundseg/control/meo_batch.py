"""Fly N PowerSat-M1 kits plus one tanker to leo_return, then send each satellite to
meo_ring. Run alongside the daemon (which executes the launch campaigns); this script
only sequences campaigns and submits the on-orbit fuelling / transfer actions.

    python -m groundseg.control.meo_batch <batch-name> [n_sats]
"""
import json
import sys
import time

from .. import config, ops
from ..client import Client
from ..db import DB
from .daemon import Daemon, POLICY_PATH

KIT_BP = "bp-38544"          # PowerSat-M1: 8.9 t dry, 14.5 t hydrolox tank
TICK_S = 2.5


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def policy(**kw):
    pol = json.loads(POLICY_PATH.read_text()) if POLICY_PATH.exists() else {}
    pol.update(kw)
    POLICY_PATH.write_text(json.dumps(pol))


def camp(db, cid):
    return next(c for c in db.kv_get("campaigns", []) if c["id"] == cid)


def wait_done(db, cid, timeout_ticks=400):
    for _ in range(timeout_ticks):
        c = camp(db, cid)
        if c.get("failed"):
            raise SystemExit(f"campaign {cid} failed: {c['failed']}")
        if c["step"] == "done":
            return c
        if db.kv_get("launch_hold"):
            raise SystemExit(f"launch hold set: {db.kv_get('launch_hold')}")
        time.sleep(TICK_S)
    raise SystemExit(f"campaign {cid} timed out at step {camp(db, cid)['step']}")


def submit(client, db, key, acts, n_wait=None):
    t = db.cursor()[2]
    ops.submit(client, db, acts, key)
    rs = ops.wait_receipts(db, t, n_wait or len(acts), timeout=25)
    ok = [r for r in rs if r["ok"]]
    log(key, f"{len(ok)}/{len(acts)} ok;", (rs[-1]["summary"] if rs else "no receipts")[:160])
    return rs


def drain(stage, sat):
    """Move a spent stage's hydrolox leftovers into a satellite, in ratio-safe chunks."""
    big = [{"kind": "transfer_propellant", "from_assembly_id": stage, "to_assembly_id": sat,
            "lox_tonnes": 0.6, "lh2_tonnes": 0.1} for _ in range(9)]
    small = [{"kind": "transfer_propellant", "from_assembly_id": stage, "to_assembly_id": sat,
              "lox_tonnes": 0.12, "lh2_tonnes": 0.02} for _ in range(5)]
    return big + small


def main():
    name, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2
    db, client = DB(config.DB_PATH), Client(source="custom")
    d = Daemon(db=db)                       # only used to create campaigns in kv
    policy(launch_enabled=True)
    sats, stages = [], []
    try:
        for i in range(n):
            c = d.new_campaign(kit_blueprint=KIT_BP, destination="leo_return",
                               cargo={"lox": 3.86, "lh2": 0.64}, hold_stage=True,
                               name=f"{name}-sat{i + 1}", site={"file": "site_compute", "overrides": {}})
            log("campaign", c["id"], "started")
            c = wait_done(db, c["id"])
            sats.append(c["station_id"]); stages.append(c["lifter_id"])
            log("sat", c["station_id"], "deployed; draining stage", c["lifter_id"])
            submit(client, db, f"{name}-drain-{i}", drain(c["lifter_id"], c["station_id"]))
        c = d.new_campaign(cargo_only=True, destination="leo_return",
                           cargo={"lox": 11.0, "lh2": 2.4}, hold_stage=True, name=f"{name}-tanker")
        log("tanker campaign", c["id"], "started")
        c = wait_done(db, c["id"])
        stages.append(c["lifter_id"])
        # launch_transit pulls whatever the tank still lacks from node inventory itself
        acts = drain(c["lifter_id"], sats[-1])
        acts += [{"kind": "launch_transit", "assembly_id": s, "destination_node": "meo_ring",
                  "tof_hours": 24.0} for s in sats]
        rs = submit(client, db, f"{name}-depart", acts)
        for r in rs[-len(sats):]:
            log("  transit:", "OK" if r["ok"] else "FAIL", r["summary"][:200])
    finally:
        policy(launch_enabled=False)
        time.sleep(3 * TICK_S)
        submit(client, db, f"{name}-scrap",
               [{"kind": "scrap_assembly", "assembly_id": s} for s in stages] or
               [{"kind": "noop"}]) if stages else None
        log("batch finished; launches disabled again")


if __name__ == "__main__":
    main()
