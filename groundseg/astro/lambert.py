"""Universal-variable Lambert solver and porkchop search for the explicit
`tof_hours` the server demands on every orbital / inter-body transfer."""
import math


def _stumpff(z):
    if z > 1e-6:
        s = math.sqrt(z)
        return (1 - math.cos(s)) / z, (s - math.sin(s)) / (s ** 3)
    if z < -1e-6:
        s = math.sqrt(-z)
        return (math.cosh(s) - 1) / (-z), (math.sinh(s) - s) / (s ** 3)
    return 0.5 - z / 24, 1 / 6 - z / 120


def _norm(v):
    return math.sqrt(sum(x * x for x in v))


def lambert(mu, r1, r2, tof_s, prograde=True):
    """Return (v1, v2) km/s for the zero-revolution transfer r1 -> r2."""
    n1, n2 = _norm(r1), _norm(r2)
    cos_d = max(-1.0, min(1.0, sum(a * b for a, b in zip(r1, r2)) / (n1 * n2)))
    cz = r1[0] * r2[1] - r1[1] * r2[0]
    dnu = math.acos(cos_d)
    if (cz < 0) == prograde:
        dnu = 2 * math.pi - dnu
    A = math.sin(dnu) * math.sqrt(n1 * n2 / (1 - cos_d)) if abs(1 - cos_d) > 1e-12 else 0.0
    if A == 0.0:
        raise ValueError("degenerate Lambert geometry")

    def y(z):
        C, S = _stumpff(z)
        return n1 + n2 + A * (z * S - 1) / math.sqrt(C)

    def t_of(z):
        C, S = _stumpff(z)
        yy = y(z)
        if yy < 0:
            return None
        return ((yy / C) ** 1.5 * S + A * math.sqrt(yy)) / math.sqrt(mu)

    lo, hi = -4 * math.pi ** 2, 4 * math.pi ** 2 - 1e-6
    while t_of(lo) is None:
        lo += 0.5
        if lo >= hi:
            raise ValueError("no Lambert bracket")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        t = t_of(mid)
        if t is None or t < tof_s:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    z = 0.5 * (lo + hi)
    yy = y(z)
    f, g, gd = 1 - yy / n1, A * math.sqrt(yy / mu), 1 - yy / n2
    v1 = tuple((b - f * a) / g for a, b in zip(r1, r2))
    v2 = tuple((gd * b - a) / g for a, b in zip(r1, r2))
    return v1, v2


def porkchop(eph, mu, src, dst, tick0, depart_ticks, tofs_hours, r_park_src=None,
             mu_src=None, r_park_dst=None, mu_dst=None):
    """Grid-search departure tick x tof for sun-parented nodes. Returns rows
    sorted by total dv: (dv_total, depart_tick, tof_hours, v_inf_dep, v_inf_arr)."""
    from .kepler import oberth_dv, HOURS_PER_TICK
    out = []
    for dt in depart_ticks:
        r1, vb1 = eph.helio_state(src, tick0 + dt)
        for tof in tofs_hours:
            r2, vb2 = eph.helio_state(dst, tick0 + dt + tof / HOURS_PER_TICK)
            try:
                v1, v2 = lambert(mu, r1, r2, tof * 3600.0)
            except (ValueError, ZeroDivisionError):
                continue
            vi1 = _norm(tuple(a - b for a, b in zip(v1, vb1)))
            vi2 = _norm(tuple(a - b for a, b in zip(v2, vb2)))
            d1 = oberth_dv(mu_src, r_park_src, vi1) if mu_src else vi1
            d2 = oberth_dv(mu_dst, r_park_dst, vi2) if mu_dst else vi2
            out.append((d1 + d2, tick0 + dt, tof, vi1, vi2))
    return sorted(out)
