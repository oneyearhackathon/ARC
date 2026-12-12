# ARC — Astro Ridge Company Ground Segment

Standalone ground segment for Space Race, built on the raw REST + WebSocket API.

**New here (human or agent)? Read in this order:** `CLAUDE.md` (rules), then
`docs/NEV_PLAYBOOK.md` (what earns, what lost money, current holdings, starting checklist),
then `coordination/BOARD.md` (live log) and `docs/ORCHESTRATOR.md` (orchestrator brief).

## Presentation and video demo

- Presentation: [ARC swarm, Systems of Intelligence hackathon](https://docs.google.com/presentation/d/1tCdKpI4ycxaggJEGQ50CkeyZSHHvcRnJ/edit?slide=id.h616605edab89f8e6_1_52#slide=id.h616605edab89f8e6_1_52)
- Video demo: [one-minute walkthrough](https://drive.google.com/file/d/1zU6fxqJa-T7JdXDqEkcQSWtkbMmxzEAt/view)

## Architecture

![ARC ground segment: Claude agents propose, one daemon on Azure acts, every action leaves a receipt](docs/architecture/arc-architecture.png)

Claude Code agents on the team's laptops never call the game's actions endpoint. The orchestrator writes a
request file to the operator inbox on an Azure Files share; the 1 s control daemon in the `arc-groundseg`
Container App is the only process that sends actions, with an idempotency key, and writes the receipt
back. The stream ingestor keeps SQLite current, so agents read `/status` or `/mcp` instead of pulling paid
telemetry. Durable Intelligence is set up (undertaking, agent, five rules stored as proposed) but not yet
in the loop: the running orchestrator session has no `di_*` tools, so no request has a Durable trace yet. Console logs go to Log Analytics and are
exported with `deploy/export_logs.sh` into `logs/<date>/`.

The diagram is code: edit `docs/architecture/build.py` and run `python3 docs/architecture/build.py --png`.
The build fails on overlapping cards or lines, and `audit_svg.py` checks the drawn file. Update it in the
same pull request as the change it describes.

```
groundseg/
  client.py          REST client (keep-alive, gzip, ICD retry rules, idempotency keys)
  db.py              SQLite store; packets keyed by (stream_epoch, seq) + typed projections
  ingestor.py        WS ingestor: ticket, hello/epoch checks, lag + gap backfill
  astro/             J2000 Kepler ephemeris, Hohmann, Lambert + porkchop, launch azimuth
  sim/flight.py      local 0.5 s RK4 twin (ascent + booster recovery)
  sim/vm.py          Python-subset linter/runner for onboard software
  flightsw/          onboard sources: ascent, booster_landing, site_compute, site_idle
  hitl.py            metered qualification-stand wrapper (never retried, always persisted)
  ops.py             manual action submission with action log + receipt wait
  control/daemon.py  fast loop: receipts, fleet watchdog, launch campaigns, market polling
  control/meo_batch.py  sequences a batch of power-satellite flights and their orbit transfers
spacerace-docs/      offline ICDs
data/                catalog, blueprint, policy.json, groundseg.db (gitignored)
```

## Run

```bash
pip install websockets
```
```bash
echo 'SPACERACE_API_TOKEN=sr-...' > .env
```
```bash
python -m groundseg run        # daemon (ingestor + control plane)
```
```bash
python -m groundseg status
```
```bash
python -m unittest discover tests
```

Spending is off by default. `data/policy.json` overrides the defaults in
`control/daemon.py` (`launch_enabled`, wind limit, cash reserve, scrap thresholds,
campaign template).

## Operating notes (learned live)

- **Never poll `/v1/company/telemetry`.** Past the free quota each pull costs
  $200–$5,000. Everything it returns is rebuilt from the free stream in `groundseg.db`.
- `leo_return`, `sso_polar` and `leo_equatorial` are debris fields (collision risk ~100%):
  stations lose ~1.5% health per tick and unpowered stages are destroyed. Scrap spent
  stages on arrival; put stations in `meo_ring` or higher.
- The twin matches the server stand closely (orbit and booster downrange within ~1%).

## Strategy agent (board task 5)

`groundseg/strategy/` is a Claude Fable 5.2 agent that sits above the daemon. Every 45 s, and
sooner when a new failed receipt or alert event appears, it reads state, asks Claude for a short
assessment and at most one proposal, and logs the decision. It never sends sim actions and never
uses the team token or the metered telemetry endpoints.

```bash
pip install anthropic azure-cosmos azure-identity
```
```bash
echo 'ANTHROPIC_API_KEY=sk-ant-...' >> .env      # gitignored
```
```bash
az login --tenant 9f02a255-40c7-4a36-90e2-bf77ca500020 --use-device-code   # for the Cosmos log
```
```bash
python -m groundseg.strategy.agent               # loop
```
```bash
python -m groundseg.strategy.agent --once --dry-run   # one decision, no request file
```

- **State** comes from the first source that works: `ARC_STATUS_URL` (the team `/status` JSON),
  `data/groundseg.db` opened read-only, or `coordination/STATE.md` from `origin/main`. Live export
  prices and the leaderboard come from the free public endpoints, cached for two minutes.
- **Decision log**: every wake is one record with `tick`, `ts`, `summary`, `reasoning`, `proposal`,
  `model`. Judges can read it in the Azure portal: Cosmos DB `astroridge-cosmos-dafa2e` > Data
  Explorer > `swarm` > `decisions` > Items. A copy is appended to `analysis/decisions.jsonl`
  (gitignored). Cosmos access is your Entra sign-in; there are no keys.
- **Proposals** become `coordination/requests/<UTC>-strategy-<slug>.json` in the `CLAUDE.md` format.
  Bounds are enforced in code (`strategy/requests.py`): action kinds must exist in
  `spacerace-docs/schema.json`; credit, dealings with other companies and deletions are never
  proposed; at most 4 actions and `--cost-cap` (default $50,000); no duplicates; one request per
  10 minutes. The agent writes the file but does not commit it: whoever runs it pushes requests.
- **Cost**: about 4,200 input and 1,000 output tokens per decision at `--effort low`, roughly
  $0.07, so about $6 an hour at the default interval. Raise `--interval` to spend less.

### Debris and market watcher

`groundseg/strategy/watcher.py` has no model in it. Every 60 s it reads the free public
`/v1/catalog` and `/v1/market/macro` (no team token), stores each sample in `analysis/watch.db`
(gitignored), and raises an alert when:

- a shell's collision risk crosses 25%, 50% or 75%, or gains 10 points within 150 ticks;
- a market's supply crosses 1x or 2x demand capacity, or its price falls 15% within 150 ticks.

The same alert is not repeated within 300 ticks. Alerts go to `analysis/alerts.jsonl`, and to
Cosmos `swarm/alerts` (same place in Data Explorer as `decisions`; `--no-cosmos` keeps them local). The strategy agent reads the
watcher's trend summary on every wake and is woken early by a new alert.

```bash
python -m groundseg.strategy.watcher                   # loop
```
```bash
python -m groundseg.strategy.watcher --once --no-cosmos   # one sample, print the summary
```

