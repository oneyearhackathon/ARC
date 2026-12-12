"""CLI: python -m groundseg {run|status|twin|transfer}"""
import json
import sys

from . import config


def status():
    from .db import DB
    db = DB(config.DB_PATH)
    p = db.latest_pulse() or {}
    print(f"tick {p.get('tick')}  cash ${p.get('cash', 0):,.0f}  debt ${p.get('credit_debt', 0):,.0f}"
          f"  weather {(p.get('home_weather') or {}).get('clearance')}")
    for a in p.get("assemblies", []):
        print("  ", a.get("assembly_id"), a.get("label"), a.get("node_id"), a.get("link_tier"),
              "health", a.get("health", a.get("health_bucket")), "fuel", a.get("fuel_t"))
    for c in db.kv_get("campaigns", []):
        print("  campaign", c["id"], c["step"], c.get("failed", ""))
    rows = db.q("SELECT tick, cash FROM pulses ORDER BY tick DESC LIMIT 41")
    if len(rows) > 1:
        print(f"  cash drift last {rows[0]['tick'] - rows[-1]['tick']} ticks: "
              f"${rows[0]['cash'] - rows[-1]['cash']:,.0f}")
    for r in db.q("SELECT tick, severity, message FROM events ORDER BY seq DESC LIMIT 5"):
        print("  event", r["tick"], r["severity"], r["message"][:140])


def twin(args):
    from . import flightsw
    from .sim import flight, vm
    bp = json.loads((config.ROOT / "data" / "bp_starter_lifter_mk1.json").read_text())
    payload = float(args[0]) if args else 0.0
    az = float(args[1]) if len(args) > 1 else 51.0
    env = flight.Env(lat_deg=36.997, elevation_m=94.0, azimuth_deg=az, wind_shear_ms=10.0)
    r = flight.run_ascent(flight.Vehicle.from_blueprint(bp), env,
                          vm.load(flightsw.source("ascent", RESERVE_T=50.0)), payload_t=payload,
                          booster_step=vm.load(flightsw.source("booster_landing")))
    print(r.outcome, r.diagnostic, f"S2 fuel left {r.fuel_left_t:.1f} t")
    if r.booster:
        print("booster:", r.booster.outcome, r.booster.diagnostic)


def transfer(args):
    from .astro import kepler
    cat = json.loads(config.CATALOG_PATH.read_text())
    nodes = {n["id"]: n["orbital_elements"] for n in cat["nodes"]}
    a, b = nodes[args[0]], nodes[args[1]]
    if a["parent"] != b["parent"] or a["parent"] not in kepler.MU:
        sys.exit("only same-parent circular transfers here; use astro.lambert.porkchop")
    dv1, dv2, tof = kepler.hohmann(kepler.MU[a["parent"]], a["a"], b["a"])
    pc = kepler.plane_change((kepler.MU[a["parent"]] / b["a"]) ** 0.5, a["inc_deg"] - b["inc_deg"])
    print(f"{args[0]} -> {args[1]}: dv {dv1 + dv2 + pc:.3f} km/s "
          f"(burns {dv1:.3f} + {dv2:.3f}, plane {pc:.3f}), tof_hours {tof:.3f}")


def main():
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "status"), sys.argv[2:]
    if cmd == "run":
        from .control.daemon import main as run
        run()
    elif cmd == "status":
        status()
    elif cmd == "twin":
        twin(args)
    elif cmd == "transfer":
        transfer(args)
    else:
        sys.exit(__doc__)


main()
