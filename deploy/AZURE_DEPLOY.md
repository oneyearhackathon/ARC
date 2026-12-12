# Deploy the ARC ground-segment daemon to Azure — instructions for a Claude Code session

You are helping 1yh (ARC orchestrator, Flight Ops) deploy the ground-segment daemon as one
Azure Container App from this laptop. Work through the steps in order. Run each command
yourself, check the stated expected result, and stop and tell 1yh if a check fails. Stop
and ask 1yh before each step marked **(ASK)**.

Read `CLAUDE.md` and `docs/NEV_PLAYBOOK.md` ("Starting checklist for the next
orchestrator") first.

**Live as of 2026-12-12 15:30 PT:** revision `arc-groundseg--0000004`, image v4, one replica, multiple-revision
mode; older revisions are deactivated. Image v5 (`clear_hold`, board task 12) is not deployed.

## Rules

- **One writer to the sim.** The daemon that ran in the Claude Code cloud session
  `session_01HW58B225z5tcDZ3cvGsED9` was stopped at tick 3562. The Azure app must be the
  only daemon. Never start `python -m groundseg run` on this laptop.
- **Never call** `/v1/company/telemetry` or `/v1/company/state`, and never send sim
  actions yourself.
- **The game token** (`SPACERACE_API_TOKEN`, starts with `sr-`) goes only into the
  gitignored `.env` file and the Container App secret. Never print it, never put it in a
  command you display, a file you commit, or chat. Ask 1yh to type it into `.env` himself.
- Spending in the sim is frozen (`data/policy.json` has `launch_enabled: false`). Do not
  change that file.

## Facts

- Azure: tenant and subscription IDs are not kept in this public repo; ask the account owner or run `az account show`. Tenant `<tenant-id>`, subscription
  `<subscription-id>`, resource group `hack-rg`, region `westus3`,
  registry `astroridgeacrdafa2e`, Container Apps environment `arc-env`.
- Build from branch `claude/tender-edison-w3zgh0` (or `main` once pull request #5 has
  merged — check that `Dockerfile` contains `websockets==17.4` either way).
- The image holds no database. The Azure daemon starts empty and rebuilds from the stream.

## Steps

### 1. Check tools

```bash
az account show --query "{user:user.name, subscription:id}" -o json
```

Expected: user `<your-user>@<tenant-domain>`, subscription
`<subscription-id>`. If not: `az login --tenant <tenant-id>`
then `az account set --subscription <subscription-id>`.

```bash
docker version
```

Expected: a "Server" section is present (Docker Desktop is running).

### 2. Get the code

```bash
git fetch origin
```

```bash
git switch claude/tender-edison-w3zgh0
```

```bash
git pull
```

```bash
grep -n "websockets" Dockerfile && ls .dockerignore deploy/server.py
```

Expected: `websockets==17.4`, and both files listed.

```bash
python -m unittest discover tests
```

Expected: `Ran 9 tests` and `OK`.

### 3. Token file

Ask 1yh to create `.env` in the repo root containing one line,
`SPACERACE_API_TOKEN=<team token>`. Do not read the file back or print it.

```bash
git check-ignore .env
```

Expected: prints `.env`.

```bash
grep -c "^SPACERACE_API_TOKEN=sr-" .env
```

Expected: `1`.

### 4. Make sure no database gets baked in

```bash
ls data/
```

If `data/groundseg.db` (or `-wal` / `-shm` files) exists on this laptop, ask 1yh, then
delete them. Expected contents: `bp_starter_lifter_mk1.json`, `catalog.json`,
`policy.json`.

```bash
cat data/policy.json
```

Expected: `"launch_enabled": false`.

### 5. Build and push

```bash
az acr login --name astroridgeacrdafa2e
```

```bash
docker build --platform linux/amd64 --tag astroridgeacrdafa2e.azurecr.io/arc-groundseg:v1 .
```

```bash
docker image inspect astroridgeacrdafa2e.azurecr.io/arc-groundseg:v1 --format '{{.Os}}/{{.Architecture}}'
```

Expected: `linux/amd64`.

```bash
docker push astroridgeacrdafa2e.azurecr.io/arc-groundseg:v1
```

### 6. (ASK) Confirm no other daemon is running

Ask 1yh to confirm that the cloud-session daemon is still stopped (the board section
"Handover to Azure" says so) and that nobody else has started one. Do not continue until
he confirms.

### 7. Load secrets into the shell

```bash
set -a; . ./.env; set +a
```

```bash
export ARC_MCP_TOKEN=$(openssl rand -hex 24)
```

Show `ARC_MCP_TOKEN` to 1yh only (he sends it privately to Raman and Cody). It is the
password for the team's read-only MCP endpoint, not the game token.

### 8. (ASK) Create the app

Steps 7 and 8 must run in the same shell so the variables are set.

```bash
az containerapp create --resource-group hack-rg --name arc-groundseg --environment arc-env \
  --image astroridgeacrdafa2e.azurecr.io/arc-groundseg:v1 \
  --registry-server astroridgeacrdafa2e.azurecr.io --registry-identity system \
  --min-replicas 1 --max-replicas 1 --cpu 0.25 --memory 0.5Gi \
  --ingress external --target-port 8080 \
  --secrets spacerace-token="$SPACERACE_API_TOKEN" arc-mcp-token="$ARC_MCP_TOKEN" \
  --env-vars SPACERACE_API_TOKEN=secretref:spacerace-token ARC_MCP_TOKEN=secretref:arc-mcp-token
```

If `.env` sets `SPACERACE_BASE_URL`, append `SPACERACE_BASE_URL=<that value>` to
`--env-vars`.

If it fails at the registry step:

1. Re-run the create without `--registry-server` and `--registry-identity`, adding
   `--system-assigned`.
2. Grant the app's identity pull rights:

   ```bash
   az role assignment create --role AcrPull \
     --assignee $(az containerapp show -g hack-rg -n arc-groundseg --query identity.principalId -o tsv) \
     --scope $(az acr show -n astroridgeacrdafa2e --query id -o tsv)
   ```

3. Point the app at the registry:

   ```bash
   az containerapp registry set --resource-group hack-rg --name arc-groundseg --server astroridgeacrdafa2e.azurecr.io --identity system
   ```

Exactly one replica must run (`--min-replicas 1 --max-replicas 1`): two replicas would be
two writers.

### 9. Verify

```bash
az containerapp show --resource-group hack-rg --name arc-groundseg --query properties.configuration.ingress.fqdn -o tsv
```

Use the printed hostname as `<fqdn>` below.

```bash
az containerapp logs show --resource-group hack-rg --name arc-groundseg --tail 50
```

Expected: a line like `ingestor INFO hello tick=... epoch=...`, no tracebacks.

```bash
curl -s https://<fqdn>/status
```

Run it twice, 30 seconds apart. Expected: `"healthy": true`, `last_tick` higher the second
time, `"launch_enabled": false`, `"launch_hold": null`.

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://<fqdn>/mcp
```

Expected: `401` (the MCP endpoint refuses requests without the token).

### 10. Announce it

Append to `coordination/BOARD.md`, with N = `last_tick` from `/status` and the hostname:

> Daemon runs on Azure (arc-groundseg, https://<fqdn>) since tick N; cloud-session daemon
> stopped. Do not start `python -m groundseg run` anywhere else.

Commit and push that one change on the current branch.

## If anything fails after step 8

Stop the Azure app before anything else, then tell 1yh. Only after the revision is
inactive may the cloud-session daemon be restarted (1yh asks that session to do it).

```bash
az containerapp revision list --resource-group hack-rg --name arc-groundseg -o table
```

```bash
az containerapp revision deactivate --resource-group hack-rg --name arc-groundseg --revision <name from the list>
```

## Limits of this deployment (tell 1yh, do not fix unasked)

- The database starts empty: `/status` and the MCP tools have no history before the first
  Azure tick.
- Container storage is ephemeral. A restart wipes the database, including any launch hold
  or campaign in progress. Do not run a launch campaign from Azure until the database is on
  a mounted volume (`GROUNDSEG_DB` pointing at it).
- The spending freeze is baked into the image. Lifting it needs a new image and 1yh's
  approval.

## Persistent database and policy (image v2, revision arc-groundseg--0000002)

The app mounts the Azure Files share `arc-groundseg` (storage account `astroridgestdafa2e`,
registered in `arc-env` as storage `arcdata`, mount option `nobrl`) at `/mnt/arc`:

| Variable | Value | Why |
| :- | :- | :- |
| `GROUNDSEG_DB` | `/mnt/arc/groundseg.db` | database survives restarts |
| `GROUNDSEG_DB_JOURNAL` | `DELETE` | WAL needs shared memory, which SMB shares lack |
| `GROUNDSEG_POLICY` | `/mnt/arc/policy.json` | policy changes need no new image |

Change the policy only within the owner's spending rule, then upload it. The daemon re-reads
the file on every telemetry pulse, so no restart is needed (check `launch_enabled` on `/status`):

```bash
az storage file upload --account-name astroridgestdafa2e --share-name arc-groundseg \
  --source policy.json --path policy.json --account-key "$(az storage account keys list -g hack-rg -n astroridgestdafa2e --query '[0].value' -o tsv)"
```

The app runs in **multiple-revision mode** (since revision 3). In single mode a template
update reactivated the old revision for ~10 s, a second writer. To roll out: deactivate
the running revision, wait for zero replicas, then update; the old one stays off.

A restart now resumes from the stored cursor. If the app was down for longer than the
stream's 16-tick ring (about 40 s), the daemon takes one metered snapshot ($200-5,000) on
reconnect, at most one per 5 minutes.

## Operator inbox (image v3, revision arc-groundseg--0000003)

`GROUNDSEG_INBOX=/mnt/arc/inbox`. To hand the daemon work, upload one JSON file per request
(format in `groundseg/control/inbox.py`: `campaign`, `actions`, `snapshot`, `stand_flight`,
`stand_autonomy`, and from image v5 `clear_hold`). The daemon takes it on the next pulse and moves it to `inbox/done/`
with the outcome under `"result"`; `actions` results gain receipts once they settle.
`snapshot` and stand runs are metered and run exactly once per file name.

```bash
KEY=$(az storage account keys list -g hack-rg -n astroridgestdafa2e --query '[0].value' -o tsv)
az storage file upload --account-name astroridgestdafa2e --account-key "$KEY" \
  --share-name arc-groundseg --source req.json --path inbox/20261212T2300-probe.json
az storage file download --account-name astroridgestdafa2e --account-key "$KEY" \
  --share-name arc-groundseg --path inbox/done/20261212T2300-probe.json --dest result.json
```

Anyone with the storage key can make the daemon act, including spend: the key is the
operator credential. Campaigns still wait for `launch_enabled` and a clear `launch_hold`.
