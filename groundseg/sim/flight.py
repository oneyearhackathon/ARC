"""Local white-box twin of the server's 0.5 s polar 2D RK4 flight engine
(physics ICD section 4). Used to iterate flight software for $0 before paying
for HITL qualification.

Supported regimes: `ascent` (with optional integrated booster recovery) and
standalone `booster_landing`.
"""
import math
from dataclasses import dataclass, field

G0 = 9.80665
DT = 0.5

BODIES = {
    "earth": dict(mu=3.986004418e14, R=6371000.0, g0=9.80665, rot=465.1, temp0=288.0,
                  rho0=1.225, p0=101325.0, H=8400.0, atm_top=110000.0, k_sg=1.7415e-4,
                  gamma_r=401.8, jet=(11500.0, 4200.0, 26.0), parking=220000.0),
    "moon": dict(mu=4.9048695e12, R=1737400.0, g0=1.625, rot=4.62, temp0=210.0, rho0=0.0,
                 p0=0.0, H=1.0, atm_top=0.0, k_sg=0.0, gamma_r=0.0, jet=None, parking=100000.0),
    "mars": dict(mu=4.282837e13, R=3389500.0, g0=3.721, rot=241.2, temp0=215.0, rho0=0.020,
                 p0=610.0, H=11100.0, atm_top=115000.0, k_sg=1.90e-4, gamma_r=250.0,
                 jet=(9000.0, 4500.0, 14.0), parking=250000.0),
}

PROPELLANT_ISP = {"kerolox": 342.0, "methalox": 378.0, "hydrolox": 455.0,
                  "lh2_ntp": 880.0, "xenon_hall": 2900.0}


def isp_vac(propellant, eps):
    eps_norm = min(1.0, max(0.0, math.log(eps / 8.0) / math.log(15.0)))
    return PROPELLANT_ISP[propellant] * (0.91 + 0.13 * eps_norm)


@dataclass
class Stage:
    name: str
    propellant: str
    prop_t: float
    dry_t: float
    engines: int
    thrust_kn: float
    eps: float
    reusable: bool = False

    @property
    def isp(self):
        return isp_vac(self.propellant, self.eps)


@dataclass
class Vehicle:
    stages: list
    fairing_d: float = 0.0
    fairing_l: float = 0.0
    fairing_mass_t: float = 0.0
    max_q_pa: float = 52000.0
    extra_dry_t: float = 0.0  # non-stage dry mass carried to orbit

    @classmethod
    def from_blueprint(cls, bp):
        stages = [Stage(s["name"], s["propellant"], s["propellant_mass_t"], s["dry_mass_t"],
                        s["engine_count"], s["thrust_per_engine_kn"],
                        s["nozzle_expansion_ratio"], s.get("reusable", False))
                  for s in bp["stages"]]
        f = bp.get("fairing") or {}
        fm = f.get("mass_t") or 0.0
        extra = max(0.0, bp.get("dry_mass_t", 0.0) - sum(s.dry_t for s in stages) - fm)
        return cls(stages, f.get("diameter_m") or 0.0, f.get("length_m") or 0.0, fm,
                   f.get("max_q_pa") or 52000.0, extra)


