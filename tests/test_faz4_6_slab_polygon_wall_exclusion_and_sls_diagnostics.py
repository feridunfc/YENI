"""Focused tests for Faz 4.6: multi-row Floor Object Connectivity, WallWithSlabSection exclusion, and fail-closed slab SLS diagnostics."""
from __future__ import annotations

import unittest

from tbdy_next.engineer_summary_report import build_engineer_summary
from tbdy_next.engineering.phase2_supplemental_binder import (
    _edge_length_mm,
    _floor_polygon_points,
    _panel_span_mm,
    bind_phase2_sls_shell_inputs,
)
from tbdy_next.engineering.serviceability_checks import evaluate_slab_serviceability
from tbdy_next.engineering.slab_flexure import evaluate_slab_flexure
from tbdy_next.etabs_source_gateway_windows import seal


def _base_points() -> dict[str, tuple[float, float, float]]:
    return {
        "1": (0.0, 0.0, 3.0),
        "2": (4.0, 0.0, 3.0),
        "3": (4.0, 5.0, 3.0),
        "4": (0.0, 5.0, 3.0),
        # 5-vertex L/notched polygon with a 150 mm notch edge (2->2a)
        "10": (0.0, 0.0, 3.0),
        "11": (5.0, 0.0, 3.0),
        "12": (5.0, 0.15, 3.0),
        "13": (5.0, 4.0, 3.0),
        "14": (0.0, 4.0, 3.0),
    }


def _make_parent_payload(*, include_wall_with_slab: bool = True, wall_uid: str = "W10") -> dict:
    pts = [
        {"UniqueName": k, "X": str(v[0]), "Y": str(v[1]), "Z": str(v[2])}
        for k, v in _base_points().items()
    ]
    area_rows = [
        {"UniqueName": "S4", "Story": "+3.00", "Label": "F4", "PropType": "Slab", "SectProp": "D20"},
        {"UniqueName": "S5", "Story": "+3.00", "Label": "F5", "PropType": "Slab", "SectProp": "D30"},
    ]
    wall_rows = []
    if include_wall_with_slab:
        area_rows.append(
            {"UniqueName": wall_uid, "Story": "+3.00", "Label": "MW1", "PropType": "Slab", "SectProp": "D20"}
        )
        wall_rows.append({"UniqueName": wall_uid, "Story": "+3.00", "WallBay": "MW1"})
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {"status": "CAPTURED", "row_count": len(pts), "rows": pts},
                "Area Assignments - Section Properties": {
                    "status": "CAPTURED",
                    "row_count": len(area_rows),
                    "rows": area_rows,
                },
                "Wall Object Connectivity": {
                    "status": "CAPTURED",
                    "row_count": len(wall_rows),
                    "rows": wall_rows,
                },
            }
        },
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {"status": "CAPTURED", "row_count": 0, "rows": []},
                "FRAME_ASSIGNMENTS": {"status": "CAPTURED", "row_count": 0, "rows": []},
                "RECTANGULAR_SECTIONS": {"status": "CAPTURED", "row_count": 0, "rows": []},
            }
        },
    }


def _make_beam_capture(parent_sha: str, model_sha: str) -> dict:
    return seal(
        {
            "schema": "tbdy.next.phase2-beam-sls-forces.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "force_source": {"errors": {}, "rowsets": {}},
        }
    )


