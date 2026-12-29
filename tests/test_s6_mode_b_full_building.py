"""Unit tests for Task 1: Mode B full-building capture, wall fallback & ETABS 23.2 restore."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import TestCase, mock

from tbdy_next.engineering.pier_seismic_shear import wall_load_scope
from tbdy_next.engineering.wall_section import wall_sections
from tbdy_next.model_profile import resolve_model_profile

from tbdy_next import phase2_capture as _cap


class ModeBFullBuildingTests(TestCase):
    def test_profile_design_assignment_mode_a_returns_default(self) -> None:
        prof = resolve_model_profile("YENI_TEMPLATE_V1")
        assignment, ref_cases = _cap.build_profile_design_assignment({}, model_profile=prof)
        self.assertEqual(assignment, _cap.DEFAULT_DESIGN_ASSIGNMENT)
        self.assertEqual(ref_cases, _cap.DEFAULT_REFERENCE_STATIC_CASES)
        assignment_all, ref_all = _cap.build_profile_design_assignment(
            {}, model_profile=prof, scope="all"
        )
        self.assertEqual(assignment_all, _cap.DEFAULT_DESIGN_ASSIGNMENT)
        self.assertEqual(ref_all, _cap.DEFAULT_REFERENCE_STATIC_CASES)
        with self.assertRaisesRegex(ValueError, "PROFILE_DESIGN_GROUPS_INCOMPLETE"):
            _cap.build_profile_design_assignment({}, model_profile=prof, scope="lower")

    def test_profile_design_assignment_mode_b_maps_ductile_upper(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")
        fake_setup = {"definition_coverage_known": True, "typed_graph_source_sha256": "a" * 64}
        fake_assigned = {
            "defaults": {
                "upper": {
                    "ductile_upper": ["EU2", "EU1", "EUH1"],
                    "gravity": ["DSG5. G+1.2Q+1.2T", "DSG2. 1.4G+1.6Q"],
                }
            }
        }
        with (
            mock.patch.object(_cap, "audit_model_analysis_setup", return_value=fake_setup),
            mock.patch.object(_cap, "design_assignments", return_value=fake_assigned),
        ):
            assignment, ref_cases = _cap.build_profile_design_assignment({}, model_profile=prof)
        self.assertEqual(assignment["profile"], "ETEX_TBDY2018_V1")
        self.assertEqual(assignment["scope"], "upper")
        self.assertEqual(assignment["groups"]["ductile"], ["EU1", "EU2", "EUH1"])
        self.assertEqual(assignment["groups"]["gravity"], ["DSG2. 1.4G+1.6Q", "DSG5. G+1.2Q+1.2T"])
        self.assertEqual(ref_cases, ())

    def test_profile_design_assignment_mode_b_incomplete_fails_closed(self) -> None:
        prof = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")
        with (
            mock.patch.object(_cap, "audit_model_analysis_setup", return_value={}),
            mock.patch.object(_cap, "design_assignments", return_value={"defaults": {"upper": {"gravity": ["G"]}}}),
        ):
            with self.assertRaisesRegex(ValueError, "PROFILE_DESIGN_GROUPS_INCOMPLETE"):
                _cap.build_profile_design_assignment({}, model_profile=prof)

    def test_build_column_axial_request_omits_empty_reference_static_cases(self) -> None:
        probe = {
            "table_reads": {
                "Load Case Definitions - Summary": {"rows": [{"Name": "Modal"}]},
            }
        }
        setup = {
            "definition_coverage_known": True,
            "typed_graph_source_sha256": "b" * 64,
            "defined_combination_names": ["DSG2", "EU1"],
        }
        assignment = {
            "profile": "ETEX_TBDY2018_V1",
            "scope": "upper",
            "groups": {"ductile": ["EU1"], "gravity": ["DSG2"]},
        }
        with mock.patch.object(_cap, "audit_model_analysis_setup", return_value=setup):
            req = _cap.build_column_axial_request(
                "B-BLOK_E226_R1.EDB",
                probe,
                design_assignment=assignment,
                reference_static_cases=(),
            )
        self.assertNotIn("reference_static_cases", req)
        self.assertEqual(req["combinations"], ["DSG2", "EU1"])

    def test_wall_load_scope_mode_b_fallback_and_keys(self) -> None:
        cases = {
            "G": {"type": "Linear Static"},
            "Q": {"type": "Linear Static"},
            "SPECX_UST": {"type": "Response Spectrum"},
        }
        graph = {
            "DSG2": {
                "operator_etabs": "Linear Add",
                "rows": [{"ref_type": "CASE", "ref": "G", "factor": "1.4"}, {"ref_type": "CASE", "ref": "Q", "factor": "1.6"}],
            },
            "EU1": {
                "operator_etabs": "Linear Add",
                "rows": [{"ref_type": "CASE", "ref": "G", "factor": "1.0"}, {"ref_type": "CASE", "ref": "SPECX_UST", "factor": "1.0"}],
            },
        }
        source = {
            "combo_book_profile": "ETEX_TBDY2018_V1",
            "vs04_basis_probe": {"table_reads": {}},
        }
        fake_assigned = {
            "defaults": {
                "upper": {
                    "gravity": ["DSG2"],
                    "ductile_upper": ["EU1"],
                }
            }
        }
        with (
            mock.patch("tbdy_next.engineering.pier_seismic_shear.wall_strength_assignments", return_value=[]),
            mock.patch("tbdy_next.engineering.analysis_setup.audit_model_analysis_setup", return_value={}),
            mock.patch("tbdy_next.engineering.design_assignments.design_assignments", return_value=fake_assigned),
            mock.patch("tbdy_next.engineering.pier_seismic_shear.native_graph", return_value=({}, cases, graph)),
            mock.patch("tbdy_next.engineering.pier_seismic_shear._model_controls", side_effect=KeyError("TSC-2018")),
        ):
            scope = wall_load_scope(source)
        self.assertEqual(set(scope.keys()), {"native_static", "native_seismic", "other", "controls"})
        self.assertEqual(list(scope["native_static"].keys()), ["DSG2"])
        self.assertEqual(list(scope["native_seismic"].keys()), ["EU1"])
        self.assertEqual(scope["controls"], {})

    def test_wall_load_scope_mode_a_skips_profile_fallback(self) -> None:
        cases = {"G": {"type": "Linear Static"}}
        graph = {"Grav_Ult": {"operator_etabs": "Linear Add", "rows": [{"ref_type": "CASE", "ref": "G", "factor": "1.4"}]}}
        with (
            mock.patch("tbdy_next.engineering.pier_seismic_shear.wall_strength_assignments", return_value=["Grav_Ult"]),
            mock.patch("tbdy_next.engineering.design_assignments.design_assignments") as da_mock,
            mock.patch("tbdy_next.engineering.pier_seismic_shear.native_graph", return_value=({}, cases, graph)),
            mock.patch("tbdy_next.engineering.pier_seismic_shear._model_controls", return_value={}),
        ):
            scope = wall_load_scope({"combo_book_profile": "ETEX_TBDY2018_V1"})
        da_mock.assert_not_called()
        self.assertEqual(list(scope["native_static"].keys()), ["Grav_Ult"])

    def test_wall_sections_resolves_mode_b_wall_families(self) -> None:
        stages = {
            "analysis_setup_reconciliation": {
                "assigned_design_families": {
                    "project_role_catalog": {
                        "available_groups": {
                            "wall_solid_upper": ["EUD5", "EUD6"],
                            "wall_coupled_upper": ["EUD9", "EUD5"],
                        }
                    }
                }
            }
        }
        result = wall_sections({}, stages, {"piers": [], "walls": []})
        self.assertEqual(result["wall_seismic_combinations"], ["EUD5", "EUD6", "EUD9"])

    def test_capture_assigned_pier_forces_excludes_empty_auto_and_tolerates_reorder(self) -> None:
        import tempfile
        from hashlib import sha256
        from tbdy_next import etabs_source_gateway_windows as gw

        with tempfile.TemporaryDirectory() as tmp:
            edb = Path(tmp) / "B-BLOK_E226_R1.EDB"
            edb.write_bytes(b"fake-edb")
            file_sha = sha256(b"fake-edb").hexdigest()

            state = {"selected": ["EU1", "DSG2"]}

            class FakeRespCombo:
                @staticmethod
                def GetNameList(_n, _names):
                    return [3, ["DSG2", "EU1", "DWalS1"], 0]

            class FakeSap:
                RespCombo = FakeRespCombo()
                DatabaseTables = object()

                @staticmethod
                def GetModelIsLocked():
                    return True

                @staticmethod
                def GetPresentUnits():
                    return 6

            def fake_set(_db, names):
                if set(names) == {"DSG2", "EU1"} and len(names) == 2:
                    # Simulate ETABS 23.2 returning reordered list on restore
                    state["selected"] = ["EU1", "DSG2"]
                else:
                    state["selected"] = list(names)

            parent = {
                "capture_metadata": {"model_filename": str(edb)},
                "column_axial": {
                    "force_source": {
                        "rowsets": {
                            "1": {
                                "pRetVal": 0,
                                "NumberResults": 1,
                                "Obj": ["1"],
                                "ObjSta": [0.0],
                                "Elm": ["1"],
                                "ElmSta": [0.0],
                                "LoadCase": ["DSG2"],
                                "StepType": ["Single Value"],
                                "StepNum": [0.0],
                                "P": [-10.0],
                                "V2": [0.0],
                                "V3": [0.0],
                                "T": [0.0],
                                "M2": [0.0],
                                "M3": [0.0],
                            }
                        }
                    }
                },
                "vs04_basis_probe": {"table_reads": {}},
            }
            fake_control = {
                "errors": {},
                "rowsets": parent["column_axial"]["force_source"]["rowsets"],
            }
            fake_receipt = {
                "status": "CAPTURED",
                "table_reads": {
                    "Pier Forces": {"rows": []},
                    "Pier Section Properties": {"rows": []},
                    "Area Assignments - Pier Labels": {"rows": []},
                },
            }
            with (
                mock.patch.object(gw, "model_file", return_value=str(edb)),
                mock.patch("tbdy_next.live_etabs._prepare_etabs_session", return_value=(str(edb), {}, {})),
                mock.patch("tbdy_next.live_etabs._verify_connection"),
                mock.patch("tbdy_next.frame_force_capture.capture_frame_forces", return_value=fake_control),
                mock.patch("tbdy_next.vs05_d4_source_authority._case_summary", return_value={}),
                mock.patch(
                    "tbdy_next.vs05_d4_source_authority._combo_source",
                    return_value={"empty_auto_combinations": ["DWalS1"]},
                ),
                mock.patch.object(gw, "selected_combinations", side_effect=lambda _db: list(state["selected"])),
                mock.patch.object(gw, "set_combinations", side_effect=fake_set),
                mock.patch.object(gw, "capture", return_value=fake_receipt),
            ):
                out = gw.capture_assigned_pier_forces(FakeSap(), 123, parent, "0" * 64, wall_modes=False)
            self.assertEqual(out["model_sha256"], file_sha)
            self.assertEqual(out["combinations"], ["DSG2", "EU1"])
            self.assertEqual(out["excluded_empty_auto_combinations"], ["DWalS1"])

    def test_capture_assigned_pier_forces_fails_on_missing_non_empty_combo(self) -> None:
        import tempfile
        from tbdy_next import etabs_source_gateway_windows as gw

        with tempfile.TemporaryDirectory() as tmp:
            edb = Path(tmp) / "B-BLOK_E226_R1.EDB"
            edb.write_bytes(b"fake-edb")
            state = {"selected": ["DSG2"]}

            class FakeRespCombo:
                @staticmethod
                def GetNameList(_n, _names):
                    return [3, ["DSG2", "EU1", "DWalS1"], 0]

            class FakeSap:
                RespCombo = FakeRespCombo()
                DatabaseTables = object()

                @staticmethod
                def GetModelIsLocked():
                    return True

                @staticmethod
                def GetPresentUnits():
                    return 6

            rowset = {
                "pRetVal": 0,
                "NumberResults": 1,
                "Obj": ["1"],
                "ObjSta": [0.0],
                "Elm": ["1"],
                "ElmSta": [0.0],
                "LoadCase": ["DSG2"],
                "StepType": ["Single Value"],
                "StepNum": [0.0],
                "P": [-10.0],
                "V2": [0.0],
                "V3": [0.0],
                "T": [0.0],
                "M2": [0.0],
                "M3": [0.0],
            }
            parent = {
                "capture_metadata": {"model_filename": str(edb)},
                "column_axial": {"force_source": {"rowsets": {"1": rowset}}},
                "vs04_basis_probe": {"table_reads": {}},
            }
            with (
                mock.patch.object(gw, "model_file", return_value=str(edb)),
                mock.patch("tbdy_next.live_etabs._prepare_etabs_session", return_value=(str(edb), {}, {})),
                mock.patch("tbdy_next.live_etabs._verify_connection"),
                mock.patch("tbdy_next.frame_force_capture.capture_frame_forces", return_value={"errors": {}, "rowsets": {"1": rowset}}),
                mock.patch("tbdy_next.vs05_d4_source_authority._case_summary", return_value={}),
                mock.patch(
                    "tbdy_next.vs05_d4_source_authority._combo_source",
                    return_value={"empty_auto_combinations": ["DWalS1"]},
                ),
                mock.patch.object(gw, "selected_combinations", side_effect=lambda _db: list(state["selected"])),
                mock.patch.object(gw, "set_combinations", side_effect=lambda _db, _n: None),
            ):
                with self.assertRaisesRegex(gw.SourceError, "PIER_COMBINATIONS_NOT_SELECTED"):
                    gw.capture_assigned_pier_forces(FakeSap(), 123, parent, "0" * 64, wall_modes=False)

