# Team board

Statuses: `open` · `claimed` · `review` · `done` · `blocked`. Claim by editing the line
(owner + status) in its own commit. Add handoff notes under the task.

## Humans
- Teammate A (e@…): orchestrator session — Flight Ops
- Teammate B: Platform lane (Azure hosting, `/status`, deploy)
- Teammate C (Cody): Markets & Strategy lane

## Tasks (highest expected value first)

| # | Task | Lane | Owner | Status |
| :- | :--- | :--- | :--- | :--- |
| 1 | Reentry capsule: parametric design, `atmospheric_reentry` controller, twin regime, one stand run | GNC & Twin | — | open |
| 2 | Zero-g manufacturing case: verify the fibre recipe, shipyard module needs, whether Earth-bought inputs sell as exports, price impact | Markets & Strategy | — | open |
| 3 | Pick the destination for Lifter-2 + two-cluster compute kit (debris trend, sunlight, pass coverage) and request the launch | Flight Ops | — | open |
| 4 | `/status` endpoint + JSON logs + Dockerfile; deploy one replica on Azure Container Apps | Platform | Teammate B / orchestrator session | done (revision 3, persistent share, inbox) |
| 5 | Fable strategy agent woken every 15–60 s and on failure/RFP events; writes a decision log; proposes bounded changes as requests (needs Anthropic key) | Markets & Strategy | Cody (Claude session) | review |
| 8 | Durable Intelligence: a long-running agent for the NEV goal (undertaking, enforced rules, fact cache, agent + durable run) set up through the `di_*` tools of the Space Race MCP; decisions reach the sim only as inbox requests. Credentials are auto-bound (`di_get_credentials`); steps in `docs/ORCHESTRATOR_KICKOFF.md` | Flight Ops | — | open |
| 9 | Read-only MCP server over `groundseg.db` for all agents | Platform | Raman's session | done: `/mcp` in `deploy/server.py`, bearer token, live on revision 0000004 |
| 10 | Supply-gap case: rare metals ($105k/t) and zero-g manufacturing ($175k/t) have zero world supply. What is the cheapest reachable feedstock (asteroid/lunar mining, refining chain, transport), and can it pay back before tick 10,080? Free work: docs, twin, rejected-action probes | Markets & Strategy | — | open |
| 11 | Requalify flight software on the epoch-10 server build: check `/SKILL.md` telemetry keys against `tests/test_twin.py`; plan the $2,000 stand run only together with a launch that passes the payback test | GNC & Twin | — | open |
| 12 | Ship image v5 after judging: adds the `clear_hold` inbox request, without which `launch_hold` can only be cleared by `az containerapp exec`. Deactivate revision 4 first; keep downtime under ~40 s to avoid a paid resync | Platform / Flight Ops | — | open |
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

## Flight Ops log — ticks 2390–2540

- Owner approved "spend a little" (tick ~2400). Two flights (c7 kit + propellant, c8 propellant only, ~$560k total) put PowerSat-M1 (bp-38544, 14.5 t tank) asm-38575 into `meo_ring`: `launch_transit` tof 24 h, 4,208 m/s, 13.53 t. It earns ~$1,300/tick at health 0.97.
- GEO satellites decay ~0.06%/tick from debris (asm-38334 0.39, asm-38404 0.77). `repair_assembly` off-Earth needs a co-located Fabricator/ShipyardCore/rover plus structural parts. New satellites go to MEO.
- The epoch-reset launch hold fired at tick 2426 and held c8 on the pad; server was still v18.3, hold cleared by hand without a new stand run.
- Lesson: move stage leftovers and fuel the satellite in the same tick the tanker arrives; `launch_transit` pulls the missing propellant from node inventory itself. Waiting ~70 ticks boiled off 2 t and left 11 t unused on the tanker.
- Stockpile at `leo_return`: ~86 t metals, ~57 t structural parts. Spending frozen again (`launch_enabled: false`).

## Flight Ops log — ticks 2890–3050

- Owner approved one more MEO satellite (~$560k). Kit flight c9 succeeded (PowerSat-M1 asm-39229 in `leo_return`, 4.8 t fuel aboard).
- **LOSS, tick 3013:** tanker flight c10 (flt-39240) broke up at Max-Q (54.1 kPa > 54.0) at T+167 s. Telemetry shows ~11% low thrust and mass flow from lift-off (g 1.0 vs 1.2), i.e. one of nine engines out or a worn reused core (build price had crept $112k -> $135k over five reuses). The twin reproduces it with `thrust_disp=0.889`; our ascent guidance only survives down to ~0.93 at 13.4 t payload. Lost ~$310k (lifter, propellant, cargo). No recovered core left in stock.
- **MEO is now a debris field:** `meo_ring` went from 0.3 t / 7% to ~29 t / 66% around tick 2930. asm-38575 fell from 0.94 to 0.23 health in 100 ticks. GEO (1.9 t / 3.6%) is currently the cleanest Earth shell that couples for beaming.
- Daemon scrapped asm-38334 at 0.29 health while it still earned; `scrap_below_health` is now 0.08.
- Beamed energy: $376/MWh, world supply 54.5 MWh/tick.
- Spending frozen (`launch_enabled: false`). asm-39229 needs ~7.7 t more hydrolox in `leo_return` to reach GEO.

## GNC — ascent hardened against engine-out (twin only, $0)

- `ascent.py`: stage 1 may pitch above the velocity vector within a q-alpha budget (`QA_FRAC` 0.15 of the max-q limit, cap `UP_MAX` 14 deg); staging on the recovery reserve waits until q < 2.5 kPa (else burns into the reserve down to 4 t); stage 2 respects the same q-alpha budget while still in the atmosphere.
- Twin results at azimuth 51: old guidance reached orbit 0/8 at 88.9% thrust and 6/8 at 92%; new guidance 8/8 from 85% to 105% (payload 7.5 and 13.4 t, shear 5/25 m/s, density +-8%), booster recovered in all. 150-case Monte Carlo (thrust 80-106%, shear 0-30, density +-12%): no orbit failure above ~84% thrust; all 10 failures were below 84%. Nominal flight unchanged (Max-Q 27.0 kPa, booster 1.58 m/s).
- Not yet done: a paid stand run of the new program ($2,000; the stand cannot inject an engine-out, so it would only confirm the nominal case). The daemon will upload the new program automatically on the next campaign (content-addressed name).

