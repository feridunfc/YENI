"""Regression checks for physical cut identity and scale ownership in the C104 study."""
import unittest

from tbdy_next.engineering.transition_design_trace import _base_rows, _comparison, _mesh_sample, _refinement_study, mesh_effects, scale_sensitivity


class DesignTraceTests(unittest.TestCase):
    def test_d_refinement_requires_both_distinct_directions(self):
        study={"schema":"tbdy.next.c104-d-refinement.v1","models":{"D_horizontal":{}}}
        with self.assertRaisesRegex(ValueError,"DESIGN_REFINEMENT_POPULATION"):
            _refinement_study({},study,{}, {},{"study_sha256":"reference"}, {},{})

    def test_refinement_rejects_wrong_spacing_or_changed_w23_before_using_forces(self):
        data={"vertical":2,"horizontal":4,"level":{"pitch_m":.025},"w23_mesh":{"cells":24},"policies":{"438":[True]}}
        with self.assertRaisesRegex(ValueError,"DESIGN_CROSSED_LEVEL_IDENTITY"):
            _mesh_sample({},data,(4,2),{}, {},data["w23_mesh"],data["policies"])
        with self.assertRaisesRegex(ValueError,"DESIGN_CROSSED_W23_IS_AN_ADDITIONAL_VARIABLE"):
            _mesh_sample({},data,(2,4),{}, {},data["w23_mesh"],{"438":[False]})

    def test_effective_total_scale_depends_on_the_observed_case_scale(self):
        # The required increase is relative to the already-scaled response.
        first = scale_sensitivity(4000.,3200.,10.)
        doubled = scale_sensitivity(4000.,6400.,20.)
        self.assertEqual(first[0]["additional_factor_on_observed"],1.)
        self.assertAlmostEqual(first[1]["additional_factor_on_observed"],1.125)
        self.assertEqual(first[1]["case_scale_for_target_m_s2"],11.25)
        self.assertEqual(doubled[1]["additional_factor_on_observed"],1.)

    def test_ineligible_static_and_spectral_steps_cannot_share_a_base_reaction(self):
        raw = [2,["LC_EQX","RSX"],["Single Value","Max"],[0,0],
               [-4000,3200],[0,0],[0,0],[0,0],[0,0],[0,0],0,0,0]
        xyz,rows = _base_rows(raw,("LC_EQX","RSX"))
        self.assertEqual(xyz,[0,0,0])
        self.assertEqual(rows["LC_EQX"]["FX"],-4000)
        raw[2][1] = "Min"
        with self.assertRaisesRegex(ValueError,"STEP"):
            _base_rows(raw,("LC_EQX","RSX"))

    def test_missing_or_duplicate_native_cases_remain_errors(self):
        raw = [2,["LC_EQX","LC_EQX"],["Single Value"]*2,[0,0],*([[0,0]]*6),0,0,0]
        with self.assertRaisesRegex(ValueError,"STEP"):
            _base_rows(raw,("LC_EQX",))
        with self.assertRaisesRegex(ValueError,"POPULATION"):
            _base_rows(raw,("LC_EQY",))

    def test_crossed_contrasts_retain_interaction(self):
        row = mesh_effects(1.,3.,6.,12.)
        self.assertEqual(row["b_minus_a_vertical"],2.)
        self.assertEqual(row["d_minus_c_vertical"],6.)
        self.assertEqual(row["c_minus_a_horizontal"],5.)
        self.assertEqual(row["d_minus_b_horizontal"],9.)
        self.assertEqual(row["interaction"],4.)
        self.assertEqual(row["a_d_difference"],2.+5.+4.)

    def test_fixed_mesh_tolerance_uses_absolute_floor_near_zero(self):
        self.assertTrue(_comparison(-.012,.020)["within_budget"])
        self.assertFalse(_comparison(-.031,.031)["within_budget"])
        self.assertAlmostEqual(_comparison(-200.,-203.)["limit"],2.03)
