import json, unittest
from groundseg import config, flightsw
from groundseg.sim import flight, vm


class Twin(unittest.TestCase):
    def test_onboard_software_lints(self):
        for name, entry in (("ascent", "step"), ("booster_landing", "step"),
                            ("site_compute", "step_site"), ("site_idle", "step_site")):
            self.assertEqual(vm.lint(flightsw.source(name), entry), [], name)

    def test_lint_rejects_forbidden(self):
        self.assertTrue(vm.lint("def step(t, m):\n    return {} if t is None else {}\n"))
        self.assertTrue(vm.lint("def step(t, m):\n    f = lambda: 1\n    return {}\n"))

    def test_ascent_and_booster_recovery(self):
        bp = json.loads((config.ROOT / "data" / "bp_starter_lifter_mk1.json").read_text())
        env = flight.Env(lat_deg=36.997, elevation_m=94.0, azimuth_deg=51.0, wind_shear_ms=11.3)
        r = flight.run_ascent(flight.Vehicle.from_blueprint(bp), env,
                              vm.load(flightsw.source("ascent")), payload_t=9.9,
                              booster_step=vm.load(flightsw.source("booster_landing")))
        self.assertTrue(r.ok, r.diagnostic)
        self.assertGreater(r.peri_m, 145000)
        self.assertTrue(r.booster.ok, r.booster.diagnostic)
        self.assertLess(r.booster.touchdown_ms, 3.5)


if __name__ == "__main__":
    unittest.main()
