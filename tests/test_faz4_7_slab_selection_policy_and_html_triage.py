"""Focused tests for Faz 4.7: --slab-selection policy (live & offline rebind) and Chapter 6 HTML triage."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tbdy_next import cli
from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering.phase2_supplemental_binder import (
    bind_phase2_sls_shell_inputs,
    rebind_slab_rebar_on_sls_packet,
)
from tbdy_next.engineering.serviceability_checks import evaluate_slab_serviceability
from tbdy_next.engineering.slab_flexure import evaluate_slab_flexure
from tbdy_next.etabs_source_gateway_windows import seal, verify


def _parent_payload() -> dict:
    pts = [
        {"UniqueName": "1", "X": "0.0", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "2", "X": "5.0", "Y": "0.0", "Z": "3.0"},
        {"UniqueName": "3", "X": "5.0", "Y": "6.0", "Z": "3.0"},
        {"UniqueName": "4", "X": "0.0", "Y": "6.0", "Z": "3.0"},
    ]
    area_rows = [
        {"UniqueName": "P1", "Story": "+3.00", "Label": "F1", "PropType": "Slab", "SectProp": "S30"},
        {"UniqueName": "P2", "Story": "+3.00", "Label": "F2", "PropType": "Slab", "SectProp": "S30"},
        {"UniqueName": "P3", "Story": "+3.00", "Label": "F3", "PropType": "Slab", "SectProp": "S60"},
    ]
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {"status": "CAPTURED", "row_count": 4, "rows": pts},
                "Area Assignments - Section Properties": {"status": "CAPTURED", "row_count": 3, "rows": area_rows},
                "Wall Object Connectivity": {"status": "CAPTURED", "row_count": 0, "rows": []},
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


def _beam_cap(parent_sha: str, model_sha: str) -> dict:
    return seal(
        {
            "schema": "tbdy.next.phase2-beam-sls-forces.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "force_source": {"errors": {}, "rowsets": {}},
        }
    )


def _shell_cap(parent_sha: str, model_sha: str) -> dict:
    rows = []
    for uid in ("P1", "P2", "P3"):
        for idx in range(25):
            m_ser = 120.0 if (uid == "P1" and idx == 24) else 25.0
            for case, m11, m22, m12 in (
                ("Grav_Ult", -m_ser * 1.4, -12.0, 2.0),
                ("Grav_Service", -m_ser, -8.0, 1.0),
                ("LC_DL", -15.0, -6.0, 0.5),
                ("LC_SDL", -5.0, -2.0, 0.2),
                ("LC_LL", -5.0, -1.0, 0.3),
            ):
                rows.append(
                    {
                        "UniqueName": uid,
                        "ShellElm": f"{uid}-{idx}",
                        "Joint": str(idx),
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
                    "Slab Property Definitions": {
                        "status": "CAPTURED",
                        "row_count": 2,
                        "rows": [
                            {"Name": "S30", "PropType": "Slab", "Thickness": "0.30", "Material": "C35/45"},
                            {"Name": "S60", "PropType": "Slab", "Thickness": "0.60", "Material": "C35/45"},
                        ],
                    },
                    "Floor Object Connectivity": {
                        "status": "CAPTURED",
                        "row_count": 3,
                        "rows": [
                            {"UniqueName": uid, "Order": "None", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"}
                            for uid in ("P1", "P2", "P3")
                        ],
                    },
                    "Element Forces - Area Shells": {
                        "status": "CAPTURED",
                        "row_count": len(rows),
                        "rows": rows,
                    },
                }
            },
        }
    )


class Faz47SlabSelectionPolicyAndHtmlTriageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.parent_sha = "a" * 64
        self.model_sha = "b" * 64
        self.parent = _parent_payload()
        self.beam_cap = _beam_cap(self.parent_sha, self.model_sha)
        self.shell_cap = _shell_cap(self.parent_sha, self.model_sha)

    def test_structured_policy_matches_live_bind_and_offline_rebind_bit_exact(self) -> None:
        policy = {
            "by_uid": {"P2": {"phi_mm": 14.0, "s_mm": 150.0, "rho_prime": 0.003}},
            "by_section": {
                "S30": {"phi_mm": 12.0, "s_mm": 150.0, "rho_prime": 0.002},
                "S60": {"phi_mm": 16.0, "s_mm": 150.0, "rho_prime": 0.002},
            },
            "default": {"phi_mm": 10.0, "s_mm": 150.0},
        }
        # Live bind with policy
        live_pkt = bind_phase2_sls_shell_inputs(
            self.parent, self.parent_sha, self.beam_cap, self.shell_cap, slab_rebar_map=policy
        )
        # Default bind then offline rebind
        base_pkt = bind_phase2_sls_shell_inputs(
            self.parent, self.parent_sha, self.beam_cap, self.shell_cap
        )
        self.assertEqual(base_pkt["summary"]["ts500_min_rho_violated_panel_count"], 3)
        rebound = rebind_slab_rebar_on_sls_packet(base_pkt, self.parent, policy)
        verify(rebound)
        self.assertEqual(rebound["summary"]["ts500_min_rho_violated_panel_count"], 0)

        # Priority: by_uid (P2: 14) > by_section (P1: 12, P3: 16) > default
        for uid, expected_phi in (("P1", 12.0), ("P2", 14.0), ("P3", 16.0)):
            fp_live = live_pkt["slab_flexure_inputs"]["panels"][uid]
            fp_reb = rebound["slab_flexure_inputs"]["panels"][uid]
            self.assertEqual(fp_reb["phi_1_mm"], expected_phi)
            self.assertEqual(fp_reb["s_1_mm"], 150.0)
            self.assertEqual(fp_reb["cage_revision"], "DESIGN_SLAB_MESH")
            self.assertEqual(fp_reb, fp_live)

            sp_live = live_pkt["slab_serviceability_inputs"]["panels"][uid]
            sp_reb = rebound["slab_serviceability_inputs"]["panels"][uid]
            self.assertAlmostEqual(sp_reb["delta_ig_mm"], sp_live["delta_ig_mm"], places=12)
            self.assertAlmostEqual(sp_reb["lambda_delta_ig_mm"], sp_live["lambda_delta_ig_mm"], places=12)
            self.assertAlmostEqual(sp_reb["crack_sigma_s_mpa"], sp_live["crack_sigma_s_mpa"], places=12)
            self.assertFalse(sp_reb["ts500_min_rho_violated"])
            self.assertEqual(sp_reb["fe_singularity_suspected"], sp_live["fe_singularity_suspected"])

    def test_malformed_policy_fails_closed(self) -> None:
        base_pkt = bind_phase2_sls_shell_inputs(
            self.parent, self.parent_sha, self.beam_cap, self.shell_cap
        )
        for bad in (
            {"by_section": {"S30": {"phi_mm": -10.0, "s_mm": 150.0}}},
            {"by_section": {"S30": {"phi_mm": 12.0, "s_mm": 0.0}}},
            {"by_uid": {"P1": "phi12"}},
        ):
            with self.assertRaisesRegex(ValueError, "SLAB_SELECTION_POLICY_INVALID"):
                rebind_slab_rebar_on_sls_packet(base_pkt, self.parent, bad)

    def test_cli_run_project_forwards_slab_selection_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            src = tdir / "src.json"
            sel = tdir / "slab_sel.json"
            src.write_text("{}", encoding="utf-8")
            sel.write_text(json.dumps({"default": {"phi_mm": 12.0, "s_mm": 150.0}}), encoding="utf-8")
            with mock.patch("tbdy_next.project_runner.run_project", return_value=(0, {"ok": True})) as m:
                rc = cli.main(
                    [
                        "run-project",
                        "--source",
                        str(src),
                        "--out",
                        str(tdir / "out"),
                        "--slab-selection",
                        str(sel),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertEqual(m.call_args.kwargs["slab_selection_path"], sel)

    def test_chapter6_html_has_no_stale_320_literal_and_renders_sls_triage(self) -> None:
        base_pkt = bind_phase2_sls_shell_inputs(
            self.parent, self.parent_sha, self.beam_cap, self.shell_cap
        )
        source = {
            **self.parent,
            "column_axial": {
                "r10_source": {
                    "table_reads": {"Slab Property Definitions": base_pkt["slab_property_definitions"]}
                }
            },
            "slab_flexure_inputs": base_pkt["slab_flexure_inputs"],
            "slab_serviceability_inputs": base_pkt["slab_serviceability_inputs"],
        }
        flex = evaluate_slab_flexure(source)
        ssls = evaluate_slab_serviceability(source)
        ssls["excluded_wall_with_slab_section_count"] = 45
        summary = build_engineer_summary(
            {
                "building_design": {
                    "slab_flexure": flex,
                    "slab_serviceability": ssls,
                    "wall_sections_summary": {
                        "evaluated_axial": 64,
                        "evaluated_capacity_shear": 64,
                        "satisfied_capacity_shear": 64,
                        "physical_walls": 20,
                        "multi_panel_walls": 12,
                        "multi_panel_scheduled": 0,
                        "piers": [],
                    },
                }
            }
        )
        summary["walls_and_joints"]["wall_sections_summary"] = {
            "evaluated_axial": 64,
            "evaluated_capacity_shear": 64,
            "satisfied_capacity_shear": 64,
            "physical_walls": 20,
            "multi_panel_walls": 12,
            "multi_panel_scheduled": 0,
            "piers": [],
        }
        html = render_engineer_summary_html(summary)
        self.assertNotIn("320/320", html)
        self.assertIn("0/20", html)
        self.assertIn("Excluded Walls w/ Slab Section", html)
        self.assertIn("SLS Triage (Fail-Closed)", html)
        self.assertIn("FE-spike", html)
        self.assertIn("rho&lt;0.002", html)


if __name__ == "__main__":
    unittest.main()