def _make_shell_capture(parent_sha: str, model_sha: str, *, spike_s4: bool = True, wall_uid: str = "W10") -> dict:
    shell_rows = []
    # 25 nodes on S4: 24 at 20 kNm/m, 1 spike at 180 kNm/m (p95 index 23 = 20, peak/p95 = 9.0 > 2.0) when spike_s4=True
    for idx in range(25):
        m_ser = 180.0 if (spike_s4 and idx == 24) else 20.0
        for case, m11, m22, m12 in (
            ("Grav_Ult", -m_ser * 1.4, -10.0, 2.0),
            ("Grav_Service", -m_ser, -8.0, 1.0),
            ("LC_DL", -12.0, -5.0, 0.5),
            ("LC_SDL", -4.0, -2.0, 0.2),
            ("LC_LL", -4.0, -1.0, 0.3),
        ):
            shell_rows.append(
                {
                    "UniqueName": "S4",
                    "ShellElm": f"S4-{idx}",
                    "Joint": str(idx),
                    "OutputCase": case,
                    "M11": str(m11),
                    "M22": str(m22),
                    "M12": str(m12),
                }
            )
    # 20 uniform nodes on S5 (peak/p95 = 1.0 <= 2.0, thick D30 h=300mm -> rho_min violated with default phi10/150)
    for idx in range(20):
        for case, m11, m22, m12 in (
            ("Grav_Ult", -30.0, -15.0, 1.0),
            ("Grav_Service", -22.0, -10.0, 0.8),
            ("LC_DL", -12.0, -6.0, 0.4),
            ("LC_SDL", -4.0, -2.0, 0.1),
            ("LC_LL", -6.0, -2.0, 0.3),
        ):
            shell_rows.append(
                {
                    "UniqueName": "S5",
                    "ShellElm": f"S5-{idx}",
                    "Joint": str(idx),
                    "OutputCase": case,
                    "M11": str(m11),
                    "M22": str(m22),
                    "M12": str(m12),
                }
            )
    # Vertical wall with Slab section (should be excluded)
    shell_rows.append(
        {
            "UniqueName": wall_uid,
            "ShellElm": f"{wall_uid}-1",
            "Joint": "0",
            "OutputCase": "Grav_Ult",
            "M11": "-10.0",
            "M22": "-5.0",
            "M12": "0.0",
        }
    )

    return seal(
        {
            "schema": "tbdy.next.phase2-shell-diaphragm-raft.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "tables": {
                "table_reads": {
                    "Slab Property Definitions": {
                        "status": "CAPTURED",
                        "row_count": 2,
                        "rows": [
                            {"Name": "D20", "PropType": "Slab", "Thickness": "0.20", "Material": "C35/45"},
                            {"Name": "D30", "PropType": "Slab", "Thickness": "0.30", "Material": "C35/45"},
                        ],
                    },
                    "Floor Object Connectivity": {
                        "status": "CAPTURED",
                        "row_count": 4,
                        "rows": [
                            {"UniqueName": "S4", "Order": "None", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"},
                            # Out-of-order multi-row 5-vertex polygon S5; last row (Order=2) has only 1 point!
                            {"UniqueName": "S5", "Order": "2", "UniquePt1": "14", "UniquePt2": "None", "UniquePt3": "None", "UniquePt4": "None"},
                            {"UniqueName": "S5", "Order": "1", "UniquePt1": "10", "UniquePt2": "11", "UniquePt3": "12", "UniquePt4": "13"},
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


class Faz46SlabPolygonWallExclusionAndSlsDiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.parent_sha = "a" * 64
        self.model_sha = "b" * 64

    def test_multi_row_polygon_aggregation_and_span(self) -> None:
        pts = _base_points()
        shell_tables = _make_shell_capture(self.parent_sha, self.model_sha)["tables"]["table_reads"]
        polys = _floor_polygon_points(shell_tables)
        self.assertEqual(polys["S4"], ["1", "2", "3", "4"])
        self.assertEqual(polys["S5"], ["10", "11", "12", "13", "14"])
        # 4-vertex rectangle stays bit-identical to _edge_length_mm
        self.assertEqual(_panel_span_mm(polys["S4"], pts), _edge_length_mm(polys["S4"], pts))
        self.assertAlmostEqual(_panel_span_mm(polys["S4"], pts), 4000.0)
        # 5-vertex notched polygon uses horizontal bbox min (4000 mm), NOT the 150 mm notch edge
        self.assertAlmostEqual(_edge_length_mm(polys["S5"], pts), 150.0)
        self.assertAlmostEqual(_panel_span_mm(polys["S5"], pts), 4000.0)

    def test_wall_with_slab_section_excluded_and_reported_only_when_nonzero(self) -> None:
        parent = _make_parent_payload(include_wall_with_slab=True)
        beam_cap = _make_beam_capture(self.parent_sha, self.model_sha)
        shell_cap = _make_shell_capture(self.parent_sha, self.model_sha)
        packet = bind_phase2_sls_shell_inputs(parent, self.parent_sha, beam_cap, shell_cap)
        self.assertEqual(packet["summary"]["slab_flexure_panel_count"], 2)
        self.assertEqual(packet["summary"]["slab_serviceability_panel_count"], 2)
        self.assertEqual(packet["summary"]["excluded_wall_with_slab_section_count"], 1)
        self.assertNotIn("W10", packet["slab_flexure_inputs"]["panels"])
        self.assertNotIn("W10", packet["slab_serviceability_inputs"]["panels"])

        source = {
            **parent,
            "column_axial": {
                "r10_source": {
                    "table_reads": {"Slab Property Definitions": packet["slab_property_definitions"]}
                }
            },
            "slab_flexure_inputs": packet["slab_flexure_inputs"],
            "slab_serviceability_inputs": packet["slab_serviceability_inputs"],
        }
        flex = evaluate_slab_flexure(source)
        self.assertEqual(flex["expected"], 2)
        self.assertEqual(flex["evaluated"] + flex.get("fe_singularity_held_count", 0), 2)
        self.assertEqual(flex["fe_singularity_held_count"], 1)
        self.assertEqual(flex["excluded_wall_with_slab_section_count"], 1)

        ssls = evaluate_slab_serviceability(source)
        self.assertEqual(ssls["expected"], 2)
        self.assertEqual(ssls["evaluated_deflection"] + ssls.get("fe_singularity_held_count", 0), 2)
        self.assertEqual(ssls["fe_singularity_held_count"], 1)
        self.assertEqual(ssls["excluded_wall_with_slab_section_count"], 1)

        # When zero walls have Slab section, excluded count key MUST be omitted
        parent_no_wall = _make_parent_payload(include_wall_with_slab=False)
        packet_nw = bind_phase2_sls_shell_inputs(parent_no_wall, self.parent_sha, beam_cap, shell_cap)
        self.assertNotIn("excluded_wall_with_slab_section_count", packet_nw["summary"])
        source_nw = {
            **parent_no_wall,
            "column_axial": {
                "r10_source": {
                    "table_reads": {"Slab Property Definitions": packet_nw["slab_property_definitions"]}
                }
            },
            "slab_flexure_inputs": packet_nw["slab_flexure_inputs"],
            "slab_serviceability_inputs": packet_nw["slab_serviceability_inputs"],
        }
        self.assertNotIn("excluded_wall_with_slab_section_count", evaluate_slab_flexure(source_nw))
        self.assertNotIn("excluded_wall_with_slab_section_count", evaluate_slab_serviceability(source_nw))

    def test_fe_singularity_flag_is_fail_closed_and_rho_min_respects_override(self) -> None:
        parent = _make_parent_payload(include_wall_with_slab=True)
        beam_cap = _make_beam_capture(self.parent_sha, self.model_sha)
        shell_spike = _make_shell_capture(self.parent_sha, self.model_sha, spike_s4=True)
        shell_unif = _make_shell_capture(self.parent_sha, self.model_sha, spike_s4=False)

        pkt_spike = bind_phase2_sls_shell_inputs(parent, self.parent_sha, beam_cap, shell_spike)
        s4 = pkt_spike["slab_serviceability_inputs"]["panels"]["S4"]
        s5 = pkt_spike["slab_serviceability_inputs"]["panels"]["S5"]
        self.assertTrue(s4["fe_singularity_suspected"])
        self.assertGreater(s4["m_ser_peak_to_p95_ratio"], 2.0)
        self.assertFalse(s4["ts500_min_rho_violated"])  # h=200mm, phi10/150 -> rho=0.00262 >= 0.002
        self.assertFalse(s5["fe_singularity_suspected"])
        self.assertTrue(s5["ts500_min_rho_violated"])  # h=300mm, phi10/150 -> rho=0.00174 < 0.002
        self.assertEqual(pkt_spike["summary"]["fe_singularity_suspected_panel_count"], 1)
        self.assertEqual(pkt_spike["summary"]["ts500_min_rho_violated_panel_count"], 1)

        # Verify exceedance status is NOT hidden/clipped by FE singularity flag
        source = {
            **parent,
            "column_axial": {
                "r10_source": {
                    "table_reads": {"Slab Property Definitions": pkt_spike["slab_property_definitions"]}
                }
            },
            "slab_flexure_inputs": pkt_spike["slab_flexure_inputs"],
            "slab_serviceability_inputs": pkt_spike["slab_serviceability_inputs"],
        }
        ssls = evaluate_slab_serviceability(source)
        by_uid = {r["uid"]: r for r in ssls["rows"]}
        self.assertEqual(by_uid["S4"]["deflection_status"], "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED")
        self.assertEqual(by_uid["S4"]["crack_status"], "HOLD_FE_CORNER_SINGULARITY_STRIP_REQUIRED")
        self.assertEqual(by_uid["S4"]["raw_deflection_status"], "Exceeds limit")
        self.assertEqual(by_uid["S4"]["raw_crack_status"], "Exceeds limit")
        self.assertTrue(by_uid["S4"]["fe_singularity_held"])
        self.assertTrue(by_uid["S4"]["fe_singularity_suspected"])

        # Uniform high moment sets fe_singularity_suspected=False
        pkt_unif = bind_phase2_sls_shell_inputs(parent, self.parent_sha, beam_cap, shell_unif)
        self.assertFalse(pkt_unif["slab_serviceability_inputs"]["panels"]["S4"]["fe_singularity_suspected"])

        # Rebar override phi14/150 on thick D30 clears ts500_min_rho_violated
        pkt_ov = bind_phase2_sls_shell_inputs(
            parent,
            self.parent_sha,
            beam_cap,
            shell_spike,
            slab_rebar_map={"S5": {"phi_mm": 14.0, "s_mm": 150.0}},
        )
        self.assertFalse(pkt_ov["slab_serviceability_inputs"]["panels"]["S5"]["ts500_min_rho_violated"])

    def test_engineer_summary_surfaces_diagnostics_and_excluded_count(self) -> None:
        parent = _make_parent_payload(include_wall_with_slab=True)
        beam_cap = _make_beam_capture(self.parent_sha, self.model_sha)
        shell_cap = _make_shell_capture(self.parent_sha, self.model_sha, spike_s4=True)
        pkt = bind_phase2_sls_shell_inputs(parent, self.parent_sha, beam_cap, shell_cap)
        source = {
            **parent,
            "column_axial": {
                "r10_source": {
                    "table_reads": {"Slab Property Definitions": pkt["slab_property_definitions"]}
                }
            },
            "slab_flexure_inputs": pkt["slab_flexure_inputs"],
            "slab_serviceability_inputs": pkt["slab_serviceability_inputs"],
        }
        flex = evaluate_slab_flexure(source)
        ssls = evaluate_slab_serviceability(source)
        summary = build_engineer_summary(
            {
                "building_design": {
                    "slab_flexure": flex,
                    "slab_serviceability": ssls,
                }
            }
        )
        sf_sum = summary["slabs_and_supports"]["slab_flexure"]
        ss_sum = summary["slabs_and_supports"]["slab_serviceability"]
        self.assertEqual(sf_sum["excluded_wall_with_slab_section_count"], 1)
        self.assertEqual(ss_sum["excluded_wall_with_slab_section_count"], 1)
        self.assertEqual(ss_sum["fe_singularity_suspected_exceedances"], 1)
        self.assertEqual(ss_sum["fe_singularity_held_count"], 1)
        self.assertIn("ts500_min_rho_violated_exceedances", ss_sum)
        top0 = ss_sum["top_fe_singularity_holds"][0]
        self.assertEqual(top0["uid"], "S4")
        self.assertTrue(top0["fe_singularity_suspected"])
        self.assertTrue(top0["fe_singularity_held"])


if __name__ == "__main__":
    unittest.main()
