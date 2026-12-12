# Onboard ascent GNC for two-stage launchers (Space Race Python-subset VM).
# Stage 1: vertical rise -> altitude-scheduled pitch-over with AoA limiting,
#          Max-Q and g throttling, staging with a propellant reserve for recovery.
# Stage 2: closed-loop radial-acceleration guidance to a low circular parking
#          orbit, vis-viva periapsis check, explicit SECO.
import math

RESERVE_T = 60.0       # stage-1 propellant kept for booster recovery
H_TURN = 62000.0       # altitude where the pitch program reaches PITCH_MIN
PITCH_MIN = 20.0
TURN_EXP = 0.62
H_HOLD = 190000.0      # parking altitude held during the stage-2 burn
PERI_GOAL = 162000.0   # SECO once periapsis altitude exceeds this
G_LIMIT = 4.0
QA_FRAC = 0.15         # stage-1 nose-up q*sin(aoa) budget as a fraction of max-q limit
UP_MAX = 14.0          # deg, cap on pitch above the velocity vector in stage 1
SEP_Q = 2500.0         # Pa, do not stage on the reserve above this dynamic pressure
SEP_FLOOR_T = 4.0      # stage regardless once stage-1 fuel is this low


def step(telem, mem):
    if mem.get("seco", False):
        return {"throttle": 0.0, "pitch_deg": 0.0}
    alt = telem["alt_m"]
    r = telem["r_m"]
    # v18.3 servers do not send body_mu_m3_s2: fall back to the constant, then to g*r^2
    mu = telem.get("body_mu_m3_s2", 0.0)
    if mu <= 0.0:
        body = telem.get("body_id", "earth")
        if body == "earth":
            mu = 3.986004418e14
        elif body == "moon":
            mu = 4.9048695e12
        elif body == "mars":
            mu = 4.282837e13
        else:
            mu = telem.get("local_g_ms2", 9.80665) * r * r
    rb = telem["body_radius_m"]
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    vrel = telem["v_rel_tangential_ms"]
    q = telem["dyn_pressure_pa"]
    qlim = telem["max_q_limit_pa"]
    stage = telem["stage_idx"]
    fuel = telem["stage_fuel_t"]
    mass = telem["mass_t"]
    fmax = max(1.0, telem["max_thrust_kn"])
    n_eng = telem["engine_count"]
    out = {}

    # vis-viva orbital elements
    energy = 0.5 * (vr * vr + vt * vt) - mu / r
    h = r * vt
    ecc = sqrt(max(0.0, 1.0 + 2.0 * energy * h * h / (mu * mu)))
    peri = -1.0e9
    apo = 1.0e12
    if energy < 0.0:
        sma = -mu / (2.0 * energy)
        peri = sma * (1.0 - ecc) - rb
        apo = sma * (1.0 + ecc) - rb

    if telem["fairing_attached"] and alt > 118000.0 and q < 5.0:
        out["fairing_jettison"] = True

    throttle = 1.0
    engines = n_eng
    if stage == 0:
        if alt < 600.0:
            pitch = 90.0
        else:
            frac = clamp((alt - 600.0) / H_TURN, 0.0, 1.0)
            pitch = 90.0 - (90.0 - PITCH_MIN) * frac ** TURN_EXP
            if q > 1500.0 and hypot(vr, vrel) > 60.0:
                fpa = degrees(atan2(vr, vrel))
                lim = 2.5
                if q < 6000.0:
                    lim = 6.0
                # Nose-up authority: with an engine out the stack climbs slowly and gravity
                # flattens the path inside the dense air. Allow pitching above the velocity
                # vector up to a q-alpha budget (structural limit is 0.30 * qlim).
                up = clamp(degrees(asin(clamp(QA_FRAC * qlim / q, 0.0, 1.0))), lim, UP_MAX)
                pitch = clamp(pitch, fpa - lim, fpa + up)
        if q > 0.62 * qlim:
            throttle = clamp(1.0 - 3.2 * (q / qlim - 0.62), 0.32, 1.0)
        glim = G_LIMIT * 9.80665 * mass / fmax
        throttle = clamp(min(throttle, glim), 0.32, 1.0)
        # Stage on the recovery reserve only once clear of the dense air; a low-thrust
        # stack keeps burning into the reserve (booster expended) to save the payload.
        if fuel <= RESERVE_T and (q < SEP_Q or fuel <= SEP_FLOOR_T):
            out["stage_sep"] = True
        out["throttle"] = throttle
        out["pitch_deg"] = clamp(pitch, -90.0, 90.0)
        return out

    # ---- upper stage -----------------------------------------------------
    if peri >= PERI_GOAL and apo < 3.5 * telem["target_alt_m"] and ecc < 0.2:
        mem["seco"] = True
        out["throttle"] = 0.0
        out["pitch_deg"] = 0.0
        return out
    a_des = G_LIMIT * 9.80665
    if peri > -900000.0:
        a_des = 9.0
    if peri > -150000.0:
        a_des = 3.0
    want_kn = a_des * mass
    if want_kn < 0.32 * fmax and n_eng > 1:
        engines = 1
        fmax_e = fmax / n_eng
    else:
        fmax_e = fmax
    throttle = clamp(want_kn / fmax_e, 0.32, 1.0)
    a_thr = throttle * fmax_e / mass
    vr_des = clamp(0.012 * (H_HOLD - alt), -120.0, 900.0)
    a_r = 0.08 * (vr_des - vr)
    need = a_r + mu / (r * r) - vt * vt / r
    sinp = clamp(need / max(0.1, a_thr), -0.35, 0.92)
    out["throttle"] = throttle
    out["active_engines"] = engines
    pitch = degrees(asin(sinp))
    if q > 800.0 and hypot(vr, vrel) > 60.0:
        fpa = degrees(atan2(vr, vrel))
        up = clamp(degrees(asin(clamp(QA_FRAC * qlim / q, 0.0, 1.0))), 2.5, 60.0)
        pitch = clamp(pitch, fpa - 2.5, fpa + up)
    out["pitch_deg"] = pitch
    return out