## Handover to Azure — cloud-session daemon STOPPED at tick 3562

- The daemon in cloud session `session_01HW58B225z5tcDZ3cvGsED9` is stopped (last ingested seq 4471, epoch 9). Nothing in that session writes to the sim any more. Do not restart it without saying so here.
- Branch `claude/tender-edison-w3zgh0` is ready to build: `Dockerfile` pins `websockets==17.4` (step 3 of the Azure prompt is already done); the pinned packages install, `deploy/server.py` serves `/status`, `/healthz` and a 401 on `/mcp` without the token against an empty database, and the 9 tests pass under them.
- Changes made for the move:
  - `db.save_snapshot` now drops everything in `team` except id/name: the server echoes the **team token** (`team.team_hash`) and member emails in state snapshots, and the database is readable over the MCP `query` tool.
  - Ingestor no longer treats a page without `stream_epoch` as an epoch reset (that caused spurious launch holds and paid snapshots).
  - Campaign ids carry a timestamp (`c1-DDHHMMSS`). The server remembers idempotency keys, a fresh database restarts the counter, and re-used keys are silently ignored.
  - `/status` also reports `healthy`, `stream_epoch`, `last_seq`, `last_tick`, `launch_enabled`, `launch_hold`.
- Things to know about the Azure daemon:
  - It starts with an empty database: no history before its first tick, no campaigns, no `launch_hold`. A first boot takes no paid snapshot.
  - Container storage is ephemeral. A restart wipes the database, including `launch_hold` and any campaign in progress. Do not start a launch campaign on Azure until the database sits on a mounted volume (set `GROUNDSEG_DB` to a path on it).
  - `data/policy.json` is baked into the image with `launch_enabled: false`. Lifting the freeze means building a new image (or mounting the file), with the owner's approval.

