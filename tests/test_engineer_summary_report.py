"""Tests for the single-authority Engineer Summary Report (JSON, HTML, CLI, Web)."""
from __future__ import annotations

import contextlib
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest import mock
import urllib.error
import urllib.request

from tbdy_next import cli
from tbdy_next.engineer_summary_report import (
    SCHEMA,
    build_engineer_summary,
    build_engineer_summary_html,
    render_engineer_summary_html,
)
from tbdy_next.web import make_handler

RUN_ID = "RUN-0123456789abcdef0123456789abcdef"


def _synthetic_complete_report() -> dict:
    return {
        "run_id": RUN_ID,
        "model": "<script>alert(1)</script>B-BLOK_Revised.EDB",
        "captured_at_utc": "2026-12-16T10:07:11+00:00",
        "source_mode": "LIVE_ETABS",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "source_provenance": {"input_sha256": "a" * 64},
        "source_snapshot": {"results_sha256": "b" * 64, "snapshot_sha256": "c" * 64},
        "physical_story_scope": {
            "physical_story_count": 4,
            "stories": [
                {"story": "+0.00", "frames": 399, "areas": 196, "joints": 269},
                {"story": "+4.50", "frames": 415, "areas": 127, "joints": 292},
            ],
            "object_counts": {"Frame": 998, "Area": 456, "Joint": 987, "Wall": 81},
        },
        "v01_v36_accounting": {
            "card_count": 3,
            "disposition_counts": {
                "DELIVERED_SCOPED_RESULT": 1,
                "LINKED_REFERENCE": 1,
                "HOLD_MISSING_INPUT": 1,
            },
            "supplemental_sources_supplied": [],
            "cards": [
                {
                    "card": "V04",
                    "disposition": "DELIVERED_SCOPED_RESULT",
                    "evaluated": 4,
                    "expected": 4,
                    "source": "input.source",
                    "result_path": "report_evidence.r08_second_order.results",
                    "detail": "Storeys with a seismic weight",
                },
                {
                    "card": "V05",
                    "disposition": "LINKED_REFERENCE",
                    "evaluated": 2,
                    "expected": 2,
                    "source": "equivalent-static-source",
                    "result_path": "report_evidence.equivalent_periods",
                    "detail": "Directional periods",
                },
                {
                    "card": "V27",
                    "disposition": "HOLD_MISSING_INPUT",
                    "evaluated": 0,
                    "expected": 353,
                    "source": "input.source",
                    "result_path": "building_design.slab_flexure.rows",
                    "detail": "Slab strips with principal shell demand",
                },
            ],
        },
        "modal_mass_table": {"note": "Case Modal, 100 modes."},
        "story_drift": {
            "evaluated_story_case_direction_count": 8,
            "expected_story_case_direction_count": 8,
            "items": [{"story": "+4.50", "case": "RSX", "direction": "X"}],
        },
        "storey_theta_table": {
            "title": "3.2 · Storey second-order indicator",
            "headers": ["Storey", "Case", "Delta", "W", "V", "h", "theta_II", "limit"],
            "rows": [
                ["+14.5", "RSX / X", "5.4", "7553", "1636", "5.5", "0.00456", "0.08571"],
                ["+9.00", "RSY / Y", "6.1", "15000", "2400", "4.5", "0.00939", "0.08571"],
            ],
            "note": "8/8 storey-direction cuts.",
        },
        "column_candidate_schedule": {
            "expected_column_count": 2,
            "bound_column_count": 2,
            "rows": [
                {
                    "member_id": "217",
                    "label": "20Ø20",
                    "story": "+0.00",
                    "section": "Column_80x80",
                    "rho_percent": 1.0,
                    "pmm_max_utilization": 0.62,
                    "magnified_pmm_utilization": 0.65,
                    "pmm_satisfied": True,
                    "tie_diameter_mm": 10,
                    "confinement_spacing_mm": 90,
                    "legs_v2": 5,
                    "legs_v3": 5,
                    "all_tbdy_checks_met": True,
                    "selection_status": "SCHEDULE_CALCULATED",
                },
                {
                    "member_id": "36",
                    "label": "20Ø20",
                    "story": "+14.5",
                    "section": "Column_80x80",
                    "rho_percent": 1.0,
                    "pmm_max_utilization": 0.45,
                    "magnified_pmm_utilization": 0.48,
                    "pmm_satisfied": True,
                    "tie_diameter_mm": 10,
                    "confinement_spacing_mm": 90,
                    "legs_v2": 5,
                    "legs_v3": 5,
                    "all_tbdy_checks_met": True,
                    "selection_status": "SCHEDULE_CALCULATED",
                },
            ],
        },
        "building_design": {
            "column_count": 2,
            "column_status_counts": {"failed": 1, "conditional": 1},
            "columns": [
                {
                    "member_id": "217",
                    "label": "C21",
                    "story": "+0.00",
                    "status": "failed",
                    "failures": ["FOUNDATION_DEPTH_BELOW_CONTINUATION"],
                    "reason": "600 < 800 mm",
                },
                {
                    "member_id": "36",
                    "label": "C1",
                    "story": "+14.5",
                    "status": "conditional",
                    "failures": [],
                    "reason": None,
                },
            ],
            "beam_count": 2,
            "beam_status_counts": {"CONDITIONAL_DESIGN_CALCULATED": 2},
            "beam_independent_design": {
                "beam_count": 2,
                "qualified_beam_count": 1,
                "native_force_vectors_checked": 1000,
                "uls_axial_flexure_torsion_status": "EXCEEDANCE_DETECTED",
                "max_n0_m3_utilization": 1.02,
                "max_axial_interval_box_utilization": 1.02,
                "max_combined_shear_torsion_web_ratio": 0.88,
                "concurrent_longitudinal_exceedances": 1,
                "concurrent_stirrup_exceedances": 0,
                "combined_web_crushing_exceedances": 0,
                "ts500_8_2_torsion_classification_counts": {"BELOW_TCR_NEGLECTED": 2},
                "beams": [
                    {
                        "member_id": "10",
                        "label": "B1",
                        "story": "+4.50",
                        "section_name": "B60x70",
                        "uls_status": "ULS_QUALIFIED",
                        "max_n0_utilization": 0.65,
                        "web_crushing_shear_torsion_ratio": 0.40,
                        "torsion_classification": "BELOW_TCR_NEGLECTED",
                    },
                    {
                        "member_id": "11",
                        "label": "B2",
                        "story": "+4.50",
                        "section_name": "B60x70",
                        "uls_status": "EXCEEDANCE_DETECTED",
                        "max_n0_utilization": 1.02,
                        "web_crushing_shear_torsion_ratio": 0.88,
                        "torsion_classification": "BELOW_TCR_NEGLECTED",
                    },
                ],
            },
            "coupling_beams": {
                "evaluated_count": 1,
                "satisfied_count": 1,
                "failed_count": 0,
                "blocked_count": 0,
                "outcome": "SATISFIED",
                "beams": [
                    {"member_id": "767", "label": "B165", "story": "+4.50", "status": "SATISFIED"},
                    {"member_id": "1", "label": "B1", "story": "+4.50", "status": "NOT_APPLICABLE"},
                ],
            },
            "c29_joint_detail": {"status": "C29_3D_DETAIL_OPEN"},
        },
        "wall_capacity_shear_table": {"status": "320 satisfied / 320 evaluated", "note": "TBDY Eq. 7.16"},
        "joint_shear_table": {"status": "166 proven / 784 joint-axis checks", "note": "TBDY §7.5.2"},
        "slab_thickness_table": {"status": "0 calculated / 353 slab objects", "note": "TS 500"},
        "support_decision_report": {
            "summary": "Physical support disposition — FAIL. 1 failed, 1 passed.",
            "headers": ["Support", "Continuation", "Overall", "Reasons"],
            "rows": [
                {"key": "217/i/926/9A", "cells": ["C21/217", "600/800 FAIL", "FAIL", "FOUNDATION_DEPTH_BELOW_CONTINUATION"], "note": "TBDY §7.3.4.1"},
                {"key": "36/i/100/9B", "cells": ["C1/36", "900/800 PASS", "PASS", "—"], "note": "OK"},
            ],
        },
    }


