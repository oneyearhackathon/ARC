#!/usr/bin/env bash
# Export the Azure game program's console logs to logs/<date>/ (read-only).
# Needs: az login with read access to the resource group. Reads nothing from the game API.
# Usage: deploy/export_logs.sh [hours_back]   (default 12)
set -euo pipefail
RG="${ARC_RG:-hack-rg}"
WS_NAME="${ARC_LOG_WORKSPACE:-workspace-hackrgjkls}"
HOURS="${1:-12}"
DAY="$(date -u +%Y-%m-%d)"
OUT="$(cd "$(dirname "$0")/.." && pwd)/logs/$DAY"
mkdir -p "$OUT"
WS="$(az monitor log-analytics workspace show -g "$RG" -n "$WS_NAME" --query customerId -o tsv)"
az monitor log-analytics query -w "$WS" -o json --analytics-query \
  "ContainerAppConsoleLogs_CL | where TimeGenerated > ago(${HOURS}h) | project TimeGenerated, ContainerAppName_s, RevisionName_s, Log_s | order by TimeGenerated asc" \
  > "$OUT/azure-console.json"
python3 "$(dirname "$0")/summarize_logs.py" "$OUT"