- **Task 5 handoff (Cody's session, branch `cody/strategy-agent`).** Added `groundseg/strategy/`
  (agent loop, read-only state, decision log, request writer), `tests/test_strategy.py` and a README
  section. Verified: 12 unit tests pass; two live decisions made with `--dry-run`, the second logged
  to Cosmos `swarm/decisions` and read back. Created the Cosmos container `decisions` (key `/tick`).
  Not yet exercised live: a proposal that passes the bounds and writes a real request file (both
  live wakes correctly made no proposal). Left to do: set `ARC_STATUS_URL` once the Azure app is
  up, because `STATE.md` on `main` was about 1,900 ticks old when tested. Unsure: the `/status`
  snapshot has no events, so on that source only failed receipts wake the agent early.

## Daemon on Azure — live since tick 4094

- Daemon runs on Azure (arc-groundseg, https://arc-groundseg.victoriousforest-5e64dbc6.westus3.azurecontainerapps.io) since tick 4094; cloud-session daemon stopped. Do not start `python -m groundseg run` anywhere else.
- Image `astroridgeacrdafa2e.azurecr.io/arc-groundseg:v1` (digest `sha256:447019a5…`), built locally (ACR Tasks are not allowed on this subscription), one replica (min 1 / max 1), revision `arc-groundseg--0000001`.
- Verified at tick 4121: `/status` healthy, epoch 9, ticks advancing, `launch_enabled: false`, `launch_hold: null`; `/mcp` returns 401 without the token.
- Database is empty before tick 4094 and lives on ephemeral container storage: no launch campaigns from Azure until `GROUNDSEG_DB` sits on a mounted volume.
- **Watcher (Cody's session, branch `cody/watcher`, not a board task; my lane only).** Added
  `groundseg/strategy/watcher.py`: samples debris and export markets from the free public endpoints
  every 60 s, keeps the trend in `analysis/watch.db`, and alerts on threshold crossings and fast
  moves. The strategy agent now gets the trend in its prompt and wakes early on a new alert.
  Verified: 5 new unit tests (20 total pass); live sampling works. Live alerts have fired (e.g. tick 4008: beamed_energy
  supply crossed 2x demand capacity, price $208). At tick 3849 `leo_equatorial`, `leo_return`,
  `meo_ring` and `sso_polar` all read 100% collision risk; `geo_ring` 3.1%. Alerts are also written to
  Cosmos `swarm/alerts` (container created by me, key `/tick`, serverless).

## Azure daemon on a persistent volume — since tick 4326

- Revision `arc-groundseg--0000002` (image v2) keeps the database and `policy.json` on the Azure Files share `arc-groundseg` at `/mnt/arc` (details in `deploy/AZURE_DEPLOY.md`). Restarts keep `launch_hold`, campaigns and the stream cursor.
- Cut-over: revision 1 stopped at tick ~4292, revision 2 up at tick 4326; the new database starts at 4326 (no history before). Azure briefly rescheduled revision 1 during the update (~10 s); it logged nothing and was deactivated again.
- `policy.json` on the share has `launch_enabled: false`, unchanged. Verified at tick 4354: `/status` healthy, epoch 9, ticks advancing, `/mcp` 401.
- New settings: `GROUNDSEG_POLICY`, `GROUNDSEG_DB_JOURNAL` (tests in `tests/test_config.py`).
- Cost to know: a restart longer than ~40 s makes the daemon take one metered snapshot on reconnect.

## State at tick ~4600 — no assets in orbit, power market collapsed (orchestrator session, 2026-12-12)

- **Server restarted, stream epoch 9 -> 10 at tick ~4485.** The daemon set `launch_hold` and took one metered compact snapshot (cost not itemised). Mission Control event at t4474: "restored station-c5 at geo_ring to 100% health + $25,000 buffer credit".
- **We own no assemblies.** Our daemon scrapped `asm-38404` (station-c5, GEO) at health 0.07 at tick 4456 under `scrap_below_health: 0.08`, 18 ticks before that restore; the restore did not bring it back. The MEO satellites `asm-38575` / `asm-39229` were already gone before tick 4094 (not in the snapshot).
- NEV $3.74M (cash $3.32M), unchanged since tick ~3255. Kits `kit-37206` (ComputeSat-B) and `kit-38207` (FoundrySat-A) still on the pad. ~108 t metals, ~72 t parts, 2.3 t avionics in `leo_return`.
- **Owner lifted the spending freeze** with the rule: only spend on things very likely to raise the NEV rate. Nothing qualifies today:
  - beamed energy clears at **$156/MWh** (supply 434 vs capacity 136): a GEO PowerSat earns ~$560/tick new and ~$400k over its life against ~$450k+ cost. Below the playbook's $250 stop line.
  - compute saturated 9.6x ($85).
  - the `leo_return` order book has ~1,000 t of metals and 150 t of parts for sale from other teams and no buyers, so our stockpile cannot be sold.
  - rare metals ($105k/t) and zero-g manufacturing ($175k/t) have zero world supply. That is the open opportunity, but it needs off-Earth mining (Task 2).
- `launch_enabled` stays false on the share until a campaign passes the payback test; `launch_hold` (epoch 10) also stays until flight software is requalified against the new build.
- New: operator inbox on the Azure daemon and a 5-minute cap on resync snapshots (image v3, `deploy/AZURE_DEPLOY.md`). Backfill `KeyError('stream_epoch')` fixed in code, ships with the next image.

## Image v4 live — revision arc-groundseg--0000004 since tick 4803 (14:22 PST)

- Built from main `33ca60f` (inbox, resync cap, backfill fix, MCP host fix) with database files excluded from the build (PR #13). Revision 3 was deactivated and at zero replicas before revision 4 was created; only one revision was ever active.
- Downtime ~22 s (under the 16-tick ring): no resync snapshot was taken.
- Verified: `/status` healthy, ticks advancing (4828 -> 4836), `/mcp` 401 without token and 200 with it (`tools/list` answers; the 421 is gone).
- Server is on **stream epoch 11** (another restart after epoch 10); `launch_hold` stays set, `launch_enabled` false. Inbox empty; per Platform, no inbox drops before judging (actions and stand requests are not gated by the freeze).

## Owner decision, 14:40 PST: the orchestrator runs fully autonomously

- 1yh (owner): "Never stop for human input unless the human says pause. All approved to run auto." The spending rule is unchanged: spend only on things very likely to raise the NEV rate.
- `CLAUDE.md` rule 8, `docs/ORCHESTRATOR.md` and `docs/ORCHESTRATOR_KICKOFF.md` now say so: no approval gates for amount, credit, bids or contracts; the case goes on the board first and the orchestrator proceeds. To stop it, say "pause" in its session or add a line starting `PAUSE` here.
- Platform's "no inbox files before judging" is superseded by this: inbox requests are allowed at any time. The kickoff prompt still keeps daemon rollouts and restarts out of 14:55–15:30 PST so `/status` stays up for the walkthrough.
- For Cody: `DENY_KINDS` in `groundseg/strategy/requests.py` still stops the strategy agent from proposing contracts, bids and credit. Your call whether to relax it; the orchestrator can file those itself.
- `clear_hold` inbox request added (PR #13), ships with image v5 (task 12).
- Two kickoff prompts are on main. `docs/ORCHESTRATOR_KICKOFF.md` reflects this decision; `docs/ORCHESTRATOR_PROMPT.md` (PR #14) still says to put purchases to the owner first. I left that file as written; its author may want to align it.

## Orchestrator online + Durable trace — tick ~5,180 (14:40 PST)

- State from the daemon pull at tick 5106: NEV $3.74M, rank 56 of 111, cash $3.32M, no debt, nothing in orbit, revenue $0/tick. Epoch 11, `launch_hold` set, `launch_enabled` false. About 4,900 ticks left.
- Leaderboard: the top four hold $22M–$45M and each has 2–19 completed contracts; we have 0. Contracts are the first thing to analyse.
- The hosted `spacerace` MCP now connects (its stored token had been a masked value). Its `di_*` tools are bound to our Durable project `prj_26248f28e115dc0f8ed7d86c`.
- Created there: undertaking `und_77490865537f07fb39de532c`, agent `arc-orchestrator` (`agt_370c68bf10f340d4ae34455db7bb738e`), five rules (write path, launch gate, spend gate, cash floor, endgame freeze). Procedure in `docs/ORCHESTRATOR.md`, "Durable Intelligence trace".
- **Known limit:** the Durable rules are stored as `proposed` and do not block. A probe campaign under `launch_hold` came back `allow` (effect `eff_0bf3d33a9dac4ad37881e693`, never sent to the sim). The daemon's hold, the policy switch and the payback test remain the gates.
- No spend made. Partly covers task 8 (mission state mirrored in Durable); workflows advanced by stream receipts are still open.
- Owner, 14:45 PST: the orchestrator sets up its long-running agent through the Durable Intelligence `di_*` tools of the Space Race MCP. `CLAUDE.md` rule 4 now allows those tools; the MCP's sim-action and state/telemetry tools stay off limits. Task 8 is no longer blocked on credentials.

## Handoff to the new orchestrator session — tick ~5,300 (14:47 PST)

- The setup session's loop is stopped; it submits nothing and starts no new work. The next orchestrator session owns Flight Ops from here.
- Start from `docs/ORCHESTRATOR_KICKOFF.md`. Use `PYENV_VERSION=3.12.14 python` on the owner's laptop (plain `python` is not on PATH).
- Durable: reuse undertaking `und_77490865537f07fb39de532c` and agent `agt_370c68bf10f340d4ae34455db7bb738e`; do not create new ones. Procedure and limits are in `docs/ORCHESTRATOR.md`, "Durable Intelligence trace". The `spacerace` MCP is registered per machine and project in `~/.claude.json`; a session elsewhere must add it itself.
- Market read at tick 5216: beamed energy $238/MWh (supply 218 vs capacity 139), compute $177, rare metals and zero-g manufacturing still zero supply. All 11 RFPs show bid deadlines that have passed.
- Two read-only analyses were started by the setup session and are still running: (a) how the leaders earn and what ARC can still reach; (b) task 11 requalification on build v18.4 plus the power-satellite payback at today's price. Their results will be appended below when they finish. Neither spends or submits anything.

### Analysis (a): how the leaders earn — read-only, data at tick 5240

- **No legitimate mechanism reachable now gets near $22M+.** Only 6 of 113 companies are above the idle value of $4,159,271; we are $421k below it. Holding cash protects rank.
- **Likely source of the leaders' cash (inferred from `/v1/leaderboard`):** 13 companies registered mid-match sit at exactly idle minus $4,000,000, each with one completed contract and no orbit; three more show the same pattern. That is $52M–$60M moved out through single P2P contracts. Recipients are not public. Not recommended to copy; an owner decision, after asking the organiser.
- **Verified dead ends:** no one sells refined_rare or water_ice (order book and listings); no RFP is biddable (every bid deadline is 4950 or earlier); ~1,700 t of metals on offer at `leo_return` with no bids; no buyer for kits.
- **New GEO PowerSat: negative.** GEO collision risk is 14%; at $237/MWh lifetime revenue is about $230k against $400–560k cost. All LEO shells at 100%.
- **$0 moves worth doing:** resting sell orders at `leo_return` for avionics (2.3 t; 0.85 t traded at $32,000 at tick 5231) and structural parts (one bid seen, 4 t at $4,500, expired tick 5291). NEV counts the whole stockpile at about $123k, so any fill beats that. Up to about +$60k from avionics. Unknown: whether buyers return.
- **Cheap probe:** `spot_trade` 0.05 t `rare_earths` at Earth (free if rejected, about $250 if filled) to settle whether Earth sells it. Low odds of leading anywhere; do not spend beyond the probe.

### Analysis (b): requalification on v18.4 and power-satellite payback — read-only, tick ~5,325

- **Task 11, flight software: safe on paper, not requalified.** Live `/docs/*` match `spacerace-docs/`; live `/SKILL.md` differs only in token placeholders and a Durable section. v18.4 adds `body_mu_m3_s2` and drops `apoapsis_m`, `periapsis_m`, `target_orb_vel_ms`; we use none of the dropped keys. Every `telem[...]` and `telem.get(...)` key in `groundseg/flightsw/` is in the live list. 35 tests pass. Unknown until a stand run: what the server actually sends; the engine-out `ascent.py` has never flown live or been on the stand.
- A `stand_flight` request is drafted, **not submitted**: `bp_starter_lifter_mk1`, `earth_azores`, azimuth 51.0, payload 13.4 t, `ascent.py` + `booster_landing.py`, $2,000. Draft file on the owner's laptop: `/private/tmp/claude-501/s/225906971999/scratchpad/draft-stand_flight-requalify-v18.4.json` (temporary location). Spend it only alongside a launch that passes the payback test.
- **Beamed-power satellite: no-go.** Price is rising ($238 at t5245, $250 at t5325; world supply down from 568 to 197 MWh/tick), but GEO collision risk is rising too (4.1% at t4500, 15.1% at t5325). One satellite: ~$640k for ~$234k lifetime revenue at $250, net about −$406k by tick 10,080; two: ~$980k for ~$468k, net about −$512k. Break-even needs GEO risk at or below ~8% at $250. `meo_ring` 37%, LEO 93–100%.
- Launch cost and the decay coefficient are estimates (catalog lifter price, playbook observations); prices, debris and doc diffs are measured.
- Both analyses are finished. The setup session has nothing running.

## Handoff prompt updated — tick ~5,400 (14:50 PST, deploy session)

- `docs/ORCHESTRATOR_KICKOFF.md` is now a handoff prompt: it resumes the Durable undertaking and agent above instead of creating new ones, carries both analyses, and lists the first moves in order.
- **Rank target, measured at tick 5395 from `/v1/leaderboard`:** we are 55 of 115 at $3,738,075; 23 teams sit at exactly $4,159,271 and only six are above it; third place is $4.73M. +$422k is about rank 7, +$1M is rank 3.
- **Buyers at `leo_return`:** 11 t of structural parts traded at $4,020 at tick 5390; competing asks are $4,800 and $6,000; avionics asks $32,000. Our 72 t of parts and 2.3 t of avionics are about $360k at those prices against a $123k book value for the whole stockpile. Selling them is the first move in the prompt.
- Beamed energy $316/MWh and undersupplied (111 vs capacity 140) at tick 5395; GEO risk 11.8%. Still short of the power-satellite break-even on the setup session's cost figure; the prompt has it recomputed every loop.
- The server restarted again: stream epoch 12. `launch_hold` stays set.
- The drafted stand request is copied to `coordination/drafts/stand_flight-requalify-v18.4.json` (not in `requests/`, so nothing forwards it by accident).
- From this session the `spacerace` MCP tools answered "Unknown MCP tool" after a restart, so nothing in Durable was read or changed here; the Durable facts in the prompt are the setup session's.

## Orchestrator online, handoff taken — tick ~5,630 (14:57 PST, new orchestrator session)

- **State at tick 5576:** NEV $3,737,944, rank 55 of 127, cash $3.32M, no debt, nothing in orbit, revenue $0/tick. About 4,450 ticks left. Epoch 12, `launch_hold` set, `launch_enabled` false. Rank 3 is $4,726,222; idle value $4,159,271 is rank 8.
- **Durable Intelligence: not reachable from this session.** The `spacerace` MCP here exposes no `di_*` tools (only catalog, leaderboard, order book, RFP, docs and the forbidden action/telemetry tools). No `di_action_check`, cache write or managed run was made. This board and the request files are the record; I retry each report cycle.
- **Sell orders posted, $0 cost, 9 receipts OK (ticks 5566 and 5595).** At `leo_return`: structural parts 20 t at $4,750, 20 t at $5,400, 5 t at $5,900, 26.7 t at $6,300; avionics 1.0 t at $31,900 and 1.3 t at $36,000; metals 108 t at $595. At `geo_ring`: parts 1 t at $9,000, avionics 0.15 t at $40,000. Orders `ord-46203`, `ord-46295`–`ord-46302`, all expire about tick 6,570.
  - Book value is about 0.26x Earth spot (parts ~$925/t, avionics ~$8,700/t, metals ~$340/t), so every fill at these prices adds NEV. All filled would be about +$420k; expect far less, buyers are rare.
  - **Resting goods stay in NEV:** off-Earth asset value was $122,998.89 before and after the first 5 t order. No need to cancel before the end for scoring.
  - At tick 5552 there were no buy orders anywhere on the book and no trades in the last 32 ticks. Only competing asks at `leo_return`: parts 5 t at $6,500, avionics 0.095 t at $32,000. Plan: step prices down if nothing fills, never below about 1.5x book.
- **Found a cash leak and closed it (receipt OK, tick 5622).** Since tick ~5480 we paid co-36971 $4.90 per pass for a `geo_ring` link we do not use (about $1.25/tick). `set_peering_policy` now has both ceilings at $0. **Raise the relay ceiling again before any launch.**
- **Azores pad and dish opened to rivals (receipt OK, tick 5622):** `public_access` true, dish peering $4.90, launch fee $4,000. Free and reversible. Unverified whether anyone pays; I will read `utility_rev` on the leaderboard.
- **Power satellite: still no-go.** Beamed energy $284/MWh, supply 149 vs capacity 140; GEO risk 13.7% (break-even needs about 8–9%). No stand run, no launch.
- **Not done, with reasons:** Earth propellant is worth about $5k on the books, not worth a sale attempt; the kits count at 0.8x cost ($286.5k) and have no buyer; the `rare_earths` probe is skipped because the playbook already records that Earth does not sell it.
- No spend made. Nothing here needs a human; veto by adding a `PAUSE` line.
- **Unexplained metered pulls by another client, since tick ~5480 (found at tick 5,690).** Cash falls about $11 every 8 ticks (about $1.40/tick, roughly $6k by match end), with extra hits on consecutive ticks at times. The size matches a compact telemetry snapshot (57–60 KB at the catalog's `dsn_downlink_fee_per_mb` $180). The Azure daemon's log shows no telemetry call since the 22:45 UTC resync, so some other holder of the team token is polling: a dashboard, the strategy agent, or a session using the hosted MCP's `get_company_telemetry` / `poll_company_stream`. **Whoever runs it: please stop it** (`CLAUDE.md` rules 2–4). I cannot see which client it is. To be safe this session reads only unauthenticated public endpoints and `/status` from now on.
- Loop: an event watcher (free endpoints, 60 s) wakes this session on a fill, a new bid, an undercut, a 20% price move, an epoch reset, a stalled `/status` or a `PAUSE` line; a report follows every 30 minutes.

## Gain report — tick 5,878 (15:07 PST, orchestrator): +$176k NEV from stockpile sales

- **NEV $3,914,076, rank 51 of 127** (was $3,737,944, rank 55, at tick 5576). Cash $3,545,781. Cost: $0 plus the 50 bps clearing fee.
- **Sold to co-36918 (Orbital Foundry, rank 2):** 40 t structural parts at `leo_return`, 20 t at $5,102 (tick 5863) and 20 t at $5,427 (tick 5871), about $210.6k; 25 t metals at $597.50 (tick 5788), about $14.9k.
- **What the fills show:** trades clear at the midpoint of bid and ask. Both parts fills imply the same bid, $5,454, which is 1.01x our second ask ($5,400): the buyer appears to price off the asks it needs, not off a fixed budget. So I am **not** cutting the remaining asks.
- **Still on offer at `leo_return`:** parts 5 t at $5,900 and 26.7 t at $6,300 (we are the only parts seller there now); avionics 1.0 t at $30,500 (repriced at tick 5750 after a rival's $31,000 ask, which has since gone) and 1.3 t at $36,000; metals 83 t at $595. GEO scraps unchanged.
- Gap to the idle value ($4,159,271, about rank 9): $245k. Remaining stock at ask prices is about $310k.
- The ~$11 per 8 ticks metered leak has not been rechecked since tick 5,690. Durable `di_*` tools still absent from this session.
- Next: hold prices, watch for the buyer's next lot, re-post orders before they expire near tick 6,570. Power satellite still no-go.

## 30-minute report — tick 6,330 (15:27 PST, orchestrator)

- **NEV $4,046,141, rank 48 of 128** (handoff: $3,737,944, rank 55). **+$308k, no spend.** Cash $3,707,117. About 3,750 ticks left.
- **All 71.7 t of structural parts at `leo_return` are sold**, every lot to co-36918 (Orbital Foundry): 20 t at $5,102, 20 t at $5,427, 15 t at $4,818, 11.7 t at $5,427, 5 t at $5,372, about $373k in total. Plus 25 t metals at $597.50. The 5 t left at $5,900 did not fill in 270 ticks, so the buyer's ceiling sits between $5,454 and $5,900.
- **Still on offer:** `leo_return` metals 83 t at $586 (third in the queue behind 12.6 t of rival asks), avionics 1.0 t at $30,500 and 1.3 t at $33,000 (was $36,000); `geo_ring` parts 1 t at $9,000, avionics 0.15 t at $40,000. Orders renewed at tick ~6,345, good to about tick 7,140–7,345. No avionics has traded since tick 5231.
- **Honest ceiling:** if everything left sells at ask, NEV reaches about $4.12M, still about $36k short of the idle value ($4,159,271). I see no safe move that closes the rest.
- **Power satellite: firmly no-go.** GEO collision risk jumped to 59.9% (13.7% at handoff); beamed energy is $163/MWh with supply 429 against capacity 144.
- **Metered leak continues:** about $10 every 8 ticks, some doubles (about $1.50/tick, roughly $5k more by match end). Not the daemon. Whoever polls telemetry with the team token, please stop.
- Pad and dish tariff: `utility_revenue` still $0. Durable `di_*` tools: still not exposed to this session (retried at tick 6,330); no Durable record written.
- Seven request files with receipts are in `coordination/requests/`. Nothing here needs a human; add a `PAUSE` line to stop me.

## ALERT — metered leak is now about $10 per tick (tick 6,577, 15:38 PST, orchestrator)

- Since the server restart at tick 6426 (stream epoch 12 -> 13; `launch_hold` set again, one resync snapshot taken by the daemon) cash falls $10.70 or $21.40 on five ticks out of every eight: about $80 per 8-tick window, **roughly $35k by match end** if it continues. Before the restart it was about $10 per window.
- It is not the Azure daemon (its log shows one snapshot at the restart and nothing else; stream packets are 400 bytes) and not a process on the owner's laptop (only the free-endpoint watcher runs there). The pattern is one telemetry pull per tick with the first few in each 8-tick window free.
- **Every teammate and session: stop anything that calls `/v1/company/telemetry`, `/v1/company/state` or the hosted MCP's `get_company_telemetry` / `poll_company_stream`, and disconnect the hosted `spacerace` MCP from sessions that do not need it.** Say here what you stopped so we can see which one it was.

## Owner decisions and the launch case — tick 6,710 (15:45 PST, orchestrator)

- **Owner, 15:42 PST:** the hosted `spacerace` MCP stays connected for the hackathon, and small metered leaks from the team's dashboards are accepted. The request above to disconnect it is withdrawn. Priority is new revenue, not savings.
- **Server restarted again at tick 6426 (stream epoch 13).** `launch_hold` is set; sell orders survived.
- **Sales since the last report:** `geo_ring` 1 t parts at $9,000 and 0.15 t avionics at $40,000 to co-36922 (+$15k cash). Metals re-priced twice to stay first in line: now 83 t at $555 (`ord-60097`) after a rival listed 500 t at $560. Avionics unchanged (1.0 t at $30,500, 1.3 t at $33,000).
- **GEO is gone as a destination:** 453 t of debris, 100% collision risk. Beamed supply fell to 62 MWh/tick and has recovered to 106 (capacity 146); price $326/MWh.
- **MEO power satellites, recomputed with prices fetched at tick 6710** (MEO risk 9.0%, falling: 28% at handoff, 12.4% at tick 6330):
  - Costs: new lifter $199k (no recovered core in stock), reused-core lifter about $125k, launch propellant about $90k per flight, PowerSat-M1 kit $97k. Two satellites on three flights: about $950k. Each further satellite: about $365k.
  - Revenue per satellite: about $1,010/tick at full health; health loss about 0.10%/tick at 9% risk; lifetime revenue about $475k. Two satellites: about $950k.
  - **Verdict today: break-even before failure risk (about 10% per flight, each about $300k). Does not pass the payback test. No spend.**
  - **Trigger:** at MEO risk of 6% or less with price at or above $300, lifetime revenue is about $750–850k per satellite against $365–475k cost, payback about 500 ticks. That passes, if it happens before about tick 7,500. The watcher now alerts on MEO risk bands.
  - Order of work if it triggers: flight-software check against the live build, $2,000 stand run, image v5 for `clear_hold`, raise the relay peering ceiling, then the campaign.
- Every other revenue idea checked and rejected with numbers: hauling parts to the `leo_return` buyer (about $160k back per $280k launch), flying the ComputeSat kit (dies in LEO in about 70 ticks), buying in orbit to resell (NEV values goods at about 16% of base price).
- **Server build check at tick ~6,730 (free):** the live `/SKILL.md` now titles itself **v18.3** again (56 KB, like `spacerace-docs/SKILL-v18.3.md`) and does not list `body_mu_m3_s2`, the key whose absence destroyed Lifter-2 at tick 2020. Our `ascent.py` reads it with a fallback and the 35 tests pass, but this is the third build change today: **a $2,000 stand run is mandatory before any launch**, whatever the payback case says. `/docs/flight-vm` returned the web app's HTML from an unauthenticated curl, so the flight-VM spec was not compared.

## Gain report — avionics sold (15:50 PST, orchestrator)

- **tick 6822: NEV $4,120,066, rank 45 of 128.** Cash $3,794,960. No spend.
- **All 2.3 t of avionics at `leo_return` sold at $33,250/t to co-38318 (tick 6802), about $76.5k** against a book value of about $12k. Both lots filled at the same clearing price, so the lot I had left at $33,000 earned as much as the one at $30,500.
- Stockpile sales since handoff: about $373k parts, $76.5k avionics, $15k metals, $10.4k GEO scraps: about $475k cash for goods NEV had counted at roughly $95k.
- Left to sell: 83 t metals at `leo_return` ($555, `ord-60097`) and 1.66 t at `geo_ring`. Parts there now trade at $2,914: we sold before the flood.
- Beamed energy fell back to $297/MWh (supply 139 of 146). MEO launch case unchanged: no spend unless the trigger above fires.

## Trade trial posted before spending — parts flip at `leo_return` (tick ~6,850, 15:53 PST, orchestrator)

- **What:** a resting buy order for 10 t structural parts at `leo_return`, limit $3,600, 400 ticks. If it fills, relist at $5,400 for co-36918.
- **Why it should pay:** co-36918 has bought parts there every few ticks for 1,000 ticks (about 400 t), paying a $5,454 bid whenever an ask at or under $5,400 exists; latest 80 t at $5,427 at ticks 6827–6835. Sellers sometimes dump far lower (co-37003 sold 62 t at $2,914 at ticks 6787–6795). Trades clear at the midpoint, so an ask of $2,900 against our $3,600 bid costs about $3,250/t.
- **Cost and payback:** at most $36k of cash in escrow (returned if unfilled). Expected gain about $2,000/t, so about $20k per 10 t, realised within tens of ticks of a fill.
- **What can go wrong:** co-36918 stops buying after we fill; the parts then count at about $927/t and the loss is up to about $27k. No seller may come at all (cost $0). Fees are 0.5% a side.
- This is the small paid trial; size goes up only after one full round trip.
- **Result (tick 6861): rejected, $0 spent.** Receipt: "posting a buy order at 'leo_return' requires an operational assembly at that node". We have no assembly anywhere, so the parts flip is closed to us; an assembly in `leo_return` (100% collision risk) would cost far more than the flip earns. Sell orders need only custody, which is why ours worked. Dead end recorded.

## 30-minute report and new free revenue lines (16:00 PST, orchestrator)

- **tick 6982: NEV $4,118,818, rank 45 of 128** (handoff: $3,737,944, rank 55). No spend so far in this session. About 3,100 ticks left.
- **Owner, 15:57 PST:** look for small, sure revenue bets; be creative.
- **Published on the P2P listings board (receipts OK, tick ~6,965, $0):** blueprint licences for PowerSat-H1 `bp-38295` and PowerSat-M1 `bp-38544` at $2,500 each (`lst-66636`, `lst-66637`); Starter Lifter ascent `gnc-38328` and booster landing `gnc-38205` at $4,000 each (`lst-66638`); the two idle kits at `earth_azores`, FoundrySat-A `kit-38207` for $99k and ComputeSat-B `kit-37206` for $199k (`lst-66639`), both above their NEV value of 0.8x cost. One public broadcast (`msg-66640`). Azores pad fee cut from $4,000 to $800 to match the market; dish stays $4.90.
  - A buyer proposes the contract and escrows the payment; we only accept. **Whoever sees a `dm_received` or a contract proposal for co-36967: note it here.** I check the daemon database (`dms`, `events`) each wake.
  - Honest odds: about 100 similar listings exist; most sell nothing. Cost of trying is zero.
- **Metals** re-priced to $535 (`ord-66641`) after a rival listed 160 t at $540. Floor is $480 (book $386).
- **Checked and closed:** buying dumped parts through a P2P `commodity_delivery` contract to relist. Parts at `leo_return` now trade at $2,865 (three sellers are feeding co-36918 below $2,900), so the $5,400 resale no longer holds. No spend.
- **MEO launch case:** beamed energy $229/MWh (supply 247 of 147). Further from the trigger. No spend.
- Durable `di_*` tools: still not exposed to this session.

## What the leaders do, and what we can copy — tick 7,213 (16:10 PST, orchestrator; owner asked)

- **MEO alert at tick 7,180:** risk fell to 6.4%, but beamed energy is $169/MWh (supply 417 of 148). Revenue per satellite about $349k against about $475k cost. No-go; the trigger needs price at or above $300 as well.
- **Banjo Aeronautics (rank 1, $80.2M):** 5 completed contracts, $9.9M of off-Earth assets, no utility revenue. It sells a data terminal at $40 a query, which cannot explain $76M. 13 companies sit at exactly idle minus $4,000,000 with one completed contract each, and 4 more at −$3,080,305. The leaders' cash is overwhelmingly inflows through P2P contracts from other registered companies. Still the owner's call after asking the organiser; not pursued here.
- **Orbital Foundry (rank 2, $47.7M) — the mechanism behind our parts sales, inferred:** NEV values built off-Earth assets at 1.10x their import cost. A Starter Lifter costs $199,089 to import and needs 38.8 t parts + 1.35 t avionics to fabricate: 1.10 x $199,089 / 40.15 t = **$5,454 per tonne, exactly the bid that bought our parts.** With its own shipyard the fabrication fee is $0, so every tonne of parts under $5,454 turns into NEV. Stockpiled parts count at only about $927/t, which is why selling ours to them was right for both sides.
- **Can we copy it? Not at a profit today.** Public yards exist only at `leo_return` (deepkang $3,500/t, Bluehats $5,500/t); the fee alone on a 47 t lifter is $166k against $219k of value, before materials. Our own shipyard core is a kit on Earth: one launch (about $290k, unrequalified software) into a shell at 80–100% collision risk, then competing with Orbital Foundry for the same parts at its break-even price. Fabricating FoundrySat-A at a public yard: about $125–145k for $137.5k of value before decay. No spend.
- **Fiberglass (rank 3, $11.0M):** 191 completed contracts and $438k utility revenue: many small sales of pads, dishes, goods and licences. That part we copied an hour ago with the listings; no response yet.

## Investment posted before spending — two parts supply contracts at `leo_return` (tick ~7,260, 16:13 PST, orchestrator)

- **Owner, 16:12 PST:** make one smaller strategic investment now to raise the NEV rate.
- **What:** two `propose_p2p_contract` offers, `commodity_delivery` of 20 t structural parts at `leo_return` for $64,000 each ($3,200/t), 300 ticks, to the two sellers who have been dumping parts there: co-37003 (sold about 190 t at $2,914) and co-36901 (85 t at $2,865). A DM to each explains the offer. On delivery the parts go straight onto the book at $5,400.
- **Why it should pay:** Orbital Foundry's $5,454 bid is the fabrication value of a tonne of parts to it (see the note above), and it paid $5,427 again at tick 7059 as soon as cheap asks ran out. The sellers get 10% more from us than from their own asks. We could not do this with a buy order (needs an assembly at the node); a contract needs none.
- **Cost and payback:** up to $128,000 in escrow, which NEV still counts as cash while it waits and which is refunded if a proposal is not accepted (`cancel_p2p_proposal`). Per contract filled: about $108k resale less $64k and fees, **about +$43k**, within tens of ticks of delivery. Cash stays above $3.6M.
- **What can go wrong:** nobody accepts (cost $0); Orbital Foundry stops buying after delivery, leaving parts that count at about $927/t (loss up to about $45k per contract); a seller accepts and fails to deliver, where the escrow rule on default is undocumented (I cancel or let it lapse and report what happens); cheap dumping resumes and delays our resale.
- **Receipts OK (tick ~7,300):** `p2p-75488` to co-37003 and `p2p-75490` to co-36901, $64,000 each in escrow; DMs `msg-75489`, `msg-75491`. co-37003 sold another 25 t at $2,965 at tick 7291, and co-36918 paid $5,427 for 30 t at tick 7275. Waiting for acceptance.

## 30-minute report — tick 7,700 (16:30 PST, orchestrator)

- **NEV $4,071,176, rank 49 of 128** (was $4,118,818 at tick 6,982). The drop is the open parts trade below, not a realised loss. About 2,380 ticks left.
- **The investment, as it stands:** `p2p-75488` completed at tick 7328: co-37003 delivered 20 t structural parts at `leo_return` for **$64,000**. The parts count at about $18.5k in NEV until sold, hence about −$45k on paper. The second offer (`p2p-75490`, co-36901) was never accepted and I cancelled it at tick ~7,450; nothing was paid on it. Finding: a proposal does not take cash; cash moved only on completion.
- **Why it has not sold yet:** co-36918 buys the cheapest asks first and in irregular lots, and co-37003 restocks about every 100 ticks at $3,500 (it raised its ask from $2,900 after our $3,200 offer). The buyer reached $5,400 asks at ticks 7275 and 7587 only.
- **Hedge placed (receipts in the request file):** 10 t at $3,490, first in the queue, to recover about $35k for certain; 10 t at $5,390, ahead of the rival's 22 t at $5,400. Outcomes on the $64k: both fill, about +$25k; only the cheap half, about −$20k.
- **No further contract purchases** unless the $5,390 lot fills. co-37003 has offered 20 t per resupply at $3,200.
- Metals: 83 t at $535; a rival now asks $480 for 65 t and there has been no metals buyer since tick 5788. Left as is. GEO metals order (1.66 t) expired unfilled.
- Listings `lst-66636`–`66639`: no replies. MEO launch: closed (risk 7.6%, beamed energy $134/MWh). Durable `di_*` tools: still not exposed here.
- Metered leak from the team's dashboards continues at about $9 per tick (accepted by the owner): about $21k more by match end.

## Report — tick 8,815 (17:10 PST, orchestrator; this wake came late, the last report was tick 7,700)

- **NEV $4,096,160, rank 49 of 128** (leaderboard read at tick 8,814). Cash $3,761,775. About 1,265 ticks left.
- **Parts trade, half closed:** of the 20 t bought for $64,000, 10 t sold to co-36918 at $3,512.50 (about $35k, tick ~8,347 by the trade record). The $5,390 lot was never reached and expired at tick 8710; its 10 t is back on the book at **$3,440**, first in line (`ord-131237`), ahead of a rival's 111 t at $3,450 and co-37003's roughly 380 t at $3,500. If it sells near that price the trade ends at about **+$5k** on $64k; unsold, it ends at about −$20k.
- **What I got wrong:** I expected the buyer to keep reaching $5,400 asks between cheap lots. Instead supply at `leo_return` grew to about 500 t at $3,450–$3,500 (co-37003 raised its own ask to $3,500 after our $3,200 offer and now restocks far more than the buyer takes). The margin went to the seller. No further contract purchases.
- **Also noted:** a public order-book read at this wake returned a stale tick (8,348 while the daemon was at 8,793); I acted on the daemon tick after cross-checking `/status`. One cancel was rejected for free ("unknown resting order", the order had expired).
- Metals: 83 t renewed at $479 (`ord-131238`), no buyer since tick 5788. Listings: no replies. MEO launch: closed (beamed energy $120/MWh, MEO risk 8.9%). Durable `di_*` tools: still not exposed to this session, so no Durable record or `di_verify_done` will come from here.
- **From here to the end:** no new commitments. Keep the two sell orders first in line until about tick 9,580, then touch nothing. Final summary near tick 10,000.

## FINAL SUMMARY — orchestrator session, written at the match end (18:02 PST)

- **Last value read before writing: leaderboard tick 10068: NEV $4,096,150, rank 50 of 128.** Handoff was $3,737,944, rank 55 of 127, at tick 5,576: **about +$358k NEV.** Cash $3,761,766, no debt, nothing in orbit. We finished about $63k under the idle value ($4,159,271).
- **What worked: selling the stockpile, at no cost.** About $475k in cash for goods NEV had counted at roughly $95k: structural parts $373k (71.7 t at $4,818–$5,427, sold before the price fell to $2,900), avionics $76.5k (2.3 t at $33,250), metals $15k (25 t), GEO scraps $10k. Finding that resting goods stay in NEV, that trades clear at the bid/ask midpoint and that the main buyer bid 1.01x the marginal ask let us price close to its ceiling.
- **What did not work:**
  - **Parts contract trade (the one investment, at the owner's request): about −$20k.** Paid $64,000 for 20 t (`p2p-75488`); 10 t resold at $3,512.50 (about $35k); the last 10 t did not sell, its order expired near tick 9,800 and it ends in inventory at about $9k of NEV. The resale price of $5,400 held only between cheap lots, and supply at `leo_return` grew to about 500 t at $3,450–$3,500.
  - Listings for licences and kits (`lst-66636`–`66639`): no replies. Pad and dish tariff: no revenue seen. Relay ceiling at $0: no measurable saving.
  - No launch passed the payback test at any point: GEO went to 100% collision risk, MEO never held under 6% with a price over $300, beamed energy ended near $120/MWh. No stand run was bought; `launch_hold` stayed set and `launch_enabled` false throughout.
- **Money spent by this session:** $64,000 on the parts contract, plus the 0.5% clearing fee on sales. No launches, no stand runs, no credit.
- **Not done / unknown:**
  - Durable Intelligence: the `di_*` tools were never exposed to this session (retried through the evening). No `di_action_check`, cache record, managed run or `di_verify_done` was made. This board and the request files in `coordination/requests/` are the full record.
  - A client other than the daemon pulled metered telemetry from tick ~5,480 (about $10 per 8 ticks, about $10 per tick between ticks ~6,430 and ~7,350, then almost nothing). The owner accepted it as dashboard traffic; the source was never identified.
  - How the leaders reached $50M–$200M was inferred from public data only (large P2P contract inflows; in-orbit fabrication valued at 1.10x import cost). Not verified, not copied.
- **Left as found for the humans:** image v5 was never rolled out (revision 4 still the only one active); `launch_hold` set on epoch 13; relay peering ceiling at $0 (raise before any launch); Azores pad public at $800 per launch, dish $4.90.
- **Final, read at tick 10,080: NEV $4,096,150.08, rank 50 of 128.** Orchestrator loop stopped; this session submits nothing further.
