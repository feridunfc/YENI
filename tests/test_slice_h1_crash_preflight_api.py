"""Slice H1 tests: Stage 17 crash guards, CSI API V08 discovery, normative preflight & diaphragm binder."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from test_faz3_beams_coupling_g6 import Faz3BeamsCouplingG6Tests, _synthetic_wall_beam_fixture
from test_faz10c_coefficient_audit_and_wall_oracle import _office_generic_snapshot
from test_slice_g1_equiv_static_bind import _equivalent_static_tables_packet, _generation_and_archive
from test_model_audit_gate import _valid_snapshot

from tbdy_next import cli
from tbdy_next.engineering.analysis_setup import audit_seismic_100_30_combinations
from tbdy_next.engineering.beam_independent_design import evaluate_beam_independent_design
from tbdy_next.engineering.building_design import _area_population, building_results
from tbdy_next.engineering.coupling_beam_design import evaluate_coupling_beams
from tbdy_next.engineering.equivalent_storey_forces import (
    discover_equivalent_static_cases,
    evaluate_native_modal_base_shear_scaling,
    project_native_storey_forces,
)
from tbdy_next.engineering.model_audit_gate import (
    audit_tbdy_model_by_coefficients,
    audit_tbdy_model_preflight,
)
from tbdy_next.engineering.phase2_supplemental_binder import _build_diaphragm_transfer_inputs
from tbdy_next.etabs_source_gateway_windows import seal
from tbdy_next.model_profile import resolve_model_profile
from tbdy_next.phase2_capture import _resolve_live_modal_case_from_probe, build_profile_design_assignment
from tbdy_next.preflight_capture import (
    _bind_live_native_v08_scaling,
    _discover_seismic_static_cases,
    _parse_mass_source,
    _resolve_canonical_edb_path,
    capture_preflight_on_sap,
)
from tbdy_next.project_runner import _resolve_offline_preflight, run_project
from tbdy_next.wall_modal_capture import capture_wall_modes


class Stage17CrashAndGuardTests(unittest.TestCase):
    def test_coupling_beam_missing_selected_subfields_emits_hold_instead_of_crash(self) -> None:
        base_source, base_stages = _synthetic_wall_beam_fixture()
        for mutator in (
            lambda b: b["ends"]["I"].pop("engineer_selection"),
            lambda b: b.pop("engineer_stirrups"),
            lambda b: b.pop("engineer_shear_ve"),
            lambda b: b.pop("end_offsets_mm"),
        ):
            source = deepcopy(base_source)
            stages = deepcopy(base_stages)
            mutator(stages["beam_r10"]["beams"][0])
            res = evaluate_coupling_beams(source, stages)
            by_id = {r["member_id"]: r for r in res["beams"]}
            self.assertEqual(by_id["767"]["status"], "HOLD")
            self.assertEqual(by_id["767"]["reason"], "SELECTED_BEAM_DESIGN_OR_FORCES_UNAVAILABLE")

    def test_coupling_beam_nonpositive_clear_span_emits_hold_instead_of_zero_division(self) -> None:
        source, stages = Faz3BeamsCouplingG6Tests._with_c35(*_synthetic_wall_beam_fixture(length_m=1.0))
        b = stages["beam_r10"]["beams"][0]
        b["length_mm"] = 1000.0
        b["end_offsets_mm"] = {"I": 600.0, "J": 500.0}
        res = evaluate_coupling_beams(source, stages)
        by_id = {r["member_id"]: r for r in res["beams"]}
        self.assertEqual(by_id["767"]["status"], "HOLD")
        self.assertEqual(by_id["767"]["reason"], "NONPOSITIVE_PHYSICAL_CLEAR_SPAN")

    def test_beam_independent_design_guards_missing_point_and_stirrup_fields(self) -> None:
        source, stages = _synthetic_wall_beam_fixture()
        source["vs06_b1_geometry_source"]["table_reads"]["Point Object Connectivity"]["rows"] = [
            r for r in source["vs06_b1_geometry_source"]["table_reads"]["Point Object Connectivity"]["rows"]
            if r["UniqueName"] != "P3B"
        ]
        stages["beam_r10"]["beams"][0]["engineer_stirrups"].pop("fywd_mpa")
        res = evaluate_beam_independent_design(source, stages)
        by_id = {r["member_id"]: r for r in res["beams"]}
        self.assertEqual(by_id["767"]["uls_status"], "DEMAND_SCOPE_INCOMPLETE")
        self.assertIn("BEAM_STAGE_SELECTION_OR_IDENTITY_UNAVAILABLE", by_id["767"]["demand_coverage"]["issues"])

    def test_building_design_survives_partial_section_and_selected_fields(self) -> None:
        minimal_source = {
            "geometry_capture": {
                "tables": {
                    "COLUMN_CONNECTIVITY": {"status": "CAPTURED", "row_count": 1, "rows": [{"UniqueName": "C1"}]},
                    "BEAM_CONNECTIVITY": {"status": "CAPTURED", "row_count": 1, "rows": [{"UniqueName": "B1"}]},
                }
            },
            "vs06_b1_geometry_source": {
                "table_reads": {
                    "Area Assignments - Section Properties": {
                        "status": "CAPTURED",
                        "row_count": 1,
                        "rows": [{"UniqueName": "A1"}],
                    }
                }
            },
        }
        areas = _area_population(minimal_source)
        self.assertEqual(areas["wall"], 0)

        minimal_stages = {
            "beam_r10": {
                "beams": [
                    {
                        "member_id": "B1",
                        "selected_design": {
                            "status": "CONDITIONAL_DESIGN_CALCULATED",
                            "utilizations": {"shear": 0.75},
                        },
                    }
                ]
            },
        }
        dummy_bulk = {
            "assigned_face_checks_expected": 0, "native_assigned_faces": 0,
            "net_area_axial_faces": 0, "reference_web_shear_faces": 0,
            "reference_friction_faces": 0, "pier_storeys": 0,
            "directional_moments": 0, "physical_walls": 0, "scheduled_panels": 0,
        }
        dummy_basement = {
            "assigned_cuts_expected": 0, "assigned_cuts_evaluated": 0,
            "combined_membrane_checks": 0, "same_cage_plate_checks": 0,
            "independent_shell_body_reference_combinations": 0,
            "assigned_pressure_panel_combinations_expected": 0,
            "assigned_pressure_panel_combinations_evaluated": 0,
            "physical_panels": 0, "scheduled_panels": 0,
            "physical_pressure_ends_expected": 0, "physical_pressure_ends_checked": 0,
            "physical_pressure_ends_satisfied": 0, "initial_column_only_shortfalls": 0,
            "assigned_pressure_end_combinations_expected": 0,
            "assigned_pressure_end_combinations_evaluated": 0,
            "native_edge_combinations": 0,
            "balanced_interior_nodal_states": 0, "checked_interior_nodal_states": 0,
        }
        dummy_pier = {
            "batch": {"counts": dummy_bulk, "rows": []},
            "gravity_exceedances": 0, "expected_gravity": 0, "evaluated_gravity": 0, "source_reason": None,
            "expected_shear_bounds": 0, "evaluated_shear_bounds": 0, "satisfied_shear_bounds": 0,
            "expected_height_cuts": 0, "evaluated_height_cuts": 0, "evaluated_axial": 0, "axial_limit_exceedances": 0,
            "evaluated_height_shear": 0, "satisfied_height_shear": 0,
            "evaluated_pmm_boxes": 0, "satisfied_pmm_boxes": 0,
            "expected_joints": 0, "evaluated_joints": 0, "satisfied_joints": 0,
            "expected_detail_panels": 0, "evaluated_detail_panels": 0, "satisfied_detail_panels": 0,
            "expected_strong_wall": 0, "evaluated_strong_wall": 0, "satisfied_strong_wall": 0,
            "conditional_seismic_sections": 0, "conditional_piers": 0,
            "expected_seismic": 0, "evaluated_seismic_design": 0, "seismic_design_reason": None,
            "basement_coverage": dummy_basement,
        }
        with mock.patch("tbdy_next.engineering.building_design.frame_confinement", return_value={"columns": [], "beams": []}), \
             mock.patch("tbdy_next.engineering.building_design.wall_boundaries", return_value={"walls": []}), \
             mock.patch("tbdy_next.engineering.building_design.wall_sections", return_value=dummy_pier), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_beam_serviceability", return_value={"status": "HOLD"}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_beam_independent_design", return_value={
                 "beams": [], "serviceability_status": "SLS_DEFLECTION_AND_CRACK_WIDTH_COMBINATIONS_NOT_CAPTURED",
                 "uls_axial_flexure_torsion_status": "HOLD", "qualified_beam_count": 0, "beam_count": 0,
                 "native_force_vectors_checked": 0,
             }), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_coupling_beams", return_value={"evaluated_count": 0, "outcome": "HOLD"}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_c29_joint_detail", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.support_dispositions", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_mat_foundation", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.slab_thickness", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_slab_flexure", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_slab_serviceability", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_building_diaphragm_transfer", return_value={}), \
             mock.patch("tbdy_next.engineering.column_shear_audit.evaluate_rotated_column_shear_holds", return_value={}), \
             mock.patch("tbdy_next.engineering.frame_storey_design.wall_compression_scope", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_building_story_sway_index", return_value={}), \
             mock.patch("tbdy_next.engineering.building_design.evaluate_spectral_demand_policy", return_value={}):
            res = building_results(minimal_source, minimal_stages, {})
        self.assertEqual(res["governing_beam"]["member_id"], "B1")
        self.assertIsNone(res["governing_beam"]["full_ve_kn"])
        self.assertIsNone(res["governing_beam"]["resistance_kn"])
        self.assertEqual(res["columns"][0]["label"], "C1")


class ZeroLiteralV08DiscoveryAndBindingTests(unittest.TestCase):
    def test_discover_equivalent_static_cases_uses_profile_then_csi_fallback(self) -> None:
        defined = {"RSX", "RSY", "G", "Q", "EQ_ST_X", "EQ_ST_Y", "DRV_X"}
        self.assertEqual(
            discover_equivalent_static_cases(defined, ("RSX", "RSY")),
            (),
        )
        self.assertEqual(
            discover_equivalent_static_cases(
                defined,
                ("RSX", "RSY"),
                profile_static_cases=("EQ_ST_X", "EQ_ST_Y"),
            ),
            ("EQ_ST_X", "EQ_ST_Y"),
        )
        self.assertEqual(
            discover_equivalent_static_cases(
                defined,
                ("RSX", "RSY"),
                seismic_static_cases=("EQ_ST_X", "EQ_ST_Y"),
            ),
            ("EQ_ST_X", "EQ_ST_Y"),
        )

    def test_evaluate_native_modal_base_shear_scaling_uses_4_8_4_1_reference(self) -> None:
        gen, archive = _generation_and_archive()
        pkt = _equivalent_static_tables_packet(gen)
        pkt_payload = json.loads(json.dumps(pkt))
        # Ensure RSX/RSY map cleanly to EQX_ST/EQY_ST via seismic_static_cases
        pkt_payload["capture"]["table_reads"]["Load Case Definitions - Linear Static"] = {
            "table_key": "Load Case Definitions - Linear Static",
            "status": "CAPTURED",
            "row_count": 2,
            "rows": [
                {"Name": "EQX_ST", "LoadType": "Load", "LoadName": "QX", "LoadSF": "1"},
                {"Name": "EQY_ST", "LoadType": "Load", "LoadName": "QY", "LoadSF": "1"},
            ],
        }
        pkt_payload["capture"] = seal({k: v for k, v in pkt_payload["capture"].items() if k != "payload_sha256"})
        pkt_sealed = seal({k: v for k, v in pkt_payload.items() if k != "payload_sha256"})
        forces = project_native_storey_forces(
            pkt_sealed,
            spectrum_cases=("RSX", "RSY"),
            static_cases=("EQX_ST", "EQY_ST"),
        )
        res = evaluate_native_modal_base_shear_scaling(pkt_sealed, forces)
        self.assertIsNotNone(res)
        self.assertIn("4.8.4.1", res["code_ref"])
        self.assertEqual(res["evaluated_directions"], 2)

    def test_build_profile_design_assignment_reads_root_equivalent_static_cases(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_V1")
        basis_probe = {"table_reads": {"Load Case Definitions - Summary": {"rows": []}}}
        with mock.patch(
            "tbdy_next.phase2_capture.audit_model_analysis_setup",
            return_value={"combination_audit": {}},
        ), mock.patch(
            "tbdy_next.phase2_capture.design_assignments",
            return_value={
                "defaults": {
                    "upper": {
                        "ductile": ["DU1"],
                        "gravity": ["GR1"],
                    }
                }
            },
        ):
            _, ref_cases = build_profile_design_assignment(basis_probe, model_profile=prof, scope="upper")
        self.assertEqual(set(ref_cases), {"EX", "EY"})

    def test_csi_api_seismic_static_discovery_and_combo_clear_restore(self) -> None:
        class _StaticLinear:
            @staticmethod
            def GetLoads(name: str):
                mapping = {
                    "EX_ST": (1, ("Load",), ("QX",), (1.0,), 0),
                    "EY_ST": (1, ("Load",), ("QY",), (1.0,), 0),
                    "GRAV": (1, ("Load",), ("G",), (1.0,), 0),
                }
                return mapping.get(name, (0, (), (), (), 1))

        class _LoadCases:
            StaticLinear = _StaticLinear()

        class _Sap:
            LoadCases = _LoadCases()

        lp_rows = [
            {"Name": "QX", "Type": "Quake"},
            {"Name": "QY", "Type": "Seismic"},
            {"Name": "G", "Type": "Dead"},
        ]
        found = _discover_seismic_static_cases(
            _Sap(),
            ["RSX", "RSY", "EX_ST", "EY_ST", "GRAV"],
            lp_rows,
            case_statuses={"RSX": 4, "RSY": 4, "EX_ST": 4, "EY_ST": 4, "GRAV": 4},
        )
        self.assertEqual(found, ["EX_ST", "EY_ST"])

        # Verify _bind_live_native_v08_scaling clears combos before reading and restores after error
        class _DummyDb:
            def __init__(self) -> None:
                self.selected_cases = ("RSX",)
                self.selected_combos = ("COMB_1",)
                self.combo_history: list[tuple[str, ...]] = []

            def GetLoadCombinationsSelectedForDisplay(self):
                return (len(self.selected_combos), list(self.selected_combos), 0)

            def SetLoadCombinationsSelectedForDisplay(self, names):
                self.selected_combos = tuple(names)
                self.combo_history.append(tuple(names))
                return 0

        db = _DummyDb()
        sap = mock.MagicMock()
        sap.DatabaseTables = db
        diag: dict = {}

        def _fake_set_cases(_db, vals):
            _db.selected_cases = tuple(vals)

        def _fake_set_combos(_db, vals):
            _db.selected_combos = tuple(vals)
            _db.combo_history.append(tuple(vals))

        with mock.patch("tbdy_next.preflight_capture.selected_cases", side_effect=lambda d: d.selected_cases), \
             mock.patch("tbdy_next.preflight_capture.selected_combinations", side_effect=lambda d: d.selected_combos), \
             mock.patch("tbdy_next.preflight_capture.set_cases", side_effect=_fake_set_cases), \
             mock.patch("tbdy_next.preflight_capture.set_combinations", side_effect=_fake_set_combos), \
             mock.patch("tbdy_next.preflight_capture.read_table", side_effect=RuntimeError("BOOM")):
            res = _bind_live_native_v08_scaling(
                sap,
                ["RSX", "RSY", "EX_ST", "EY_ST"],
                [{"Name": "RSX", "LoadName": "U1"}, {"Name": "RSY", "LoadName": "U2"}],
                seismic_static_cases=found,
                diagnostics=diag,
            )
        self.assertIsNone(res)
        self.assertEqual(db.selected_combos, ("COMB_1",))
        self.assertIn((), db.combo_history)
        self.assertIn("BOOM", diag.get("error", ""))

    def test_resolve_canonical_edb_path_maps_dollar_et_to_existing_edb(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            et_file = root / "sample.$et"
            edb_file = root / "sample.EDB"
            et_file.write_text("export", encoding="utf-8")
            edb_file.write_bytes(b"edb-binary")
            resolved = _resolve_canonical_edb_path(str(et_file))
            self.assertEqual(Path(resolved), edb_file)

    def test_offline_preflight_binds_v08_from_equivalent_static_tables(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            gen, archive = _generation_and_archive()
            eq_pkt = _equivalent_static_tables_packet(gen)
            eq_path = root / "equivalent_static_tables.json"
            eq_path.write_text(json.dumps(eq_pkt), encoding="utf-8")
            snap = _office_generic_snapshot()
            snap["analysis_archive"] = archive
            snap["preflight_inputs"].pop("base_shear_scaling", None)
            snap["preflight_inputs"]["defined_seismic_static_cases"] = ["EQX_ST", "EQY_ST"]
            snap["preflight_inputs"]["load_pattern_definitions_present"] = True
            audit = _resolve_offline_preflight(
                snap,
                profile_id=None,
                scope="upper",
                occupancy_class="office",
                equivalent_static_path=eq_path,
            )
            self.assertIsNotNone(audit)
            self.assertEqual(audit["gate_decision"], "QUALIFIED_FOR_CALCULATION")
            self.assertNotIn("base_shear_scaling", snap["preflight_inputs"])

    def test_pure_rs_missing_static_ref_emits_hold_not_fail(self) -> None:
        snap = _office_generic_snapshot()
        snap["preflight_inputs"].pop("base_shear_scaling", None)
        snap["preflight_inputs"]["defined_seismic_static_cases"] = []
        audit = audit_tbdy_model_by_coefficients(snap)
        by_id = {c["id"]: c for c in audit["checks"]}
        v08 = by_id["spectrum_axis_and_scaling"]
        self.assertEqual(v08["status"], "HOLD")
        self.assertIn("EQUIVALENT_STATIC_REFERENCE_CASE_ABSENT", v08["reasons"])


class NormativePreflightAndBinderTests(unittest.TestCase):
    def test_weight_combination_accepts_g_plus_03q_and_flags_mass_source_mismatch(self) -> None:
        lp_rows = [{"Name": "G", "Type": "Dead", "SelfWtMult": "1"}, {"Name": "Q", "Type": "Live", "SelfWtMult": "0"}]
        ms_rows = [
            {"Name": "MSS1", "IsDefault": "Yes", "IncludeElemSelfMass": "Yes", "LoadPattern": "G", "Multiplier": "1"},
            {"Name": "MSS1", "IsDefault": "Yes", "IncludeElemSelfMass": "Yes", "LoadPattern": "Q", "Multiplier": "0.3"},
        ]
        good_combos = [
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "Q", "SF": "0.3"},
        ]
        parsed_ok = _parse_mass_source(ms_rows, ["G"], ["Q"], good_combos, load_pattern_rows=lp_rows)
        self.assertEqual(parsed_ok["weight_combo_mass_source_mismatches"], [])
        self.assertEqual(parsed_ok["weight_combinations"][0]["matches_mass_source"], True)

        bad_combos = [
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "G", "SF": "1"},
            {"Name": "SEIS_WT", "Type": "Linear Add", "LoadName": "Q", "SF": "0.6"},
        ]
        parsed_bad = _parse_mass_source(ms_rows, ["G"], ["Q"], bad_combos, load_pattern_rows=lp_rows)
        self.assertEqual(len(parsed_bad["weight_combo_mass_source_mismatches"]), 1)

    def test_response_spectrum_vs_linear_static_four_sign_audit(self) -> None:
        # Unsigned symmetric RS combos with both 1.0G+Q and 0.9G + X/Y directions must pass without 4-sign false positive
        rs_combos = [
            {"Name": "SX_1", "Type": "Linear Add", "LoadName": "G", "SF": "1.0"},
            {"Name": "SX_1", "Type": "Linear Add", "LoadName": "Q", "SF": "1.0"},
            {"Name": "SX_1", "Type": "Linear Add", "LoadName": "RSX", "SF": "1.0"},
            {"Name": "SX_1", "Type": "Linear Add", "LoadName": "RSY", "SF": "0.3"},
            {"Name": "SX_2", "Type": "Linear Add", "LoadName": "G", "SF": "0.9"},
            {"Name": "SX_2", "Type": "Linear Add", "LoadName": "RSX", "SF": "1.0"},
            {"Name": "SX_2", "Type": "Linear Add", "LoadName": "RSY", "SF": "0.3"},
            {"Name": "SY_1", "Type": "Linear Add", "LoadName": "G", "SF": "1.0"},
            {"Name": "SY_1", "Type": "Linear Add", "LoadName": "Q", "SF": "1.0"},
            {"Name": "SY_1", "Type": "Linear Add", "LoadName": "RSY", "SF": "1.0"},
            {"Name": "SY_1", "Type": "Linear Add", "LoadName": "RSX", "SF": "0.3"},
            {"Name": "SY_2", "Type": "Linear Add", "LoadName": "G", "SF": "0.9"},
            {"Name": "SY_2", "Type": "Linear Add", "LoadName": "RSY", "SF": "1.0"},
            {"Name": "SY_2", "Type": "Linear Add", "LoadName": "RSX", "SF": "0.3"},
        ]
        res_rs = audit_seismic_100_30_combinations(
            rs_combos,
            spectrum_x="RSX",
            spectrum_y="RSY",
            is_response_spectrum=True,
            require_both_directions=True,
            require_gravity_branches=True,
            require_four_signs=False,
            dead_patterns=("G",),
            live_patterns=("Q",),
        )
        self.assertEqual(res_rs["status"], "EXACT_100_30_VERIFIED")

        # Missing 0.9G branch must fail for RS combos
        res_rs_missing_grav = audit_seismic_100_30_combinations(
            [c for c in rs_combos if c["Name"] not in ("SX_2", "SY_2")],
            spectrum_x="RSX",
            spectrum_y="RSY",
            is_response_spectrum=True,
            require_both_directions=True,
            require_gravity_branches=True,
            require_four_signs=False,
            dead_patterns=("G",),
            live_patterns=("Q",),
        )
        self.assertNotEqual(res_rs_missing_grav["status"], "EXACT_100_30_VERIFIED")

        # Signed Linear Static without all 4 signs (++ +- -+ --) must fail when require_four_signs=True
        res_stat = audit_seismic_100_30_combinations(
            rs_combos,
            spectrum_x="RSX",
            spectrum_y="RSY",
            require_four_signs=True,
        )
        self.assertEqual(res_stat["status"], "INCOMPLETE_FOUR_SIGN_ENVELOPE")

    def test_zero_denominator_combo_rows_never_passes(self) -> None:
        snap_none = _valid_snapshot("ETEX_TBDY2018_V1")
        snap_none["preflight_inputs"].pop("combination_rows", None)
        audit_none = audit_tbdy_model_preflight(snap_none, profile=resolve_model_profile("ETEX_TBDY2018_V1"))
        cb_none = {c["id"]: c for c in audit_none["checks"]}["combination_book"]
        self.assertEqual(cb_none["status"], "HOLD")
        self.assertIn("NO_ORTHOGONAL_SEISMIC_COMBOS", cb_none["reasons"])

        snap_empty = _valid_snapshot("ETEX_TBDY2018_V1")
        snap_empty["preflight_inputs"]["combination_rows"] = []
        audit_empty = audit_tbdy_model_preflight(snap_empty, profile=resolve_model_profile("ETEX_TBDY2018_V1"))
        cb_empty = {c["id"]: c for c in audit_empty["checks"]}["combination_book"]
        self.assertEqual(cb_empty["status"], "FAIL")

    def test_critical_table_capture_error_causes_hold_not_pass(self) -> None:
        snap = _office_generic_snapshot()
        snap["preflight_inputs"]["table_capture_errors"] = {
            "Wall Object Connectivity": "ETABS_RET_CODE_1",
            "Point Object Connectivity": "ETABS_RET_CODE_1",
        }
        audit = audit_tbdy_model_by_coefficients(snap)
        by_id = {c["id"]: c for c in audit["checks"]}
        self.assertEqual(by_id["cracked_section_modifiers"]["status"], "HOLD")

    def test_unlocked_model_does_not_call_set_present_units(self) -> None:
        sap = mock.MagicMock()
        sap.GetModelFilename.return_value = ""
        sap.GetModelIsLocked.return_value = False
        sap.GetPresentUnits.return_value = 12
        sap.LoadPatterns.GetNameList.return_value = (2, ("G", "Q"), 0)
        sap.LoadPatterns.GetLoadType.side_effect = lambda name: (1 if name == "G" else 3, 0)
        sap.LoadPatterns.GetSelfWTMultiplier.side_effect = lambda name: (1.0 if name == "G" else 0.0, 0)
        sap.LoadCases.GetNameList.return_value = (3, ("Modal", "EX", "EY"), 0)
        sap.Analyze.GetCaseStatus.return_value = (0, (), (), 0)
        sap.DatabaseTables.GetAvailableTables.return_value = (0, (), 0)
        with mock.patch("tbdy_next.preflight_capture.read_table", return_value={"status": "CAPTURED", "rows": []}), \
             mock.patch("tbdy_next.preflight_capture.field_schema", return_value={"status": "OK", "units_by_field": {}}), \
             mock.patch("tbdy_next.preflight_capture._bind_live_native_v08_scaling", return_value=None):
            capture_preflight_on_sap(sap, prof=None, mode="coefficient")
        sap.SetPresentUnits.assert_not_called()

    def test_diaphragm_binder_never_fabricates_apple_vs_orange_or_fake_rebar(self) -> None:
        eq_tables = {
            "Section Cut Forces - Analysis": {
                "status": "CAPTURED",
                "rows": [
                    {"SectionCut": "SC_DIAPH_S2_D1", "OutputCase": "SX", "F1": "900.0", "F2": "100.0"},
                    {"SectionCut": "SC_STORY_S3", "OutputCase": "SX", "F1": "300.0", "F2": "50.0"},
                ],
            },
        }
        shell_tables = {
            "Diaphragm Definitions": {"status": "CAPTURED", "rows": [{"Name": "D1"}]},
            "Area Assignments - Diaphragms": {"status": "CAPTURED", "rows": [{"Story": "S2", "Diaphragm": "D1"}]},
        }
        parent = {
            "case_roles": {
                "live_load_pattern": "Q",
                "spectrum_case_x": "SX",
                "spectrum_case_y": "SY",
                "gravity_service_combination": "GS",
                "gravity_ultimate_combination": "GU",
            },
        }
        res = _build_diaphragm_transfer_inputs(
            parent_payload=parent,
            shell_tables=shell_tables,
            eq_tables=eq_tables,
            slab_props={},
            fyd_mpa=365.2,
            d_overstrength=2.5,
        )
        iface = res["interfaces"]["S2:D1"]
        self.assertEqual(iface["status"], "HOLD")
        self.assertEqual(iface["reason"], "DIAPHRAGM_COMPATIBLE_PIER_CUTS_OR_COLLECTOR_REBAR_MISSING")


class TwoStageLiveModalResolutionTests(unittest.TestCase):
    def test_auto_resolve_live_modal_case_from_spectrum_modal_case(self) -> None:
        probe = {
            "table_reads": {
                "Load Case Definitions - Response Spectrum": {
                    "rows": [
                        {"Name": "RS_UP_X", "LoadName": "U1", "ModalCase": "Modal_Upper"},
                        {"Name": "RS_UP_Y", "LoadName": "U2", "ModalCase": "Modal_Upper"},
                    ]
                }
            }
        }
        self.assertEqual(_resolve_live_modal_case_from_probe(probe, scope="upper"), "Modal_Upper")

    def test_wall_modal_capture_supports_zero_and_multi_modal_cases(self) -> None:
        parent_empty = {
            "column_axial": {"demand_support": {"force_source": {"expected_modal_modes": {}}}}
        }
        res_empty = capture_wall_modes(mock.MagicMock(), parent_empty, "a" * 64)
        self.assertEqual(res_empty["status"], "SCOPED_SKIP_NO_MODAL_CASE")

        # Multi-modal capture loops cleanly over both modal cases
        parent_multi = {
            "modal_case": "Modal_Upper",
            "column_axial": {
                "demand_support": {
                    "force_source": {
                        "expected_modal_modes": {"Modal_Lower": [1, 2], "Modal_Upper": [1, 2]},
                        "output_selection_during": {"cases": {}},
                    }
                }
            },
            "vs04_basis_probe": {
                "table_reads": {
                    "Load Case Definitions - Response Spectrum": {"rows": []},
                    "Load Pattern Definitions": {"rows": []},
                    "Load Case Definitions - Linear Static": {"rows": []},
                }
            },
        }
        sap = mock.MagicMock()
        sap.LoadCases.GetNameList.return_value = (2, ("Modal_Lower", "Modal_Upper"), 0)
        sap.RespCombo.GetNameList.return_value = (1, ("COMB_1",), 0)
        sap.Results.Setup.GetOptionModeShape.return_value = (1, 1, False, 0)
        sap.Results.Setup.DeselectAllCasesAndCombosForOutput.return_value = 0
        sap.Results.Setup.SetCaseSelectedForOutput.return_value = 0
        sap.Results.Setup.SetOptionModeShape.return_value = 0
        with mock.patch("tbdy_next.wall_modal_capture.wall_cut_plan", return_value=({}, {})), \
             mock.patch("tbdy_next.wall_modal_capture.get_results_setup_state", return_value={"cases": {}, "combos": {}}), \
             mock.patch("tbdy_next.wall_modal_capture.restore_results_setup_state", return_value=None), \
             mock.patch("tbdy_next.wall_modal_capture._modal_tables", return_value={"Story Forces": {}}):
            # Side-effect so during-check matches selected=[modal] dynamically
            call_selected = {"val": []}
            mode_opt = {"val": (1, 1, False)}

            def _sel_case(name, flag):
                if flag:
                    call_selected["val"] = [name]
                return 0

            def _desel():
                call_selected["val"] = []
                return 0

            def _set_mode_opt(lo, hi, all_modes):
                mode_opt["val"] = (lo, hi, bool(all_modes))
                return 0

            def _get_mode_opt(_lo, _hi, _all):
                return (*mode_opt["val"], 0)

            def _get_state(*_a, **_kw):
                return {"cases": {c: True for c in call_selected["val"]}, "combos": {}}

            sap.Results.Setup.DeselectAllCasesAndCombosForOutput.side_effect = _desel
            sap.Results.Setup.SetCaseSelectedForOutput.side_effect = _sel_case
            sap.Results.Setup.SetOptionModeShape.side_effect = _set_mode_opt
            sap.Results.Setup.GetOptionModeShape.side_effect = _get_mode_opt
            with mock.patch("tbdy_next.wall_modal_capture.get_results_setup_state", side_effect=_get_state):
                res_multi = capture_wall_modes(sap, parent_multi, "a" * 64)
        self.assertEqual(res_multi["modal_case"], "Modal_Upper")
        self.assertEqual(set(res_multi["by_modal_case"]), {"Modal_Lower", "Modal_Upper"})

    def test_cli_run_live_suite_auto_resolves_modal_case_when_omitted(self) -> None:
        with TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            with mock.patch("tbdy_next.live_etabs._with_etabs", return_value="Modal_Auto"), \
                 mock.patch("tbdy_next.live_etabs.read_quick_suite_from_running_etabs", return_value={"payload_sha256": "a" * 64}) as m_quick, \
                 mock.patch("tbdy_next.engineering.pipeline.EnginePipelineRunner") as m_runner, \
                 mock.patch("tbdy_next.reporting.build_complete_report", return_value={"summary": {}}), \
                 mock.patch("tbdy_next.reporting.build_printable_html", return_value="<html/>"), \
                 mock.patch("tbdy_next.engineer_summary_report.build_engineer_summary", return_value={"checks": []}):
                m_runner.return_value.run.return_value = {"status": "OK"}
                rc = cli.main(["run-live-suite", "--etabs-pid", "1234", "--profile", "auto", "--out", str(out_dir)])
        self.assertEqual(rc, 0)
        self.assertEqual(m_quick.call_args.args[0], "Modal_Auto")
        self.assertEqual(m_runner.return_value.run.call_args.kwargs["case"], "Modal_Auto")


if __name__ == "__main__":
    unittest.main()
