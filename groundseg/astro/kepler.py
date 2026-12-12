"""J2000 Keplerian ephemeris from /v1/catalog orbital elements (physics ICD s3).

Positions are returned in km in the parent's frame; `helio_state` walks the
parent chain for bodies orbiting the Sun, planets and moons.
"""
import math

AU_KM = 149597870.7
MU = {"sun": 1.32712440018e11, "earth": 398600.4418, "moon": 4904.8695,
      "mars": 42828.37, "jupiter": 126686534.0}
HOURS_PER_TICK = 8.64


def solve_kepler(M, e, tol=1e-13):
    M = math.fmod(M, 2 * math.pi)
    E = M if e < 0.8 else math.pi
    for _ in range(60):
        d = (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
        E -= d
        if abs(d) < tol:
            break
    return E


def _rot(xp, yp, inc, lan, argp):
    ci, si = math.cos(inc), math.sin(inc)
    co, so = math.cos(lan), math.sin(lan)
    cw, sw = math.cos(argp), math.sin(argp)
    x = (co * cw - so * sw * ci) * xp + (-co * sw - so * cw * ci) * yp
    y = (so * cw + co * sw * ci) * xp + (-so * sw + co * cw * ci) * yp
    z = (sw * si) * xp + (cw * si) * yp
    return (x, y, z)


def state_in_parent(oe, t_hours):
    """(pos_km, vel_kms) of an element set relative to its parent at t_hours."""
    parent = oe["parent"]
    a = oe["a"] * (AU_KM if parent == "sun" else 1.0)
    e = oe["e"]
    T = oe["period_hours"]
    if not T:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)
    M = math.radians(oe["mean_anomaly_0_deg"]) + 2 * math.pi * (t_hours / T)
    E = solve_kepler(M, e)
    b = a * math.sqrt(1 - e * e)
    xp, yp = a * (math.cos(E) - e), b * math.sin(E)
    n = 2 * math.pi / (T * 3600.0)
    edot = n / (1 - e * math.cos(E))
    vxp, vyp = -a * math.sin(E) * edot, b * math.cos(E) * edot
    ang = [math.radians(oe[k]) for k in ("inc_deg", "lon_asc_node_deg", "arg_periapsis_deg")]
    return _rot(xp, yp, *ang), _rot(vxp, vyp, *ang)


class Ephemeris:
    def __init__(self, catalog):
        self.nodes = {n["id"]: n for n in catalog["nodes"]}

    def elements(self, node_id):
        return self.nodes[node_id]["orbital_elements"]

    def parent_state(self, node_id, tick):
        return state_in_parent(self.elements(node_id), tick * HOURS_PER_TICK)

    def helio_state(self, node_id, tick):
        """Heliocentric state for sun-parented nodes (planets, asteroids)."""
        oe = self.elements(node_id)
        if oe["parent"] != "sun":
            raise ValueError(f"{node_id} is not sun-parented ({oe['parent']})")
        return state_in_parent(oe, tick * HOURS_PER_TICK)


def hohmann(mu, r1_km, r2_km):
    """Coplanar circular Hohmann: (dv1, dv2 km/s, tof_hours)."""
    at = 0.5 * (r1_km + r2_km)
    v1, v2 = math.sqrt(mu / r1_km), math.sqrt(mu / r2_km)
    vp = math.sqrt(mu * (2 / r1_km - 1 / at))
    va = math.sqrt(mu * (2 / r2_km - 1 / at))
    return abs(vp - v1), abs(v2 - va), math.pi * math.sqrt(at ** 3 / mu) / 3600.0


def plane_change(v_kms, d_inc_deg):
    return 2 * v_kms * math.sin(math.radians(abs(d_inc_deg)) / 2)


def launch_azimuths(lat_deg, inc_deg, az_min, az_max):
    """Direct-ascent azimuths (deg) reaching inclination inc within the range
    corridor: cos(inc) = cos(lat) * sin(az). Returns [] if unreachable."""
    s = math.cos(math.radians(inc_deg)) / math.cos(math.radians(lat_deg))
    if abs(s) > 1:
        return []
    a = math.degrees(math.asin(s))
    cands = {round(a % 360, 4), round((180 - a) % 360, 4)}
    return sorted(x for x in cands if az_min <= x <= az_max)


def achieved_inclination(lat_deg, az_deg):
    return math.degrees(math.acos(math.cos(math.radians(lat_deg)) * math.sin(math.radians(az_deg))))


def oberth_dv(mu, r_park_km, v_inf_kms):
    vc = math.sqrt(mu / r_park_km)
    return math.sqrt(v_inf_kms ** 2 + 2 * vc * vc) - vc


def propellant_for(dv_ms, isp_s, m0_t):
    return m0_t * (1 - math.exp(-dv_ms / (isp_s * 9.80665)))