@dataclass
class Env:
    body: str = "earth"
    lat_deg: float = 0.0
    elevation_m: float = 0.0
    azimuth_deg: float = 90.0
    wind_shear_ms: float = 0.0
    atm_disp: float = 1.0
    thrust_disp: float = 1.0
    wind_disp: float = 0.0
    target_alt_m: float = 400000.0

    def __post_init__(self):
        b = BODIES[self.body]
        self.b = b
        if self.body == "earth":
            self.v_rot = 465.1 * math.cos(math.radians(self.lat_deg)) * math.sin(
                math.radians(self.azimuth_deg))
        else:
            self.v_rot = b["rot"]

    def atmos(self, alt):
        b = self.b
        h = max(0.0, alt) + max(0.0, self.elevation_m)
        if b["rho0"] <= 0.0 or h >= b["atm_top"]:
            return 0.0, 0.0, 300.0, 0.0
        h_eff = (1.04 if h < 12000.0 else 0.90) * b["H"]
        tau = min(1.0, max(0.0, (b["atm_top"] - h) / 6000.0))
        f = math.exp(-h / h_eff) * tau * self.atm_disp
        temp = max(190.0, b["temp0"] - 0.0055 * min(h, 12000.0))
        a = max(180.0, math.sqrt(b["gamma_r"] * temp))
        return b["rho0"] * f, b["p0"] * f, a, self.wind(h)

    def wind(self, h):
        b = self.b
        if not b["jet"]:
            return 0.0
        peak, width, amp = b["jet"]
        z = (h - peak) / width
        if self.wind_shear_ms != 0.0:
            sign = -1.0 if self.wind_disp < -0.15 else 1.0
            fade = min(1.0, max(0.0, (b["atm_top"] - h) / 35000.0))
            return sign * self.wind_shear_ms * (0.32 + 0.68 * math.exp(-0.5 * z * z)) * fade * (
                1.0 + 0.10 * self.wind_disp)
        return self.wind_disp * amp * math.exp(-0.5 * z * z)


@dataclass
class Result:
    phase: str
    outcome: str
    diagnostic: str
    t: float = 0.0
    peak_q: float = 0.0
    peak_g: float = 0.0
    apo_m: float = 0.0
    peri_m: float = 0.0
    fuel_left_t: float = 0.0
    touchdown_ms: float = 0.0
    downrange_m: float = 0.0
    pad_error_m: float = 0.0
    events: list = field(default_factory=list)
    trace: list = field(default_factory=list)
    booster: object = None

    @property
    def ok(self):
        return self.outcome == "success"


def elements(r, vr, vt, mu, R):
    E = 0.5 * (vr * vr + vt * vt) - mu / r
    h = r * vt
    e = math.sqrt(max(0.0, 1.0 + 2.0 * E * h * h / (mu * mu)))
    if E >= 0:
        return float("inf"), r * 0 + (h * h / mu) / (1 + e) - R, e
    a = -mu / (2 * E)
    return a * (1 + e) - R, a * (1 - e) - R, e


class _Engine:
    """Shared integrator for one rigid body under thrust + drag + gravity."""

    def __init__(self, env):
        self.env = env
        self.mu = env.b["mu"]
        self.R = env.b["R"]

    def aero(self, r, vr, vt):
        rho, p, a_snd, wind = self.env.atmos(r - self.R)
        v_air_t = vt - self.env.v_rot * (r / self.R) - wind
        v_air = math.hypot(vr, v_air_t)
        return rho, p, a_snd, v_air_t, v_air

    def deriv(self, s, F, pitch, cd_area_fn, isp_eff):
        r, th, vr, vt, m = s
        rho, p, a_snd, v_air_t, v_air = self.aero(r, vr, vt)
        D = 0.0
        if rho > 0.0 and v_air > 1e-6:
            D = 0.5 * rho * v_air * v_air * cd_area_fn(v_air / a_snd)
        Dr = -D * vr / v_air if v_air > 1e-6 else 0.0
        Dt = -D * v_air_t / v_air if v_air > 1e-6 else 0.0
        Fr, Ft = F * math.sin(pitch), F * math.cos(pitch)
        return (vr,
                vt / r - self.env.v_rot / self.R,
                (Fr + Dr) / m - self.mu / (r * r) + vt * vt / r,
                (Ft + Dt) / m - vr * vt / r,
                -F / (isp_eff * G0) if F > 0 else 0.0)

    def rk4(self, s, F, pitch, cd_area_fn, isp_eff, dt=DT):
        def add(a, b, k):
            return tuple(x + k * y for x, y in zip(a, b))
        k1 = self.deriv(s, F, pitch, cd_area_fn, isp_eff)
        k2 = self.deriv(add(s, k1, dt / 2), F, pitch, cd_area_fn, isp_eff)
        k3 = self.deriv(add(s, k2, dt / 2), F, pitch, cd_area_fn, isp_eff)
        k4 = self.deriv(add(s, k3, dt), F, pitch, cd_area_fn, isp_eff)
        return tuple(x + dt / 6 * (a + 2 * b + 2 * c + d)
                     for x, a, b, c, d in zip(s, k1, k2, k3, k4))


