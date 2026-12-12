"""Metered HITL qualification stand wrapper. Every run (request + full
response) is persisted so paid results are never lost. No automatic retries."""
import json
import time

from . import config
from .client import Client
from .db import DB


def flight(client: Client, db: DB, **body):
    resp = client.test_stand_flight(**body)
    _save(db, "flight", body, resp)
    return resp


def autonomy(client: Client, db: DB, **body):
    resp = client.test_stand_autonomy(**body)
    _save(db, "autonomy", body, resp)
    return resp


def _save(db, stand, body, resp):
    tick = (resp or {}).get("tick") if isinstance(resp, dict) else None
    db.x("INSERT INTO hitl_runs VALUES(?,?,?,?,?)",
         (time.time(), tick, stand, json.dumps(body), json.dumps(resp)))