class EngineerSummaryReportTests(unittest.TestCase):
    @contextlib.contextmanager
    def _patched_complete_report(self, report):
        with contextlib.ExitStack() as stack:
            for target in (
                "tbdy_next.reporting.build_complete_report",
                "tbdy_next.web.build_complete_report",
            ):
                stack.enter_context(mock.patch(target, return_value=report))
            yield

    def test_minimal_empty_report_degrades_safely_and_never_claims_ready(self):
        summary = build_engineer_summary({})
        self.assertEqual(summary["schema"], SCHEMA)
        self.assertEqual(summary["engineering_release"], "NOT_READY")
        self.assertEqual(summary["formal_compliance"], "NOT_PROVEN")

        html_text = build_engineer_summary_html({})
        self.assertIn("<!DOCTYPE html>", html_text)
        self.assertNotIn("<script", html_text.lower())

    def test_splits_delivered_linked_and_held_cards_and_preserves_failures(self):
        report = _synthetic_complete_report()
        summary = build_engineer_summary(report)

        delivered_ids = {c["card"] for c in summary["coverage"]["delivered_cards"]}
        held_ids = {c["card"] for c in summary["coverage"]["held_cards"]}
        self.assertEqual(delivered_ids, {"V04", "V05"})
        self.assertEqual(held_ids, {"V27"})
        self.assertEqual(summary["coverage"]["delivered_count"], 2)
        self.assertEqual(summary["coverage"]["held_count"], 1)

        self.assertAlmostEqual(summary["global_behavior"]["storey_theta"]["max_theta_ii"], 0.00939)

        failed_cols = summary["columns"]["failed_columns"]
        self.assertEqual(len(failed_cols), 1)
        self.assertIn("FOUNDATION_DEPTH_BELOW_CONTINUATION", failed_cols[0]["reason"])
        self.assertEqual(failed_cols[0]["tie_label"], "Ø10/90 (5x5L)")

        beams = summary["beams"]
        self.assertEqual(beams["non_qualified_total"], 1)
        self.assertEqual([b["member_id"] for b in beams["non_qualified_beams"]], ["11"])
        self.assertEqual([b["member_id"] for b in beams["coupling_beams"]["beams"]], ["767"])

        self.assertEqual(summary["slabs_and_supports"]["failed_support_count"], 1)

        html_text = render_engineer_summary_html(summary)
        self.assertIn("Part A", html_text)
        self.assertIn("Part B", html_text)
        self.assertIn("NOT_READY", html_text)
        self.assertIn("FOUNDATION_DEPTH_BELOW_CONTINUATION", html_text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_text)
        self.assertNotIn("<script", html_text.lower())

    def test_web_summary_routes_and_cli_engineer_summary(self):
        report = _synthetic_complete_report()
        with TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            html_out = tmpdir / "summary.html"
            json_out = tmpdir / "summary.json"

            with self._patched_complete_report(report):
                rc = cli.main([
                    "engineer-summary",
                    "--out", str(tmpdir),
                    "--run-id", RUN_ID,
                    "--html", str(html_out),
                    "--json", str(json_out),
                ])

            self.assertEqual(rc, 0)
            self.assertTrue(html_out.is_file())
            self.assertTrue(json_out.is_file())
            self.assertEqual(json.loads(json_out.read_text(encoding="utf-8"))["schema"], SCHEMA)
            self.assertIn("Engineer Summary Report", html_out.read_text(encoding="utf-8"))

            server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(tmpdir))
            thread = Thread(target=server.serve_forever, daemon=True)
            try:
                with self._patched_complete_report(report):
                    thread.start()
                    base = f"http://127.0.0.1:{server.server_port}"

                    def get(path: str):
                        try:
                            with urllib.request.urlopen(base + path, timeout=5) as resp:
                                return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read().decode("utf-8")
                        except urllib.error.HTTPError as exc:
                            return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read().decode("utf-8")

                    st, hdrs, body = get(f"/api/engineer-summary?run_id={RUN_ID}")
                    self.assertEqual(st, 200)
                    self.assertIn("application/json", hdrs.get("content-type", ""))
                    self.assertEqual(json.loads(body)["schema"], SCHEMA)

                    st, hdrs, body = get(f"/report/summary?run_id={RUN_ID}")
                    self.assertEqual(st, 200)
                    self.assertIn("text/html", hdrs.get("content-type", ""))
                    self.assertIn("default-src 'none'", hdrs.get("content-security-policy", ""))
                    self.assertIn("Part A", body)
                    self.assertIn("Part B", body)
                    self.assertNotIn("<script", body.lower())

                    st, _hdrs, body = get("/report/summary?run_id=bad")
                    self.assertEqual(st, 400)
                    self.assertIn("EXACT_RUN_ID_REQUIRED", body)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=3)

    def test_surfaces_v08_beta_storey_shears_and_hold_reasons(self) -> None:
        report = _synthetic_complete_report()
        report["modal_base_shear_scaling"] = {
            "status": "SCALING_REQUIRED",
            "code_ref": "TBDY 2018 §4.8.3.1 / Eq. 4.31",
            "governing_gamma_e": "0.90",
            "gamma_e_basis": "Conservative 0.90",
            "any_scaling_required": True,
            "directions": [
                {
                    "axis": "X",
                    "modal_case": "RSX",
                    "static_case": "LC_EQX",
                    "equivalent_base_shear_kn": "15468.90",
                    "minimum_modal_base_shear_kn": "13922.01",
                    "modal_base_shear_kn": "11424.50",
                    "modal_to_equivalent_ratio": "0.7385",
                    "required_scale_factor": "1.2186",
                    "applied_trans_acc_sf": "10",
                    "recommended_trans_acc_sf": "12.1861",
                    "scaling_required": True,
                    "status": "SCALING_REQUIRED",
                },
                {
                    "axis": "Y",
                    "modal_case": "RSY",
                    "static_case": "LC_EQY",
                    "equivalent_base_shear_kn": "15468.90",
                    "minimum_modal_base_shear_kn": "13922.01",
                    "modal_base_shear_kn": "11585.37",
                    "modal_to_equivalent_ratio": "0.7489",
                    "required_scale_factor": "1.2017",
                    "applied_trans_acc_sf": "10",
                    "recommended_trans_acc_sf": "12.0169",
                    "scaling_required": True,
                    "status": "SCALING_REQUIRED",
                },
            ],
        }
        report["equivalent_storey_forces"] = {
            "weight_kn": "152330.36",
            "directions": [
                {
                    "axis": "X",
                    "rows": [{"story": "+14.5", "height_above_base_m": "19.65", "weight_kn": "7553.74", "fi_kn": "1636.0", "cut_kn": "-1636.0"}],
                },
                {
                    "axis": "Y",
                    "rows": [{"story": "+14.5", "height_above_base_m": "19.65", "weight_kn": "7553.74", "fi_kn": "1636.0", "cut_kn": "-1636.0"}],
                },
            ],
        }
        report["building_design"]["columns"].append({
            "member_id": "99",
            "label": "C99",
            "story": "+4.50",
            "status": "hold",
            "failures": [],
            "reason": "WALL_BELOW_ROTATIONAL_STIFFNESS_UNBOUND",
        })
        report["building_design"]["wall_sections"] = {
            "evaluated_axial": 320,
            "axial_limit_exceedances": 0,
            "evaluated_capacity_shear": 320,
            "satisfied_capacity_shear": 320,
            "evaluated_joints": 160,
            "satisfied_joints": 160,
            "evaluated_pmm_boxes": 320,
            "satisfied_pmm_boxes": 320,
            "evaluated_detail_panels": 20,
            "satisfied_detail_panels": 20,
            "piers": [
                {
                    "pier": "P2",
                    "reinforcement": {
                        "web_bar_diameter_mm": 12,
                        "web_horizontal_pitch_mm": 200,
                        "boundary_bars_per_end": 10,
                        "total_vertical_bars": 44,
                        "rho_web_horizontal": 0.00283,
                        "vr_kn": 3402.5,
                    },
                    "governing_pmm_ratio": 0.42,
                    "governing_v2_over_vr": 0.35,
                    "seismic_sections": [{"axial_ratio": 0.08}],
                    "construction_joints": [{"satisfied": True}],
                }
            ],
        }
        summary = build_engineer_summary(report)
        gb = summary["global_behavior"]
        self.assertTrue(gb["modal_base_shear_scaling"]["any_scaling_required"])
        self.assertEqual(len(gb["modal_base_shear_scaling"]["directions"]), 2)
        self.assertGreaterEqual(len(gb["storey_shears"]["rows"]), 1)
        self.assertEqual(summary["columns"]["hold_reason_counts"]["WALL_BELOW_ROTATIONAL_STIFFNESS_UNBOUND"], 1)
        ws_sum = summary["walls_and_joints"]["wall_sections_summary"]
        self.assertEqual(ws_sum["evaluated_axial"], 320)
        self.assertEqual(ws_sum["satisfied_joints"], 160)
        self.assertEqual(ws_sum["piers"][0]["pier"], "P2")

        html_doc = render_engineer_summary_html(summary)
        self.assertIn("V08 Beta (X / Y)", html_doc)
        self.assertIn("1.219 / 1.202", html_doc)
        self.assertIn("Storey Shears", html_doc)
        self.assertIn("WALL_BELOW_ROTATIONAL_STIFFNESS_UNBOUND", html_doc)
        self.assertIn("Shear Wall Checks", html_doc)
        self.assertIn("Ø12/200", html_doc)

    def test_surfaces_all_7_superstructure_chapters(self) -> None:
        report = _synthetic_complete_report()
        report["seismic_project_profile"] = {
            "fields": {
                "DD": {"value": "DD-2", "origin": "PROJECT_DEFAULT"},
                "SiteClass": {"value": "ZD", "origin": "ETABS_FUNCTION"},
                "SDS": {"value": 0.52578, "origin": "ETABS_FUNCTION"},
                "SD1": {"value": 0.263958, "origin": "ETABS_FUNCTION"},
                "DTS": {"value": "2a", "origin": "DERIVED"},
                "BYS": {"value": 5, "origin": "DERIVED"},
                "Rx": {"value": 7.0, "origin": "ETABS_FUNCTION"},
                "Ry": {"value": 7.0, "origin": "ETABS_FUNCTION"},
                "I": {"value": 1.5, "origin": "ETABS_FUNCTION"},
            }
        }
        report["material_member_groups"] = [
            {"material_name": "C35/45", "member_type": "Column", "member_count": 260, "material_classification": "RESOLVED_CONCRETE_USAGE"}
        ]
        report["modal_mass_table"] = {
            "headers": ["Mode", "UX (%)", "UY (%)", "SumUX (%)", "SumUY (%)", "Contribution > 3% in", "First ≥ 95% in"],
            "rows": [["1", "54.41", "12.20", "54.41", "12.20", "X, Y", "—"]],
            "note": "Case Modal, 100 modes.",
        }
        report["story_drift"]["items"] = [
            {"story": "+14.5", "case": "RSX", "direction": "X", "primary_direction": True, "height_m": "5.5", "etabs_derived_delta_mm": "7.062", "etabs_story_drift_ratio": "0.001284"}
        ]
        report["checks"] = [
            {"check_id": "a1_torsion_x", "category": "A1_SOURCE_CLASSIFICATION", "items": [{"story": "+0.00", "direction": "X", "source_case": "RSX", "eta_bi": "1.877", "limit": "1.2", "status": "A1_OBSERVED"}]}
        ]
        report["vs06_b1_result"] = {"b1_numerical": {"eta_ci_min": "1.064", "active_physical_stories": 4, "computed_story_direction_pairs": 6, "expected_story_direction_pairs": 6}}
        report["project_seismic_axial_table"] = {
            "rows": [["+0.00", "272", "Column_80x80", "640000", "35.00", "Duct_SeisY_Soil", "0", "272", "0", "Min", "-3971.6", "3971.6", "8960.0", "44.33", "8/8", "48/48", "Within limit", "—"]]
        }
        report["r10_live"] = {
            "per_member": {
                "279": {
                    "confinement_regions": {"longitudinal": "32Φ16", "end_ties": "Φ10/90", "middle_ties": "Φ10/90", "lateral_leg_spacing_mm": 180.0, "lateral_leg_limit_mm": 250.0},
                    "column_transverse_and_shear": {"capacity_shear_ve": {"axes": {"V2": {"cases": [{"utilization_ts500": 1.018, "vd_floor_kn": 10.2}]}}}},
                }
            },
            "scwb_joints": [
                {
                    "joint_id": "1056",
                    "column_ids": ["287"],
                    "beam_ids": ["974", "992"],
                    "direction": "X",
                    "low_axial_exception": {"exempt": False},
                    "engineer_selected_scwb": {"sampled_minimum_column_sum_knm": 1220.6, "sampled_minimum_beam_sum_knm": 1110.5, "sampled_minimum_normalized_ratio": 0.892, "reference_satisfied": False},
                    "status": "SCENARIO_SCWB_EVALUATED_NOT_PROVEN",
                }
            ],
        }
        report["beam_r10"] = {
            "beams": [
                {
                    "member_id": "942",
                    "label": "B325",
                    "story": "+0.00",
                    "section_name": "B60x100",
                    "ends": {"I": {"engineer_selection": {"top_label": "2Φ14 + 3Φ22", "bottom_label": "2Φ14 + 9Φ16"}}, "J": {"engineer_selection": {"top_label": "2Φ14 + 9Φ16", "bottom_label": "2Φ14 + 3Φ22"}}},
                    "engineer_shear_ve": {"scenario_ve_kn": 1249.1},
                    "engineer_stirrups": {"confinement": {"label": "Φ10/80", "utilization_conservative": 0.455}},
                }
            ]
        }
        report["building_design"]["wall_boundaries"] = {
            "piers": [
                {
                    "pier": "P2",
                    "length_mm": 4000.0,
                    "thickness_mm": 400.0,
                    "foundation_tie_continuation_min_mm": 400.0,
                    "height_branches": {"LOWEST_MODELLED_WALL_BASE": {"hw_over_lw": 3.54, "minimum_hcr_mm": 4000.0, "ends_required": True}},
                    "adopted_constant_detail": {"end_width_mm": 800.0, "bars_per_end": 10, "diameter_mm": 22.0, "provided_as_per_end_mm2": 3801.3, "minimum_as_per_end_mm2": 3200.0, "pitch_limit_mm": 132.0},
                }
            ]
        }
        report["joint_shear_table"] = {
            "status": "PROVEN",
            "rows": [["+9.00", "C51 / 95 · J", "343 · V2", "2+", "UNENCLOSED (1.0)", "800.0 × 800.0", "Proven", "2387", "0", "2387.6", "3786.3", "63.06", "Within Vmax"]],
        }
        report["building_design"]["beam_independent_design"]["e2k_modifiers_and_releases"] = {
            "sections": {"B60x70": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0}}
        }
        report["building_design"]["wall_sections"] = {
            "batch": {
                "modal_base": {
                    "base_reactions": [
                        {"direction": "X", "native_moment_knm": 188913.6},
                        {"direction": "Y", "native_moment_knm": 178937.1},
                    ]
                },
                "rows": [
                    {"story": "+0.00", "pier": "P1", "overturning": {"X": {"magnitude_knm": 10000.0}, "Y": {"magnitude_knm": 8000.0}}},
                    {"story": "+4.50", "pier": "P1", "overturning": {"X": {"magnitude_knm": 22586.6}, "Y": {"magnitude_knm": 17401.8}}},
                ],
            }
        }
        report["equivalent_storey_forces"] = {
            "directions": [
                {"axis": "X", "rows": [{"story": "+0.00", "height_above_base_m": "5.15", "fi_kn": "2985"}, {"story": "+4.50", "height_above_base_m": "9.65", "fi_kn": "4365"}, {"story": "+9.00", "height_above_base_m": "14.15", "fi_kn": "6150"}, {"story": "+14.5", "height_above_base_m": "19.65", "fi_kn": "1968"}]},
                {"axis": "Y", "rows": [{"story": "+0.00", "height_above_base_m": "5.15", "fi_kn": "2985"}, {"story": "+4.50", "height_above_base_m": "9.65", "fi_kn": "4365"}, {"story": "+9.00", "height_above_base_m": "14.15", "fi_kn": "6150"}, {"story": "+14.5", "height_above_base_m": "19.65", "fi_kn": "1968"}]},
            ]
        }
        summary = build_engineer_summary(report)
        self.assertEqual(summary["irregularities"]["a1"]["observed_count"], 1)
        self.assertAlmostEqual(summary["columns"]["column_engineering"]["axial"]["max_use_pct"], 44.33, places=2)
        self.assertAlmostEqual(summary["beams"]["beam_engineering"]["rebar_and_shear"]["max_shear_util"], 0.455, places=3)
        self.assertEqual(summary["walls_and_joints"]["wall_boundaries"]["piers"][0]["lw_mm"], 4000.0)
        self.assertEqual(summary["joints_and_scwb"]["scwb"]["below_1_0_count"], 1)
        self.assertEqual(len(summary["seismic_and_modal"]["table42_modifiers"]["beam_sections"]), 1)
        self.assertEqual(len(summary["walls_and_joints"]["wall_overturning_alpha_s"]["rows"]), 2)

        tr_doc = render_engineer_summary_html(summary, lang="tr")
        for token in (
            "Depremsellik, Malzeme ve Modal Analiz",
            "Etkin Kesit Rijitlik Çarpanları (TBDY 2018 Tablo 4.2)",
            "Bina Düzensizlikleri",
            "Kolon Eksenel Yük Kontrolü",
            "Kiriş Seçilen Donatılar ve Kesme Güvenliği",
            "Perde Başlık Bölgesi ve Kritik Yükseklik",
            "Perde Devrilme Momenti Oranı",
            "Birleşim Bölgesi Kesme Güvenliği",
            "Güçlü Kolon–Zayıf Kiriş Kontrolü (SCWB",
            "1056",
            "4000 × 400",
        ):
            self.assertIn(token, tr_doc)

        en_doc = render_engineer_summary_html(summary, lang="en")
        for token in (
            "1. Seismic Design Basis, Materials &amp; Modal Analysis",
            "1.4 · Cracked Section Stiffness Modifiers (TBDY 2018 Table 4.2)",
            "3. Structural Irregularities (TBDY 2018 Table 3.6",
            "4.1 · Column Axial Load Check",
            "5.1 · Beam Selected Reinforcement &amp; Shear Safety",
            "6.2 · Wall Boundary Zone &amp; Critical Height",
            "6.3 · Wall Overturning Moment Ratio",
            "7.1 · Beam-Column Joint Shear Safety",
            "7.2 · Strong-Column Weak-Beam Check (SCWB",
            "1056",
            "4000 × 400",
        ):
            self.assertIn(token, en_doc)
        for tr_leak in (
            "Deprem Parametreleri",
            "DÜZENSİZLİK YOK",
            "Birleşim",
            "Göreli Kat Ötelemesi",
        ):
            self.assertNotIn(tr_leak, en_doc)

    def test_p0_audit_integrity_provenance_scwb_v22_pmm_supports(self):
        report = _synthetic_complete_report()
        # P0-1: empty source_snapshot falls back to design_stage_provenance
        report["source_snapshot"] = {}
        report["design_stage_provenance"] = {
            "snapshot_results_sha256": "d" * 64,
            "method": {
                "package_sha256": "e" * 64,
                "configuration_sha256": "f" * 64,
                "schema": "tbdy.next.method-fingerprint.v2",
                "python_version": "3.12.10",
            },
        }
        # P0-2: SCWB governing case (Joint 344) + boundary None (Joint 317)
        report["r10_live"] = {
            "scwb_joints": [
                {
                    "joint_id": "344",
                    "column_ids": ["96", "149"],
                    "beam_ids": ["512", "513"],
                    "direction": "X",
                    "low_axial_exception": {"exempt": False},
                    "sampled_minimum_column_sum_knm": 1187.9,
                    "sampled_minimum_beam_sum_knm": 817.0,
                    "scenario_reference_satisfied": False,
                    "engineer_selected_scwb": {
                        "sampled_minimum_normalized_ratio": 0.97257,
                        "reference_satisfied": False,
                        "cases": [
                            {
                                "output_case": "G+Q+EX",
                                "rotation_sign": 1,
                                "sum_mrc_reference_knm": 1187.9,
                                "sum_mrb_reference_knm": 817.0,
                                "normalized_reference_ratio": 1.2116,
                                "reference_satisfied": True,
                                "status": "SATISFIED",
                            },
                            {
                                "output_case": "G+Q-EX",
                                "rotation_sign": -1,
                                "sum_mrc_reference_knm": 1187.9,
                                "sum_mrb_reference_knm": 1017.9,
                                "normalized_reference_ratio": 0.97257,
                                "reference_satisfied": False,
                                "status": "EXCEEDED",
                            },
                        ],
                    },
                },
                {
                    "joint_id": "317",
                    "column_ids": ["88", "141"],
                    "beam_ids": ["480", "481"],
                    "direction": "X",
                    "low_axial_exception": {"exempt": False},
                    "sampled_minimum_column_sum_knm": 1171.3,
                    "sampled_minimum_beam_sum_knm": 973.1,
                    "scenario_reference_satisfied": False,
                    "engineer_selected_scwb": {
                        "sampled_minimum_normalized_ratio": 1.0031,
                        "reference_satisfied": None,
                        "cases": [
                            {
                                "output_case": "G+Q-EX",
                                "rotation_sign": -1,
                                "sum_mrc_reference_knm": 1171.3,
                                "sum_mrb_reference_knm": 973.1,
                                "normalized_reference_ratio": 1.0031,
                                "reference_satisfied": None,
                                "status": "NUMERIC_BOUNDARY_UNRESOLVED",
                            },
                        ],
                    },
                },
            ],
            "per_member": {
                "36": {
                    "confinement_regions": {"lc_mm": 600.0},
                    "column_transverse_and_shear": {
                        "capacity_shear_ve": {
                            "axes": {
                                "V2": {
                                    "cases": [{"utilization_ts500": 1.05, "ve_kn": 600.0}]
                                }
                            }
                        }
                    },
                }
            },
        }
        # P0-3: Supports all HOLD, 0 failed, 0 satisfied
        report["support_decision_report"] = {
            "summary": "Supports: unknown population, 0 failed, 2 held, 0 satisfied.",
            "headers": ["Support", "Overall"],
            "rows": [
                {"key": "1", "cells": ["C1", "HOLD"], "note": "V33 missing"},
                {"key": "2", "cells": ["C2", "HOLD"], "note": "V33 missing"},
            ],
        }
        # P0-4: Column magnified PMM + shear exceedance (in r10_live.per_member above)
        report["column_candidate_schedule"]["rows"][0]["pmm_max_utilization"] = 0.172
        report["column_candidate_schedule"]["rows"][0]["magnified_pmm_utilization"] = 4.58
        # P0-5: V22 4-bucket reconciliation sums to total
        report["joint_shear_table"] = {
            "status": "PROVEN",
            "rows": [
                ["+9.00", "C1 / 1", "10 · V2", "2+", "UNENCLOSED", "800x800", "Proven", "100", "50", "50", "500", "10.0", "Within Vmax (proven geometry & Vkol)"],
                ["+9.00", "C2 / 2", "11 · V2", "2+", "UNENCLOSED", "800x800", "Vkol=0", "100", "0", "100", "500", "20.0", "Within Vmax (Vkol open)"],
                ["+9.00", "C3 / 3", "12 · V2", "2+", "WALL", "800x800", "Hold", "0", "0", "0", "0", "0", "Wall panel at joint — HOLD"],
                ["+9.00", "C4 / 4", "13 · V2", "2+", "UNENCLOSED", "800x800", "Hold", "0", "0", "0", "0", "0", "Face offsets unverified"],
            ],
        }

        summary = build_engineer_summary(report)
        # P0-1 assertions
        self.assertEqual(summary["provenance"]["results_sha256"], "d" * 64)
        self.assertEqual(summary["provenance"]["snapshot_sha256"], "e" * 64)
        self.assertEqual(summary["provenance"]["configuration_sha256"], "f" * 64)
        # P0-2 assertions
        scwb = summary["joints_and_scwb"]["scwb"]
        self.assertEqual(scwb["below_1_0_count"], 1)
        self.assertEqual(scwb["boundary_review_count"], 1)
        by_joint = {r["joint_id"]: r for r in scwb["bottom_rows"]}
        self.assertAlmostEqual(by_joint["344"]["sum_mrb"], 1017.9, places=1)
        self.assertIs(by_joint["344"]["satisfied"], False)
        self.assertAlmostEqual(by_joint["317"]["norm_ratio"], 1.0031, places=3)
        self.assertIsNone(by_joint["317"]["satisfied"])
        # P0-3 assertions
        self.assertEqual(summary["slabs_and_supports"]["held_support_count"], 2)
        self.assertEqual(summary["slabs_and_supports"]["satisfied_support_count"], 0)
        # P0-4 assertions
        self.assertAlmostEqual(summary["columns"]["failed_columns"][0]["magnified_pmm_utilization"], 4.58, places=2)
        self.assertEqual(summary["columns"]["critical_schedule_rows"][0]["member_id"], "217")
        # P0-5 assertions
        js = summary["joints_and_scwb"]["joint_shear"]
        cats = js["category_counts"]
        self.assertEqual(js["total"], 4)
        self.assertEqual(
            cats["proven_vkol"] + cats["screening_vkol_zero"] + cats["wall_coupled_hold"] + cats["unverified_face_offsets"],
            4,
        )

        html_doc = render_engineer_summary_html(summary)
        self.assertIn("d" * 64, html_doc)
        self.assertIn("e" * 64, html_doc)
        self.assertIn("1 FAIL (1 direct magnified PMM · 1 capacity shear · 0 detailing · 1 fnd-cont · 0 connected-beam cascade)", html_doc)
        self.assertIn("0 fail · 2 HOLD", html_doc)
        self.assertIn("4.580", html_doc)
        self.assertIn("BOUNDARY", html_doc)
        self.assertNotIn("SINIR (BOUNDARY)", html_doc)
        self.assertIn("SINIR (BOUNDARY)", render_engineer_summary_html(summary, lang="tr"))
        self.assertIn("1017.9", html_doc)
        self.assertIn("Unified Column Check Reconciliation", html_doc)

    def test_p1_1_scwb_dedup_engineer_shear_period_preview_v26_and_nonq_beams(self):
        report = _synthetic_complete_report()
        # 1. SCWB Joint 80 duplicated twice (once per connected column end)
        j80_x = {
            "joint_id": "80",
            "column_ids": ["195", "278"],
            "beam_ids": ["936", "937"],
            "direction": "X",
            "low_axial_exception": {"exempt": False},
            "engineer_selected_scwb": {
                "cases": [{
                    "output_case": "G+Q+EX",
                    "rotation_sign": 1,
                    "sum_mrc_reference_knm": 1300.0,
                    "sum_mrb_reference_knm": 900.0,
                    "normalized_reference_ratio": 1.2037,
                    "reference_satisfied": True,
                    "status": "SATISFIED",
                }]
            },
        }
        report["r10_live"] = {
            "scwb_joints": [j80_x, dict(j80_x)],
            # 2. Engineer-selected shear preferred over template shear
            "per_member": {
                "279": {
                    "confinement_regions": {"longitudinal": "20Φ24", "end_ties": "Φ12/75", "middle_ties": "Φ12/80"},
                    "column_transverse_and_shear": {
                        "capacity_shear_ve": {"axes": {"V3": {"cases": [{"utilization_ts500": 1.0196, "ve_unreduced_kn": 1151.0, "vr_ts500_min_kn": 1128.9, "combination": "Grav_Ult"}]}}},
                        "engineer_capacity_shear_ve": {"axes": {"V3": {"cases": [{"utilization_ts500": 0.5935, "ve_unreduced_kn": 1200.0, "vr_ts500_min_kn": 2021.9, "combination": "Grav_Ult"}]}}},
                    },
                }
            },
        }
        # 3. Period table Unresolved because HN.origin == PROJECT_DEFAULT
        report["seismic_project_profile"] = {
            "fields": {"HN": {"value": 19.65, "origin": "PROJECT_DEFAULT", "basis": "Verify building base."}}
        }
        report["equivalent_period_table"] = {
            "headers": ["Direction", "Modal case", "Mode", "Modal T (s)", "HN (m)", "Ct (s/m^0.75)", "TpA (s)", "1.4 TpA (s)", "min(modal T, cap) (s)", "Static case", "Load pattern", "ETABS period setting", "T used for static load (s)", "Used T vs cap"],
            "rows": [["X", "Modal", "2", "0.543", "—", "0.07", "—", "—", "—", "LC_EQX", "LC_EQX", "USER", "0.557", "Unresolved"]],
        }
        # 4. Rich V26 coupling beam
        report["building_design"]["coupling_beams"] = {
            "evaluated_count": 1,
            "satisfied_count": 0,
            "failed_count": 1,
            "blocked_count": 0,
            "outcome": "NUMERICAL_EXCEEDANCE",
            "beams": [{
                "member_id": "449",
                "label": "B148",
                "story": "+9.00",
                "width_mm": 400.0,
                "height_mm": 700.0,
                "ln_over_h_physical": 2.93,
                "ve_physical_kn": 543.0,
                "tbdy_7_6_8_1_shear_threshold_kn": 530.1,
                "tbdy_7_6_8_1_shear_ratio": 1.024,
                "ve_over_vr_confinement": 0.497,
                "max_torsion_knm": 140.5,
                "tcr_ignore_knm": 33.5,
                "diagonal_reinforcement_required": True,
                "failures": ["TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED"],
                "status": "NUMERICAL_EXCEEDANCE",
            }],
        }
        # 5. Non-qualified beam with axial > 0.10 Ac fck
        report["building_design"]["beam_independent_design"]["beams"][1]["axial_over_0_10_ac_fck"] = 1.149
        report["building_design"]["beam_independent_design"]["beams"][1]["max_axial_interval_box_utilization"] = 0.9044
        # 6. Cross-report P0 items: Beam SLS, Slab Flexure/SLS, Wall full-qualified separation, R03 modifier note
        report["building_design"]["beam_serviceability"] = {
            "expected": 2,
            "evaluated_deflection": 2,
            "evaluated_crack": 2,
            "rows": [
                {"uid": "10", "label": "B1", "story": "+4.50", "section_name": "B60x70", "clear_span_mm": 6000.0, "combination_id": "Grav_Service", "delta_total_mm": 5.0, "total_limit_mm": 12.5, "omega_mm": 0.10, "crack_limit_mm": 0.30, "deflection_status": "Within limit", "crack_status": "Within limit"},
                {"uid": "11", "label": "B2", "story": "+4.50", "section_name": "B60x70", "clear_span_mm": 6000.0, "combination_id": "Grav_Service", "delta_total_mm": 18.0, "total_limit_mm": 12.5, "omega_mm": 0.15, "crack_limit_mm": 0.30, "deflection_status": "Exceeds limit", "crack_status": "Within limit"},
            ],
        }
        report["building_design"]["slab_flexure"] = {
            "expected": 2,
            "evaluated": 2,
            "rows": [{"status": "Within capacity"}, {"status": "Within capacity"}],
        }
        report["building_design"]["slab_serviceability"] = {
            "expected": 2,
            "evaluated_deflection": 2,
            "evaluated_crack": 2,
            "rows": [
                {"uid": "100", "label": "F1", "story": "+4.50", "assigned_mm": 200.0, "ln_mm": 6000.0, "delta_total_mm": 30.0, "total_limit_mm": 25.0, "crack_width_mm": 0.35, "crack_limit_mm": 0.30, "deflection_status": "Exceeds limit", "crack_status": "Exceeds limit"},
                {"uid": "101", "label": "F2", "story": "+4.50", "assigned_mm": 200.0, "ln_mm": 6000.0, "delta_total_mm": 10.0, "total_limit_mm": 25.0, "crack_width_mm": 0.10, "crack_limit_mm": 0.30, "deflection_status": "Within limit", "crack_status": "Within limit"},
            ],
        }
        report["building_design"]["wall_sections"] = {
            "evaluated_axial": 320,
            "axial_limit_exceedances": 0,
            "evaluated_capacity_shear": 320,
            "satisfied_capacity_shear": 320,
            "evaluated_joints": 160,
            "satisfied_joints": 160,
            "evaluated_pmm_boxes": 320,
            "satisfied_pmm_boxes": 320,
            "evaluated_detail_panels": 20,
            "satisfied_detail_panels": 20,
            "conditional_seismic_sections": 48,
            "batch": {"physical_walls": 81},
        }
        report["building_design"]["basement_piers"] = {"physical_panels": 60, "scheduled_panels": 0}
        report["building_design"]["beam_independent_design"]["e2k_modifiers_and_releases"] = {
            "sections": {"B60x70": {"I2MOD": 0.35, "I3MOD": 0.35, "JMOD": 1.0}}
        }
        report["analysis_setup"] = {"status": "BLOCKED"}
        report["analysis_setup_reconciliation"] = {"effective_stiffness": {"status": "MODIFIERS_INCOMPLETE_OR_MISMATCHED"}}

        summary = build_engineer_summary(report)
        # SCWB deduplicated
        scwb = summary["joints_and_scwb"]["scwb"]
        self.assertEqual(scwb["total"], 1)
        self.assertEqual(scwb["raw_entry_count"], 2)
        # Engineer-selected shear preferred (0.5935, 0 exceedances)
        sh = summary["columns"]["column_engineering"]["shear_confinement"]
        self.assertEqual(sh["basis"], "ENGINEER_SELECTED_CAGE")
        self.assertEqual(sh["exceedances"], 0)
        self.assertAlmostEqual(sh["max_ve_vr_ratio"], 0.5935, places=4)
        # Period reference preview computed without mutating Unresolved row
        pref = summary["global_behavior"]["drifts_periods_diaphragm"]["period_table"]["reference_preview"]
        self.assertAlmostEqual(pref["tpa_s"], 0.65331, places=4)
        self.assertAlmostEqual(pref["cap_1_4_tpa_s"], 0.91464, places=4)
        self.assertAlmostEqual(pref["used_over_cap"], 0.557 / pref["cap_1_4_tpa_s"], places=4)
        # V26 & non-qualified beams rich fields
        cb = summary["beams"]["coupling_beams"]["beams"][0]
        self.assertEqual(cb["section"], "400×700")
        self.assertAlmostEqual(cb["tbdy_7_6_8_1_shear_ratio"], 1.024, places=3)
        self.assertEqual(summary["beams"]["non_qualified_status_counts"], {"EXCEEDANCE_DETECTED": 1})
        # Cross-report SLS, Slab, Wall full-qualified separation
        self.assertEqual(summary["beams"]["serviceability"]["deflection_exceedances"], 1)
        self.assertEqual(summary["slabs_and_supports"]["slab_flexure"]["satisfied_count"], 2)
        self.assertEqual(summary["slabs_and_supports"]["slab_serviceability"]["deflection_exceedances"], 1)
        self.assertEqual(summary["slabs_and_supports"]["slab_serviceability"]["crack_exceedances"], 1)
        self.assertEqual(summary["walls_and_joints"]["wall_sections_summary"]["conditional_seismic_sections"], 48)

        html_doc = render_engineer_summary_html(summary, lang="en")
        for token in (
            "ENGINEER_SELECTED_CAGE",
            "0.915",
            "TBDY_7_6_8_2_DIAGONAL_CAGE_REQUIRED",
            "REQUIRED",
            "1.149",
            "deduplicated",
            "1 fail / 2",
            "1 defl · 1 crack",
            "Full qualified 0/320",
            "Full slab design incl. punching remains 0/2",
            "MODIFIERS_INCOMPLETE_OR_MISMATCHED",
        ):
            self.assertIn(token, html_doc)

        tr_doc = render_engineer_summary_html(summary, lang="tr")
        self.assertIn("ZORUNLU", tr_doc)
        self.assertIn("mükerrer temizlendi", tr_doc)


if __name__ == "__main__":
    unittest.main()
