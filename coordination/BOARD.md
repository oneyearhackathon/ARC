# Team board

Statuses: `open` · `claimed` · `review` · `done` · `blocked`. Claim by editing the line
(owner + status) in its own commit. Add handoff notes under the task.

## Humans
- Teammate A (e@…): orchestrator session — Flight Ops
- Teammate B: Platform lane (Azure hosting, `/status`, deploy)
- Teammate C: _fill in lane_

## Tasks (highest expected value first)

| # | Task | Lane | Owner | Status |
| :- | :--- | :--- | :--- | :--- |
| 1 | Reentry capsule: parametric design, `atmospheric_reentry` controller, twin regime, one stand run | GNC & Twin | — | open |
| 2 | Zero-g manufacturing case: verify the fibre recipe, shipyard module needs, whether Earth-bought inputs sell as exports, price impact | Markets & Strategy | — | open |
| 3 | Pick the destination for Lifter-2 + two-cluster compute kit (debris trend, sunlight, pass coverage) and request the launch | Flight Ops | — | open |
| 4 | `/status` endpoint + JSON logs + Dockerfile; deploy one replica on Azure Container Apps | Platform | Teammate B | claimed |
| 5 | Fable strategy agent woken every 15–60 s and on failure/RFP events; writes a decision log; proposes bounded changes as requests (needs Anthropic key) | Markets & Strategy | — | open |
| 8 | Durable Swarm API: mirror campaign states as durable workflows advanced by receipts (needs Durable token, endpoint, starter repo) | Platform | — | open |
| 9 | Read-only MCP server over `groundseg.db` for all agents | Platform | — | open |
| 6 | Beamed-power station design and economics at reachable shells | Markets & Strategy | — | open |
| 7 | Orbital transfer capability to `meo_ring` (self-propelled station or larger launcher) | GNC & Twin | — | open |

## Stand runs and metered spend log
| Tick | Who | What | Cost | Result |
| :- | :- | :- | :- | :- |
| 540 | orchestrator | flight stand: ascent + booster recovery | $2,000 | success, matched twin |
| 645 | orchestrator | autonomy stand: kessler_debris | $750 | survived |

## Notes

## Flight Ops log — ticks 1795–2250 (orchestrator session)

- **Stand runs:** reentry capsule bp-38165 ($2,000, pass, 7.6 m/s touchdown); ascent+booster requalification on v18.3 ($2,000, pass, 164.8 x 190.2 km, booster 1.59 m/s).
- **LOSS, tick 2020:** the server restarted (stream epoch 7 -> 8) on build v18.3, whose flight telemetry has no `body_mu_m3_s2`. Our ascent program indexed it directly and crashed at T+0: Lifter-2, a PowerSat kit and its propellant were destroyed (~$300k). Fix: `ascent.py` falls back to a constant; tests pin flight code to keys present in both builds; the daemon now sets a launch hold on any epoch reset until someone requalifies and clears `launch_hold`.
- **Dead end:** Earth's market does not sell `refined_rare` or `water_ice`, so zero-g manufacturing cannot be fed from Earth. FoundrySat kit kit-38207 ($117.5k) and ComputeSat-B kit kit-37206 are parked at earth_azores.
- **Working revenue line:** two PowerSat-H1 (bp-38295: frame_orbital + solar_power_transmitter + radiator + 12.5 t hydrolox kick stage) are in `geo_ring` (asm-38334 health 0.56 after 150 ticks of LEO debris; asm-38404 health 0.94). Together ~$2,500/tick beamed-power revenue.
- **Recipe that got them there:** 3 launches (2 kits + 4.6 t hydrolox each, 1 propellant-only), spent-stage leftovers moved with `transfer_propellant`, then `launch_transit` to `geo_ring` with `tof_hours: 24` (server needs 3,990 m/s, 12.3-12.4 t; at tof 5.3 h it wants 4,827 m/s). The server's transfer cost ignores phasing: it is Hohmann + combined plane change, cheaper with longer tof up to ~12-24 h. LH2 boils out of satellite tanks in ~90 ticks: load and depart in the same tick. Load LOX and LH2 together (ratio check).
- **Stockpile:** ~44 t metals and ~29 t structural parts at `leo_return` from scrapped stages.
- **Spending freeze (owner instruction, tick ~2215):** `data/policy.json` has `launch_enabled: false`. No purchases until a human lifts it.
