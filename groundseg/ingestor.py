"""WebSocket stream ingestor implementing the ICD reconnect state machine:

  ticket -> connect(after_seq=last) -> hello -> epoch/gap checks -> live frames
  stream_lagged / reconnect -> HTTP cursor backfill -> dedupe by (epoch, seq)

Subscribers (the control plane) get every *new* packet exactly once via
`on_packets(list)`, after it has been committed to the DB.
"""
import asyncio
import json
import logging
import time

import websockets

from . import config
from .client import ApiError, Client
from .db import DB

log = logging.getLogger("ingestor")
RECONNECT_BACKOFF = (0.5, 1.0, 2.0, 5.0)


class Ingestor:
    def __init__(self, client: Client, db: DB, on_packets=None, on_resync=None):
        self.client = client
        self.db = db
        self.on_packets = on_packets
        self.on_resync = on_resync  # called when a cold-recovery snapshot is warranted
        self.connected = False
        self.last_frame_ts = 0.0

    # -- helpers -----------------------------------------------------------
    async def _call(self, fn, *a, **kw):
        return await asyncio.get_running_loop().run_in_executor(None, lambda: fn(*a, **kw))

    async def _deliver(self, epoch, packets):
        fresh = self.db.ingest(epoch, packets)
        if fresh and self.on_packets:
            try:
                r = self.on_packets(fresh)
                if asyncio.iscoroutine(r):
                    await r
            except Exception:
                log.exception("subscriber failed")
        return fresh

    async def backfill(self):
        """HTTP cursor gap recovery over the 16-tick ring."""
        total = 0
        while True:
            epoch, last_seq, _ = self.db.cursor()
            page = await self._call(self.client.stream, after_seq=last_seq, limit=1000)
            self._check_cursor(page)
            epoch, last_seq, _ = self.db.cursor()
            pk = [p for p in page.get("packets", []) if "seq" in p]
            total += len(await self._deliver(page.get("stream_epoch", epoch), pk))
            if not page.get("has_more") or not pk:
                break
        if total:
            log.info("backfilled %d packets", total)
        return total

    def _check_cursor(self, hello):
        """Epoch-reset and eviction-gap detection shared by hello + HTTP pages."""
        epoch, last_seq, _ = self.db.cursor()
        h_epoch = hello.get("stream_epoch")
        if h_epoch is None:
            return  # some pages omit the epoch; never treat that as a reset
        if epoch is None:
            self.db.reset_epoch(h_epoch, "first_boot")
            return
        if h_epoch != epoch or hello.get("latest_seq", 0) < last_seq:
            log.warning("stream epoch reset %s -> %s; rebootstrapping", epoch, h_epoch)
            self.db.reset_epoch(h_epoch, "epoch_reset")
            if self.on_resync:
                self.on_resync("epoch_reset")
            return
        ev = hello.get("buffer_evicted_before_seq")
        if ev is not None and last_seq and ev > last_seq + 1:
            log.warning("evicted gap: seq %d..%d lost", last_seq + 1, ev - 1)
            self.db.log_gap(epoch, last_seq + 1, ev - 1, "evicted")
            if self.on_resync:
                self.on_resync("evicted_gap")

    # -- main loop ---------------------------------------------------------
    async def run(self):
        attempt = 0
        while True:
            try:
                ticket = await self._call(self.client.ws_ticket)
                _, last_seq, _ = self.db.cursor()
                url = f"{config.WS_URL}?ticket={ticket}&after_seq={last_seq}"
                async with websockets.connect(url, max_size=64 * 1024 * 1024,
                                              ping_interval=20, ping_timeout=30) as ws:
                    async for raw in ws:
                        self.last_frame_ts = time.time()
                        msg = json.loads(raw)
                        kind = msg.get("kind")
                        if kind == "hello":
                            self._check_cursor(msg)
                            self.connected = True
                            attempt = 0
                            log.info("hello tick=%s epoch=%s latest_seq=%s",
                                     msg.get("current_tick"), msg.get("stream_epoch"),
                                     msg.get("latest_seq"))
                            if self.db.cursor()[1] == 0 and last_seq != 0:
                                break  # epoch reset: reconnect with after_seq=0
                        elif kind == "stream_lagged":
                            log.warning("stream_lagged skipped=%s", msg.get("skipped"))
                            await self.backfill()
                        elif "seq" in msg:
                            epoch, cur_seq, _ = self.db.cursor()
                            if msg["seq"] > cur_seq + 1 and cur_seq:
                                await self.backfill()
                            await self._deliver(epoch, [msg])
            except asyncio.CancelledError:
                raise
            except (ApiError, OSError, websockets.WebSocketException, asyncio.TimeoutError) as e:
                log.warning("stream disconnected: %r", e)
            except Exception:
                log.exception("ingestor error")
            self.connected = False
            delay = RECONNECT_BACKOFF[min(attempt, len(RECONNECT_BACKOFF) - 1)]
            attempt += 1
            await asyncio.sleep(delay)
            try:
                await self.backfill()
            except Exception as e:
                log.warning("backfill failed: %r", e)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    db = DB(config.DB_PATH)
    ing = Ingestor(Client(source="daemon"), db,
                   on_packets=lambda ps: log.info(
                       "tick %s +%d [%s]", ps[-1].get("tick"), len(ps),
                       ",".join(sorted({p["kind"] for p in ps}))))
    asyncio.run(ing.run())


if __name__ == "__main__":
    main()
