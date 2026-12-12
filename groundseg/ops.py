"""Action submission with deterministic idempotency keys, a persistent action
log, and receipt confirmation from the ingested stream (HTTP 200 == queued)."""
import json
import time

from .client import ApiError


def submit(client, db, actions, key):
    """Enqueue actions under idempotency key `key`. Safe to call repeatedly."""
    prior = db.q("SELECT response FROM action_log WHERE idempotency_key=? AND error IS NULL", (key,))
    if prior:
        return json.loads(prior[0]["response"])
    tick = db.cursor()[2]
    try:
        resp = client.actions(actions, key)
        err = None
    except ApiError as e:
        resp, err = None, str(e)
    db.x("INSERT OR REPLACE INTO action_log VALUES(?,?,?,?,?,?)",
         (key, time.time(), tick, json.dumps(actions), json.dumps(resp), err))
    if err:
        raise ApiError(400, err)
    return resp


def receipts_since(db, tick):
    return [dict(r) for r in db.q(
        "SELECT seq, tick, ok, summary, created_id, data FROM receipts WHERE tick>=? ORDER BY seq",
        (tick,))]


def wait_receipts(db, since_tick, count, timeout=30.0):
    """Block until `count` receipts with tick >= since_tick are ingested."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        rs = receipts_since(db, since_tick)
        if len(rs) >= count:
            return rs
        time.sleep(0.5)
    return receipts_since(db, since_tick)
