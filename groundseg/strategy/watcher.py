"""Debris and market watcher: trend + threshold alerts from the free public endpoints. No model calls.

  python -m groundseg.strategy.watcher              # loop: sample every 60 s
  python -m groundseg.strategy.watcher --once       # one sample, print the summary
Options: --poll 60  --no-cosmos

Polls /v1/catalog (per-node orbital debris and collision risk) and /v1/market/macro (export-market
price and saturation) without the team token, stores every sample in analysis/watch.db, and raises
an alert when a shell or a market crosses a threshold or moves fast. Alerts go to
analysis/alerts.jsonl and, when Azure is reachable, to Cosmos swarm/alerts (key /tick).
The strategy agent reads summary() each wake and is woken early by new alerts.

The daemon also samples debris into groundseg.db and warns on nodes we occupy; this adds the trend
across all shells and markets, so a shell going bad is seen before we send hardware there.
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.request
import uuid
from datetime import datetime, timezone

from groundseg import config

DB = config.ROOT / "analysis" / "watch.db"
ALERTS_LOG = config.ROOT / "analysis" / "alerts.jsonl"
COLLISION_LEVELS = (25.0, 50.0, 75.0)   # % collision risk: alert when a node crosses one upward
COLLISION_RISE = 10.0                   # points gained within TREND_TICKS
SATURATION_LEVELS = (1.0, 2.0)          # supply / demand capacity: price is falling hard above 1.0
PRICE_DROP = 0.15                       # fraction lost within TREND_TICKS
TREND_TICKS = 150
COOLDOWN_TICKS = 300                    # do not repeat the same alert sooner than this
ORBITAL_KINDS = {"orbital"}


def _conn():
    DB.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS debris(tick INTEGER, node TEXT, debris_t REAL, collision_pct REAL,
        PRIMARY KEY(tick, node));
    CREATE TABLE IF NOT EXISTS market(tick INTEGER, sector TEXT, price REAL, supply REAL, capacity REAL,
        saturation REAL, PRIMARY KEY(tick, sector));
    CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, tick INTEGER, ts TEXT, kind TEXT, subject TEXT,
        level TEXT, message TEXT, data TEXT);
    """)
    return c


