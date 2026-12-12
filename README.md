# ARC — Astro Ridge Company Ground Segment

Standalone ground segment for Space Race, built on the raw REST + WebSocket API.

**New here (human or agent)? Read in this order:** `CLAUDE.md` (rules), then
`docs/NEV_PLAYBOOK.md` (what earns, what lost money, current holdings, starting checklist),
then `coordination/BOARD.md` (live log) and `docs/ORCHESTRATOR.md` (orchestrator brief).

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
