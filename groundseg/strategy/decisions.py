"""Decision log. Every decision goes to analysis/decisions.jsonl and, when Azure is reachable,
to Cosmos DB (account astroridge-cosmos-dafa2e, database swarm, container decisions, key /tick).

Cosmos auth is the caller's Microsoft Entra sign-in (DefaultAzureCredential): no account keys.
"""
import json
import os
import uuid

from groundseg import config

COSMOS_ENDPOINT = os.environ.get("ARC_COSMOS_ENDPOINT", "https://astroridge-cosmos-dafa2e.documents.azure.com:443/")
COSMOS_DB = os.environ.get("ARC_COSMOS_DB", "swarm")
COSMOS_CONTAINER = "decisions"
LOCAL_LOG = config.ROOT / "analysis" / "decisions.jsonl"
# The data-plane role cannot create containers; this one-time control-plane command can:
CREATE_HINT = ("az cosmosdb sql container create -g hack-rg -a astroridge-cosmos-dafa2e -d swarm "
               "-n decisions --partition-key-path /tick")


class DecisionLog:
    def __init__(self, use_cosmos=True):
        self.container = None
        self.cosmos_error = None
        if use_cosmos:
            try:
                from azure.cosmos import CosmosClient
                from azure.identity import DefaultAzureCredential
                client = CosmosClient(COSMOS_ENDPOINT, credential=DefaultAzureCredential())
                self.container = client.get_database_client(COSMOS_DB).get_container_client(COSMOS_CONTAINER)
                self.container.read()  # fails fast if the container is missing or access is denied
            except Exception as e:
                self.container = None
                self.cosmos_error = f"{type(e).__name__}: {str(e)[:200]}"

    def write(self, rec):
        """rec has tick, ts, summary, reasoning, proposal, model (+ extras). Returns where it went."""
        rec = dict(rec)
        rec.setdefault("id", uuid.uuid4().hex)
        rec["tick"] = int(rec.get("tick") or 0)  # partition key must be present
        LOCAL_LOG.parent.mkdir(exist_ok=True)
        with LOCAL_LOG.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        where = ["analysis/decisions.jsonl"]
        if self.container is not None:
            try:
                self.container.upsert_item(json.loads(json.dumps(rec, default=str)))
                where.append("cosmos swarm/decisions")
            except Exception as e:
                self.cosmos_error = f"{type(e).__name__}: {str(e)[:200]}"
        return where
