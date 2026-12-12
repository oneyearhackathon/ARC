import json, math, unittest
from groundseg import config
from groundseg.astro import kepler, lambert


class Astro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = json.loads(config.CATALOG_PATH.read_text())
        cls.eph = kepler.Ephemeris(cls.cat)

    def test_kepler_matches_server_state_vectors(self):
        tick = self.cat["tick"]
        for nid in ("mercury", "venus", "mars", "nea_apophis", "belt_ceres"):
            pos, vel = self.eph.helio_state(nid, tick)
            sv = self.eases(nid)
            r = math.sqrt(sum(x * x for x in pos)) / kepler.AU_KM
            self.assertAlmostEqual(r, sv["helio_r_au"], delta=2e-3, msg=nid)
            v = math.sqrt(sum(x * x for x in vel))
            vs = math.sqrt(sum(x * x for x in sv["vel_kms"]))
            self.assertAlmostEqual(v, vs, delta=0.05 * vs, msg=nid)

    def eases(self, nid):
        return self.eph.nodes[nid]["state_vector"]

    def test_lambert_recovers_hohmann(self):
        mu = kepler.MU["earth"]
        r1, r2 = 6778.0, 26578.0
        dv1, dv2, tof_h = kepler.hohmann(mu, r1, r2)
        ang = math.radians(179.5)
        v1, v2 = lambert.lambert(mu, (r1, 0, 0), (r2 * math.cos(ang), r2 * math.sin(ang), 0),
                                 tof_h * 3600 * 0.997)
        self.assertAlmostEqual(math.hypot(*v1[:2]) - math.sqrt(mu / r1), dv1, delta=0.03)

    def test_azimuth(self):
        az = kepler.launch_azimuths(36.997, 51.64, 10, 195)
        self.assertAlmostEqual(az[0], 51.0, delta=0.1)
        self.assertAlmostEqual(kepler.achieved_inclination(36.997, az[0]), 51.64, delta=1e-3)
        self.assertEqual(kepler.launch_azimuths(36.997, 28.5, 10, 195), [])


if __name__ == "__main__":
    unittest.main()