def _engine_state(stage, p_amb, thrust_disp):
    loss = min(0.72, max(0.0, (p_amb / 101325.0) * (0.045 + 0.0072 * stage.eps)))
    eta = max(0.20, 1.0 - loss)
    f_max = stage.engines * stage.thrust_kn * 1000.0 * eta * thrust_disp
    return f_max, stage.isp * eta


def _throttle(cmd, stage):
    thr = float(cmd.get("throttle", 0.0) or 0.0)
    n = cmd.get("active_engines")
    n = stage.engines if n is None else int(min(stage.engines, max(1, n)))
    if thr <= 0.0:
        return 0.0, n
    return min(1.0, max(0.32, thr)), n


def _telem(phase, env, eng, t, s, stage, stage_idx, fuel_t, mass_t, f_max, isp_eff,
           q, mach, aoa_deg, g_load, v_air, p_amb, fairing, max_q, heat=0.0):
    r, th, vr, vt, _ = s
    R = eng.R
    v_rel_t = vt - env.v_rot * (r / R)
    v_surf = math.hypot(vr, v_rel_t)
    inertial = math.hypot(vr, vt)
    return {
        "phase": phase, "body_id": env.body, "t": t, "alt_m": r - R, "r_m": r,
        "body_radius_m": R, "body_mu_m3_s2": eng.mu, "body_g_ms2": env.b["g0"],
        "gravity_ms2": env.b["g0"], "local_g_ms2": eng.mu / (r * r), "rot_vel_ms": env.v_rot,
        "escape_vel_ms": math.sqrt(2 * eng.mu / r), "target_alt_m": env.target_alt_m,
        "downrange_m": th * R, "pad_error_m": abs(th * R), "v_radial_ms": vr,
        "v_tangential_ms": vt, "v_rel_tangential_ms": v_rel_t, "v_surface_ms": v_surf,
        "v_air_ms": v_air, "wind_shear_ms": env.wind_shear_ms, "orbital_speed_ms": inertial,
        "speed_ms": inertial if phase == "ascent" else v_surf, "mach": mach,
        "dyn_pressure_pa": q, "max_q_limit_pa": max_q, "aoa_deg": aoa_deg,
        "atm_pressure_pa": p_amb, "heat_flux_wm2": heat, "convective_heat_wm2": heat,
        "radiative_heat_wm2": 0.0, "ablator_remaining_t": 0.0, "g_load": g_load,
        "mass_t": mass_t, "stage_idx": stage_idx, "stage_fuel_t": fuel_t,
        "engine_count": stage.engines, "single_engine_thrust_kn": f_max / stage.engines / 1000.0,
        "min_throttle": 0.32, "max_thrust_kn": f_max / 1000.0, "isp_eff_s": isp_eff,
        "nozzle_eps": stage.eps, "fairing_attached": fairing,
        "max_touchdown_speed_ms": 3.5 if phase == "booster_landing" else 7.5,
        "chutes_deployed": False, "chute_max_mass_t": 0.0, "terrain_slope_deg": 0.0,
        "boulder_hazard": 0.0,
    }


