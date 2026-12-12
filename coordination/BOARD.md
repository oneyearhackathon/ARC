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
| 4 | `/status` endpoint + JSON logs + Dockerfile; deploy one replica on Azure Container Apps | Platform | Teammate B | claimed |
| 5 | Fable strategy agent woken every 15–60 s and on failure/RFP events; writes a decision log; proposes bounded changes as requests (needs Anthropic key) | Markets & Strategy | Cody (Claude session) | claimed |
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
