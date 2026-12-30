"""End-to-end tests for Phase 2 supplemental SLS/shell binder and production owners."""
from __future__ import annotations

import base64
import copy
import unittest
import zlib

from tbdy_next.engineering.floor_openings import reviewed_floor_plan
from tbdy_next.engineering.floor_projections import floor_projections
from tbdy_next.engineering.phase2_supplemental_binder import (
    FLOOR_OPENING_PLAN_SCHEMA,
    SCHEMA,
    bind_phase2_sls_shell_inputs,
    build_phase2_floor_opening_plan,
)
from tbdy_next.engineering.serviceability_checks import (
    evaluate_beam_serviceability,
    evaluate_slab_serviceability,
)
from tbdy_next.engineering.slab_flexure import evaluate_slab_flexure
from tbdy_next.engineering.supplemental_sources import normalize_supplemental_inputs
from tbdy_next.etabs_source_gateway_windows import SourceError, seal, verify


def _make_parent_payload():
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {
                    "status": "CAPTURED",
                    "row_count": 6,
                    "rows": [
                        {"UniqueName": "1", "X": "0.0", "Y": "0.0", "Z": "4.5"},
                        {"UniqueName": "2", "X": "4.0", "Y": "0.0", "Z": "4.5"},
                        {"UniqueName": "3", "X": "4.0", "Y": "5.0", "Z": "4.5"},
                        {"UniqueName": "4", "X": "0.0", "Y": "5.0", "Z": "4.5"},
                        {"UniqueName": "10", "X": "0.0", "Y": "0.0", "Z": "4.5"},
                        {"UniqueName": "11", "X": "6.0", "Y": "0.0", "Z": "4.5"},
                    ],
                },
                "Area Assignments - Section Properties": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "33", "Story": "+4.50", "Label": "F1", "PropType": "Slab", "SectProp": "Slab_d=15"},
                        {"UniqueName": "99", "Story": "Base", "Label": "M1", "PropType": "Slab", "SectProp": "Foundation_60cm"},
                    ],
                },
            }
        },
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "10", "Story": "+4.50", "BeamBay": "B1", "UniquePtI": "10", "UniquePtJ": "11"},
                        {"UniqueName": "415", "Story": "+4.50", "BeamBay": "B2", "UniquePtI": "10", "UniquePtJ": "11"},
                    ],
                },
                "FRAME_ASSIGNMENTS": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "10", "AnalysisSect": "B30x60"},
                        {"UniqueName": "415", "AnalysisSect": "B30x60"},
                    ],
                },
                "RECTANGULAR_SECTIONS": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"Name": "B30x60", "t2": "0.3", "t3": "0.6"}],
                },
            }
        },
    }


def _make_beam_capture(parent_sha: str, model_sha: str):
    return seal(
        {
            "schema": "tbdy.next.phase2-beam-sls-forces.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "force_source": {
                "errors": {"415": "BankError: FORCE_STATION_NEGATIVE_OR_FULL_KEY_DUPLICATE"},
                "rowsets": {
                    "10": {
                        "NumberResults": 4,
                        "LoadCase": ["LC_DL", "LC_SDL", "LC_LL", "Grav_Service"],
                        "ObjSta": [3.0, 3.0, 3.0, 3.0],
                        "M3": [40.0, 15.0, 20.0, 75.0],
                    }
                },
            },
        }
    )


