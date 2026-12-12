"""Turn a model proposal into a request file for the orchestrator (format in CLAUDE.md).

Bounds enforced here, in code, whatever the model says:
  - action kinds must exist in spacerace-docs/schema.json, and must not be in DENY_KINDS
  - at most MAX_ACTIONS actions and est_cost_usd <= cost cap
  - the same proposal is never filed twice, and at most one request per MIN_GAP_S
The agent never sends actions: the orchestrator validates, budgets and executes.
"""
import hashlib
import json
import time
from datetime import datetime, timezone

from groundseg import config

REQUESTS_DIR = config.ROOT / "coordination" / "requests"
SCHEMA = config.ROOT / "spacerace-docs" / "schema.json"
MAX_ACTIONS = 4
MIN_GAP_S = 600
# Needs a human under docs/ORCHESTRATOR.md (credit, dealings with other companies, deletions): never proposed.
DENY_KINDS = {"draw_credit", "repay_credit", "send_comms", "propose_p2p_contract", "accept_p2p_contract",
              "submit_rfp_bid", "propose_consortium", "claim_consortium_leg", "publish_service_listing",
              "set_trusted_peers", "set_peering_policy", "subscribe_power_grid", "buy_depot_fuel",
              "delete_blueprint", "delete_flight_software", "delete_site_autonomy"}


def _schema():
    try:
        acts = json.loads(SCHEMA.read_text()).get("actions", [])
        return {a["kind"]: a for a in acts}
    except Exception:
        return {}


def validate(proposal, cost_cap_usd):
    """Returns (actions, problems). Empty problems means the proposal may be filed."""
    problems = []
    try:
        actions = json.loads(proposal.get("actions_json") or "[]")
    except ValueError as e:
        return [], [f"actions_json is not valid JSON: {e}"]
    if not isinstance(actions, list) or not actions:
        return [], ["no actions"]
    if len(actions) > MAX_ACTIONS:
        problems.append(f"{len(actions)} actions (max {MAX_ACTIONS})")
    kinds = _schema()
    for a in actions:
        k = a.get("kind") if isinstance(a, dict) else None
        if not k:
            problems.append("action without kind")
        elif k in DENY_KINDS:
            problems.append(f"{k} needs a human decision")
        elif kinds and k not in kinds:
            problems.append(f"unknown action kind {k}")
        elif kinds:
            missing = [f for f in kinds[k].get("required", []) if f not in a]
            if missing:
                problems.append(f"{k} missing {missing}")
    cost = proposal.get("est_cost_usd")
    if not isinstance(cost, (int, float)) or cost < 0:
        problems.append("est_cost_usd missing")
    elif cost > cost_cap_usd:
        problems.append(f"est_cost_usd {cost:,.0f} above cap {cost_cap_usd:,.0f}")
    if not str(proposal.get("evidence", "")).strip():
        problems.append("evidence missing")
    return actions, problems


class RequestWriter:
    def __init__(self, cost_cap_usd=50000.0, dry_run=False):
        self.cost_cap_usd = cost_cap_usd
        self.dry_run = dry_run
        self.last_filed = 0.0
        self.seen = set()
        if REQUESTS_DIR.exists():  # survive restarts: do not refile what is already there
            for f in REQUESTS_DIR.glob("*-strategy-*.json"):
                try:
                    self.seen.add(self._digest(json.loads(f.read_text()).get("actions", [])))
                except Exception:
                    pass

    @staticmethod
    def _digest(actions):
        return hashlib.sha256(json.dumps(actions, sort_keys=True).encode()).hexdigest()[:16]

    def file(self, proposal, tick, now=None):
        """Returns {"filed": path} or {"skipped": reason}."""
        now = time.time() if now is None else now
        actions, problems = validate(proposal, self.cost_cap_usd)
        if problems:
            return {"skipped": "; ".join(problems)}
        d = self._digest(actions)
        if d in self.seen:
            return {"skipped": "same proposal already filed"}
        if now - self.last_filed < MIN_GAP_S:
            return {"skipped": f"rate limit: one request per {MIN_GAP_S // 60} min"}
        slug = "".join(ch if ch.isalnum() else "-" for ch in str(proposal.get("slug") or actions[0]["kind"]).lower())[:40].strip("-")
        name = f"{datetime.fromtimestamp(now, timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-strategy-{slug}.json"
        body = {
            "requested_by": "strategy (Fable strategy agent, Cody's session)",
            "why": str(proposal.get("why", ""))[:300],
            "actions": actions,
            "est_cost_usd": proposal["est_cost_usd"],
            "evidence": str(proposal["evidence"])[:1200],
            "urgency_ticks": int(proposal.get("urgency_ticks") or 200),
            "proposed_at_tick": tick,
        }
        if self.dry_run:
            return {"skipped": "dry run", "would_file": name, "body": body}
        REQUESTS_DIR.mkdir(parents=True, exist_ok=True)
        (REQUESTS_DIR / name).write_text(json.dumps(body, indent=2) + "\n")
        self.seen.add(d)
        self.last_filed = now
        return {"filed": f"coordination/requests/{name}"}