def run_ascent(vehicle, env, step, payload_t=0.0, booster_step=None, fuel_fraction=1.0,
               t_max=4000.0, trace_every=10):
    eng = _Engine(env)
    R, mu, b = eng.R, eng.mu, env.b
    stages = vehicle.stages
    fuel = [s.prop_t * 1000.0 * fuel_fraction for s in stages]
    idx = 0
    fairing = vehicle.fairing_mass_t > 0 or vehicle.fairing_d > 0
    res = Result("ascent", "failure", "")

    def mass():
        m = payload_t * 1000.0 + vehicle.extra_dry_t * 1000.0
        m += sum((stages[i].dry_t * 1000.0 + fuel[i]) for i in range(idx, len(stages)))
        if fairing:
            m += vehicle.fairing_mass_t * 1000.0
        return m

    if vehicle.fairing_d > 0:
        d = max(1.0, vehicle.fairing_d)
        a_ref = math.pi * (d / 2) ** 2
        fin = min(12.0, max(1.5, vehicle.fairing_l / vehicle.fairing_d))
    else:
        a_ref, fin = 16.0, 2.8
    cd_base = min(0.34, max(0.14, 0.34 / math.sqrt(fin)))

    def cd_area(mach):
        cd = cd_base + 0.28 * math.exp(-((mach - 1.05) / 0.32) ** 2)
        if mach > 1.25:
            cd += 0.13 / math.sqrt(max(0.3, mach * mach - 0.85))
        return cd * (1.0 if fairing else 2.75) * a_ref

    s = (R, 0.0, 0.0, env.v_rot, mass())
    mem = {}
    t = 0.0
    max_q_lim = vehicle.max_q_pa
    target_alt = max(env.target_alt_m, b["atm_top"] + (35000.0 if b["atm_top"] > 0 else 15000.0))
    min_peri = b["atm_top"] + 35000.0 if b["atm_top"] > 0 else max(5000.0, 0.45 * b["parking"])
    g_load = 0.0
    pitch = math.pi / 2
    sep_state = None
    n = 0
    while t < t_max:
        r, th, vr, vt, m = s
        rho, p_amb, a_snd, v_air_t, v_air = eng.aero(r, vr, vt)
        q = 0.5 * rho * v_air * v_air
        mach = v_air / a_snd
        fpa = math.atan2(vr, v_air_t) if v_air > 15.0 else math.pi / 2
        aoa = min(math.pi, abs(pitch - fpa)) if v_air > 40.0 else 0.0
        st = stages[idx]
        f_max, isp_eff = _engine_state(st, p_amb, env.thrust_disp)
        heat = b["k_sg"] * math.sqrt(rho / 1.5) * v_air ** 3 if not fairing else 0.0
        tel = _telem("ascent", env, eng, t, s, st, idx, fuel[idx] / 1000.0, m / 1000.0, f_max,
                     isp_eff, q, mach, math.degrees(aoa), g_load, v_air, p_amb, fairing,
                     max_q_lim, heat)
        try:
            cmd = step(tel, mem) or {}
        except Exception as e:  # mirrors server script_error
            res.outcome, res.diagnostic = "script_error", f"T+{t:.1f}s {type(e).__name__}: {e}"
            break
        if cmd.get("fairing_jettison") and fairing:
            fairing = False
            if r - R < b["atm_top"]:
                max_q_lim = 14000.0
            res.events.append(f"T+{t:.1f}s fairing jettison at {(r - R) / 1000:.1f} km")
            s = (r, th, vr, vt, mass())
            m = s[4]
        if cmd.get("stage_sep") and idx < len(stages) - 1:
            sep_state = (t, s, fuel[idx], idx)
            res.events.append(
                f"T+{t:.1f}s stage {idx + 1} sep alt {(r - R) / 1000:.1f} km "
                f"vr {vr:.0f} vt {vt:.0f} fuel {fuel[idx] / 1000:.1f} t")
            idx += 1
            s = (r, th, vr, vt, mass())
            m = s[4]
            st = stages[idx]
            f_max, isp_eff = _engine_state(st, p_amb, env.thrust_disp)
        thr, n_act = _throttle(cmd, st)
        pitch = math.radians(min(90.0, max(-90.0, float(cmd.get("pitch_deg", 90.0)))))
        F = f_max * thr * (n_act / st.engines) if fuel[idx] > 0 else 0.0
        if F > 0:
            burn = F / (isp_eff * G0) * DT
            if burn > fuel[idx]:
                F *= fuel[idx] / burn
        g_load = F / (m * G0)
        # --- limits -------------------------------------------------------
        fail = None
        if q > max_q_lim:
            fail = f"Max-Q exceeded {q / 1000:.1f} kPa > {max_q_lim / 1000:.1f}"
        elif q > 5000.0 and q * math.sin(aoa) > 0.30 * max_q_lim:
            fail = f"Q-alpha exceeded (q {q / 1000:.1f} kPa, aoa {math.degrees(aoa):.1f} deg)"
        elif heat > 280000.0:
            fail = "unfaired heating limit"
        elif g_load > 13.0:
            fail = f"axial load {g_load:.1f} g"
        res.peak_q, res.peak_g = max(res.peak_q, q), max(res.peak_g, g_load)
        apo, peri, e = elements(r, vr, vt, mu, R)
        if fail:
            res.outcome, res.diagnostic = "rud", f"T+{t:.1f}s {fail}"
            break
        if thr < 0.01 and t > 5.0 and peri >= min_peri and e < 0.22 and apo < 4 * target_alt:
            res.outcome = "success"
            res.diagnostic = (f"Orbit achieved at T+{t:.1f}s: {peri / 1000:.1f} x "
                              f"{apo / 1000:.1f} km (Max-Q {res.peak_q / 1000:.1f} kPa, "
                              f"peak {res.peak_g:.1f}g)")
            break
        if n % trace_every == 0:
            res.trace.append(dict(t=t, alt=r - R, vr=vr, vt=vt, q=q, m=m / 1000, thr=thr,
                                  pitch=math.degrees(pitch), stage=idx, apo=apo, peri=peri))
        ns = eng.rk4(s, F, pitch, cd_area, isp_eff)
        fuel[idx] = max(0.0, fuel[idx] - (s[4] - ns[4]))
        s = (ns[0], ns[1], ns[2], ns[3], mass())
        if s[0] < R:
            if t < 30.0 and s[2] <= 0:
                s = (R, 0.0, 0.0, env.v_rot, s[4])  # still held on the pad
            else:
                res.outcome, res.diagnostic = "crash", f"T+{t:.1f}s impacted surface"
                break
        t += DT
        n += 1
    else:
        res.diagnostic = "timeout without valid orbit + SECO"
    r, th, vr, vt, m = s
    res.t = t
    res.apo_m, res.peri_m, _ = elements(r, vr, vt, mu, R)
    res.fuel_left_t = fuel[idx] / 1000.0
    res.downrange_m = th * R
    if booster_step and sep_state and stages[sep_state[3]].reusable and sep_state[2] > 100.0:
        st0 = sep_state[1]
        res.booster = run_booster(vehicle, env, booster_step,
                                  init=(st0[0], st0[1], st0[2], st0[3]),
                                  fuel_t=sep_state[2] / 1000.0, stage_idx=sep_state[3])
    return res