def _make_shell_capture(parent_sha: str, model_sha: str):
    slab_props = {
        "status": "CAPTURED",
        "row_count": 2,
        "rows": [
            {"Name": "Slab_d=15", "PropType": "Slab", "Thickness": "0.15", "Material": "C35/45"},
            {"Name": "Foundation_60cm", "PropType": "Mat", "Thickness": "0.6", "Material": "Mat"},
        ],
    }
    shell_rows = []
    for case, m11, m22, m12 in (
        ("Grav_Ult", -14.0, -10.0, 2.0),
        ("Grav_Service", -9.5, -7.0, 1.2),
        ("LC_DL", -5.0, -3.5, 0.5),
        ("LC_SDL", -2.0, -1.5, 0.2),
        ("LC_LL", -2.5, -2.0, 0.5),
    ):
        for uid in ("33", "99"):
            shell_rows.append(
                {
                    "UniqueName": uid,
                    "ShellElm": f"{uid}-1",
                    "Joint": "1",
                    "OutputCase": case,
                    "M11": str(m11),
                    "M22": str(m22),
                    "M12": str(m12),
                }
            )
    return seal(
        {
            "schema": "tbdy.next.phase2-shell-diaphragm-raft.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "tables": {
                "table_reads": {
                    "Slab Property Definitions": slab_props,
                    "Floor Object Connectivity": {
                        "status": "CAPTURED",
                        "row_count": 2,
                        "rows": [
                            {"UniqueName": "33", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"},
                            {"UniqueName": "99", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"},
                        ],
                    },
                    "Element Forces - Area Shells": {
                        "status": "CAPTURED",
                        "row_count": len(shell_rows),
                        "rows": shell_rows,
                    },
                }
            },
        }
    )


class Phase2SupplementalBinderTests(unittest.TestCase):
    def setUp(self):
        self.parent_sha = "a" * 64
        self.model_sha = "b" * 64
        self.parent_payload = _make_parent_payload()
        self.beam_capture = _make_beam_capture(self.parent_sha, self.model_sha)
        self.shell_capture = _make_shell_capture(self.parent_sha, self.model_sha)

    def test_binds_slabs_and_beams_into_existing_production_owners(self):
        packet = bind_phase2_sls_shell_inputs(
            self.parent_payload,
            self.parent_sha,
            self.beam_capture,
            self.shell_capture,
        )
        self.assertEqual(packet["schema"], SCHEMA)
        verify(packet)

        normalized = normalize_supplemental_inputs(
            {"phase2_sls_shell_inputs": packet},
            input_sha=self.parent_sha,
            source=self.parent_payload,
        )
        self.assertIn("sls-shell-source", normalized)

        source = {
            **self.parent_payload,
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Slab Property Definitions": packet["slab_property_definitions"],
                    }
                }
            },
            "slab_flexure_inputs": packet["slab_flexure_inputs"],
            "slab_serviceability_inputs": packet["slab_serviceability_inputs"],
            "beam_serviceability_inputs": packet["beam_serviceability_inputs"],
        }

        flex = evaluate_slab_flexure(source)
        self.assertEqual(flex["expected"], 1)
        self.assertEqual(flex["evaluated"], 1)

        slab_sls = evaluate_slab_serviceability(source)
        self.assertEqual(slab_sls["expected"], 1)
        self.assertEqual(slab_sls["evaluated_deflection"], 1)
        self.assertEqual(slab_sls["evaluated_crack"], 1)

        beam_sls = evaluate_beam_serviceability(source)
        self.assertEqual(beam_sls["expected"], 2)
        self.assertEqual(beam_sls["evaluated_deflection"], 1)
        self.assertEqual(beam_sls["evaluated_crack"], 1)
        row_415 = next(r for r in beam_sls["rows"] if r["uid"] == "415")
        self.assertEqual(row_415["status"], "Missing input")

    def test_continuous_signed_moments_and_design_rebar_reduce_deflection(self):
        cont_beam_cap = seal(
            {
                "schema": "tbdy.next.phase2-beam-sls-forces.v1",
                "parent_input_sha256": self.parent_sha,
                "model_sha256": self.model_sha,
                "force_source": {
                    "errors": {},
                    "rowsets": {
                        "10": {
                            "NumberResults": 12,
                            "LoadCase": [
                                "LC_DL", "LC_DL", "LC_DL",
                                "LC_SDL", "LC_SDL", "LC_SDL",
                                "LC_LL", "LC_LL", "LC_LL",
                                "Grav_Service", "Grav_Service", "Grav_Service",
                            ],
                            "ObjSta": [0.0, 3.0, 6.0] * 4,
                            "M3": [
                                -45.0, 22.5, -45.0,
                                -15.0, 7.5, -15.0,
                                -20.0, 10.0, -20.0,
                                -80.0, 40.0, -80.0,
                            ],
                        }
                    },
                },
            }
        )
        pkt_fb = bind_phase2_sls_shell_inputs(
            self.parent_payload, self.parent_sha, self.beam_capture, self.shell_capture
        )
        self.assertEqual(pkt_fb["beam_serviceability_inputs"]["beams"]["10"]["deflection_method"], "SIMPLY_SUPPORTED_FALLBACK")
        self.assertEqual(pkt_fb["beam_serviceability_inputs"]["beams"]["10"]["reinforcement_role"], "CANDIDATE_SLS_ESTIMATE")

        pkt_cont = bind_phase2_sls_shell_inputs(
            self.parent_payload,
            self.parent_sha,
            cont_beam_cap,
            self.shell_capture,
            beam_rebar_map={"10": {"as_mm2": 1200.0, "as_prime_mm2": 600.0, "crack_bar_count": 6}},
            slab_rebar_map={"33": {"phi_mm": 12.0, "s_mm": 150.0, "rho_prime": 0.005}},
            partition_condition="floor_no_partition",
            environment_class="indoor_normal",
        )
        b10 = pkt_cont["beam_serviceability_inputs"]["beams"]["10"]
        self.assertEqual(b10["deflection_method"], "SIGNED_END_MIDSPAN_MOMENT_AREA")
        self.assertEqual(b10["reinforcement_role"], "DESIGN_REBAR")
        self.assertGreater(b10["rho_prime"], 0.0)
        self.assertEqual(b10["partition_condition"], "floor_no_partition")
        self.assertEqual(b10["environment_class"], "indoor_normal")
        s33 = pkt_cont["slab_serviceability_inputs"]["panels"]["33"]
        self.assertEqual(s33["rebar_basis"], "DESIGN_SLAB_MESH")
        self.assertLess(s33["lambda_delta_ig_mm"], 2.0 * s33["delta_ig_mm"])

        def _eval(pkt):
            src = {
                **self.parent_payload,
                "column_axial": {"r10_source": {"table_reads": {"Slab Property Definitions": pkt["slab_property_definitions"]}}},
                "beam_serviceability_inputs": pkt["beam_serviceability_inputs"],
            }
            return next(r for r in evaluate_beam_serviceability(src)["rows"] if r["uid"] == "10")

        r_fb = _eval(pkt_fb)
        r_cont = _eval(pkt_cont)
        self.assertEqual(r_cont["deflection_method"], "SIGNED_END_MIDSPAN_MOMENT_AREA")
        self.assertAlmostEqual(r_cont["total_limit_mm"], 6000.0 / 240.0, places=8)
        self.assertLess(r_cont["delta_total_mm"], r_fb["delta_total_mm"])

    def test_rejects_mismatched_parent_or_model_sha(self):
        bad_parent = _make_beam_capture("c" * 64, self.model_sha)
        with self.assertRaises(SourceError) as ctx:
            bind_phase2_sls_shell_inputs(
                self.parent_payload, self.parent_sha, bad_parent, self.shell_capture
            )
        self.assertIn("SUPPLEMENTAL_PARENT_SHA256_MISMATCH", str(ctx.exception))

        bad_model = _make_shell_capture(self.parent_sha, "d" * 64)
        with self.assertRaises(SourceError) as ctx2:
            bind_phase2_sls_shell_inputs(
                self.parent_payload, self.parent_sha, self.beam_capture, bad_model
            )
        self.assertIn("SUPPLEMENTAL_MODEL_SHA256_MISMATCH", str(ctx2.exception))

        packet = bind_phase2_sls_shell_inputs(
            self.parent_payload, self.parent_sha, self.beam_capture, self.shell_capture
        )
        tampered = copy.deepcopy(packet)
        tampered["summary"]["beam_serviceability_beam_count"] = 999
        with self.assertRaises(SourceError):
            verify(tampered)

    def test_binds_diaphragm_transfer_when_seismic_section_cuts_captured(self):
        from tbdy_next.diaphragm_linkage import evaluate_building_diaphragm_transfer

        # Fail-closed when no seismic section cuts provided
        no_eq = bind_phase2_sls_shell_inputs(
            self.parent_payload, self.parent_sha, self.beam_capture, self.shell_capture
        )
        self.assertIsNone(no_eq["diaphragm_transfer_inputs"])

        parent_with_diaph = copy.deepcopy(self.parent_payload)
        diaph_tables = {
            "Diaphragm Definitions": {
                "status": "CAPTURED",
                "row_count": 2,
                "rows": [
                    {"Name": "D1", "Rigidity": "Rigid"},
                    {"Name": "D2", "Rigidity": "Rigid"},
                ],
            },
            "Area Assignments - Diaphragms": {
                "status": "CAPTURED",
                "row_count": 2,
                "rows": [
                    {"Story": "+0.00", "UniqueName": "A1", "Diaphragm": "D1"},
                    {"Story": "+4.50", "UniqueName": "A2", "Diaphragm": "D2"},
                ],
            },
            "Joint Assignments - Diaphragms": {
                "status": "CAPTURED",
                "row_count": 2,
                "rows": [
                    {"Story": "+0.00", "UniqueName": "J1", "Diaphragm": "D1"},
                    {"Story": "+4.50", "UniqueName": "J2", "Diaphragm": "D2"},
                ],
            },
        }
        parent_with_diaph["vs04_diaphragm_probe"] = {"diaphragm_tables": diaph_tables}

        # Apple-vs-orange SC_DIAPH vs SC_STORY without compatible cuts & declared rebar -> fail-closed HOLD (never fabricated)
        eq_cap_apple = seal(
            {
                "capture": {
                    "table_reads": {
                        "Section Cut Forces - Analysis": {
                            "status": "CAPTURED",
                            "row_count": 4,
                            "rows": [
                                {"SectionCut": "SC_DIAPH_+0.00_D1", "OutputCase": "RSX", "F1": "13922.0", "F2": "100.0"},
                                {"SectionCut": "SC_STORY_+0.00", "OutputCase": "RSX", "F1": "13922.0", "F2": "100.0"},
                                {"SectionCut": "SC_DIAPH_+4.50_D2", "OutputCase": "RSX", "F1": "11838.0", "F2": "100.0"},
                                {"SectionCut": "SC_STORY_+4.50", "OutputCase": "RSX", "F1": "11838.0", "F2": "100.0"},
                            ],
                        }
                    }
                }
            }
        )
        pkt_hold = bind_phase2_sls_shell_inputs(
            parent_with_diaph,
            self.parent_sha,
            self.beam_capture,
            self.shell_capture,
            equivalent_static_capture=eq_cap_apple,
        )
        self.assertEqual(pkt_hold["summary"]["diaphragm_transfer_interface_count"], 0)
        self.assertEqual(pkt_hold["summary"]["diaphragm_transfer_held_count"], 2)
        for iface in pkt_hold["diaphragm_transfer_inputs"]["interfaces"].values():
            self.assertEqual(iface["status"], "HOLD")
            self.assertEqual(iface["reason"], "DIAPHRAGM_COMPATIBLE_PIER_CUTS_OR_COLLECTOR_REBAR_MISSING")
        diaph_hold = evaluate_building_diaphragm_transfer(
            {**parent_with_diaph, "diaphragm_transfer_inputs": pkt_hold["diaphragm_transfer_inputs"]}
        )
        self.assertEqual(diaph_hold["expected"], 2)
        self.assertEqual(diaph_hold["evaluated"], 0)

        # Happy path: compatible same-object lower & upper section cuts + declared collector rebar
        eq_cap = seal(
            {
                "capture": {
                    "table_reads": {
                        "Section Cut Forces - Analysis": {
                            "status": "CAPTURED",
                            "row_count": 4,
                            "rows": [
                                {"SectionCut": "SC_DIAPH_+0.00_D1_LOWER", "OutputCase": "RSX", "F1": "1800.0", "F2": "100.0"},
                                {"SectionCut": "SC_DIAPH_+0.00_D1_UPPER", "OutputCase": "RSX", "F1": "1200.0", "F2": "80.0"},
                                {"SectionCut": "SC_DIAPH_+4.50_D2_LOWER", "OutputCase": "RSX", "F1": "1500.0", "F2": "100.0"},
                                {"SectionCut": "SC_DIAPH_+4.50_D2_UPPER", "OutputCase": "RSX", "F1": "1000.0", "F2": "80.0"},
                            ],
                        }
                    }
                }
            }
        )
        diaphragm_rebar = {
            "+0.00:D1": {"asa_each_mm2": 1200.0, "asb_mm2": 2400.0},
            "+4.50:D2": {"asa_each_mm2": 1200.0, "asb_mm2": 2400.0},
        }
        pkt = bind_phase2_sls_shell_inputs(
            parent_with_diaph,
            self.parent_sha,
            self.beam_capture,
            self.shell_capture,
            equivalent_static_capture=eq_cap,
            diaphragm_rebar_map=diaphragm_rebar,
        )
        self.assertEqual(pkt["summary"]["diaphragm_transfer_interface_count"], 2)
        self.assertEqual(pkt["summary"]["diaphragm_transfer_held_count"], 0)
        diaph_out = evaluate_building_diaphragm_transfer(
            {**parent_with_diaph, "diaphragm_transfer_inputs": pkt["diaphragm_transfer_inputs"]}
        )
        self.assertEqual(diaph_out["expected"], 2)
        self.assertEqual(diaph_out["evaluated"], 2)


