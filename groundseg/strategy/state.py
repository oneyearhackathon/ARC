"""Read-only state for the strategy agent. No team token, no metered endpoints.

Sources, first that works:
  1. ARC_STATUS_URL  - the team's read-only /status JSON (Azure deploy)
  2. data/groundseg.db - the daemon's database, opened read-only, if it is on this machine
  3. coordination/STATE.md - the orchestrator's brief (may be minutes old)
plus the free public market and leaderboard endpoints, cached and polled at a modest rate.
"""
import json
import os
import re
import sqlite3
import subprocess
import time
import urllib.request

from groundseg import config

STATE_MD = config.ROOT / "coordination" / "STATE.md"
PUBLIC_TTL_S = 120.0
_public_cache = {}


def _get_json(url, timeout=10):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "arc-strategy"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _public(path):
    """Free public endpoint, cached for PUBLIC_TTL_S. Never sends the team token."""
    now = time.time()
    hit = _public_cache.get(path)
    if hit and now - hit[0] < PUBLIC_TTL_S:
        return hit[1]
    try:
        data = _get_json(config.BASE_URL + path)
    except Exception as e:  # network trouble must not stop the loop
        data = hit[1] if hit else {"error": str(e)[:200]}
    _public_cache[path] = (now, data)
    return data


def _from_status_url(url):
    s = _get_json(url)
    return {
        "source": "arc /status",
        "tick": s.get("tick"), "cash": s.get("cash"), "credit_debt": s.get("credit_debt"),
        "home_weather": s.get("home_weather"), "assemblies": s.get("assemblies", []),
        "campaigns": s.get("campaigns", []),
        "receipts": [{"tick": r.get("tick"), "ok": bool(r.get("ok")), "summary": r.get("summary")}
                     for r in s.get("recent_receipts", [])],
        "events": [],
    }


def _from_db(path):
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    try:
        row = c.execute("SELECT * FROM pulses ORDER BY tick DESC LIMIT 1").fetchone()
        pulse = {}
        if row:
            d = dict(row)
            blob = next((d[k] for k in ("data", "json", "payload") if isinstance(d.get(k), str)), None)
            pulse = json.loads(blob) if blob else d
        rec = [dict(r) for r in c.execute("SELECT tick, ok, summary FROM receipts ORDER BY seq DESC LIMIT 15")]
        try:
            ev = [dict(r) for r in c.execute("SELECT * FROM events ORDER BY rowid DESC LIMIT 10")]
        except sqlite3.Error:
            ev = []
    finally:
        c.close()
    return {
        "source": "groundseg.db",
        "tick": pulse.get("tick"), "cash": pulse.get("cash"), "credit_debt": pulse.get("credit_debt"),
        "home_weather": pulse.get("home_weather"),
        "assemblies": [{k: a.get(k) for k in ("assembly_id", "label", "node_id", "link_tier", "health", "fuel_t")}
                       for a in pulse.get("assemblies", [])],
        "campaigns": [],
        "receipts": [{"tick": r["tick"], "ok": bool(r["ok"]), "summary": r["summary"]} for r in rec],
        "events": [{"tick": e.get("tick"), "severity": e.get("severity"), "message": e.get("message")} for e in ev],
    }