def run_booster(vehicle, env, step, init=None, fuel_t=None, stage_idx=0, t_max=2500.0,
                trace_every=10):
    """Stage-1 recovery. Standalone default matches the HITL stand: 62 km alt,
    95 km downrange, v_r=+380 m/s, v_t=v_rot+1550 m/s."""
    eng = _Engine(env)
    R, mu, b = eng.R, eng.mu, env.b
    st = vehicle.stages[stage_idx]
    if init is None:
        init = (R + 62000.0, 95000.0 / R, 380.0, env.v_rot + 1550.0)
    fuel = (st.prop_t * 0.08 if fuel_t is None else fuel_t) * 1000.0
    area = min(28.0, max(7.0, 6.5 + 0.045 * st.prop_t))
    cd_area = lambda mach: 1.15 * area
    s = (init[0], init[1], init[2], init[3], st.dry_t * 1000.0 + fuel)
    res = Result("booster_landing", "failure", "")
    mem, t, n, g_load = {}, 0.0, 0, 0.0
    while t < t_max:
        r, th, vr, vt, m = s
        # booster recovery uses zero synoptic wind
        rho, p_amb, a_snd, _ = env.atmos(r - R)
        v_air_t = vt - env.v_rot * (r / R)
        v_air = math.hypot(vr, v_air_t)
        q = 0.5 * rho * v_air * v_air
        f_max, isp_eff = _engine_state(st, p_amb, env.thrust_disp)
        heat = b["k_sg"] * math.sqrt(rho / 2.0) * v_air ** 3
        tel = _telem("booster_landing", env, eng, t, s, st, stage_idx, fuel / 1000.0,
                     m / 1000.0, f_max, isp_eff, q, v_air / a_snd, 0.0, g_load, v_air, p_amb,
                     False, 72000.0, heat)
        try:
            cmd = step(tel, mem) or {}
        except Exception as e:
            res.outcome, res.diagnostic = "script_error", f"T+{t:.1f}s {type(e).__name__}: {e}"
            break
        thr, n_act = _throttle(cmd, st)
        pitch = math.radians(min(180.0, max(-180.0, float(cmd.get("pitch_deg", 90.0)))))
        F = f_max * thr * (n_act / st.engines) if fuel > 0 else 0.0
        if F > 0:
            burn = F / (isp_eff * G0) * DT
            if burn > fuel:
                F *= fuel / burn
        D = q * 1.15 * area
        g_load = math.hypot(F, D) / (m * G0)
        res.peak_q, res.peak_g = max(res.peak_q, q), max(res.peak_g, g_load)
        if q > 72000.0:
            res.outcome, res.diagnostic = "rud", f"T+{t:.1f}s entry Q {q / 1000:.1f} kPa > 72"
            break
        if g_load > 14.5:
            res.outcome, res.diagnostic = "rud", f"T+{t:.1f}s load {g_load:.1f} g"
            break
        if n % trace_every == 0:
            res.trace.append(dict(t=t, alt=r - R, vr=vr, vt=v_air_t, q=q, m=m / 1000, thr=thr,
                                  n=n_act, pitch=math.degrees(pitch), dr=th * R))
        eng_noW = eng
        # wind-free aero for the booster: temporarily zero the wind
        saved = env.wind_shear_ms, env.wind_disp
        env.wind_shear_ms, env.wind_disp = 0.0, 0.0
        ns = eng_noW.rk4(s, F, pitch, cd_area, isp_eff)
        env.wind_shear_ms, env.wind_disp = saved
        fuel = max(0.0, fuel - (s[4] - ns[4]))
        s = (ns[0], ns[1], ns[2], ns[3], st.dry_t * 1000.0 + fuel)
        t += DT
        n += 1
        if s[0] <= R:
            v_touch = math.hypot(s[2], s[3] - env.v_rot)
            dr = s[1] * R
            res.touchdown_ms, res.downrange_m, res.pad_error_m = v_touch, dr, abs(dr)
            zone = "RTLS" if abs(dr) <= 1500.0 else ("ASDS" if 20000.0 <= dr <= 680000.0 else None)
            if v_touch <= 3.5 and zone:
                res.outcome = "success"
                res.diagnostic = (f"{zone} touchdown {v_touch:.2f} m/s at {dr / 1000:.1f} km "
                                  f"downrange, fuel left {fuel / 1000:.2f} t")
            else:
                res.outcome = "crash"
                res.diagnostic = (f"touchdown {v_touch:.1f} m/s at {dr / 1000:.1f} km "
                                  f"downrange (zone {zone})")
            break
    else:
        res.diagnostic = "timeout"
    res.t = t
    res.fuel_left_t = fuel / 1000.0
    return res
