# ARC — rules for every agent working in this repo

You are one of several Claude agents working for a three-person team (Astro Ridge
Company) in the Space Race sim run by Durable Intelligence. Read this file fully, then
`coordination/BOARD.md`. The master orchestrator's brief is `docs/ORCHESTRATOR.md`.
Before proposing or making any spend in the sim, read `docs/NEV_PLAYBOOK.md`: it records what
earns, what has lost money, the working launch recipe and the current holdings.

## Hard rules (these cost us real in-sim money when broken)

1. **One writer to the sim.** Only the Flight Ops daemon (`python -m groundseg run`, owned
   by the orchestrator session) may call `POST /v1/company/actions`. Everyone else asks for
   actions by adding a file to `coordination/requests/` (format below).
2. **Never call `/v1/company/telemetry` or `/v1/company/state`.** Each pull past the free
   quota costs $200–$5,000; a stray poller cost us ~$85k. Read `coordination/STATE.md`
   or the ingested database instead.
3. **Do not open your own stream ingestor or dashboard against the team token** unless the
   board assigns it to you. Free public endpoints are fine at a modest rate: `/v1/catalog`,
   `/v1/market/*`, `/v1/rfps`, `/v1/leaderboard`, `/v1/p2p/listings`, `/docs/*`.
4. **The hosted Space Race MCP is for docs, inspection and its `di_*` Durable Intelligence
   tools only** — never for sim actions, and never for its state/telemetry tools.
5. **The team token lives only in `.env`** (gitignored) or your session's secret store.
   Never commit it, paste it into a file, or put it in a URL in committed text.
6. **Metered test stands** ($2,000 flight, $750 autonomy): iterate in the local twin
   (`groundseg/sim`) first; never auto-retry a stand call; log the run on the board.
7. **Tell the truth on the board.** Report failures, costs and unknowns as they are.
8. **Spending is pre-approved by the owner (2026-12-12) under one rule:** spend only on things
   very likely to raise the rate at which NEV grows. The orchestrator decides without waiting
   for a human and stops only when a human says "pause". Post cost, payback and risks on the
   board before each spend. `launch_enabled: false` is lifted only for a campaign that passes
   that rule; a set `launch_hold` is cleared only after flight software is requalified.

## Lanes

Each lane owns its paths. Edit outside your lane only via a note on the board.

| Lane | Owns | Typical work |
| :--- | :--- | :--- |
| Flight Ops / Orchestrator | `groundseg/control/`, `groundseg/ops.py`, `data/policy.json`, `coordination/` | daemon, action execution, launch campaigns, state brief |
| GNC & Twin | `groundseg/sim/`, `groundseg/flightsw/`, `groundseg/astro/` | controllers, local twin, transfer planning, vehicle designs |
| Markets & Strategy | `groundseg/strategy/`, `analysis/` | market and RFP analysis, pricing, the Fable strategy agent |
| Platform | `deploy/`, `dashboard/` | Azure hosting, shared database, dashboard |

## Asking for a sim action

Add `coordination/requests/<UTC-time>-<lane>-<slug>.json`:

```json
{
  "requested_by": "gnc (session of <teammate>)",
  "why": "one sentence",
  "actions": [{"kind": "upload_flight_software", "name": "...", "phase": "...", "source_file": "groundseg/flightsw/reentry.py"}],
  "est_cost_usd": 0,
  "evidence": "twin run / analysis that supports this",
  "urgency_ticks": 200
}
```

The orchestrator validates it against `spacerace-docs/schema.json`, checks budget, runs it
through the daemon with an idempotency key, and writes the receipts back into the same file
under `"result"`.

## Working together through git

- Branch per agent session; small commits; open a PR to `main` and say so on the board.
- Claim a task by editing its line in `coordination/BOARD.md` (owner + status) in its own
  commit, before starting. If the push conflicts, someone else got there first — pull and
  pick another task.
- Finish with a handoff note on the board: what changed, how it was verified, what is
  left, anything you are unsure of.
- Run `python -m unittest discover tests` before pushing.
