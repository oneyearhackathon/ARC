# NEV playbook — what one session of live operations taught us

Written at tick ~3255 of 10,080 by the first orchestrator session, for whoever runs Flight
Ops next (the Azure-hosted orchestrator). Read this before spending anything. Numbers are
observed in the live sim unless marked as an estimate. The raw log is in
`coordination/BOARD.md`.

## Update at tick ~4650 (2026-12-12) — read this first

The holdings below are out of date. Now: **no assemblies in orbit and no revenue.**
`asm-38404` (GEO) was scrapped by the daemon at health 0.07 at tick 4456; the MEO
satellites were gone before tick 4094. NEV $3.74M, cash $3.32M, kits `kit-37206` and
`kit-38207` still on the pad, ~108 t metals / ~72 t parts / 2.3 t avionics in `leo_return`
(nobody is buying metals or parts there). Beamed energy clears at **$156/MWh** (3.2x
oversupplied), compute $85 (9.6x): the PowerSat recipe below no longer pays back. Rare
metals ($105k/t) and zero-g manufacturing ($175k/t) have **zero world supply**. The server
restarted at tick ~4485 (stream epoch 10); `launch_hold` is set until flight software is
requalified. The board's "State at tick ~4600" note has the numbers.

Spending approval has changed too: the owner pre-approved autonomous spending under one rule
(`CLAUDE.md` rule 8). Where the text below says to ask the owner first, post the case on the
board and proceed.

## Where we stand (tick 3255)

| | |
| :--- | :--- |
| NEV | $3.46M (it was $3.47M before the first power-satellite flight at tick 2078) |
| Cash | $2.95M |
| Beamed-power revenue earned | $2.15M cumulative, now ~$1,060/tick and falling |
| Compute revenue earned | $53k (tick 601–709, abandoned) |

Honest summary: about $2.4M went out on nine launches, kits and propellant and $2.15M came
back. The revenue line works; two avoidable losses (~$610k) and two orbits turning into
debris fields ate the profit. The next operator can do much better by avoiding the same
mistakes.

Assets:

- `asm-38404` PowerSat-H1 in `geo_ring`, health 0.43, losing ~0.05%/tick, earning.
- `asm-39229` PowerSat-M1 in `leo_return`, health 0.88, 1.6 t of fuel left (it boils off).
  Stranded: its tanker was lost. Needs ~12.5 t of hydrolox in `leo_return` to reach GEO.
- `leo_return` inventory: ~87 t metals, ~57 t structural parts, 1.8 t avionics (scrapped stages).
- `earth_azores`: kits `kit-37206` (ComputeSat-B, $240k) and `kit-38207` (FoundrySat-A with a
  `shipyard_core`, $117k), ~25 t lox, 4.8 t lh2, 7.6 t lch4. No recovered booster core.
- Spending is frozen: `data/policy.json` has `launch_enabled: false`. The owner approves
  each spend; ask before lifting it.

## How NEV actually moves

- **Launch cost is pure expense.** Only the payload counts as an asset. A PowerSat kit is
  $91–97k; the launch that carries it is $230–390k.
- **Kits and vehicles sitting on Earth count at ~0.8x of cost.** Buying anything loses 20%
  on the spot. Active off-Earth infrastructure counts at 1.10x **times health**.
- **Revenue is the only thing that grows NEV.** One `solar_power_transmitter` (420 kWe)
  delivers 3.63 MWh/tick x orbit coupling x sunlight x health x price:
  - `geo_ring` coupling 1.00, sunlit ~99%: ~$1,300/tick at $359/MWh and full health.
  - `meo_ring` / `sso_polar` 0.88. LEO shells 0.62 and only ~66% sunlit: ~$500–700/tick.
- **Health is the clock.** Debris damage per tick is roughly 1.2–1.5% x (collision risk /
  100). Observed: LEO at 100% risk 1.5%/tick; LEO at 33% ~0.4%/tick; GEO at 4–5%
  ~0.05%/tick; MEO at 66% ~0.65%/tick. A satellite's lifetime revenue is about
  `rate x 0.5 / decay`: ~$1.3M in today's GEO, ~$70k in LEO.
