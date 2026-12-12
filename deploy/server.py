"""Read-only web front for the ARC ground segment.

  GET /status   JSON snapshot of the company (public, read-only)
  GET /healthz  liveness
  /mcp          MCP server (streamable HTTP) for Claude Code, bearer-token protected

Reads groundseg.db only. It never calls the Space Race API, so it costs nothing in-sim
and cannot send actions. The daemon (python -m groundseg run) stays the only writer.
"""
import json
import os
import sqlite3

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse
from starlette.routing import Route

from groundseg import config
from groundseg.db import DB

MCP_TOKEN = os.environ.get("ARC_MCP_TOKEN", "")
MAX_ROWS = 500
db = DB(config.DB_PATH)


def _ro():
    """Read-only connection: SQLite refuses every write on it."""
    c = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


def snapshot():
    p = db.latest_pulse() or {}
    epoch, last_seq, last_tick = db.cursor()
    try:
        from groundseg.control.daemon import load_policy
        launch_enabled = bool(load_policy().get("launch_enabled"))
    except Exception:
        launch_enabled = None
    return {
        "healthy": last_tick is not None,
        "stream_epoch": epoch, "last_seq": last_seq, "last_tick": last_tick,
        "launch_enabled": launch_enabled, "launch_hold": db.kv_get("launch_hold"),
        "tick": p.get("tick"),
        "cash": p.get("cash"),
        "credit_debt": p.get("credit_debt"),
        "home_weather": p.get("home_weather"),
        "assemblies": [{k: a.get(k) for k in ("assembly_id", "label", "node_id", "link_tier",
                                                "health", "fuel_t")}
                       for a in p.get("assemblies", [])],
        "campaigns": [{k: c.get(k) for k in ("id", "step", "destination", "failed")}
                      for c in db.kv_get("campaigns", [])],
        "recent_receipts": [dict(r) for r in db.q(
            "SELECT tick, ok, summary FROM receipts ORDER BY seq DESC LIMIT 10")],
    }


# host="0.0.0.0": the server listens on every address in Azure. With the default 127.0.0.1 the
# mcp library turns on DNS-rebinding protection that only accepts Host: localhost, so calls to the
# Azure hostname got HTTP 421. The bearer-token gate below still refuses callers without the token.
mcp = FastMCP("arc-groundseg", stateless_http=True, json_response=True, host="0.0.0.0")


@mcp.tool()
def status() -> dict:
    """Current company snapshot from the ingested stream: tick, cash, debt, weather,
    assemblies, launch campaigns and the last 10 action receipts. Free: no sim API call."""
    return snapshot()


@mcp.tool()
def schema() -> dict:
    """Tables and columns in the ground segment database (groundseg.db)."""
    with _ro() as c:
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {t: [r[1] for r in c.execute(f"PRAGMA table_info('{t}')")] for t in tables}


@mcp.tool()
def query(sql: str, limit: int = 100) -> dict:
    """Run one read-only SELECT against groundseg.db (full history: pulses, receipts,
    events, market_ticks, ...). Writes are refused. Returns at most 500 rows."""
    s = sql.strip().rstrip(";")
    if ";" in s or not s.lower().startswith(("select", "with")):
        return {"error": "only a single SELECT (or WITH ... SELECT) statement is allowed"}
    limit = max(1, min(int(limit), MAX_ROWS))
    try:
        with _ro() as c:
            cur = c.execute(s)
            rows = cur.fetchmany(limit)
            return {"columns": [d[0] for d in cur.description or []],
                    "rows": [list(r) for r in rows], "truncated_at": limit}
    except sqlite3.Error as e:
        return {"error": str(e)}


async def status_route(request):
    return JSONResponse(json.loads(json.dumps(snapshot(), default=str)))


async def healthz(request):
    return JSONResponse({"ok": True})


app = mcp.streamable_http_app()
app.router.routes.append(Route("/status", status_route))
app.router.routes.append(Route("/", status_route))
app.router.routes.append(Route("/healthz", healthz))


class RequireToken:
    """Bearer-token gate for /mcp. With no ARC_MCP_TOKEN set, /mcp is closed."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/mcp"):
            auth = dict(scope.get("headers") or []).get(b"authorization", b"").decode()
            if not MCP_TOKEN or auth != f"Bearer {MCP_TOKEN}":
                await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
                return
        await self.inner(scope, receive, send)


if __name__ == "__main__":
    uvicorn.run(RequireToken(app), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
                log_level="warning")
