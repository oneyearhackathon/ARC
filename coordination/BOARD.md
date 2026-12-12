# Team board

Statuses: `open` · `claimed` · `review` · `done` · `blocked`. Claim by editing the line
(owner + status) in its own commit. Add handoff notes under the task.

## Humans
- Teammate A (e@…): orchestrator session — Flight Ops
- Teammate B: _fill in lane_
- Teammate C: _fill in lane_

## Tasks (highest expected value first)

| # | Task | Lane | Owner | Status |
| :- | :--- | :--- | :--- | :--- |
| 1 | Reentry capsule: parametric design, `atmospheric_reentry` controller, twin regime, one stand run | GNC & Twin | — | open |
| 2 | Zero-g manufacturing case: verify the fibre recipe, shipyard module needs, whether Earth-bought inputs sell as exports, price impact | Markets & Strategy | — | open |
| 3 | Pick the destination for Lifter-2 + two-cluster compute kit (debris trend, sunlight, pass coverage) and request the launch | Flight Ops | — | open |
| 4 | Host daemon + database on Azure; read-only dashboard from the database | Platform | — | open |
| 5 | Fable strategy agent: reads the database, proposes bounded `policy.json` changes as requests | Markets & Strategy | — | open |
| 6 | Beamed-power station design and economics at reachable shells | Markets & Strategy | — | open |
| 7 | Orbital transfer capability to `meo_ring` (self-propelled station or larger launcher) | GNC & Twin | — | open |

## Stand runs and metered spend log
| Tick | Who | What | Cost | Result |
| :- | :- | :- | :- | :- |
| 540 | orchestrator | flight stand: ascent + booster recovery | $2,000 | success, matched twin |
| 645 | orchestrator | autonomy stand: kessler_debris | $750 | survived |

## Notes
