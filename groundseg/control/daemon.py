"""Deterministic fast-loop control plane.

One process: the stream ingestor feeds every committed packet to `on_packets`;
each `telemetry_pulse` drives one control cycle:

  1. settle the in-flight action batch against its `action_receipt`s
  2. fleet watchdog (scrap spent stages / dying stations before they become
     debris, raise alerts)
  3. advance launch campaigns (order -> load -> launch -> deploy -> activate)
  4. periodic free market / debris polling into the analytics tables

At most one action batch is in flight at a time, each with a deterministic
idempotency key, so a crash + restart can never double-execute a step.
All tunables live in data/policy.json (the strategic layer's interface).
"""
import asyncio
import json
import logging
import time
from pathlib import Path

from .. import config, flightsw
from ..astro import kepler
from ..client import ApiError, Client
from ..db import DB
from ..ingestor import Ingestor
from .inbox import Inbox

log = logging.getLogger("daemon")
POLICY_PATH = config.POLICY_PATH

DEFAULT_POLICY = {
    "launch_enabled": False,          # master switch for spending cash on launches
    "max_wind_shear_ms": 30.0,
    "min_cash_reserve_usd": 1500000,
    "scrap_spent_stages": True,       # scrap launcher stages as soon as they reach orbit
    "scrap_below_health": 0.30,       # scrap off-Earth assets before they turn into wrecks
    "debris_alert_t": 8.0,            # warn when a node we occupy exceeds this debris mass
    "market_poll_ticks": 20,
    "campaign_template": {
        "lifter_blueprint": "bp_starter_lifter_mk1",
        "kit_blueprint": "ComputeSat-B",
        "destination": "leo_return",
        "ascent": {"file": "ascent", "overrides": {"RESERVE_T": 50.0}},
        "booster": {"file": "booster_landing", "overrides": {}},
        "site": {"file": "site_compute", "overrides": {"T_SOFT": 333.0, "T_HARD": 347.0}},
        "propellant": {"lox": 414.07, "lch4": 90.2, "lh2": 15.73},
    },
}
RESYNC_MIN_INTERVAL_S = 300   # at most one metered resync snapshot per 5 minutes
STEPS = ("order", "load", "launch", "deploy", "activate", "done")


def load_policy():
    pol = json.loads(json.dumps(DEFAULT_POLICY))
    if POLICY_PATH.exists():
        try:
            pol.update(json.loads(POLICY_PATH.read_text()))
        except ValueError:
            log.error("policy.json is invalid JSON; using defaults")
    return pol


