# Onboard booster recovery GNC (ASDS downrange landing, no boostback).
# coast -> supersonic entry burn (bounds entry Q) -> aero coast -> single-engine
# hoverslam with explicit surface-retrograde attitude and a soft final descent.
import math

ENTRY_ALT = 60000.0     # entry burn may start below this altitude
ENTRY_V = 1150.0        # entry burn ends below this surface-relative speed
ENTRY_ENGINES = 3
LAND_ENGINES = 1
Q_GUARD = 42000.0       # relight if dynamic pressure climbs past this
LAND_ALT = 5000.0       # hoverslam ignition is only considered below this
FINAL_V = 1.6           # commanded sink rate for the last metres


def step(telem, mem):
    alt = telem["alt_m"]
    vr = telem["v_radial_ms"]
    vrel = telem["v_rel_tangential_ms"]
    vs = telem["v_surface_ms"]
    mass = telem["mass_t"]
    fuel = telem["stage_fuel_t"]
    g = telem["local_g_ms2"]
    f1 = max(1.0, telem["single_engine_thrust_kn"])
    ph = mem.get("ph", 0)
    retro = degrees(atan2(0.0 - vr, 0.0 - vrel))
    if vs < 4.0:
        retro = 90.0
    out = {"throttle": 0.0, "pitch_deg": retro}
    if fuel <= 0.05:
        return out

    if ph == 0:
        if vr < 0.0 and alt < ENTRY_ALT:
            ph = 1
    if ph == 1:
        if vs <= ENTRY_V or alt < 12000.0:
            ph = 2
        else:
            out["throttle"] = 1.0
            out["active_engines"] = ENTRY_ENGINES
    if ph == 2:
        if telem["dyn_pressure_pa"] > Q_GUARD and vs > 300.0:
            mem["qb"] = True
        if telem["dyn_pressure_pa"] < 0.7 * Q_GUARD or vs < 280.0:
            mem["qb"] = False
        if mem.get("qb", False):
            out["throttle"] = 1.0
            out["active_engines"] = ENTRY_ENGINES
        a_net = LAND_ENGINES * f1 / mass - g
        if alt < LAND_ALT and a_net > 0.5:
            d_stop = vs * vs / (2.0 * 0.80 * a_net)
            if alt <= d_stop + 60.0 + 1.5 * vs:
                ph = 3
    if ph == 3:
        n_land = LAND_ENGINES
        if vs > 70.0 and vs * vs / (2.0 * max(1.0, alt - 8.0)) > 0.9 * (LAND_ENGINES * f1 / mass - g):
            n_land = 3
        fl = n_land * f1
        if alt > 12.0:
            a_req = vs * vs / (2.0 * max(1.0, alt - 8.0))
            thr = (a_req + g) * mass / fl
        else:
            thr = mass * (g + 1.2 * (0.0 - FINAL_V - vr)) / fl
            out["pitch_deg"] = 90.0
        out["throttle"] = clamp(thr, 0.32, 1.0)
        out["active_engines"] = n_land
    mem["ph"] = ph
    return out