class Phase2FloorOpeningPlanBinderTests(unittest.TestCase):
    @staticmethod
    def _make_physical_scope(include_disconnected=False):
        stories = [
            {"story": "+0.00", "applicability": "IN_SCOPE", "upper_elevation_m": "0"},
            {"story": "+4.50", "applicability": "IN_SCOPE", "upper_elevation_m": "4.5"},
        ]
        if include_disconnected:
            stories.append({"story": "+9.00", "applicability": "IN_SCOPE", "upper_elevation_m": "9"})
        return {"source_inventory_complete": True, "stories": stories}

    @staticmethod
    def _make_floor_source(include_disconnected=False):
        floor_rows = [
            {"UniqueName": "S1", "Story": "+0.00", "FloorBay": "F1", "Area": "36.00", "UniquePt1": "P1", "UniquePt2": "P6", "UniquePt3": "P4", "UniquePt4": "P5"},
            {"UniqueName": "S2", "Story": "+0.00", "FloorBay": "F2", "Area": "24.00", "UniquePt1": "P6", "UniquePt2": "P2", "UniquePt3": "P3", "UniquePt4": "P4"},
            {"UniqueName": "S3", "Story": "+0.00", "FloorBay": "F3", "Area": "24.00", "UniquePt1": "P5", "UniquePt2": "P4", "UniquePt3": "P8", "UniquePt4": "P7"},
            {"UniqueName": "S4", "Story": "+4.50", "FloorBay": "F4", "Area": "36.00", "UniquePt1": "P20", "UniquePt2": "P21", "UniquePt3": "P22", "UniquePt4": "P23"},
        ]
        point_rows = [
            {"UniqueName": "P1", "PointBay": "P1", "Story": "+0.00", "X": "0", "Y": "0", "Z": "0"},
            {"UniqueName": "P2", "PointBay": "P2", "Story": "+0.00", "X": "10", "Y": "0", "Z": "0"},
            {"UniqueName": "P3", "PointBay": "P3", "Story": "+0.00", "X": "10", "Y": "6", "Z": "0"},
            {"UniqueName": "P4", "PointBay": "P4", "Story": "+0.00", "X": "6", "Y": "6", "Z": "0"},
            {"UniqueName": "P5", "PointBay": "P5", "Story": "+0.00", "X": "0", "Y": "6", "Z": "0"},
            {"UniqueName": "P6", "PointBay": "P6", "Story": "+0.00", "X": "6", "Y": "0", "Z": "0"},
            {"UniqueName": "P7", "PointBay": "P7", "Story": "+0.00", "X": "0", "Y": "10", "Z": "0"},
            {"UniqueName": "P8", "PointBay": "P8", "Story": "+0.00", "X": "6", "Y": "10", "Z": "0"},
            {"UniqueName": "P10", "PointBay": "P10", "Story": "+0.00", "X": "2", "Y": "2", "Z": "0"},
            {"UniqueName": "P11", "PointBay": "P11", "Story": "+0.00", "X": "4", "Y": "2", "Z": "0"},
            {"UniqueName": "P12", "PointBay": "P12", "Story": "+0.00", "X": "4", "Y": "4", "Z": "0"},
            {"UniqueName": "P13", "PointBay": "P13", "Story": "+0.00", "X": "2", "Y": "4", "Z": "0"},
            {"UniqueName": "P20", "PointBay": "P20", "Story": "+4.50", "X": "0", "Y": "0", "Z": "4.5"},
            {"UniqueName": "P21", "PointBay": "P21", "Story": "+4.50", "X": "6", "Y": "0", "Z": "4.5"},
            {"UniqueName": "P22", "PointBay": "P22", "Story": "+4.50", "X": "6", "Y": "6", "Z": "4.5"},
            {"UniqueName": "P23", "PointBay": "P23", "Story": "+4.50", "X": "0", "Y": "6", "Z": "4.5"},
        ]
        area_rows = [
            {"UniqueName": "S1", "Label": "F1", "Story": "+0.00", "PropType": "Slab", "SectProp": "S15"},
            {"UniqueName": "S2", "Label": "F2", "Story": "+0.00", "PropType": "Slab", "SectProp": "S15"},
            {"UniqueName": "S3", "Label": "F3", "Story": "+0.00", "PropType": "Slab", "SectProp": "S15"},
            {"UniqueName": "S4", "Label": "F4", "Story": "+4.50", "PropType": "Slab", "SectProp": "S15"},
            {"UniqueName": "O1", "Label": "A1", "Story": "+0.00", "PropType": "Opening", "SectProp": "Opening"},
            {"UniqueName": "D1", "Label": "F99", "Story": "+4.50", "PropType": "Deck", "SectProp": "Deck1"},
        ]
        if include_disconnected:
            floor_rows.extend([
                {"UniqueName": "S5", "Story": "+9.00", "FloorBay": "F5", "Area": "16.00", "UniquePt1": "P30", "UniquePt2": "P31", "UniquePt3": "P32", "UniquePt4": "P33"},
                {"UniqueName": "S6", "Story": "+9.00", "FloorBay": "F6", "Area": "16.00", "UniquePt1": "P34", "UniquePt2": "P35", "UniquePt3": "P36", "UniquePt4": "P37"},
            ])
            point_rows.extend([
                {"UniqueName": "P30", "PointBay": "P30", "Story": "+9.00", "X": "0", "Y": "0", "Z": "9"},
                {"UniqueName": "P31", "PointBay": "P31", "Story": "+9.00", "X": "4", "Y": "0", "Z": "9"},
                {"UniqueName": "P32", "PointBay": "P32", "Story": "+9.00", "X": "4", "Y": "4", "Z": "9"},
                {"UniqueName": "P33", "PointBay": "P33", "Story": "+9.00", "X": "0", "Y": "4", "Z": "9"},
                {"UniqueName": "P34", "PointBay": "P34", "Story": "+9.00", "X": "8", "Y": "0", "Z": "9"},
                {"UniqueName": "P35", "PointBay": "P35", "Story": "+9.00", "X": "12", "Y": "0", "Z": "9"},
                {"UniqueName": "P36", "PointBay": "P36", "Story": "+9.00", "X": "12", "Y": "4", "Z": "9"},
                {"UniqueName": "P37", "PointBay": "P37", "Story": "+9.00", "X": "8", "Y": "4", "Z": "9"},
            ])
            area_rows.extend([
                {"UniqueName": "S5", "Label": "F5", "Story": "+9.00", "PropType": "Slab", "SectProp": "S15"},
                {"UniqueName": "S6", "Label": "F6", "Story": "+9.00", "PropType": "Slab", "SectProp": "S15"},
            ])
        e2k = (
            'AREA "A1" AREA 4 "P10" "P11" "P12" "P13" 0 0 0 0\n'
            'AREAASSIGN "A1" "+0.00" OPENING "Yes"\n'
        )
        return {
            "capture_metadata": {"model_filename": "C:\\tmp\\SYNTH.EDB"},
            "analysis_archive": {
                "model_export_base64": base64.b64encode(e2k.encode("utf-8")).decode("ascii"),
            },
            "vs06_b1_geometry_source": {
                "table_reads": {
                    "Point Object Connectivity": {
                        "status": "CAPTURED",
                        "fields": ["UniqueName", "PointBay", "Story", "X", "Y", "Z"],
                        "field_metadata": {
                            "status": "OK",
                            "field_keys": ["UniqueName", "PointBay", "Story", "X", "Y", "Z"],
                            "units_by_field": {"X": "m", "Y": "m", "Z": "m"},
                        },
                        "row_count": len(point_rows),
                        "rows": point_rows,
                    },
                    "Area Assignments - Section Properties": {
                        "status": "CAPTURED",
                        "fields": ["UniqueName", "Label", "Story", "PropType", "SectProp"],
                        "field_metadata": {
                            "status": "OK",
                            "field_keys": ["UniqueName", "Label", "Story", "PropType", "SectProp"],
                            "units_by_field": {},
                        },
                        "row_count": len(area_rows),
                        "rows": area_rows,
                    },
                }
            },
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Slab Property Definitions": {
                            "status": "CAPTURED",
                            "fields": ["Name", "PropType"],
                            "field_metadata": {
                                "status": "OK",
                                "field_keys": ["Name", "PropType"],
                                "units_by_field": {},
                            },
                            "row_count": 1,
                            "rows": [{"Name": "S15", "PropType": "Slab"}],
                        },
                        "Floor Object Connectivity": {
                            "status": "CAPTURED",
                            "fields": [
                                "UniqueName", "Story", "FloorBay", "Area",
                                "UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4",
                            ],
                            "field_metadata": {
                                "status": "OK",
                                "field_keys": [
                                    "UniqueName", "Story", "FloorBay", "Area",
                                    "UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4",
                                ],
                                "units_by_field": {"Area": "m2"},
                            },
                            "row_count": len(floor_rows),
                            "rows": floor_rows,
                        },
                    }
                }
            },
        }

    def test_builds_valid_floor_plan_and_passes_a2i_a3_owners(self):
        src = self._make_floor_source()
        physical_scope = self._make_physical_scope()
        plan = build_phase2_floor_opening_plan(src, input_sha256="a" * 64)
        self.assertEqual(plan["schema"], FLOOR_OPENING_PLAN_SCHEMA)
        self.assertEqual([s["story"] for s in plan["stories"]], ["+0.00"])
        self.assertIn("+4.50", [e["story"] for e in plan["excluded_stories"]])

        normalized = normalize_supplemental_inputs(
            {"floor_opening_plan": plan}, input_sha="a" * 64, source=src
        )
        self.assertIn("floor-opening-source", normalized)

        opening, outlines = reviewed_floor_plan(src, physical_scope, plan)
        self.assertEqual(opening["evaluated_stories"], 1)
        self.assertEqual(opening["stories"][0]["status"], "A2-I not observed")

        proj = floor_projections(outlines, opening)
        self.assertEqual(proj["measured_count"], 1)
        self.assertEqual(proj["status"], "A3 observed")

    def test_excludes_disconnected_storey_fail_closed(self):
        src = self._make_floor_source(include_disconnected=True)
        plan = build_phase2_floor_opening_plan(src)
        excluded = {e["story"]: e["reason"] for e in plan["excluded_stories"]}
        self.assertIn("+9.00", excluded)
        self.assertIn("DISCONNECTED_OUTER_LOOPS", excluded["+9.00"])


if __name__ == "__main__":
    unittest.main()
