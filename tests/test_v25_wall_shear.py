"""V25 / CHK-144 (TBDY 2018 Eqs. 7.16–7.18) golden, boundary, negative and report parity tests."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_v22_joint_report import _fixture_with_archive, _run_whole_building
from vertical_slice_fixture import generic, source_and_request

from tbdy_next.engineering.pier_height_design import pier_design_checks
from tbdy_next.engineering.pier_seismic_shear import (
    pier_capacity_shear,
    plastic_wall_section,
    upper_shear,
    wall_capacity_shear_check,
)
from tbdy_next.engineering.report_card_coverage import report_card_coverage
from tbdy_next.engineering.wall_boundary import _boundary_cage, _section_minima
from tbdy_next.engineering.wall_section import reinforced_section
from tbdy_next.reporting import _wall_capacity_shear_table
from tbdy_next.wall_design_report import wall_design_calculations


def _p2_stack_fixture(*, d_factor=2.5):
    minima = _section_minima(4000.0, 400.0, diameter=14)
    pier = {
        "pier": "P2",
        "length_mm": 4000.0,
        "thickness_mm": 400.0,
        "bottom_z_m": -5.15,
        "top_z_m": 9.0,
        "member_ids": ["417", "428", "472"],
        "adopted_constant_detail": minima["critical"],
        "height_branches": {
            "LOWEST_MODELLED_WALL_BASE": {
                "reference_z_m": -5.15,
                "wall_height_mm": 14150.0,
                "hw_over_lw": 14150.0 / 4000.0,
                "ends_required": True,
                "minimum_hcr_mm": 4000.0,
                "critical_interval_z_m": [-5.15, -1.15],
            },
            "RIGID_FIRST_BASEMENT_SCENARIO": {
                "reference_z_m": 0.0,
                "wall_height_mm": 9000.0,
                "hw_over_lw": 9000.0 / 4000.0,
                "ends_required": True,
                "minimum_hcr_mm": 4000.0,
                "critical_interval_z_m": [-5.15, 4.0],
            },
        },
    }
    material = {"grade": "B500C", "fywk_mpa": 500.0, "cover_mm": 40.0, "concrete": "C35/45"}
    pier["transverse_cage"] = _boundary_cage(pier, 35.0, material, tie=10)
    feature = json.loads(source_and_request()[0])["column_axial"]
    pmm_reads = feature["pmm_section_source"]["table_reads"]
    pmm_reads["Material Properties - Basic Mechanical Properties"]["rows"][0]["Material"] = "B500C"
    pmm_reads["Material Properties - Rebar Data"]["rows"][0].update(Material="B500C", Fy="500000")
    section, detail = reinforced_section(pier, feature)
    objects = {
        "472": {"member_id": "472", "story": "+0.00"},
        "428": {"member_id": "428", "story": "+4.50"},
        "417": {"member_id": "417", "story": "+9.00"},
    }
    properties = {
        ("P2", "+0.00"): [{"CGBotZ": "-5.15", "CGTopZ": "0.0"}],
        ("P2", "+4.50"): [{"CGBotZ": "0.0", "CGTopZ": "4.5"}],
        ("P2", "+9.00"): [{"CGBotZ": "4.5", "CGTopZ": "9.0"}],
    }

    def env_pair(p_min, p_max, v_min, v_max, m3_min, m3_max):
        return [
            {"CaseType": "Combination", "StepType": "Min", "P": p_min, "V2": v_min, "V3": 0.0, "T": 0.0, "M2": -10.0, "M3": m3_min},
            {"CaseType": "Combination", "StepType": "Max", "P": p_max, "V2": v_max, "V3": 0.0, "T": 0.0, "M2": 10.0, "M3": m3_max},
        ]

    combo = "Crack_SeisX_Soil"
    cap_combo = "Cap_SeisX_Soil"
    cut_specs = {
        ("+0.00", "Bottom", "472"): (-2095.6294, -779.0446, 286.3160, 1023.0396, 57.5550, 2906.3195),
        ("+0.00", "Top", "472"): (-1850.0, -700.0, 250.0, 980.0, -900.0, 1800.0),
        ("+4.50", "Bottom", "428"): (-1500.0, -550.0, -400.0, 620.0, -2100.0, 3322.2537),
        ("+4.50", "Top", "428"): (-1200.0, -450.0, -350.0, 540.0, -1100.0, 1450.0),
        ("+9.00", "Bottom", "417"): (-750.0, -250.0, -240.0, 310.0, -800.0, 1024.4214),
        ("+9.00", "Top", "417"): (-400.0, -120.0, -180.0, 210.0, -250.0, 320.0),
    }
    groups = {}
    scope = {
        "controls": {combo: {"combination": cap_combo, "d_factor": d_factor}},
        "native_seismic": {combo: {}},
    }
    seismic_shear = []
    for (story, face, member), (p_lo, p_hi, v_lo, v_hi, m_lo, m_hi) in cut_specs.items():
        groups["P2", story, face, combo] = env_pair(p_lo, p_hi, v_lo, v_hi, m_lo, m_hi)
        v_center = 0.5 * (v_lo + v_hi)
        v_rad = 0.5 * (v_hi - v_lo)
        groups["P2", story, face, cap_combo] = env_pair(
            p_lo, p_hi, v_center - d_factor * v_rad, v_center + d_factor * v_rad, m_lo, m_hi
        )
        sh = upper_shear(scope, combo, groups, ("P2", story, face), {cap_combo}, detail, (0.0, 0.0))
        seismic_shear.append({"member": member, "story": story, "face": face, **sh})

    bound = {"groups": groups, "properties": properties}
    clear = {"472": 1.2, "428": 1.2, "417": 1.2}
    designs, panels, joints = pier_design_checks(
        pier, objects, section, detail, bound, {combo: {}}, seismic_shear, clear
    )
    return pier, section, detail, bound, designs, panels, joints, seismic_shear


class V25WallShearTests(unittest.TestCase):
    def test_ge_chk_144_pb301_golden_assertions(self):
        result = wall_capacity_shear_check(
            vd=29.63,
            mp_t=213.44,
            md_t=110.23,
            beta_v=1.5,
            ve_limit=62.51,
            vr=184.77,
            ve_max=256.36,
            hw_over_lw=3.2,
            wall_id="PB301",
            base_wall_id="PB301",
            base_cut_key="PB301:BASE:Bottom",
            demand_base_cut_key="PB301:BASE:Bottom",
        )
        # GE-CHK-144-A01: printed 86.05 tf within 0.02 tf; exact 86.05951918715413 tf
        self.assertAlmostEqual(result["ve_prime"], 86.05951918715413, places=12)
        self.assertLessEqual(abs(result["ve_prime"] - 86.05), 0.02)
        # GE-CHK-144-A02: final Ve = min(86.059519, 62.51) = 62.51 tf
        self.assertAlmostEqual(result["ve_final"], 62.51, delta=1e-8)
        self.assertEqual(result["governing_branch"], "ALTERNATIVE_D_LIMIT")
        # GE-CHK-144-A03: Ve / Vr = 62.51 / 184.77 = 0.3383124966174162
        self.assertAlmostEqual(result["ve_over_vr"], 0.3383124966174162, delta=1e-8)
        self.assertAlmostEqual(result["ve_over_ve_max"], 62.51 / 256.36, places=12)
        # GE-CHK-144-A04: Ve <= Ve_max exact identity
        self.assertIs(result["within_vr"], True)
        self.assertIs(result["within_ve_max"], True)
        self.assertEqual(result["status"], "CAPACITY_SHEAR_SATISFIED")

    def test_ge_chk_144_boundary_and_resistance_split_counterexamples(self):
        # Boundary 1: Ve_limit = 100 tf selects primary Eq. 7.16 candidate 86.059519 tf
        primary = wall_capacity_shear_check(
            vd=29.63,
            mp_t=213.44,
            md_t=110.23,
            beta_v=1.5,
            ve_limit=100.0,
            vr=184.77,
            ve_max=256.36,
            hw_over_lw=3.2,
        )
        self.assertEqual(primary["governing_branch"], "PRIMARY_EQ_7_16")
        self.assertAlmostEqual(primary["ve_final"], 86.05951918715413, places=12)
        self.assertIs(primary["within_vr"], True)
        self.assertIs(primary["within_ve_max"], True)

        # Boundary 2: Demand 190 tf exceeds Vr = 184.77 tf while remaining below Ve_max = 256.36 tf
        exceeds_vr_only = wall_capacity_shear_check(
            vd=190.0,
            mp_t=213.44,
            md_t=110.23,
            beta_v=1.5,
            ve_limit=190.0,
            vr=184.77,
            ve_max=256.36,
            hw_over_lw=3.2,
        )
        self.assertAlmostEqual(exceeds_vr_only["ve_final"], 190.0, places=12)
        self.assertIs(exceeds_vr_only["within_vr"], False)
        self.assertIs(exceeds_vr_only["within_ve_max"], True)
        self.assertEqual(exceeds_vr_only["status"], "EXCEEDS_WEB_SHEAR_RESISTANCE")

        # Boundary 3: Demand 260 tf exceeds section upper limit Ve_max = 256.36 tf
        exceeds_vmax = wall_capacity_shear_check(
            vd=260.0,
            mp_t=213.44,
            md_t=110.23,
            beta_v=1.5,
            ve_limit=260.0,
            vr=184.77,
            ve_max=256.36,
            hw_over_lw=3.2,
        )
        self.assertIs(exceeds_vmax["within_ve_max"], False)
        self.assertEqual(exceeds_vmax["status"], "EXCEEDS_SECTION_UPPER_LIMIT")

        # Boundary 4: Squat wall Hw/lw <= 2.0 takes Ve = Vd without slender Eq. 7.16 amplification
        squat = wall_capacity_shear_check(
            vd=29.63,
            mp_t=213.44,
            md_t=110.23,
            beta_v=1.5,
            ve_limit=62.51,
            vr=184.77,
            ve_max=256.36,
            hw_over_lw=2.0,
        )
        self.assertIs(squat["slender_eq_7_16_applicable"], False)
        self.assertEqual(squat["governing_branch"], "SQUAT_WALL_VE_EQUALS_VD")
        self.assertAlmostEqual(squat["ve_final"], 29.63, places=12)

    def test_negative_guards_reject_double_d_and_mismatched_base_identities(self):
        base_kwargs = dict(
            vd=29.63,
            mp_t=213.44,
            md_t=110.23,
            beta_v=1.5,
            ve_limit=62.51,
            vr=184.77,
            ve_max=256.36,
            wall_id="P2",
            base_wall_id="P2",
            base_cut_key="P2:472:Bottom",
            demand_base_cut_key="P2:472:Bottom",
            cage_revision="rev1",
            demand_cage_revision="rev1",
        )
        with self.assertRaisesRegex(ValueError, "PRIMARY_EQ_7_16_VD_MUST_BE_UNAMPLIFIED"):
            wall_capacity_shear_check(**base_kwargs, vd_already_d_amplified=True)
        with self.assertRaisesRegex(ValueError, "CAPACITY_SHEAR_WALL_IDENTITY_MISMATCH"):
            wall_capacity_shear_check(**{**base_kwargs, "base_wall_id": "P3"})
        with self.assertRaisesRegex(ValueError, "CAPACITY_SHEAR_BASE_CUT_MISMATCH"):
            wall_capacity_shear_check(**{**base_kwargs, "demand_base_cut_key": "P2:428:Bottom"})
        with self.assertRaisesRegex(ValueError, "CAPACITY_SHEAR_CAGE_REVISION_MISMATCH"):
            wall_capacity_shear_check(**{**base_kwargs, "demand_cage_revision": "rev2"})
        with self.assertRaisesRegex(ValueError, "NONPOSITIVE_BASE_MOMENT_FOR_CAPACITY_SHEAR"):
            wall_capacity_shear_check(**{**base_kwargs, "md_t": 0.0})
        with self.assertRaisesRegex(ValueError, "INVALID_TBDY_7_6_6_3_BETA_V"):
            wall_capacity_shear_check(**{**base_kwargs, "beta_v": 1.25})

    def test_p2_472_base_cut_plastic_moment_trace_report_and_primary_branch_switch(self):
        pier, section, detail, bound, designs, panels, joints, seismic_shear = _p2_stack_fixture(d_factor=2.5)
        hard = plastic_wall_section(section, detail)
        self.assertAlmostEqual(hard.material.fcd, 35.0, places=9)
        self.assertAlmostEqual(hard.material.fyd, 625.0, places=9)

        summary = pier_capacity_shear(pier, section, detail, bound, designs, seismic_shear)
        self.assertEqual(summary["status"], "CAPACITY_SHEAR_CALCULATED")
        self.assertEqual((summary["evaluated_cuts"], summary["satisfied_cuts"]), (6, 6))

        base_cut = next(r for r in designs if r["member"] == "472" and r["face"] == "Bottom")
        cap = base_cut["capacity_shear"]
        self.assertEqual(cap["status"], "CAPACITY_SHEAR_SATISFIED")
        self.assertAlmostEqual(cap["vd_raw_kn"], 1023.0396, places=4)
        hb = cap["height_branches"]["LOWEST_MODELLED_WALL_BASE"]
        self.assertEqual(hb["base_cut_key"], "P2:472:Bottom")
        self.assertAlmostEqual(hb["md_raw_knm"], 2906.3195, places=4)
        self.assertGreater(hb["mp_interval_knm"][0], hb["approx_125_mr_interval_knm"][0])
        base_sh = next(r for r in seismic_shear if r["member"] == "472" and r["face"] == "Bottom")
        self.assertAlmostEqual(base_sh["branches"]["solid"]["ve_upper_kn"], 1759.7654, places=4)
        self.assertAlmostEqual(base_sh["branches"]["coupled"]["ve_upper_kn"], 1943.9465, places=4)
        for kind in ("solid", "coupled"):
            expected_ve = base_sh["branches"][kind]["ve_upper_kn"]
            branch = hb["branches"][kind]
            self.assertIs(branch["branch_certain_local"], True)
            self.assertEqual(branch["governing_branch_local"], "ALTERNATIVE_D_LIMIT")
            self.assertGreater(branch["ve_prime_interval_kn"][0], expected_ve)
            self.assertAlmostEqual(branch["ve_selected_local_kn"], expected_ve, places=6)
            self.assertAlmostEqual(branch["ve_height_kn"], expected_ve, places=6)
        self.assertAlmostEqual(hb["branches"]["coupled"]["vr_kn"], 3402.545544, places=5)
        self.assertAlmostEqual(
            hb["branches"]["coupled"]["ve_over_vr"],
            base_sh["branches"]["coupled"]["ve_upper_kn"] / 3402.545544,
            places=6,
        )

        building = {
            "area_population": {"wall": 4},
            "wall_boundaries": {"walls": []},
            "wall_sections": {
                "expected_capacity_shear": 6,
                "evaluated_capacity_shear": 6,
                "satisfied_capacity_shear": 6,
                "piers": [{
                    "pier": "P2",
                    "members": ["417", "428", "472"],
                    "reinforcement": detail,
                    "seismic_sections": designs,
                    "seismic_shear": seismic_shear,
                    "construction_joints": joints,
                    "panel_details": panels,
                }],
                "batch": {
                    "rows": [
                        {"pier": "P2", "story": "+0.00", "members": ["472"],
                         "design": {"shear": {"ratio": base_cut["shear_upper_ratio"], "combination": "Crack_SeisX_Soil", "face": "Bottom"}}},
                        {"pier": "xP1", "story": "+0.00", "members": ["501", "502"], "design": {}},
                    ]
                },
            },
        }
        table = _wall_capacity_shear_table(building)["wall_capacity_shear_table"]
        self.assertEqual(len(table["headers"]), 14)
        self.assertEqual(len(table["rows"]), 7)
        first = table["rows"][0]
        self.assertEqual(first[0], "P2")
        self.assertEqual(first[1], "+0.00 · 472 · Bottom (-5.15 m)")
        self.assertEqual(first[2], "Crack_SeisX_Soil")
        self.assertIn("472 Bot (-5.15 m)", first[3])
        self.assertEqual(first[6], "1023.040")
        self.assertIn("Alt. D-limit", first[9])
        self.assertEqual(first[10], "3402.546")
        self.assertIn("multi-panel basement pier", table["rows"][-1][-1])

        calcs = wall_design_calculations(building["wall_sections"])
        shear_calc_row = next(r for r in calcs["groups"][0]["rows"] if r[0] == "Design shear")
        self.assertIn("Eq. 7.16 Ve'", shear_calc_row[3])

        coverage = report_card_coverage({"building_design": building}, {}, ())
        v25 = next(c for c in coverage["cards"] if c["card"] == "V25")
        self.assertEqual((v25["evaluated"], v25["expected"], v25["disposition"]), (6, 6, "DELIVERED_SCOPED_RESULT"))

        # High D-limit variant forces PRIMARY_EQ_7_16 to govern on the upper panel
        pier_hi, sec_hi, det_hi, bnd_hi, des_hi, _, _, sh_hi = _p2_stack_fixture(d_factor=40.0)
        pier_capacity_shear(pier_hi, sec_hi, det_hi, bnd_hi, des_hi, sh_hi)
        roof_top = next(r for r in des_hi if r["member"] == "417" and r["face"] == "Top")
        roof_branch = roof_top["capacity_shear"]["height_branches"]["LOWEST_MODELLED_WALL_BASE"]["branches"]["solid"]
        self.assertEqual(roof_branch["governing_branch_local"], "PRIMARY_EQ_7_16")

    def test_whole_building_report_holds_v25_for_unassigned_wall_and_skips_pure_frame(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_frame, req_frame = _fixture_with_archive(wall_at_roof=False)
            rep_frame, html_frame = _run_whole_building(root / "frame", raw_frame, req_frame)
            cards_frame = {r["card"]: r for r in rep_frame["v01_v36_accounting"]["cards"]}
            self.assertEqual(
                (cards_frame["V25"]["evaluated"], cards_frame["V25"]["expected"], cards_frame["V25"]["disposition"]),
                (0, 0, "NOT_APPLICABLE"),
            )
            self.assertNotIn("wall_capacity_shear_table", rep_frame)
            self.assertNotIn('id="wall-capacity-shear"', html_frame)

            raw_wall, req_wall = _fixture_with_archive(wall_at_roof=True)
            src_wall = json.loads(raw_wall)
            b1_reads = dict(src_wall["vs06_b1_geometry_source"]["table_reads"])
            area_tab = dict(b1_reads["Area Assignments - Section Properties"])
            area_rows = list(area_tab["rows"]) + [
                {"Story": "S1", "Label": "W1", "UniqueName": "W1", "SectProp": "Wall_40cm", "PropType": "Wall"}
            ]
            area_tab["rows"] = area_rows
            area_tab["row_count"] = len(area_rows)
            b1_reads["Area Assignments - Section Properties"] = area_tab
            src_wall["vs06_b1_geometry_source"] = generic(b1_reads)
            from hashlib import sha256
            from tbdy_next.engineering.design_scenario import _digest, _source_data
            native_sha = _digest(_source_data(src_wall))
            raw_wall_2 = json.dumps(src_wall, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
            req_wall["parent_input_sha256"] = sha256(raw_wall_2).hexdigest()
            for key in ("analysis_basis", "second_order_basis", "analysis_archive"):
                req_wall[key]["source_data_sha256"] = native_sha
            rep_wall, html_wall = _run_whole_building(root / "wall", raw_wall_2, req_wall)
            cards_wall = {r["card"]: r for r in rep_wall["v01_v36_accounting"]["cards"]}
            self.assertEqual(
                (cards_wall["V25"]["evaluated"], cards_wall["V25"]["expected"], cards_wall["V25"]["disposition"]),
                (0, None, "HOLD_MISSING_INPUT"),
            )
            self.assertIn("wall_capacity_shear_table", rep_wall)
            self.assertIn('id="wall-capacity-shear"', html_wall)
            self.assertIn("Hold ·", rep_wall["wall_capacity_shear_table"]["rows"][0][-1])


if __name__ == "__main__":
    unittest.main()
