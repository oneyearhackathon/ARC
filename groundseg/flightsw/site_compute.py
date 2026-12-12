# Edge site autonomy (FDIR) for orbital compute / power stations.
# Runs once per tick at zero lag: thermal duty management, coolant-loop
# selection, SEU scrubbing, latch-up recovery, conjunction avoidance.
import math

T_SOFT = 326.0   # start derating duty above this bus temperature
T_HARD = 342.0   # minimum duty at/above this temperature
T_COLD = 236.0   # survival heater below this


def step_site(telem, mem):
    temp = telem.get("bus_temp_k", 295.0)
    out = {"enabled": True, "priority": 5, "auto_repair": True}
    duty = 1.0
    if temp > T_SOFT:
        duty = clamp(1.0 - 0.8 * (temp - T_SOFT) / (T_HARD - T_SOFT), 0.2, 1.0)
    batt = telem.get("battery_pct", 100.0)
    if batt > 1.5:
        batt = batt / 100.0
    if telem.get("last_power_ratio", 1.0) < 0.97 and batt < 0.15:
        duty = min(duty, max(0.3, mem.get("duty", 1.0) - 0.1))
    elif mem.get("duty", 1.0) < duty:
        duty = min(duty, mem.get("duty", 1.0) + 0.05)
    if telem.get("flare_active", False):
        out["edac_scrub"] = True
    mem["duty"] = duty
    out["duty_cycle"] = duty

    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    # a decaying header pressure means a pinhole leak: latch that loop out
    if pa < mem.get("pa", pa) - 4.0 or pa < 200.0:
        mem["a_bad"] = True
    if pb < mem.get("pb", pb) - 4.0 or pb < 200.0:
        mem["b_bad"] = True
    mem["pa"] = pa
    mem["pb"] = pb
    code = telem.get("anomaly_code", None)
    if code == "coolant_loop" and not mem.get("a_bad", False) and not mem.get("b_bad", False):
        mem["a_bad"] = True
    a_ok = not mem.get("a_bad", False)
    b_ok = not mem.get("b_bad", False)
    if a_ok and b_ok:
        out["coolant_loop"] = 3
    elif a_ok:
        out["coolant_loop"] = 1
    elif b_ok:
        out["coolant_loop"] = 2
    else:
        if pa >= pb:
            out["coolant_loop"] = 1
        else:
            out["coolant_loop"] = 2
        out["duty_cycle"] = min(duty, 0.5)

    if temp < T_COLD:
        out["heater_kw"] = clamp(2.0 * (T_COLD + 6.0 - temp), 0.0, 40.0)
    else:
        out["heater_kw"] = 0.0
    if telem.get("sel_latched", False):
        out["avionics_power_cycle"] = True
    if telem.get("edac_seu_count", 0) >= 3:
        out["edac_scrub"] = True
    if telem.get("collision_risk_pct", 0.0) > 1.5:
        out["evade_conjunction"] = True
    if telem.get("solar_dust_coat", 0.0) > 0.15:
        out["eds_dust_sweep_kw"] = 5.0
    return out
