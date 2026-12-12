#!/usr/bin/env python3
"""Draw docs/architecture/arc-architecture.svg (and .png) from the spec below.

    python3 docs/architecture/build.py           # write the SVG, check it, audit it
    python3 docs/architecture/build.py --png     # also a 2400px PNG for slides
    python3 docs/architecture/build.py --check   # geometry assertions only

Update this file in the same pull request as any change to what it draws.
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_svg  # noqa: E402
from engine import (GROUP, GROUP_TINT, HERE, Edge, Group, Node, check,  # noqa: E402
                    render)

AZURE, AZURE_TINT = "#0078D4", "#F5FAFE"     # Azure's brand blue, at about 4%
GAME, GAME_TINT = "#4285F4", "#F6F9FE"       # the organiser's hosted services


def arc():
    n = {}

    def N(*a, **k):
        node = Node(*a, **k)
        n[node.key] = node
        return node

    # Row 0: services somebody else runs.
    N("gh", 0, 0, "GitHub repo", "board, request files, exported logs",
      icon="brand-github", kind="external")
    N("di", 1, 0, "Durable Intelligence", "undertaking and 5 rules, set up; not yet called",
      kind="external", accent=GAME)
    N("sr", 3, 0, "Space Race server", "actions API, WebSocket stream",
      kind="external", accent=GAME)

    # Rows 2-3: ours. Column 0 runs on laptops, columns 1-3 on Azure.
    N("orch", 0, 2, "Orchestrator agent", "Claude Code, Flight Ops",
      icon="brand-anthropic", step=1)
    N("strat", 0, 3, "Strategy agent", "Claude Fable 5.2, every 45-60 s",
      icon="brand-anthropic")
    N("inbox", 1, 2, "Operator inbox", "Azure Files share",
      kind="logic", accent=AZURE, step=2)
    N("daemon", 2, 2, "Control daemon", "1 s loop, the only sim writer",
      kind="logic", accent=AZURE, step=3)
    N("ingest", 3, 2, "Stream ingestor", "events into SQLite on the share",
      kind="logic", accent=AZURE, step=4)
    N("status", 1, 3, "/status and /mcp", "read the SQLite state, no paid telemetry",
      kind="logic", accent=AZURE)
    N("cosmos", 2, 3, "Cosmos DB", "decisions and alerts, serverless",
      accent=AZURE)
    N("logs", 3, 3, "Log Analytics", "console logs, 30 days",
      accent=AZURE)

    groups = [
        Group("Azure", 1, 2, 3, 3, colour=AZURE, tint=AZURE_TINT,
              qual="hack-rg, westus3", inset=-4, lift=90, drop=18),
        Group("Laptops", 0, 2, 0, 3, colour=GROUP, tint=GROUP_TINT, label_size=18,
              qual="", inset=-4, lift=90, drop=18),
    ]
    E = Edge
    edges = [
        E(n["orch"], n["gh"], "git"),
        E(n["orch"], n["di"], "set up", route="hv", dashed=True),
        E(n["orch"], n["inbox"], "file"),
        E(n["inbox"], n["daemon"], "poll"),
        E(n["daemon"], n["sr"], "actions", route="hv"),
        E(n["sr"], n["ingest"], "events"),
        E(n["ingest"], n["logs"], "logs"),
        E(n["status"], n["strat"], "read"),
        E(n["strat"], n["cosmos"], "decisions", dashed=True),
    ]
    note = [
        "One writer: only the control daemon calls the game's actions endpoint. Every agent asks through a request file in the operator inbox, with who, why and cost; the daemon sends it with an idempotency key and writes the receipt back. Paid telemetry is never pulled by an agent: /status and the bearer-protected /mcp serve the ingested state.",
        "DEPLOYED 2026-12-12: Container App arc-groundseg, revision 0000004 (image v4), one replica, westus3. The daemon, ingestor, /status and /mcp run in that one container; SQLite and the inbox live on its Azure Files share. Launches are off: launch_enabled is false in data/policy.json.",
        "Durable Intelligence is set up, not yet in the loop: an earlier session created the undertaking, the arc-orchestrator agent and five rules (stored as proposed, so they block nothing). The orchestrator session running since 14:57 PT has no di_* tools, so no di_action_check or cache write was made for today's orders (coordination/BOARD.md). The real gates are launch_enabled, launch_hold and the payback rule.",
        "The strategy agent runs on a laptop, not on Azure, and logs to Cosmos DB (dashed). Logs are exported with deploy/export_logs.sh into logs/<date>/. NOT BUILT: the arc-swarm app and the gatekeeper in docs/SWARM_PLAN.md.",
    ]
    return ("arc-architecture.svg", "ARC ground segment",
            "Claude agents propose; one daemon on Azure acts; every action leaves a receipt.",
            list(n.values()), groups, edges, note)


PNG_WIDTH = 2400


def _png(svg_path):
    out = svg_path.replace(".svg", ".png")
    if not shutil.which("rsvg-convert"):
        print("  no rsvg-convert, so no PNG")
        return
    subprocess.run(["rsvg-convert", "-w", str(PNG_WIDTH), svg_path, "-o", out], check=True)
    print(f"  wrote {os.path.basename(out)}  {os.path.getsize(out) // 1024}KB")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--png", action="store_true")
    args = ap.parse_args(argv)
    path, title, sub, nodes, groups, edges, note = arc()
    check(path, nodes, edges, groups)
    if args.check:
        print(f"  ok  {path}  {len(nodes)} nodes, {len(edges)} edges")
        return 0
    out = os.path.join(HERE, path)
    render(out, title, sub, nodes, groups, edges, note)
    print(f"  wrote {path}  {len(nodes)} nodes, {len(edges)} edges")
    rc = audit_svg.main([out])
    if args.png:
        _png(out)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
