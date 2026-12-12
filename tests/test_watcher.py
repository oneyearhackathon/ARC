"""Debris and market watcher: sampling, threshold and trend alerts, cooldown. No network."""
import tempfile
import unittest
from pathlib import Path

from groundseg.strategy import watcher as w


def catalog(tick, **pct):
    nodes = [{"id": n, "kind": "orbital", "orbital_debris_t": p / 2, "collision_risk_pct": p} for n, p in pct.items()]
    nodes.append({"id": "earth_azores", "kind": "surface"})
    return {"tick": tick, "nodes": nodes}


def macro(price, sat):
    return {"sectors": {"orbital_compute": {"clearing_price_usd": price, "tick_world_supply": sat * 100,
                                            "demand_capacity": 100, "saturation_ratio": sat}}}


class WatcherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (w.DB, w.ALERTS_LOG)
        w.DB = Path(self.tmp.name) / "watch.db"
        w.ALERTS_LOG = Path(self.tmp.name) / "alerts.jsonl"
        self.c = w._conn()

    def tearDown(self):
        self.c.close()
        w.DB, w.ALERTS_LOG = self.old
        self.tmp.cleanup()

    def step(self, tick, price=500.0, sat=0.5, **pct):
        t = w.sample(self.c, catalog(tick, **pct), macro(price, sat))
        alerts = w.detect(self.c, t)
        w.store_alerts(self.c, t, alerts)
        return alerts

    def test_first_sample_never_alerts(self):
        self.assertEqual(self.step(100, meo_ring=90.0), [])

    def test_threshold_crossing_and_rise(self):
        self.step(100, meo_ring=7.0, geo_ring=3.0)
        a = self.step(140, meo_ring=30.0, geo_ring=3.2)
        levels = {(x["subject"], x["level"]) for x in a}
        self.assertEqual(levels, {("meo_ring", "collision>=25%"), ("meo_ring", "rising")})
        a = self.step(180, meo_ring=66.0, geo_ring=3.3)
        self.assertEqual([x["level"] for x in a], ["collision>=50%"])  # 'rising' is in cooldown

    def test_cooldown_expires(self):
        self.step(100, meo_ring=7.0)
        self.step(140, meo_ring=20.0)
        self.assertEqual(self.step(200, meo_ring=32.0)[0]["level"], "collision>=25%")
        self.step(300, meo_ring=20.0)
        self.assertEqual(self.step(350, meo_ring=26.0), [])            # same crossing within cooldown
        self.assertTrue(self.step(700, meo_ring=40.0) == [] and self.step(710, meo_ring=20.0) == [])
        self.assertEqual(self.step(720, meo_ring=31.0)[0]["level"], "collision>=25%")

    def test_market_saturation_and_price_drop(self):
        self.step(100, price=554.0, sat=0.8, geo_ring=3.0)
        a = self.step(200, price=400.0, sat=1.4, geo_ring=3.0)
        self.assertEqual({x["level"] for x in a}, {"saturation>=1x", "price falling"})
        self.assertIn("28%", next(x["message"] for x in a if x["level"] == "price falling"))

    def test_surface_nodes_ignored_and_summary_shape(self):
        self.step(100, meo_ring=7.0, geo_ring=0.2)
        self.step(150, meo_ring=30.0, geo_ring=0.2)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM debris WHERE node='earth_azores'").fetchone()[0], 0)
        s = w.summary()
        self.assertEqual(s["sampled_tick"], 150)
        self.assertEqual([x["node"] for x in s["shells"]], ["meo_ring"])  # quiet geo_ring left out
        self.assertEqual(s["shells"][0]["change_pts"], 23.0)
        self.assertEqual(len(s["recent_alerts"]), 2)
        self.assertTrue(w.alert_signature())


if __name__ == "__main__":
    unittest.main()