class Daemon:
    def __init__(self, client=None, db=None):
        self.client = client or Client(source="daemon")
        self.db = db or DB(config.DB_PATH)
        self.catalog = json.loads(Path(config.CATALOG_PATH).read_text())
        self.spaceports = {s["id"]: s for s in self.catalog["earth_spaceports"]}
        self.nodes = {n["id"]: n for n in self.catalog["nodes"]}
        self.ingestor = Ingestor(self.client, self.db, on_packets=self.on_packets,
                                 on_resync=self.on_resync)
        self.pending = self.db.kv_get("pending_batch")
        self.queue = []          # [(key, actions, callback_name, ctx)]
        self.fresh_receipts = []
        self.home = None
        self.inbox = Inbox(self)

    # -- plumbing ----------------------------------------------------------
    def on_resync(self, reason):
        if "epoch" in str(reason):
            # A new stream epoch means the server restarted, possibly on another build
            # (v18.4 -> v18.3 at tick 1966 changed flight telemetry and cost us a vehicle).
            # Nothing launches until a human or the orchestrator requalifies and clears this.
            self.db.kv_set("launch_hold", f"stream epoch reset ({reason}); requalify flight software")
            log.error("LAUNCH HOLD set: %s", self.db.kv_get("launch_hold"))
        last = self.db.kv_get("last_resync_ts", 0)
        if time.time() - last < RESYNC_MIN_INTERVAL_S:
            return  # caps a restart loop at one metered snapshot per 5 minutes
        self.db.kv_set("last_resync_ts", time.time())
        log.warning("cold-recovery resync requested (%s); taking one metered snapshot", reason)
        try:
            snap = self.client.telemetry()
            self.db.save_snapshot(snap.get("tick"), "compact", snap)
        except ApiError as e:
            log.error("resync snapshot failed: %s", e)

    async def on_packets(self, packets):
        pulse = None
        for p in packets:
            k = p["kind"]
            if k == "action_receipt":
                self.fresh_receipts.append(p)
            elif k == "event":
                d = p["data"]
                lvl = logging.WARNING if d.get("severity") in ("warning", "alert") else logging.INFO
                log.log(lvl, "EVENT t%s [%s] %s", p["tick"], d.get("category"), d.get("message"))
            elif k == "flight_playback":
                d = p["data"]
                log.info("FLIGHT %s %s %s: %s", d.get("id"), d.get("phase"), d.get("outcome"),
                         d.get("diagnostic"))
            elif k == "telemetry_pulse":
                pulse = p
        if pulse:
            try:
                await asyncio.get_running_loop().run_in_executor(None, self.cycle, pulse["data"])
            except Exception:
                log.exception("control cycle failed")

    def enqueue(self, key, actions, cb=None, ctx=None):
        if self.db.q("SELECT 1 FROM action_log WHERE idempotency_key=?", (key,)):
            return False
        if any(q[0] == key for q in self.queue) or (self.pending and self.pending["key"] == key):
            return False
        self.queue.append((key, actions, cb, ctx))
        return True

    def _flush(self, tick):
        if self.pending or not self.queue:
            return
        key, actions, cb, ctx = self.queue.pop(0)
        try:
            resp = self.client.actions(actions, key)
            err = None
        except ApiError as e:
            resp, err = None, str(e)
        self.db.x("INSERT OR REPLACE INTO action_log VALUES(?,?,?,?,?,?)",
                  (key, time.time(), tick, json.dumps(actions), json.dumps(resp), err))
        if err:
            log.error("batch %s rejected: %s", key, err)
            self._callback(cb, ctx, None, err)
            return
        log.info("batch %s queued (%d actions)", key, len(actions))
        self.pending = {"key": key, "n": len(actions), "tick": tick, "cb": cb, "ctx": ctx,
                        "receipts": []}
        self.db.kv_set("pending_batch", self.pending)

    def _settle(self, tick):
        if not self.pending:
            self.fresh_receipts.clear()
            return
        p = self.pending
        for r in self.fresh_receipts:
            if r["tick"] > p["tick"] and len(p["receipts"]) < p["n"]:
                p["receipts"].append(r["data"])
        self.fresh_receipts.clear()
        if len(p["receipts"]) >= p["n"] or tick - p["tick"] > 8:
            if len(p["receipts"]) < p["n"]:
                log.warning("batch %s: only %d/%d receipts after 8 ticks", p["key"],
                            len(p["receipts"]), p["n"])
            for r in p["receipts"]:
                log.log(logging.INFO if r.get("ok") else logging.ERROR, "receipt %s: %s",
                        "OK" if r.get("ok") else "FAIL", r.get("summary"))
            self.pending = None
            self.db.kv_set("pending_batch", None)
            self._callback(p["cb"], p["ctx"], p["receipts"], None)
        else:
            self.db.kv_set("pending_batch", p)

    def _callback(self, cb, ctx, receipts, err):
        if cb:
            getattr(self, cb)(ctx, receipts, err)

    # -- control cycle -----------------------------------------------------
    def cycle(self, pulse):
        tick = pulse["tick"]
        self.home = pulse.get("home_spaceport_id")
        pol = load_policy()
        self._settle(tick)
        self.watchdog(pulse, pol)
        self.inbox.poll(tick)
        self.campaigns(pulse, pol)
        self._flush(tick)
        if tick % max(1, int(pol["market_poll_ticks"])) == 0:
            self.poll_market(tick, pulse, pol)

    # -- fleet watchdog ----------------------------------------------------
    def watchdog(self, pulse, pol):
        tick = pulse["tick"]
        launchers = set(self.db.kv_get("launcher_ids", []))
        held = {c.get("lifter_id") for c in self.db.kv_get("campaigns", [])
                if c["step"] != "done" or c.get("hold_stage")}
        launchers -= held
        for a in pulse.get("assemblies", []):
            aid, node = a["assembly_id"], a.get("node_id") or ""
            if a.get("in_transit") or node.startswith("earth_"):
                continue
            health = a.get("health")
            if pol["scrap_spent_stages"] and aid in launchers:
                if self.enqueue(f"scrap-spent-{aid}", [{"kind": "scrap_assembly", "assembly_id": aid}]):
                    log.warning("scrapping spent stage %s at %s to avoid debris", aid, node)
                continue
            if health is not None and health < pol["scrap_below_health"]:
                if self.enqueue(f"scrap-dying-{aid}", [{"kind": "scrap_assembly", "assembly_id": aid}]):
                    log.warning("scrapping %s at %s (health %.2f)", aid, node, health)
            elif a.get("has_fault") and tick % 10 == 0:
                log.warning("assembly %s (%s) reports a fault at %s", aid, a.get("label"), node)

    # -- launch campaigns --------------------------------------------------
    def new_campaign(self, **over):
        pol = load_policy()
        camps = self.db.kv_get("campaigns", [])
        n = self.db.kv_get("campaign_seq", 0) + 1
        # The server remembers idempotency keys across our restarts, and a fresh database
        # restarts the counter, so the id carries a timestamp to keep action keys unique.
        c = dict(pol["campaign_template"], id=f"c{n}-{time.strftime('%d%H%M%S', time.gmtime())}",
                 step="order", attempt=0)
        c.update(over)
        camps.append(c)
        self.db.kv_set("campaigns", camps)
        self.db.kv_set("campaign_seq", n)
        return c

    def _save_campaign(self, c):
        camps = self.db.kv_get("campaigns", [])
        camps = [c if x["id"] == c["id"] else x for x in camps]
        self.db.kv_set("campaigns", camps)

    def _program(self, phase, spec):
        """Program name for a controller spec; uploads are content-addressed."""
        import hashlib
        src = flightsw.source(spec["file"], **spec.get("overrides", {}))
        name = f"{spec['file']}_{hashlib.sha1(src.encode()).hexdigest()[:8]}"
        return name, src

    def azimuth_for(self, dest):
        sp = self.spaceports[self.home]
        inc = self.nodes[dest]["orbital_elements"]["inc_deg"]
        az = kepler.launch_azimuths(sp["lat_deg"], inc, sp["min_azimuth_deg"], sp["max_azimuth_deg"])
        return az[0] if az else None

    def campaigns(self, pulse, pol):
        tick = pulse["tick"]
        for c in self.db.kv_get("campaigns", []):
            if c["step"] == "done" or c.get("busy"):
                continue
            cid, att = c["id"], c.get("attempt", 0)
            if c["step"] == "order":
                if not pol["launch_enabled"] or pulse["cash"] < pol["min_cash_reserve_usd"]:
                    continue
                acts = []
                uploaded = self.db.kv_get("programs", {})
                for phase, key in (("ascent", "ascent"), ("booster_landing", "booster")):
                    name, src = self._program(phase, c[key])
                    c[key + "_prog"] = name
                    if name not in uploaded:
                        acts.append({"kind": "upload_flight_software", "name": name,
                                     "phase": phase, "source": src})
                name, src = self._program(None, c["site"])
                c["site_prog"] = name
                if name not in uploaded:
                    acts.append({"kind": "upload_site_autonomy", "name": name, "source": src})
                c["lifter_label"], c["kit_label"] = f"lifter-{cid}", f"kit-{cid}"
                if not c.get("lifter_id"):
                    acts.append({"kind": "build_assembly", "blueprint_id": c["lifter_blueprint"],
                                 "node_id": self.home, "label": c["lifter_label"]})
                if not c.get("kit_id") and not c.get("cargo_only"):
                    acts.append({"kind": "build_assembly", "blueprint_id": c["kit_blueprint"],
                                 "node_id": self.home, "packed": True, "label": c["kit_label"]})
                if not c.get("propellant_bought"):
                    for com, t in c["propellant"].items():
                        acts.append({"kind": "spot_trade", "node_id": "earth", "commodity": com,
                                     "delta_tonnes": round(t * 1.01 + 0.5, 2)})
                if not c.get("cargo_bought"):
                    for com, t in (c.get("cargo") or {}).items():
                        acts.append({"kind": "spot_trade", "node_id": "earth", "commodity": com,
                                     "delta_tonnes": t})
                self._go(c, f"{cid}-order-{att}", acts, "cb_order")
            elif c["step"] == "load":
                p = c["propellant"]
                ids = self.db.kv_get("programs", {})
                st = {a["assembly_id"]: a for a in pulse.get("assemblies", [])}.get(c["lifter_id"]) or {}
                acts = [{"kind": "refuel_assembly", "assembly_id": c["lifter_id"],
                         "lox_tonnes": p.get("lox", 0.0), "lch4_tonnes": p.get("lch4", 0.0),
                         "lh2_tonnes": p.get("lh2", 0.0)},
                        {"kind": "bind_flight_software", "assembly_id": c["lifter_id"],
                         "phase": "ascent", "program_id": ids.get(c["ascent_prog"], c["ascent_prog"])},
                        {"kind": "bind_flight_software", "assembly_id": c["lifter_id"],
                         "phase": "booster_landing", "program_id": ids.get(c["booster_prog"], c["booster_prog"])}]
                self._go(c, f"{cid}-load-{att}", acts, "cb_all_ok", next_step="launch")
            elif c["step"] == "launch":
                w = pulse.get("home_weather") or {}
                if not pol["launch_enabled"]:
                    continue
                if self.db.kv_get("launch_hold"):
                    if tick % 50 == 0:
                        log.warning("%s: launch held: %s", cid, self.db.kv_get("launch_hold"))
                    continue
                if w.get("clearance") != "clear" or w.get("wind_shear_ms", 99) > pol["max_wind_shear_ms"]:
                    continue
                az = c.get("azimuth_deg") or self.azimuth_for(c["destination"])
                if az is None:
                    log.error("%s: no in-corridor azimuth for %s", cid, c["destination"])
                    c["step"] = "done"
                    self._save_campaign(c)
                    continue
                acts = [{"kind": "launch_transit", "assembly_id": c["lifter_id"],
                         "destination_node": c["destination"], "launch_azimuth_deg": az}]
                if c.get("kit_id"):
                    acts[0]["kits"] = [c["kit_id"]]
                if c.get("cargo"):
                    acts[0]["cargo"] = c["cargo"]
                self._go(c, f"{cid}-launch-{att}", acts, "cb_launch")
            elif c["step"] == "deploy" and c.get("cargo_only"):
                st = {a["assembly_id"]: a for a in pulse.get("assemblies", [])}.get(c["lifter_id"])
                if st and not st.get("in_transit") and st.get("node_id") == c["destination"]:
                    c["step"] = "done"
                    self._save_campaign(c)
            elif c["step"] == "deploy":
                st = {a["assembly_id"]: a for a in pulse.get("assemblies", [])}.get(c["lifter_id"])
                if st and (st.get("in_transit") or st.get("node_id") != c["destination"]):
                    continue
                acts = [{"kind": "deploy_kit", "kit_id": c["kit_id"], "label": f"station-{cid}"}]
                self._go(c, f"{cid}-deploy-{att}", acts, "cb_deploy")
            elif c["step"] == "activate":
                acts = [{"kind": "bind_site_autonomy", "assembly_id": c["station_id"],
                         "program_id": self.db.kv_get("programs", {}).get(c["site_prog"], c["site_prog"])},
                        {"kind": "set_policy", "assembly_id": c["station_id"], "enabled": True,
                         "duty_cycle": 1.0, "priority": 5}]
                if c.get("recipe"):
                    acts[1]["recipe"] = c["recipe"]
                self._go(c, f"{cid}-activate-{att}", acts, "cb_all_ok", next_step="done")

    def _go(self, c, key, acts, cb, **ctx):
        if not acts:
            getattr(self, cb)(dict(ctx, cid=c["id"]), [], None)
            return
        if self.enqueue(key, acts, cb, dict(ctx, cid=c["id"])):
            c["busy"] = True
            self._save_campaign(c)

    def _camp(self, cid):
        return next(x for x in self.db.kv_get("campaigns", []) if x["id"] == cid)

    def _retry(self, c, why):
        c["busy"] = False
        c["attempt"] = c.get("attempt", 0) + 1
        log.error("campaign %s step %s failed (%s); attempt %d", c["id"], c["step"], why, c["attempt"])
        if c["attempt"] > 6:
            c["step"] = "done"
            c["failed"] = why
        self._save_campaign(c)

    def cb_inbox(self, ctx, receipts, err):
        self.inbox.settle(ctx["file"], receipts, err)

    def cb_order(self, ctx, receipts, err):
        c = self._camp(ctx["cid"])
        if err or receipts is None:
            return self._retry(c, err or "no receipts")
        progs = self.db.kv_get("programs", {})
        bad = None
        for r in receipts:
            s, cid_ = r.get("summary", ""), r.get("created_id") or ""
            if not r.get("ok"):
                bad = s
                continue
            if cid_.startswith(("gnc-", "edge-")):
                for key in ("ascent_prog", "booster_prog", "site_prog"):
                    if f"'{c[key]}'" in s:
                        progs[c[key]] = cid_
            elif cid_.startswith("kit-"):
                c["kit_id"] = cid_
            elif cid_.startswith("asm"):
                c["lifter_id"] = cid_
                self.db.kv_set("launcher_ids", self.db.kv_get("launcher_ids", []) + [cid_])
            elif s.startswith("bought"):
                c["propellant_bought"] = True
                c["cargo_bought"] = True
        self.db.kv_set("programs", progs)
        if c.get("lifter_id") and c["lifter_id"] not in self.db.kv_get("launcher_ids", []):
            self.db.kv_set("launcher_ids", self.db.kv_get("launcher_ids", []) + [c["lifter_id"]])
        if bad or not ((c.get("kit_id") or c.get("cargo_only")) and c.get("lifter_id")):
            return self._retry(c, bad or "missing ids")
        c.update(step="load", busy=False, attempt=0)
        self._save_campaign(c)

    def cb_all_ok(self, ctx, receipts, err):
        c = self._camp(ctx["cid"])
        if err or not receipts or not all(r.get("ok") for r in receipts):
            return self._retry(c, err or "receipt failure")
        c.update(step=ctx["next_step"], busy=False, attempt=0)
        self._save_campaign(c)

    def cb_launch(self, ctx, receipts, err):
        c = self._camp(ctx["cid"])
        if err or not receipts:
            return self._retry(c, err or "no receipt")
        r = receipts[0]
        if r.get("ok"):
            c.update(step="deploy", busy=False, attempt=0, launch_summary=r.get("summary"))
            self._save_campaign(c)
        else:
            # scrub holds are safe on the pad: retry with a fresh key next clear tick
            self._retry(c, r.get("summary"))

    def cb_deploy(self, ctx, receipts, err):
        c = self._camp(ctx["cid"])
        if err or not receipts or not receipts[0].get("ok"):
            return self._retry(c, err or (receipts[0].get("summary") if receipts else "none"))
        c.update(step="activate", busy=False, attempt=0, station_id=receipts[0].get("created_id"))
        self._save_campaign(c)

    # -- analytics ---------------------------------------------------------
    def poll_market(self, tick, pulse, pol):
        try:
            macro = self.client.macro()
            cat = self.client.catalog()
        except Exception as e:
            log.warning("market poll failed: %r", e)
            return
        debris = {n["id"]: [n.get("orbital_debris_t"), n.get("collision_risk_pct"),
                            n.get("solar_flux")] for n in cat["nodes"] if n["kind"] == "orbital"}
        self.db.x("INSERT OR REPLACE INTO market_ticks VALUES(?,?,?)",
                  (tick, "macro", json.dumps(macro)))
        self.db.x("INSERT OR REPLACE INTO market_ticks VALUES(?,?,?)",
                  (tick, "debris", json.dumps(debris)))
        self.db.x("INSERT OR REPLACE INTO market_ticks VALUES(?,?,?)",
                  (tick, "spot_earth", json.dumps(cat.get("spot_prices_earth"))))
        occupied = {a.get("node_id") for a in pulse.get("assemblies", [])}
        for nid in occupied:
            if nid in debris and (debris[nid][0] or 0) > pol["debris_alert_t"]:
                log.warning("DEBRIS ALERT %s: %.1f t, collision risk %.0f%%", nid,
                            debris[nid][0], debris[nid][1] or 0)

    async def run(self):
        log.info("ground segment daemon up; policy=%s", json.dumps(load_policy())[:200])
        await self.ingestor.run()


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    asyncio.run(Daemon().run())


if __name__ == "__main__":
    main()