def parse_state_md(text):
    """Parse the orchestrator's STATE.md brief into the same shape as the other sources."""
    out = {"source": "coordination/STATE.md", "tick": None, "cash": None, "credit_debt": None,
           "home_weather": None, "assemblies": [], "campaigns": [], "receipts": [], "events": [],
           "brief_sections": {}}
    m = re.search(r"Sim state at tick (\d+)", text)
    if m:
        out["tick"] = int(m.group(1))
    m = re.search(r"Cash: \$([\d,]+).*?credit debt: \$([\d,]+)", text)
    if m:
        out["cash"] = float(m.group(1).replace(",", ""))
        out["credit_debt"] = float(m.group(2).replace(",", ""))
    section = None
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            out["brief_sections"][section] = []
            continue
        if not line.startswith("- ") or section is None:
            continue
        item = line[2:].strip()
        out["brief_sections"][section].append(item)
        if section == "Assemblies":
            out["assemblies"].append(item)
        elif section == "Campaigns":
            out["campaigns"].append(item)
        elif section.startswith("Last") and "receipts" in section:
            m = re.match(r"t(\d+) (OK|FAIL\w*|ERR\w*) (.*)", item)
            if m:
                out["receipts"].append({"tick": int(m.group(1)), "ok": m.group(2) == "OK", "summary": m.group(3)})
        elif section.startswith("Last") and "events" in section:
            m = re.match(r"t(\d+) \[(\w+)\] (.*)", item)
            if m:
                out["events"].append({"tick": int(m.group(1)), "severity": m.group(2), "message": m.group(3)})
    return out


_git_cache = [0.0, None]


def _state_md_text():
    """Latest STATE.md from origin/main (fetched at most once a minute; the working tree is not touched)."""
    now = time.time()
    if now - _git_cache[0] > 60:
        _git_cache[0] = now
        try:
            subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=config.ROOT, timeout=20, check=True,
                           capture_output=True)
            _git_cache[1] = subprocess.run(["git", "show", "origin/main:coordination/STATE.md"], cwd=config.ROOT,
                                           timeout=10, check=True, capture_output=True, text=True).stdout
        except Exception:
            pass
    if _git_cache[1]:
        return _git_cache[1]
    return STATE_MD.read_text() if STATE_MD.exists() else ""


def read_company():
    url = os.environ.get("ARC_STATUS_URL", "").strip()
    if url:
        try:
            return _from_status_url(url)
        except Exception as e:
            err = f"/status failed: {str(e)[:120]}"
        else:
            err = None
    else:
        err = None
    if os.path.exists(config.DB_PATH):
        try:
            return _from_db(config.DB_PATH)
        except Exception as e:
            err = f"db read failed: {str(e)[:120]}"
    text = _state_md_text()
    st = parse_state_md(text) if text else {"source": "none", "receipts": [], "events": []}
    if err:
        st["source_note"] = err
    return st


def read_markets():
    macro = _public("/v1/market/macro")
    board = _public("/v1/leaderboard")
    rows = board.get("leaderboard", []) if isinstance(board, dict) else []
    top = []
    for r in rows[:5]:
        s = r.get("score", {})
        top.append({"rank": r.get("rank"), "name": s.get("name"), "nev": s.get("net_economic_value")})
    ours = next(({"rank": r.get("rank"), "nev": r.get("score", {}).get("net_economic_value")}
                 for r in rows if "astro ridge" in str(r.get("score", {}).get("name", "")).lower()), None)
    sectors = (macro.get("sectors") or {}) if isinstance(macro, dict) else {}
    macro = {k: {"price_usd": round(v.get("clearing_price_usd", 0), 1), "base_usd": v.get("base_price_usd"),
                 "supply": round(v.get("tick_world_supply", 0), 1), "capacity": round(v.get("demand_capacity", 0), 1),
                 "saturation": round(v.get("saturation_ratio", 0), 2), "unit": v.get("unit_label")}
             for k, v in sectors.items()}
    return {"macro": macro, "leaderboard_top": top, "our_rank": ours, "companies": len(rows),
            "public_tick": board.get("tick") if isinstance(board, dict) else None}


def trigger_signature(company):
    """Changes when a new failed receipt or a warning/alert event appears: wakes the agent early."""
    bad = [f"r{r['tick']}:{r['summary']}" for r in company.get("receipts", []) if not r.get("ok")]
    ev = [f"e{e['tick']}:{e['message']}" for e in company.get("events", [])
          if str(e.get("severity", "")).lower() in ("warning", "alert", "critical", "error")]
    return "|".join(sorted(bad + ev))