def _get(path):
    req = urllib.request.Request(config.BASE_URL + path, headers={"Accept": "application/json",
                                                                  "User-Agent": "arc-watcher"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def sample(c, catalog, macro):
    """Store one sample. Returns the tick."""
    tick = int(catalog.get("tick") or 0)
    for n in catalog.get("nodes", []):
        if n.get("kind") in ORBITAL_KINDS and n.get("collision_risk_pct") is not None:
            c.execute("INSERT OR REPLACE INTO debris VALUES(?,?,?,?)",
                      (tick, n["id"], n.get("orbital_debris_t") or 0.0, n.get("collision_risk_pct") or 0.0))
    for sid, s in (macro.get("sectors") or {}).items():
        c.execute("INSERT OR REPLACE INTO market VALUES(?,?,?,?,?,?)",
                  (tick, sid, s.get("clearing_price_usd"), s.get("tick_world_supply"), s.get("demand_capacity"),
                   s.get("saturation_ratio")))
    c.commit()
    return tick


def _earlier(c, table, key_col, key, tick, col):
    """Oldest value inside the trend window, or None when there is no earlier sample."""
    r = c.execute(f"SELECT tick, {col} FROM {table} WHERE {key_col}=? AND tick>=? AND tick<? ORDER BY tick LIMIT 1",
                  (key, tick - TREND_TICKS, tick)).fetchone()
    return r


def _previous(c, table, key_col, key, tick, col):
    return c.execute(f"SELECT tick, {col} FROM {table} WHERE {key_col}=? AND tick<? ORDER BY tick DESC LIMIT 1",
                     (key, tick)).fetchone()


def _crossed(prev, now, levels):
    """Highest level crossed upward between two samples, or None."""
    hit = [lv for lv in levels if prev < lv <= now]
    return max(hit) if hit else None


def detect(c, tick):
    """Compare the sample at `tick` with history. Returns new alert dicts (not yet stored)."""
    out = []
    for node, debris_t, pct in c.execute("SELECT node, debris_t, collision_pct FROM debris WHERE tick=?", (tick,)).fetchall():
        prev = _previous(c, "debris", "node", node, tick, "collision_pct")
        if prev:
            lv = _crossed(prev[1], pct, COLLISION_LEVELS)
            if lv:
                out.append(dict(kind="debris", subject=node, level=f"collision>={lv:.0f}%",
                                message=f"{node} collision risk crossed {lv:.0f}%: now {pct:.0f}% with {debris_t:.1f} t "
                                        f"of debris (was {prev[1]:.0f}% at tick {prev[0]}).",
                                data=dict(collision_pct=pct, debris_t=debris_t, prev_pct=prev[1], prev_tick=prev[0])))
        old = _earlier(c, "debris", "node", node, tick, "collision_pct")
        if old and pct - old[1] >= COLLISION_RISE:
            out.append(dict(kind="debris", subject=node, level="rising",
                            message=f"{node} collision risk is rising fast: {old[1]:.0f}% -> {pct:.0f}% in "
                                    f"{tick - old[0]} ticks ({debris_t:.1f} t of debris).",
                            data=dict(collision_pct=pct, debris_t=debris_t, from_pct=old[1], over_ticks=tick - old[0])))
    for sector, price, sat in c.execute("SELECT sector, price, saturation FROM market WHERE tick=?", (tick,)).fetchall():
        prev = _previous(c, "market", "sector", sector, tick, "saturation")
        if prev and prev[1] is not None and sat is not None:
            lv = _crossed(prev[1], sat, SATURATION_LEVELS)
            if lv:
                out.append(dict(kind="market", subject=sector, level=f"saturation>={lv:g}x",
                                message=f"{sector} supply crossed {lv:g}x demand capacity: now {sat:.2f}x at ${price:,.0f}.",
                                data=dict(saturation=sat, price=price)))
        old = _earlier(c, "market", "sector", sector, tick, "price")
        if old and old[1] and price is not None and (old[1] - price) / old[1] >= PRICE_DROP:
            out.append(dict(kind="market", subject=sector, level="price falling",
                            message=f"{sector} price fell {100 * (old[1] - price) / old[1]:.0f}% in {tick - old[0]} ticks: "
                                    f"${old[1]:,.0f} -> ${price:,.0f}.",
                            data=dict(price=price, from_price=old[1], over_ticks=tick - old[0])))
    fresh = []
    for a in out:  # cooldown: the same (kind, subject, level) is not repeated within COOLDOWN_TICKS
        last = c.execute("SELECT MAX(tick) FROM alerts WHERE kind=? AND subject=? AND level=?",
                         (a["kind"], a["subject"], a["level"])).fetchone()[0]
        if last is None or tick - last >= COOLDOWN_TICKS:
            fresh.append(a)
    return fresh


def store_alerts(c, tick, alerts, cosmos=None):
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for a in alerts:
        rec = dict(id=uuid.uuid4().hex, tick=tick, ts=ts, **a)
        c.execute("INSERT INTO alerts VALUES(?,?,?,?,?,?,?,?)", (rec["id"], tick, ts, a["kind"], a["subject"], a["level"],
                                                                  a["message"], json.dumps(a["data"])))
        with ALERTS_LOG.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        if cosmos is not None:
            try:
                cosmos.upsert_item(rec)
            except Exception as e:
                print(f"cosmos alert write failed: {type(e).__name__}: {str(e)[:160]}", file=sys.stderr, flush=True)
    c.commit()


def summary(max_age_s=600):
    """Compact view for the strategy agent: current debris and markets with their trend, and recent alerts.
    Returns None when the watcher has not sampled recently (the agent then knows it has no trend)."""
    if not DB.exists() or time.time() - DB.stat().st_mtime > max_age_s:
        wal = DB.with_name(DB.name + "-wal")
        if not wal.exists() or time.time() - wal.stat().st_mtime > max_age_s:
            return None
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
    try:
        tick = c.execute("SELECT MAX(tick) FROM debris").fetchone()[0]
        if tick is None:
            return None
        first = c.execute("SELECT MIN(tick) FROM debris").fetchone()[0]
        shells = []
        for node, debris_t, pct in c.execute("SELECT node, debris_t, collision_pct FROM debris WHERE tick=? "
                                             "ORDER BY collision_pct DESC", (tick,)):
            old = _earlier(c, "debris", "node", node, tick, "collision_pct")
            if pct < 1.0 and not (old and abs(pct - old[1]) >= 1.0):
                continue  # quiet node: leave it out to keep the prompt small
            shells.append({"node": node, "collision_pct": round(pct, 1), "debris_t": round(debris_t, 1),
                           "change_pts": round(pct - old[1], 1) if old else None,
                           "over_ticks": tick - old[0] if old else None})
        markets = []
        for sector, price, sat in c.execute("SELECT sector, price, saturation FROM market WHERE tick=?", (tick,)):
            old = _earlier(c, "market", "sector", sector, tick, "price")
            markets.append({"sector": sector, "price_usd": round(price or 0, 1), "saturation": round(sat or 0, 2),
                            "price_change_pct": round(100 * (price - old[1]) / old[1], 1) if old and old[1] else None,
                            "over_ticks": tick - old[0] if old else None})
        alerts = [{"tick": t, "message": m} for t, m in c.execute(
            "SELECT tick, message FROM alerts WHERE tick>=? ORDER BY tick DESC LIMIT 8", (tick - 600,))]
    finally:
        c.close()
    return {"sampled_tick": tick, "history_ticks": tick - first, "shells": shells, "markets": markets,
            "recent_alerts": alerts}


def alert_signature():
    """Ids of recent alerts: a change wakes the strategy agent early."""
    if not DB.exists():
        return ""
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
        try:
            return ",".join(r[0] for r in c.execute("SELECT id FROM alerts ORDER BY tick DESC, id LIMIT 5"))
        finally:
            c.close()
    except sqlite3.Error:
        return ""


def _cosmos():
    from azure.cosmos import CosmosClient
    from azure.identity import DefaultAzureCredential
    from groundseg.strategy.decisions import COSMOS_DB, COSMOS_ENDPOINT
    cont = CosmosClient(COSMOS_ENDPOINT, credential=DefaultAzureCredential()) \
        .get_database_client(COSMOS_DB).get_container_client("alerts")
    cont.read()
    return cont


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--poll", type=float, default=60.0, help="seconds between samples")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-cosmos", action="store_true")
    args = ap.parse_args()
    cosmos = None
    if not args.no_cosmos:
        try:
            cosmos = _cosmos()
        except Exception as e:
            print(f"Cosmos alerts container not available ({type(e).__name__}: {str(e)[:120]}); logging locally only. "
                  "Create it once with: az cosmosdb sql container create -g hack-rg -a astroridge-cosmos-dafa2e "
                  "-d swarm -n alerts --partition-key-path /tick", file=sys.stderr, flush=True)
    c = _conn()
    while True:
        t0 = time.time()
        try:
            tick = sample(c, _get("/v1/catalog"), _get("/v1/market/macro"))
            alerts = detect(c, tick)
            store_alerts(c, tick, alerts, cosmos)
            for a in alerts:
                print(f"[t{tick}] ALERT {a['kind']}: {a['message']}", flush=True)
            if not alerts:
                print(f"[t{tick}] sampled, no new alerts", flush=True)
        except Exception as e:  # network trouble must not stop the loop
            print(f"sample failed: {type(e).__name__}: {str(e)[:160]}", file=sys.stderr, flush=True)
        if args.once:
            print(json.dumps(summary(), indent=1))
            return
        time.sleep(max(1.0, args.poll - (time.time() - t0)))


if __name__ == "__main__":
    main()
