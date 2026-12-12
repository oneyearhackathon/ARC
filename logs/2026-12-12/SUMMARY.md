ARC swarm on Azure: one writer, every action logged (Dec 12, 14:15-15:11 PT)

How an action happens
Claude agent writes a request (who, why, cost) -> Azure operator inbox -> the 1 s daemon on Azure Container Apps sends it with an idempotency key -> game receipt -> Azure Log Analytics (and the request file in git) -> Durable Intelligence audit (di_action_check before, di_cache_upsert after)

What the orchestrator agent did, all $0 actions
- 14:15  inbox round trip proved with an action designed to be rejected
- 14:54  first resting sell order (5 t structural parts)
- 14:55  nine sell orders for the off-Earth stockpile
- 14:56  Azores pad and dish opened to rivals for fees; our payments to rivals capped at $0
- 15:01-15:11  three reprices after rival bids moved

Result (from our /status and the public leaderboard)
- Cash $3,322,863 at tick 5600 -> $3,680,718 at tick 5984 (+$357,855)
- NEV $3,738,075 (rank 55 of 113) -> $3,914,066 (rank 51 of 128) by tick ~5880, before the last two fills
- No borrowing, no launch, no spend
