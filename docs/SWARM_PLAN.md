# ARC swarm on Azure: gatekeeper, Durable workflows, logs

Plan written 2026-12-12 at about 2:40 PM PT (tick ~5000). **Nothing here is deployed yet.**

**Status at 15:30 PT, 2026-12-12.** Still a plan: `arc-swarm` and the gatekeeper are not built. Changed since
it was written:
- Durable is no longer blocked on credentials. The endpoint, MCP server and project arrived at the event; an
  undertaking, an `arc-orchestrator` agent and five rules exist (stored as proposed, so they block nothing).
  The orchestrator session running since 14:57 PT has no `di_*` tools, so no request has a Durable trace yet
  (`coordination/BOARD.md`).
- The pad tariff is done: tick 5623 opened pad `pad-co-36967-home` at `earth_azores` to rivals ($4,000 per
  launch, $4.90 dish peering) and capped what we pay rivals at $0. Whether any rival launches from it is
  still unmeasured.
- Logs: `deploy/export_logs.sh` exports the daemon's console logs to `logs/<date>/` (read-only query).
- The orchestrator now runs without human approval gates (`CLAUDE.md` rule 8, PR #15), so the gatekeeper
  checks below would be the only automatic limit on credit and deals with other companies.
Owner of this plan: Platform lane. Decisions marked **(decide)** need a human.

## Goal

1. Every ARC component runs on Azure (resource group `hack-rg`).
2. Claude agents look for ways to raise NEV; a deterministic **gatekeeper** decides what reaches
   the sim, knows every agent that touches our stack, and screens every other company we deal with.
3. Every step is traced (Durable workflows) and logged (Log Analytics), and the logs can be exported.
4. The daemon in `arc-groundseg` stays the only process that sends sim actions.

## What runs where

| Azure Container App | Runs | Status |
| :--- | :--- | :--- |
| `arc-groundseg` | daemon (only sim writer), `/status`, `/mcp` | live, revision `0000004`, image v4 |
| `arc-swarm` (new, 1 replica, 0.25 vCPU / 0.5 GiB) | scout, strategy agent, watcher, outcome grader, gatekeeper, log exporter | not built |

Secrets on `arc-swarm` (Container App secrets, never in git): `ANTHROPIC_API_KEY` (event credit),
`DURABLE_API_KEY` (secret name `durable-key`, as the event's Azure runbook names it),
`ARC_GATE_KEY` (signing key, also on `arc-groundseg`), `ARC_MCP_TOKEN_SWARM` (its own MCP token).

### Harness: Claude Agent SDK on Azure (recommended) **(decide)**

| | Claude Agent SDK in `arc-swarm` | Managed Agents, self-hosted sandbox on Azure |
| :--- | :--- | :--- |
| Where the agent loop runs | Azure | Anthropic |
| Where tools run | Azure | Azure (outbound-polling worker) |
| Session history | ours (Log Analytics, Cosmos) | kept by Anthropic until deleted |
| Built-in extras | dynamic workflows (fan-out) | outcome grader, Console session viewer, scheduled runs |
| Fits "everything on Azure" | yes | partly |

Recommendation: Agent SDK, because the user's rule is "everything runs on Azure" and we must own
and export the logs. Take the cookbook patterns and implement them ourselves:

- **Plan big, execute small** (cookbook `managed-agents-cma-plan-big-execute-small`): Claude Fable 5.2
  plans at a low rate (every 60 s or on an alert); Claude Sonnet 5.5 workers, as in the cookbook,
  do the high-volume work in parallel (scanning listings, comms, orderbook, summarising rivals).
  In the cookbook's runs 84 to 98% of input tokens went at the worker rate. Each run gets a hard
  dollar cap, as the cookbook sets with a session `budget`.
- **Context engineering tools** (cookbook `tool-use-context-engineering-context-engineering-tools`):
  agent tools return small, purpose-built summaries (`/status`, a rivals table, a payback table)
  instead of raw database rows; old tool results are cleared (`clear_tool_uses_20250919`);
  compaction only where losing small details is acceptable (the cookbook's probe lost obscure
  values); long-lived notes go through the memory tool into Cosmos.
- **Verify with an outcome grader** (cookbook `managed-agents-cma-verify-with-outcome-grader`): a
  separate grader agent scores every proposal against a fixed rubric (payback inside the remaining
  ticks, evidence cited, schema valid, inside authority, no rival counterparty without a human)
  before it reaches the gatekeeper, with a capped number of revise rounds (the cookbook's
  default is 3). The built-in grader is a Managed Agents feature, so on the Agent SDK we write our
  own with the same rubric idea. The grader advises; the gatekeeper decides.
- **Dynamic workflows** (cookbook `claude-agent-sdk-08-dynamic-workflows`): the scout fans out one
  worker per rival company or market, then merges the results. It runs inside our own container
  (up to 16 agents at once) and needs `claude-agent-sdk>=0.2.90`, Python 3.11+ and the Claude Code
  CLI 2.1.154+, so the `arc-swarm` image carries Node and the CLI.

## Gatekeeper (deterministic code, no model)

A model proposes; rules decide. Deny by default. Every request, from any agent or human, passes
these checks in order:

1. **Known requester.** Listed in `coordination/agents.json` (id, kind, where it runs, its Azure
   identity or human name, allowed request kinds, spending cap). Unknown means deny plus an alert.
2. **Kind allowed** for that requester.
3. **Schema valid** against `spacerace-docs/schema.json` (48 action kinds).
4. **Authority** from `docs/ORCHESTRATOR.md`: free actions, orchestrator; stands up to $10k, lane
   agent; up to $300k, orchestrator, announced first; above $300k, credit, contracts or bids with
   other companies, anything irreversible and untested: a human.
5. **Cash reserve** of $1.5M kept after the spend; the owner's standing rule on the board.
6. **Blackout windows**, such as floor judging.
7. **Duplicates and rate**: same actions within 10 minutes, or more than N requests an hour.

Verdicts: `approved` (signed and sent to the inbox), `denied` (with the reason), `needs_human`
(posted on the board and in Cosmos). Every verdict is written to Cosmos `swarm/gate`.

**Enforcement.** The daemon's inbox accepts only files signed by the gate (HMAC-SHA256 with
`ARC_GATE_KEY`). That is a daemon change in the Flight Ops lane, image v5 **(decide: Ethan)**.
Until then the gate is advisory: anyone holding the storage key can still drop a file, and inbox
`actions` and stand requests skip the spending freeze today. Humans approve through the gate,
which records who approved; nobody writes to the share by hand.

## Identifying agents

**Ours.** Azure Container Apps and their managed identities; role assignments and activity-log
callers on `hack-rg`; one MCP token per agent (a `deploy/server.py` change) so `/mcp` logs who read
what; `requested_by` on every request; `Claude-Session` trailers in git commits.

**Other companies**, from free public endpoints only, cached: `/v1/leaderboard`, `/v1/p2p/listings`,
`/v1/p2p/orderbook`, `/v1/comms`, `/v1/rfps`. A counterparty table records what each company sells,
its prices and whether it honoured contracts. Inbound P2P proposals and direct messages
(`dm_received` on our stream) go through the gate; any deal needs a human.

**Gatekeeping inside the game** (sim actions, all through the gate):

- `set_trusted_peers`: nobody by default; add a company only with a human's yes.
- `set_peering_policy`: fee ceilings on what we pay rivals for relay and pad use.
- `set_earth_pad_tariff`: `public_access`, `launch_fee_usd`, `dish_peering_fee_usd`. Rival rockets
  auto-lease pads and rival spacecraft auto-peer dishes within their own ceilings, so this can earn
  fees without a launch. **Unverified:** whether rivals launch from or pass over our spaceport;
  the scout must measure that before anyone counts on the revenue.

## Durable workflows

From the event pages: missions are "explicit durable state machines" advanced only by verified
receipts, and Durable triggers wake Claude agents on a failure, an alert or an RFP. Two workflows:

- Request: `PROPOSED -> GRADED -> GATED -> SUBMITTED -> SETTLED` (or `DENIED`, `NEEDS_HUMAN`).
- Campaign (board task 8): `PLANNED -> FUELED -> AWAITING_WEATHER -> LAUNCHED -> IN_TRANSIT ->
  ARRIVED -> DEPLOYED`.

**Blocked:** no Durable endpoint, SDK, starter repo or trace viewer is published on the event site
or durableintel.com (its API is invite-only). The event shared them on Discord at the 9:30 AM
check-in. Fallback if they never arrive: the same state machines kept in Cosmos, labelled as ours,
not Durable.

## Logs: track and export

- Every app writes one JSON object per log line to stdout. Judges asked for "JSON logs"; the daemon
  writes plain text today, so that is part of image v5.
- The Container Apps environment sends stdout to Log Analytics `workspace-hackrgjkls`. Checked
  2026-12-12: receiving console and system logs, 30-day retention, pay-as-you-go; the first 5 GB a
  month is free, then $2.30 per GB (Azure retail price, westus3).
- Structured records in Cosmos (serverless): `decisions`, `alerts`, and new `gate` and `workflows`.
- Export: an hourly job in `arc-swarm` runs saved KQL queries and writes JSON lines to blob
  `swarm-data/logs/<date>/` in `astroridgestdafa2e`; at the end of the event, a full export of Log
  Analytics and Cosmos to the same place, then a copy into the repo without secrets.
- Saved KQL for the judges' table: daemon actions and receipts, gate verdicts, errors.

## Order of work

1. **Now, no deploys** (freeze from 2:40 PM): this plan; gate, scout and grader code with tests;
   JSON log formatter; KQL queries. Collect from Discord: the Durable key, endpoint and starter
   repo, and the Anthropic credit code.
2. **After floor judging, about 3:15 PM**, without touching `arc-groundseg`: create `arc-swarm`,
   move the strategy agent and watcher there, stop the copy on Cody's laptop.
3. **After the 4:30 PM finals**: image v5 of `arc-groundseg` (gate signatures, JSON logs, one MCP
   token per agent). The restart costs one metered resync.
4. **When Durable credentials arrive**: request and campaign workflows on Durable.

## Cost

- `arc-swarm`: about $0.65 a day (0.25 vCPU and 0.5 GiB always on, Azure retail price, westus3).
- Claude: about $4 to $6 an hour today for the strategy agent, from the $500 event credit.
- Log Analytics inside the free 5 GB; blob export a few cents.

## Needs from people

- **Raman:** from Discord, the Durable key, endpoint and starter repo, and the Anthropic credit code;
  approve `arc-swarm` (about $0.65 a day) and the Agent SDK choice.
- **Ethan (Flight Ops):** agree to gate signatures in the inbox (v5) and when to deploy it.
- **Cody (Markets & Strategy):** agree to move the strategy agent and watcher to `arc-swarm`.
