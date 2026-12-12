# Edge site autonomy for parked/spent vehicles: safe the stage by venting
# residual cryogens (no ZBO hardware worth powering) and keep the bus alive.
import math


def step_site(telem, mem):
    out = {"enabled": False, "duty_cycle": 0.0, "auto_repair": True}
    pa = telem.get("loop_a_kpa", 250.0)
    pb = telem.get("loop_b_kpa", 250.0)
    if pa < mem.get("pa", pa) - 4.0 or pa < 200.0:
        mem["a_bad"] = True
    mem["pa"] = pa
    if mem.get("a_bad", False) and pb > 100.0:
        out["coolant_loop"] = 2
    else:
        out["coolant_loop"] = 1
    vent = {}
    lox = telem.get("fuel_lox_t", 0.0)
    lh2 = telem.get("fuel_lh2_t", 0.0)
    lch4 = telem.get("fuel_lch4_t", 0.0)
    if lox > 0.0:
        vent["lox"] = lox
    if lh2 > 0.0:
        vent["lh2"] = lh2
    if lch4 > 0.0:
        vent["lch4"] = lch4
    if len(vent) > 0:
        out["vent"] = vent
    if telem.get("bus_temp_k", 290.0) < 236.0:
        out["heater_kw"] = 3.0
    if telem.get("sel_latched", False):
        out["avionics_power_cycle"] = True
    if telem.get("collision_risk_pct", 0.0) > 1.5:
        out["evade_conjunction"] = True
    return out
