# ARC strategy layer: demo sheet

Markets & Strategy lane. Everything quoted here is copied from the live logs; figures are as of
22:04 UTC on 2026-12-12 (sim tick 4381).

## What it is

Two small services that sit above the Flight Ops daemon. Neither can act on the sim.

```
free public endpoints ──> watcher (no model, every 60 s) ──> Cosmos swarm/alerts
  /v1/catalog, /v1/market/macro        │ trend + alerts
                                       v
team /status (Azure) ──────────> strategy agent (Claude Fable 5.2) ──> Cosmos swarm/decisions
                                   every 60 s, or at once on a new      │
                                   failed receipt or watcher alert      v
                                                             coordination/requests/*.json
                                                             (orchestrator validates and executes)
```

- **Two speeds.** The daemon is the deterministic fast loop and the only writer to the sim. The
  agent is the slow loop: it reads, reasons and proposes.
- **No metered calls.** The agent and watcher never use the team token and never call
  `/v1/company/telemetry` or `/v1/company/state`.
- **Bounds are in code, not in the prompt** (`groundseg/strategy/requests.py`): real action kinds
  only, at most 4 actions, a $50,000 cost cap, no duplicates, one request per 10 minutes, and no
  credit, deals with other companies, or deletions.

## Where to look

Azure portal > Cosmos DB `astroridge-cosmos-dafa2e` > Data Explorer > `swarm`:

- `decisions` > Items: one record per wake (`tick`, `ts`, `summary`, `reasoning`, `proposal`, `model`).
- `alerts` > Items: one record per watcher alert.

Code: `groundseg/strategy/` (`agent.py`, `watcher.py`, `state.py`, `decisions.py`, `requests.py`).
Tests: `tests/test_strategy.py`, `tests/test_watcher.py`.

## The run so far

| | |
| :--- | :--- |
| Decisions logged | 50, from 21:11 to 22:04 UTC, no errors |
| Woken on schedule / woken early by a failure or alert | 41 / 9 |
| Watcher alerts | 12 |
| Proposals filed | 0 (see below) |
| Model | `claude-fable-5-2`, effort `low` |
| Tokens | 249,512 in, 30,582 out: about $3.20 in total, $0.06 per decision |

**Why no proposals.** The agent is told to propose only with specific evidence and exact action
fields, and for most of the run its company state was hundreds of ticks old. It declined every time
and said why. We think that is the right behaviour for an agent whose mistakes cost the team money,
but it also means the proposal-to-request path has only been exercised in unit tests.

## Three moments from the log

**1. It caught bad data and distrusted its own earlier output** (tick 3359, woken by a failure):

> My earlier summaries cited a Lifter-2 at earth_azores and $3.24M cash; neither matches this
> state, so treat them as unreliable.

**2. A watcher alert woke it, and it refused to act on a stale asset list** (tick 3987). The alert:

> leo_return collision risk crossed 75%: now 100% with 10.7 t of debris (was 69% at tick 3984).

Five seconds later the agent logged:

> Station-c9 (health 0.85, 1.3 t fuel, fault flag set, fault type unknown) was there at tick 3285,
> but that state is ~720 ticks stale; any move or scrap action could hit an 'unknown assembly'
> failure like the asm-39238 receipts.

Live state later showed station-c9 was no longer listed.

**3. It overturned a standing rule from the trend** (tick 4359, on live `/status`). Its prompt says
to prefer `meo_ring`. From the watcher it concluded:

> Watcher (tick 4355) shows leo_equatorial, leo_freeflyer, meo_ring and sso_polar at 100%, so
> meo_ring is no longer a safe default. [...] For humans: only geo_ring, llo_depot and
> eml4_shipyard are under 10% risk.

## Market alerts the watcher raised

> beamed_energy supply crossed 2x demand capacity: now 2.01x at $208. (tick 4008)

> beamed_energy price fell 22% in 144 ticks: $223 -> $174. (tick 4211)

> orbital_compute price fell 19% in 144 ticks: $107 -> $86. (tick 4187)

## Known limits

- No proposal has been filed live, so no request file has gone through the orchestrator.
- The agent writes request files but does not commit them; whoever runs it pushes them.
- `/status` carries no events, so on that source only failed receipts and watcher alerts wake the
  agent early.
- Both services run on a laptop, not on Azure.

## Run it

```bash
python -m groundseg.strategy.watcher
```
```bash
ARC_STATUS_URL=https://<app>/status python -m groundseg.strategy.agent
```
