# ARC: how the project works

Five diagrams. GitHub renders them; in an editor, use a Mermaid preview.

## 1. The whole system

One process writes to the sim. Everything else reads, reasons, and asks.

```mermaid
flowchart LR
    subgraph SIM["Space Race sim (shared, metered)"]
        WS["Company stream (WebSocket)"]
        ACT["POST /v1/company/actions"]
        PUB["Free public endpoints: catalog, markets, leaderboard"]
    end

    subgraph AZ["Azure, resource group hack-rg"]
        subgraph APP["Container App arc-groundseg (1 replica)"]
            DAEMON["Flight Ops daemon: deterministic fast loop"]
            DB[("groundseg.db (SQLite)")]
            WEB["deploy/server.py: /status and /mcp, read-only"]
        end
        COSMOS[("Cosmos DB swarm: decisions, alerts")]
    end

    subgraph STRAT["Strategy layer (groundseg/strategy)"]
        WATCH["Watcher: no model, every 60 s"]
        AGENT["Strategy agent: Claude Fable 5.2"]
    end

    subgraph REPO["Git repo: coordination/"]
        REQ["requests/*.json"]
        BOARD["BOARD.md and STATE.md"]
    end

    ORCH["Orchestrator session + humans"]

    WS -->|packets| DAEMON
    DAEMON -->|"idempotent action batches"| ACT
    DAEMON <--> DB
    DB --> WEB
    PUB --> WATCH
    PUB --> AGENT
    WEB -->|"/status JSON"| AGENT
    WATCH -->|"trend + alerts"| AGENT
    WATCH --> COSMOS
    AGENT -->|"every decision"| COSMOS
    AGENT -->|"at most one bounded proposal"| REQ
    REQ --> ORCH
    BOARD <--> ORCH
    ORCH -->|"validate, cost-check, execute via daemon"| DAEMON
```

## 2. One wake of the strategy agent

```mermaid
sequenceDiagram
    participant W as Watcher
    participant A as Strategy agent
    participant S as Team /status
    participant P as Public endpoints
    participant C as Claude Fable 5.2
    participant K as Cosmos swarm/decisions
    participant R as coordination/requests

    loop every 10 s (cheap check, no model)
        A->>S: read company state
        A->>W: any new alert?
    end
    Note over A: Wake if 60 s have passed, or at once on a new failed receipt or watcher alert
    A->>P: market prices, leaderboard (cached 2 min)
    A->>W: trend summary
    A->>C: state as JSON + bounds, effort low, JSON schema output
    C-->>A: summary, reasoning, watch, optional proposal
    alt proposal present and passes the bounds
        A->>R: write request file
    else no proposal, or bounds rejected it
        Note over A: reason recorded in the decision
    end
    A->>K: write decision (tick, ts, summary, reasoning, proposal, model)
```

## 3. From proposal to action

The agent cannot act. A proposal has to pass three gates before anything reaches the sim.

```mermaid
flowchart TD
    M["Model returns a proposal"] --> B{"Bounds in code (requests.py)"}
    B -->|"unknown or forbidden action kind, more than 4 actions, cost above $50k, no evidence, duplicate, or under 10 min since the last"| X["Skipped. Reason logged in the decision."]
    B -->|pass| F["Request file: why, actions, est_cost_usd, evidence, urgency_ticks"]
    F --> O{"Orchestrator: schema, budget, spending authority"}
    O -->|reject| N["Rejected with a reason in the file"]
    O -->|"above $300k, credit, or other companies"| H["A human decides"]
    O -->|approve| D["Daemon sends the action batch"]
    H -->|yes| D
    D --> RC["Receipt from the sim written back under result"]
    RC -->|"a failed receipt wakes the agent early"| M
```

## 4. Repo structure and lanes

```mermaid
flowchart TB
    subgraph FO["Flight Ops (orchestrator): the only writer"]
        direction TB
        c1["groundseg/control/daemon.py"]
        c2["groundseg/ingestor.py, client.py, db.py, ops.py"]
    end
    subgraph GNC["GNC and Twin"]
        direction TB
        g1["groundseg/flightsw: ascent, booster landing, reentry, site autonomy"]
        g2["groundseg/sim: local RK4 twin + flight VM"]
        g3["groundseg/astro: Kepler, Lambert"]
        g4["groundseg/hitl.py: metered test stands"]
    end
    subgraph PL["Platform"]
        direction TB
        p1["deploy/server.py: /status, /mcp"]
        p2["Dockerfile, deploy/AZURE_DEPLOY.md"]
    end
    subgraph MS["Markets and Strategy"]
        direction TB
        s1["groundseg/strategy/agent.py"]
        s2["watcher.py, state.py"]
        s3["decisions.py, requests.py"]
        s4["analysis/"]
    end
    subgraph CO["Shared coordination"]
        direction TB
        k1["CLAUDE.md: hard rules"]
        k2["coordination/BOARD.md: tasks, claims, handoffs"]
        k3["coordination/STATE.md: published sim state"]
        k4["coordination/requests/: asks to the orchestrator"]
    end
    GNC -->|"qualified flight software"| FO
    FO -->|"database"| PL
    PL -->|"/status"| MS
    MS -->|"request files"| CO
    CO -->|"orchestrator reads"| FO
```

## 5. Azure resources

```mermaid
flowchart LR
    subgraph RG["hack-rg, westus3"]
        ACR["Container registry astroridgeacrdafa2e"]
        CA["Container App arc-groundseg, min 1 / max 1"]
        CDB[("Cosmos DB astroridge-cosmos-dafa2e, serverless")]
        ST["Storage astroridgestdafa2e, container swarm-data"]
    end
    ACR -->|"image arc-groundseg"| CA
    CDB --- D1["swarm/decisions"]
    CDB --- D2["swarm/alerts"]
    CDB --- D3["swarm/state"]
    ENTRA["Entra sign-in, Azure Admin group"] -->|"data roles, no keys"| CDB
    ENTRA --> ACR
    ENTRA --> ST
    JUDGE["Judges: portal, Data Explorer"] --> CDB
```
