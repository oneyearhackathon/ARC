"""Persistent SQLite store. Every stream packet is written idempotently keyed
by (stream_epoch, seq); typed projections are derived in the same transaction
so the cursor and the data can never disagree."""
import json
import sqlite3
import threading
import time

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS packets(
  epoch INTEGER NOT NULL, seq INTEGER NOT NULL, tick INTEGER, kind TEXT, data TEXT,
  PRIMARY KEY(epoch, seq));
CREATE INDEX IF NOT EXISTS packets_kind ON packets(kind, tick);
CREATE TABLE IF NOT EXISTS cursor(
  id INTEGER PRIMARY KEY CHECK(id=1), epoch INTEGER, last_seq INTEGER, last_tick INTEGER);
CREATE TABLE IF NOT EXISTS stream_gaps(
  ts REAL, epoch INTEGER, from_seq INTEGER, to_seq INTEGER, reason TEXT);
CREATE TABLE IF NOT EXISTS pulses(
  tick INTEGER PRIMARY KEY, cash REAL, credit_debt REAL, clearance TEXT,
  wind_shear_ms REAL, in_transit_count INTEGER, command_queue_len INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS assembly_state(
  assembly_id TEXT PRIMARY KEY, tick INTEGER, node_id TEXT, in_transit INTEGER,
  link_tier TEXT, fuel_t REAL, health REAL, data TEXT);
CREATE TABLE IF NOT EXISTS receipts(
  epoch INTEGER, seq INTEGER, tick INTEGER, ok INTEGER, summary TEXT, created_id TEXT,
  data TEXT, PRIMARY KEY(epoch, seq));
CREATE TABLE IF NOT EXISTS events(
  epoch INTEGER, seq INTEGER, tick INTEGER, severity TEXT, category TEXT, message TEXT,
  PRIMARY KEY(epoch, seq));
CREATE TABLE IF NOT EXISTS flights(
  id TEXT PRIMARY KEY, tick INTEGER, assembly_id TEXT, phase TEXT, outcome TEXT,
  diagnostic TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS geo_cells(
  body_id TEXT, lat_deg REAL, lon_deg REAL, scanned_tick INTEGER, data TEXT,
  PRIMARY KEY(body_id, lat_deg, lon_deg, scanned_tick));
CREATE TABLE IF NOT EXISTS assays(
  node_id TEXT, tick INTEGER, survey_level INTEGER, data TEXT,
  PRIMARY KEY(node_id, survey_level));
CREATE TABLE IF NOT EXISTS fills(
  id TEXT PRIMARY KEY, tick INTEGER, node_id TEXT, commodity TEXT, price REAL,
  quantity REAL, data TEXT);
CREATE TABLE IF NOT EXISTS dms(
  id TEXT PRIMARY KEY, tick INTEGER, sender_id TEXT, topic TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS commands(
  command_id TEXT PRIMARY KEY, target_node TEXT, queued_tick INTEGER,
  queued_for_pass_tick INTEGER, execute_tick INTEGER);
CREATE TABLE IF NOT EXISTS snapshots(
  ts REAL, tick INTEGER, kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS market_ticks(
  tick INTEGER, source TEXT, data TEXT, PRIMARY KEY(tick, source));
CREATE TABLE IF NOT EXISTS action_log(
  idempotency_key TEXT PRIMARY KEY, ts REAL, tick INTEGER, actions TEXT,
  response TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS hitl_runs(
  ts REAL, tick INTEGER, stand TEXT, request TEXT, response TEXT);
"""


def redact(data):
    """The server echoes the team token (team.team_hash) and member emails in state
    snapshots. Never persist them: the database is exposed read-only over MCP."""
    if isinstance(data, dict) and isinstance(data.get("team"), dict):
        data = dict(data)
        data["team"] = {k: v for k, v in data["team"].items()
                        if k in ("company_id", "name", "archetype", "home_spaceport_id")}
    return data


class DB:
    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        if config.DB_JOURNAL not in ("WAL", "DELETE", "TRUNCATE"):
            raise ValueError(f"GROUNDSEG_DB_JOURNAL={config.DB_JOURNAL!r}: use WAL, DELETE or TRUNCATE")
        self.conn.execute(f"PRAGMA journal_mode={config.DB_JOURNAL}")
        self.conn.executescript(SCHEMA)
        self.conn.execute("PRAGMA busy_timeout=5000")

    def q(self, sql, args=()):
        with self._lock:
            return self.conn.execute(sql, args).fetchall()

    def x(self, sql, args=()):
        with self._lock:
            self.conn.execute(sql, args)

    # -- cursor ------------------------------------------------------------
    def cursor(self):
        r = self.q("SELECT epoch, last_seq, last_tick FROM cursor WHERE id=1")
        return (r[0]["epoch"], r[0]["last_seq"], r[0]["last_tick"]) if r else (None, 0, 0)

    def reset_epoch(self, epoch, reason):
        old_epoch, old_seq, tick = self.cursor()
        with self._lock:
            self.conn.execute("BEGIN IMMEDIATE")
            self.conn.execute("INSERT INTO stream_gaps VALUES(?,?,?,?,?)",
                              (time.time(), old_epoch, old_seq, 0, reason))
            self.conn.execute(
                "INSERT INTO cursor(id,epoch,last_seq,last_tick) VALUES(1,?,0,?) "
                "ON CONFLICT(id) DO UPDATE SET epoch=excluded.epoch,last_seq=0", (epoch, tick or 0))
            self.conn.execute("COMMIT")

    def log_gap(self, epoch, from_seq, to_seq, reason):
        self.x("INSERT INTO stream_gaps VALUES(?,?,?,?,?)",
               (time.time(), epoch, from_seq, to_seq, reason))

    # -- packet ingest -----------------------------------------------------
    def ingest(self, epoch, packets):
        """Persist packets + projections + cursor atomically. Returns the list
        of packets that were new (not duplicates)."""
        if not packets:
            return []
        fresh = []
        with self._lock:
            c = self.conn
            c.execute("BEGIN IMMEDIATE")
            try:
                max_seq, max_tick = 0, 0
                for p in packets:
                    seq, tick, kind = p["seq"], p.get("tick"), p.get("kind")
                    data = p.get("data") or {}
                    cur = c.execute(
                        "INSERT OR IGNORE INTO packets VALUES(?,?,?,?,?)",
                        (epoch, seq, tick, kind, json.dumps(data, separators=(",", ":"))))
                    max_seq, max_tick = max(max_seq, seq), max(max_tick, tick or 0)
                    if cur.rowcount == 0:
                        continue
                    fresh.append(p)
                    self._project(c, epoch, seq, tick, kind, data)
                c.execute(
                    "INSERT INTO cursor(id,epoch,last_seq,last_tick) VALUES(1,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET epoch=excluded.epoch,"
                    "last_seq=MAX(last_seq,excluded.last_seq),"
                    "last_tick=MAX(last_tick,excluded.last_tick)",
                    (epoch, max_seq, max_tick))
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return fresh

    @staticmethod
    def _project(c, epoch, seq, tick, kind, d):
        j = json.dumps(d, separators=(",", ":"))
        if kind == "telemetry_pulse":
            w = d.get("home_weather") or {}
            c.execute("INSERT OR REPLACE INTO pulses VALUES(?,?,?,?,?,?,?,?)",
                      (tick, d.get("cash"), d.get("credit_debt"), w.get("clearance"),
                       w.get("wind_shear_ms"), d.get("in_transit_count"),
                       d.get("command_queue_len"), j))
            for a in d.get("assemblies") or []:
                c.execute("INSERT OR REPLACE INTO assembly_state VALUES(?,?,?,?,?,?,?,?)",
                          (a["assembly_id"], tick, a.get("node_id"), int(bool(a.get("in_transit"))),
                           a.get("link_tier"), a.get("fuel_t"), a.get("health"),
                           json.dumps(a, separators=(",", ":"))))
        elif kind == "action_receipt":
            c.execute("INSERT OR REPLACE INTO receipts VALUES(?,?,?,?,?,?,?)",
                      (epoch, seq, tick, int(bool(d.get("ok"))), d.get("summary"),
                       d.get("created_id"), j))
            if d.get("command_id"):
                DB._cmd(c, d, tick)
        elif kind == "command_queued":
            DB._cmd(c, d, tick)
        elif kind == "event":
            c.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?)",
                      (epoch, seq, tick, d.get("severity"), d.get("category"), d.get("message")))
        elif kind == "flight_playback":
            c.execute("INSERT OR REPLACE INTO flights VALUES(?,?,?,?,?,?,?)",
                      (d.get("id") or f"{epoch}-{seq}", tick, d.get("assembly_id"),
                       d.get("phase"), d.get("outcome"), d.get("diagnostic"), j))
        elif kind == "recon_geoscan":
            for cell in d.get("cells") or []:
                c.execute("INSERT OR REPLACE INTO geo_cells VALUES(?,?,?,?,?)",
                          (cell.get("body_id") or d.get("body_id"), cell.get("lat_deg"),
                           cell.get("lon_deg"), cell.get("scanned_tick"),
                           json.dumps(cell, separators=(",", ":"))))
        elif kind == "assay_discovery":
            c.execute("INSERT OR REPLACE INTO assays VALUES(?,?,?,?)",
                      (d.get("node_id"), tick, d.get("survey_level"), j))
        elif kind == "order_fill":
            c.execute("INSERT OR REPLACE INTO fills VALUES(?,?,?,?,?,?,?)",
                      (d.get("id") or f"{epoch}-{seq}", tick, d.get("node_id"),
                       d.get("commodity"), d.get("price"), d.get("quantity"), j))
        elif kind == "dm_received":
            c.execute("INSERT OR REPLACE INTO dms VALUES(?,?,?,?,?)",
                      (d.get("id") or f"{epoch}-{seq}", tick, d.get("sender_id"),
                       d.get("topic"), d.get("body")))

    @staticmethod
    def _cmd(c, d, tick):
        c.execute("INSERT OR REPLACE INTO commands VALUES(?,?,?,?,?)",
                  (d.get("command_id"), d.get("target_node"), d.get("queued_tick", tick),
                   d.get("queued_for_pass_tick"), d.get("execute_tick")))

    # -- misc --------------------------------------------------------------
    def kv_get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0]["v"]) if r else default

    def kv_set(self, k, v):
        self.x("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, json.dumps(v)))

    def save_snapshot(self, tick, kind, data):
        self.x("INSERT INTO snapshots VALUES(?,?,?,?)",
               (time.time(), tick, kind, json.dumps(redact(data), separators=(",", ":"))))

    def latest_snapshot(self, kind):
        r = self.q("SELECT data FROM snapshots WHERE kind=? ORDER BY ts DESC LIMIT 1", (kind,))
        return json.loads(r[0]["data"]) if r else None

    def latest_pulse(self):
        r = self.q("SELECT data FROM pulses ORDER BY tick DESC LIMIT 1")
        return json.loads(r[0]["data"]) if r else None