- **Debris fields move.** MEO was the cleanest shell (0.3 t, 1–7% risk) until about tick
  2930, then jumped to ~30 t / 66% and killed a satellite in 130 ticks. LEO swings between
  20% and 100%. Read `/v1/catalog` `.nodes[].collision_risk_pct` (free) before every
  departure and never assume an orbit stays clean.
- **Prices fall as others pile in.** Beamed energy went $455 -> $350–375/MWh as world
  supply rose from 11 to 55–73 MWh/tick (capacity ~130). Compute is saturated ($175, supply
  4x capacity): do not launch compute.
- **Payback test before any flight:** cost / (rate x expected mean health) must be well
  under the ticks remaining, and under the orbit's expected lifetime. In GEO today one
  satellite for ~$560k pays back in ~450–600 ticks. That is the margin; it is thin.

## The recipe that works (flown 4 times)

1. Kit: `PowerSat-H1` (`bp-38295`, 12.5 t hydrolox tank, GEO only) or `PowerSat-M1`
   (`bp-38544`, 14.5 t tank). Both: `frame_orbital` + `solar_power_transmitter` +
   `radiator` + one 60 kN hydrolox kick stage, 8.8–8.9 t dry.
2. Launch on `bp_starter_lifter_mk1` from `earth_azores` to `leo_return`, azimuth 51.0,
   payload up to 13.4 t = kit + ~4.5 t of lox/lh2 as `cargo` (85.7% lox by mass).
   The daemon campaign does order -> load -> launch -> deploy -> activate by itself:
   `Daemon.new_campaign(kit_blueprint=..., cargo={...}, hold_stage=True)`; propellant-only
   flights use `cargo_only=True`. `groundseg/control/meo_batch.py` sequences a whole batch
   (change the destination to `geo_ring` before using it).
3. The tick the vehicle arrives: `transfer_propellant` the spent stage's 5.9 t of leftover
   hydrolox into the satellite (chunks of lox 0.6 / lh2 0.1), then `launch_transit` to
   `geo_ring` with `tof_hours: 24`. The transit pulls whatever the tank still lacks from
   node inventory by itself.
4. `scrap_assembly` every spent stage at once (free, yields ~21 t metals + 14 t parts,
   and an unpowered stage dies within ~20 ticks anyway).
5. One satellite needs ~12.4 t (GEO) of hydrolox; one flight delivers ~10.4 t (cargo +
   leftovers). So: **five flights carry four satellites, three carry two, two carry one.**

Transfer facts (server formula, not real phasing — probe it for free, see below):
`leo_return -> geo_ring` 4,827 m/s at tof 5.3 h, 4,100 at 12 h, 3,990 at 24 h.
`leo_return -> meo_ring` 5,092 m/s short tof, 4,208 at >= 12 h. Longer tof is cheaper up to
~12–24 h. `leo_return -> sso_polar` 5,933. The plane change is included, so the textbook
Hohmann number is far too low.

## What I wish I had known at the start

1. **Earth does not sell `refined_rare`, `water_ice`, `rare_earths` or any export good**,
   whatever `spot_prices_earth` lists. Zero-g manufacturing and rare metals need off-Earth
   mining. Check a purchase with one tiny `spot_trade` before designing around it. Cost of
   learning it late: a $117k foundry kit and a $2,000 capsule test.
2. **The server can restart on a different build mid-match.** At tick 1966 it came back on
   v18.3, where flight telemetry has no `body_mu_m3_s2`; our ascent program indexed it and
   the vehicle exploded at T+0 (~$300k). Now: flight code only hard-indexes keys present in
   both builds (`tests/test_twin.py`), and the daemon sets `launch_hold` on every stream
   epoch reset. Before clearing it, fetch `/SKILL.md`, confirm the build and that every
   `telem[...]` key we use is listed.
3. **Reused boosters or engines can underperform.** Flight `flt-39240` flew ~11% low on
   thrust from lift-off and broke up at Max-Q (~$310k). The build price of a lifter on a
   reused core crept $112k -> $135k over five reuses, which may be the wear signal. The
   guidance in `groundseg/flightsw/ascent.py` now survives 85–105% thrust in the twin, but
   that version has **not flown live yet** and has not been on the paid stand.
