"""Fable strategy agent (board task 5).

  python -m groundseg.strategy.agent                # loop: a decision every 45 s, sooner on new failures
  python -m groundseg.strategy.agent --once         # one decision, then exit
  python -m groundseg.strategy.agent --dry-run      # log decisions, never write request files
Options: --interval 45  --poll 10  --cost-cap 50000  --no-cosmos  --effort low  --max-decisions N

Reads state (never the metered endpoints, never the team token), asks Claude Fable for a short
assessment and at most one bounded proposal, logs the decision, and files a proposal as a request
in coordination/requests/. It never sends sim actions: the Flight Ops daemon is the only writer.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone

import anthropic

from groundseg import config  # noqa: F401  (loads .env, incl. ANTHROPIC_API_KEY)
from groundseg.strategy import state, watcher
from groundseg.strategy.decisions import CREATE_HINT, DecisionLog
from groundseg.strategy.requests import DENY_KINDS, MAX_ACTIONS, RequestWriter

MODEL = "claude-fable-5-2"

SYSTEM = """You are the strategy agent for Astro Ridge Company (ARC), a three-person team in Space Race, \
a shared real-physics space-economy simulation scored on Net Economic Value (NEV) at match end. \
A deterministic daemon flies the company; you advise it. Each time you are woken you get the current \
state and return a short assessment and at most one proposal.

How your output is used: every decision is written to a log that the team and the judges read, so \
write for a reader who has not seen the state. A proposal becomes a request file that the orchestrator \
validates, costs and executes; you never act directly, and a wrong proposal costs the team real attention.

Standing facts from this match:
- Low Earth shells fill with debris and destroy assets: leo_return, leo_equatorial and sso_polar have \
killed our hardware. Check the debris figures before recommending any destination; prefer meo_ring or higher.
- Export markets saturate fast (compute fell from $554 to under $230). Prefer markets with little supply \
and re-check the price in the state before any commitment.
- The team keeps at least $1.5M cash in reserve. Spending is decided by the orchestrator and the humans.
- "watcher" gives the trend: change_pts is the change in collision risk over over_ticks, and \
recent_alerts lists threshold crossings. A shell that is rising fast is unsafe even if its level is still low. \
If watcher is null you have no trend; say so.
- State may be minutes old; say so when a recommendation depends on something that could have changed.

Proposals:
- Propose only when the state gives a specific, evidenced reason and the action is within the bounds \
you are given. Most wakes should end with no proposal: say what you checked and what would change your mind.
- Do not repeat a proposal listed under open requests or recent decisions.
- If you lack the facts to fill in an action's fields exactly, do not guess: put the idea in the \
assessment for the humans and leave the proposal empty.
- actions_json is a JSON array of sim action objects, each with a "kind" and that kind's exact fields.

