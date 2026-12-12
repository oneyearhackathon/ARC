# Onboard reentry GNC for a lifting capsule (Space Race Python-subset VM).
# Holds a moderate angle of attack and steers the lift vector with bank angle to
# track a sink-rate corridor: lift-up when sinking too fast (bounds g and heat),
# lift-down when climbing (prevents skip-out). Chutes handle touchdown.
import math

AOA = 18.0        # trim angle of attack, deg
SINK_HI = 110.0   # desired sink rate while hypersonic, m/s
SINK_LO = 45.0    # desired sink rate when slower, m/s
BAND = 25.0


def step(telem, mem):
    vr = telem["v_radial_ms"]
    speed = telem["v_surface_ms"]
    alt = telem["alt_m"]
    g = telem["g_load"]
    want = SINK_LO
    if speed > 5500.0:
        want = SINK_HI
    sink = 0.0 - vr
    bank = 90.0
    if sink > want + BAND:
        bank = 0.0
    elif sink < want - BAND:
        bank = 180.0
    else:
        bank = 90.0 - 90.0 * (sink - want) / BAND
    if g > 7.5:
        bank = 0.0
    aoa = AOA
    if speed < 600.0 or alt < 15000.0:
        aoa = 0.0
        bank = 0.0
    return {"aoa_cmd_deg": aoa, "bank_deg": clamp(bank, 0.0, 180.0), "throttle": 0.0}
