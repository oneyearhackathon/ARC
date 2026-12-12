"""Runtime configuration. The team token is read from the environment or a
gitignored .env file -- it is never committed."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv():
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

BASE_URL = os.environ.get("SPACERACE_BASE_URL", "https://space-race.durableintel.com").rstrip("/")
WS_URL = BASE_URL.replace("https://", "wss://").replace("http://", "ws://") + "/ws/company/stream"
TOKEN = os.environ.get("SPACERACE_API_TOKEN", "")
DB_PATH = os.environ.get("GROUNDSEG_DB", str(ROOT / "data" / "groundseg.db"))
# WAL needs shared memory, which network file shares (Azure Files) do not support;
# set DELETE there.
DB_JOURNAL = os.environ.get("GROUNDSEG_DB_JOURNAL", "WAL").upper()
INBOX_DIR = Path(os.environ.get("GROUNDSEG_INBOX", str(ROOT / "data" / "inbox")))
POLICY_PATH = Path(os.environ.get("GROUNDSEG_POLICY", str(ROOT / "data" / "policy.json")))
CATALOG_PATH = ROOT / "data" / "catalog.json"

SIM_HOURS_PER_TICK = 8.64
SECONDS_PER_TICK = 31104.0
