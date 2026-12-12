"""Raw REST client for the Space Race company plane.

Zero third-party dependencies: http.client keep-alive, gzip, and the retry
rules from the protocol ICD:
  * GETs, ws-ticket and idempotency-keyed action POSTs retry with backoff on
    429/502/503/504 and connection resets.
  * Metered test-stand POSTs are NEVER retried automatically.
"""
import gzip
import http.client
import json
import os
import ssl
import threading
import time
import urllib.parse

from . import config

RETRY_STATUS = {429, 502, 503, 504}
BACKOFF = (0.35, 0.8, 1.6)


class ApiError(Exception):
    def __init__(self, status, body):
        self.status = status
        self.body = body
        super().__init__(f"HTTP {status}: {str(body)[:400]}")


class Client:
    def __init__(self, token=None, base_url=None, source="daemon"):
        self.token = token or config.TOKEN
        if not self.token:
            raise RuntimeError("SPACERACE_API_TOKEN is not set (env or .env)")
        self.base = urllib.parse.urlsplit(base_url or config.BASE_URL)
        self.source = source
        self._local = threading.local()

    # -- transport ---------------------------------------------------------
    def _connect(self):
        host = self.base.hostname
        port = self.base.port
        if self.base.scheme == "http":
            return http.client.HTTPConnection(host, port or 80, timeout=60)
        ctx = ssl.create_default_context()
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        if proxy:
            p = urllib.parse.urlsplit(proxy)
            conn = http.client.HTTPSConnection(p.hostname, p.port or 3128, timeout=60, context=ctx)
            conn.set_tunnel(host, port or 443)
            return conn
        return http.client.HTTPSConnection(host, port or 443, timeout=60, context=ctx)

    def _conn(self, fresh=False):
        c = getattr(self._local, "conn", None)
        if c is None or fresh:
            if c is not None:
                try:
                    c.close()
                except Exception:
                    pass
            c = self._connect()
            self._local.conn = c
        return c

    def _once(self, method, path, body, fresh):
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept-Encoding": "gzip",
            "Accept": "application/json",
            "X-Spacerace-Source": self.source,
            "Connection": "keep-alive",
        }
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        conn = self._conn(fresh)
        conn.request(method, path, body=data, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        if resp.getheader("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = raw.decode("utf-8", "replace")
        return resp.status, parsed

    def request(self, method, path, body=None, params=None, retry=True):
        if params:
            q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            path = f"{path}?{q}"
        attempts = len(BACKOFF) + 1 if retry else 1
        last = None
        for i in range(attempts):
            try:
                status, parsed = self._once(method, path, body, fresh=i > 0)
            except (OSError, http.client.HTTPException) as e:
                self._local.conn = None
                last = e
                if not retry or i == attempts - 1:
                    raise
                time.sleep(BACKOFF[i])
                continue
            if status in RETRY_STATUS and retry and i < attempts - 1:
                time.sleep(BACKOFF[i])
                continue
            if status >= 400:
                raise ApiError(status, parsed)
            return parsed
        raise last  # pragma: no cover

    def get(self, path, **params):
        return self.request("GET", path, params=params or None)

    # -- company plane -----------------------------------------------------
    def whoami(self):
        return self.get("/v1/company/whoami")

    def health(self):
        return self.get("/v1/health")

    def ws_ticket(self):
        return self.request("POST", "/v1/company/ws-ticket")["ticket"]

    def stream(self, after_seq=0, limit=1000):
        return self.get("/v1/company/stream", after_seq=after_seq, limit=limit)

    def telemetry(self, full=False):
        """METERED cold-recovery snapshot. Do not poll."""
        return self.get("/v1/company/telemetry", **({"compact": 0} if full else {}))

    def actions(self, actions, idempotency_key):
        """Enqueue actions. HTTP 200 == queued; confirm via action_receipt."""
        if not idempotency_key:
            raise ValueError("idempotency_key is mandatory")
        return self.request(
            "POST", "/v1/company/actions",
            body={"actions": actions, "idempotency_key": idempotency_key})

    def test_stand_flight(self, **body):
        """METERED ($2,000/run). Never auto-retried."""
        return self.request("POST", "/v1/company/test-stand/flight", body=body, retry=False)

    def test_stand_autonomy(self, **body):
        """METERED ($750/run). Never auto-retried."""
        return self.request("POST", "/v1/company/test-stand/autonomy", body=body, retry=False)

    # -- public data -------------------------------------------------------
    def catalog(self):
        return self.get("/v1/catalog")

    def macro(self):
        return self.get("/v1/market/macro")

    def orderbook(self, node_id=None, commodity=None):
        return self.get("/v1/market/orderbook", node_id=node_id, commodity=commodity)

    def rfps(self):
        return self.get("/v1/rfps")

    def listings(self):
        return self.get("/v1/p2p/listings")

    def leaderboard(self):
        return self.get("/v1/leaderboard")

    def contracts(self):
        return self.get("/v1/p2p/contracts")

    def comms(self, since_tick=None):
        return self.get("/v1/comms", since_tick=since_tick)