Keep summary to one or two sentences and reasoning under 120 words."""

SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "reasoning": {"type": "string"},
        "watch": {"type": "string"},
        "has_proposal": {"type": "boolean"},
        "proposal": {
            "type": "object",
            "properties": {
                "slug": {"type": "string"},
                "why": {"type": "string"},
                "actions_json": {"type": "string"},
                "est_cost_usd": {"type": "number"},
                "evidence": {"type": "string"},
                "urgency_ticks": {"type": "integer"},
            },
            "required": ["slug", "why", "actions_json", "est_cost_usd", "evidence", "urgency_ticks"],
            "additionalProperties": False,
        },
    },
    "required": ["summary", "reasoning", "watch", "has_proposal", "proposal"],
    "additionalProperties": False,
}


def open_requests():
    d = config.ROOT / "coordination" / "requests"
    out = []
    if d.exists():
        for f in sorted(d.glob("*.json"))[-8:]:
            try:
                b = json.loads(f.read_text())
                out.append({"file": f.name, "why": b.get("why"), "kinds": [a.get("kind") for a in b.get("actions", [])],
                            "done": "result" in b})
            except Exception:
                pass
    return out


def build_prompt(company, markets, recent, reason, cost_cap):
    sections = company.pop("brief_sections", {}) if isinstance(company, dict) else {}
    ctx = {
        "woken_because": reason,
        "company": company,
        "debris_tonnes_collision_pct_flux": sections.get(next((k for k in sections if k.startswith("Orbital debris")), ""), []),
        "export_markets_live": markets.get("macro"),
        # trend and alerts from the debris/market watcher; null when it is not running
        "watcher": watcher.summary(),
        "leaderboard": {k: markets.get(k) for k in ("leaderboard_top", "our_rank", "companies", "public_tick")},
        "open_requests": open_requests(),
        "your_recent_decisions": recent[-4:],
        "bounds": {"max_actions": MAX_ACTIONS, "max_est_cost_usd": cost_cap,
                   "never_propose_kinds": sorted(DENY_KINDS)},
    }
    return "Current state as JSON. Assess it and decide whether one bounded proposal is warranted.\n\n" + \
        json.dumps(ctx, default=str, separators=(",", ":"))


def decide(client, prompt, effort):
    """One Claude call. Returns (decision dict or None, meta dict)."""
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
        # If a safety classifier declines, the API re-runs the request on a fallback model in the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    meta = {"model": resp.model, "stop_reason": resp.stop_reason,
            "input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens}
    if resp.stop_reason == "refusal":
        return None, meta
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if not text:
        return None, meta
    try:
        return json.loads(text), meta
    except ValueError:  # e.g. cut off at max_tokens
        return None, meta


def run(args):
    client = anthropic.Anthropic(timeout=120.0)
    log = DecisionLog(use_cosmos=not args.no_cosmos)
    if not args.no_cosmos and log.container is None:
        print(f"Cosmos not available ({log.cosmos_error}). Logging locally only.\n"
              f"If the container is missing, create it once with:\n  {CREATE_HINT}", file=sys.stderr, flush=True)
    writer = RequestWriter(cost_cap_usd=args.cost_cap, dry_run=args.dry_run)
    recent, last_sig, last_decision, n = [], None, 0.0, 0
    while True:
        company = state.read_company()
        sig = state.trigger_signature(company) + "#" + watcher.alert_signature()
        now = time.time()
        new_trouble = last_sig is not None and sig != last_sig
        if now - last_decision >= args.interval or new_trouble or args.once:
            reason = "new failed receipt, alert event or watcher alert" if new_trouble else "scheduled wake"
            last_sig, last_decision = sig, now
            markets = state.read_markets()
            tick = max(company.get("tick") or 0, markets.get("public_tick") or 0)
            rec = {"tick": tick, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "woken_because": reason, "state_source": company.get("source"), "state_tick": company.get("tick"),
                   "public_tick": markets.get("public_tick")}
            try:
                d, meta = decide(client, build_prompt(company, markets, recent, reason, args.cost_cap), args.effort)
            except anthropic.RateLimitError as e:
                d, meta = None, {"error": f"rate limited: {str(e)[:120]}"}
            except anthropic.APIStatusError as e:
                d, meta = None, {"error": f"API {e.status_code}: {str(e)[:160]}"}
            except anthropic.APIConnectionError as e:
                d, meta = None, {"error": f"connection: {str(e)[:120]}"}
            rec.update(meta)
            rec.setdefault("model", MODEL)
            if d is None:
                rec.update(summary="No decision this wake.", reasoning=meta.get("error") or f"stop_reason={meta.get('stop_reason')}",
                           proposal=None)
            else:
                prop = d["proposal"] if d.get("has_proposal") else None
                rec.update(summary=d["summary"], reasoning=d["reasoning"], watch=d.get("watch"), proposal=prop)
                if prop:
                    rec["request"] = writer.file(prop, tick)
                recent.append({"tick": tick, "summary": d["summary"],
                               "proposal": (prop or {}).get("why"), "request": rec.get("request")})
            where = log.write(rec)
            n += 1
            print(f"[t{tick}] {rec['summary']}" + (f"\n    proposal: {rec['proposal']['why']} -> {rec.get('request')}" if rec.get("proposal") else "")
                  + f"\n    ({rec.get('input_tokens', '?')} in / {rec.get('output_tokens', '?')} out, logged to {', '.join(where)})", flush=True)
            if args.once or (args.max_decisions and n >= args.max_decisions):
                return
        else:
            last_sig = sig if last_sig is None else last_sig
        time.sleep(args.poll)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=float, default=45.0, help="seconds between scheduled decisions (30-60)")
    ap.add_argument("--poll", type=float, default=10.0, help="seconds between state checks for new failures")
    ap.add_argument("--cost-cap", type=float, default=50000.0, help="largest est_cost_usd the agent may propose")
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="never write request files")
    ap.add_argument("--no-cosmos", action="store_true")
    ap.add_argument("--max-decisions", type=int, default=0)
    run(ap.parse_args())


if __name__ == "__main__":
    main()
