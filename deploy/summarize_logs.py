"""Turn an exported azure-console.json into readable files for people and slides.

Writes, next to the input:
  azure-console.txt   every log line, times in US Pacific (UTC-8)
  actions.md          one row per inbox request: time, requester, why, game receipts
Refuses to write anything if a line looks like it carries a credential.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

SECRET = re.compile(r"sr-[A-Za-z0-9]{12}|dik_[A-Za-z0-9]{8}|sk-ant-|AccountKey=|Bearer [A-Za-z0-9]{8}")


def pt(ts: str) -> str:
    return (dt.datetime.fromisoformat(ts[:19]) - dt.timedelta(hours=8)).strftime("%H:%M:%S")


def main(folder: str) -> None:
    out = Path(folder)
    rows = json.loads((out / "azure-console.json").read_text())
    leaks = [r for r in rows if SECRET.search(r.get("Log_s", ""))]
    if leaks:
        sys.exit(f"refusing: {len(leaks)} log lines look like they carry a credential")
    (out / "azure-console.txt").write_text(
        "".join(f"{pt(r['TimeGenerated'])} PT  {r['Log_s'].rstrip()}\n" for r in rows))
    events, cur = [], None
    for r in rows:
        line = r["Log_s"]
        m = re.search(r"inbox WARNING inbox (\S+)\.json: \w+ \(requested by (.+?)\): (.*)", line)
        if m:
            who = re.sub(r"\s*\(orchestrator session of [^)]*$", "", m.group(2)).strip()
            cur = {"t": pt(r["TimeGenerated"])[:5], "who": who, "why": m.group(3).strip().rstrip(")"), "rc": []}
            events.append(cur)
            continue
        m = re.search(r"receipt (OK|REJECTED|FAILED)?:? ?(.*)", line)
        if m and cur and "receipt" in line:
            cur["rc"].append(m.group(2).replace(" (clears end-of-tick)", ""))
    table = ["| Time (PT) | Requested by | Why | Game receipts |", "|---|---|---|---|"]
    for e in events:
        table.append(f"| {e['t']} | {e['who']} | {e['why'][:160]} | {'; '.join(e['rc'])[:300] or 'none logged'} |")
    (out / "actions.md").write_text("\n".join(table) + "\n")
    print(f"{len(rows)} log lines, {len(events)} inbox requests -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