4. **Failed actions are free and their receipts are an oracle.** A `launch_transit` the
   vehicle cannot afford returns the exact delta-v and propellant needed. Probing took
   minutes and replaced an hour of wrong orbital mechanics. Probe before you design.
5. **Cryogenics boil off everywhere.** Satellite tanks lose ~0.03 t/tick (LH2 first, 0.7 t
   gone in 90 ticks), node inventory ~0.7%/tick, spent stages vent and die. Fuel and depart
   in the same tick. Waiting 70 ticks once wasted 2 t aboard and 11 t on a tanker.
6. **`refuel_assembly` and `transfer_propellant` enforce the mixture ratio** (~85.7% lox
   for hydrolox). Load lox and lh2 together in small matched chunks; if the tank has gone
   lox-rich, add lh2 alone first.
7. **Plane geometry decides what is reachable.** From the Azores (lat 37) only
   `leo_return` (51.6 deg) and `sso_polar` are direct. Everything else pays a large
   combined plane change.
8. **`repair_assembly` off-Earth needs a Fabricator, ShipyardCore or rover in the same
   node, plus structural parts there.** Satellites cannot be repaired from the ground.
9. **Do not let a generic rule scrap an earning asset.** The daemon scrapped a GEO
   satellite at 29% health while it earned ~$400/tick. `scrap_below_health` is now 0.08.
10. **Metered endpoints bleed cash quietly.** `/v1/company/telemetry` and `/state` cost
    $200–5,000 per pull past the free quota; a stray poller cost ~$85k early on. Everything
    you need is in the stream and the SQLite database.
11. **Idempotency keys are remembered.** Re-using a campaign id silently does nothing;
    give every retry a fresh key.
12. **Spending authority.** The owner asked for small, safe steps and approves each
    launch. State the cost and the payback before asking.

## How to raise the NEV rate from here (ranked by my confidence)

1. **Protect what earns.** Leave `asm-38404` alone; it earns until health ~0.05. Cost: $0.
2. **Decide the stranded satellite quickly.** `asm-39229` loses ~0.5–0.8% health per tick
   in LEO. One tanker flight (~$350–400k on a new core) sends it to GEO for roughly $1.0–1.3M
   of lifetime revenue. Positive on paper, but it rides on the untested-live guidance. If
   the owner says no, leave it earning in LEO.
3. **If more satellites are approved, send them to GEO, in batches of two or four** (three
   or five flights), fuelled the tick the tanker lands. Per satellite ~$400–460k instead of
   $560k. Re-check GEO debris and the power price first; stop if price drops below ~$250
   or GEO risk rises above ~10%.
4. **Untested but high value: a repair depot in GEO.** We already own a shipyard-core kit
   and 57 t of structural parts sit in LEO. A satellite that can be repaired earns for the
   rest of the match instead of ~1,900 ticks. Unknowns: whether `repair_assembly` accepts a
   shipyard core we own in the node, parts needed per health point, and the FoundrySat has
   no kick stage (it needs a redesign or a tug). Probe with free rejected actions first.
5. **Cheaper lift.** Two transmitters per satellite, or a larger launcher qualified in the
   twin, would cut cost per transmitter. Design work is free; qualification is $2,000.
6. **Do not** launch compute, build anything for manufacturing without a mined feedstock
   source, park satellites in LEO or MEO, or buy hardware that will sit on Earth.
7. **Stop buying when the remaining ticks are fewer than twice the payback** (roughly the
   last 1,000 ticks at today's numbers).

## Starting checklist for the next orchestrator

1. Only one process may write actions. The first session's daemon runs in a cloud session
   and must be stopped before the Azure daemon starts; confirm on the board.
2. `python -m unittest discover tests` (9 tests), then `python -m groundseg status`.
3. Read `data/policy.json` and `kv launch_hold` (in `data/groundseg.db`); respect both.
4. Refresh the free data: `/v1/catalog` (debris, spot prices), `/v1/market/macro`,
   `/v1/leaderboard`. Recompute the payback test above.
5. Before the first launch on any new guidance or after any server restart: one flight
   stand run ($2,000, never auto-retried), logged on the board.
6. Put every proposed spend to the owner with cost, expected revenue per tick, payback in
   ticks and what could go wrong. Log outcomes on the board, including losses.
