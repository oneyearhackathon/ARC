import json, unittest
from groundseg import config, flightsw
from groundseg.sim import flight, vm


class Twin(unittest.TestCase):
    def test_onboard_software_lints(self):
        for name, entry in (("ascent", "step"), ("booster_landing", "step"), ("reentry", "step"),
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

    # Keys present in BOTH server builds we have seen (v18.3 and v18.4). The server was
    # rolled back mid-match once and a hard telem["body_mu_m3_s2"] destroyed a vehicle.
    COMMON = set("""phase body_id t alt_m r_m body_radius_m downrange_m pad_error_m v_radial_ms
        v_tangential_ms v_rel_tangential_ms v_surface_ms v_air_ms wind_shear_ms orbital_speed_ms
        speed_ms target_alt_m escape_vel_ms rot_vel_ms body_g_ms2 gravity_ms2 local_g_ms2 mach
        dyn_pressure_pa max_q_limit_pa aoa_deg atm_pressure_pa heat_flux_wm2 convective_heat_wm2
        radiative_heat_wm2 ablator_remaining_t g_load mass_t stage_idx stage_fuel_t engine_count
        single_engine_thrust_kn min_throttle max_thrust_kn isp_eff_s nozzle_eps
        fairing_attached""".split())

    def test_flight_software_only_hard_indexes_common_keys(self):
        import re
        for name in ("ascent", "booster_landing", "reentry"):
            used = set(re.findall(r'telem\["(\w+)"\]', flightsw.source(name)))
            self.assertEqual(used - self.COMMON, set(), name)

    def test_ascent_survives_v183_telemetry(self):
        bp = json.loads((config.ROOT / "data" / "bp_starter_lifter_mk1.json").read_text())
        env = flight.Env(lat_deg=36.997, elevation_m=94.0, azimuth_deg=51.0, wind_shear_ms=11.3)
        inner = vm.load(flightsw.source("ascent", RESERVE_T=50.0))
        binner = vm.load(flightsw.source("booster_landing"))

        def strip(fn):
            def step(telem, mem):
                return fn({k: v for k, v in telem.items() if k in self.COMMON}, mem)
            return step
        r = flight.run_ascent(flight.Vehicle.from_blueprint(bp), env, strip(inner),
                              payload_t=13.4, booster_step=strip(binner))
        self.assertTrue(r.ok, r.diagnostic)
        self.assertTrue(r.booster.ok, r.booster.diagnostic)

    def test_ascent_survives_one_engine_out(self):
        # flt-39240 (tick 3013) lost a tanker with ~11% low thrust from lift-off.
        bp = json.loads((config.ROOT / "data" / "bp_starter_lifter_mk1.json").read_text())
        for thrust in (0.889, 0.86):
            env = flight.Env(lat_deg=36.997, elevation_m=94.0, azimuth_deg=51.0,
                             wind_shear_ms=7.9, thrust_disp=thrust)
            r = flight.run_ascent(flight.Vehicle.from_blueprint(bp), env,
                                  vm.load(flightsw.source("ascent", RESERVE_T=50.0)),
                                  payload_t=13.4,
                                  booster_step=vm.load(flightsw.source("booster_landing")))
            self.assertTrue(r.ok, f"thrust {thrust}: {r.diagnostic}")


if __name__ == "__main__":
    unittest.main()
