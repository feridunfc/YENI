"""VS5 (GAP-011): C29 applicability, independent mat foundation continuation, and detailing projections."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering.c29_joint_detail import evaluate_c29_joint_detail
from tbdy_next.engineering.confinement_regions import frame_confinement
from tbdy_next.engineering.support_disposition import FAIL, HOLD, PASS, support_dispositions
from tbdy_next.reporting_docx import render_docx_projection


def _table(fields, rows, *, units=None, table_version=1):
    return {
        "status": "CAPTURED",
        "fields": list(fields),
        "row_count": len(rows),
        "rows": [dict(zip(fields, row)) for row in rows],
        "field_metadata": {
            "status": "OK",
            "field_keys": list(fields),
            "units_by_field": dict(units or {}),
            "table_version": table_version,
        },
    }


def _mat_source(*, mat_thickness_m=0.5, sloped_mat=False, t2_m=0.4, t3_m=0.6):
    z4 = 0.25 if sloped_mat else 0.0
    points = _table(
        ("UniqueName", "Story", "X", "Y", "Z"),
        [
            ("P1", "Base", "0", "0", "0"),
            ("P2", "Story1", "0", "0", "3.0"),
            ("P3", "Base", "1", "0", "0"),
            ("P4", "Base", "1", "1", "0"),
            ("P5", "Base", "0", "1", str(z4)),
        ],
        units={"X": "m", "Y": "m", "Z": "m"},
    )
    area_assignments = _table(
        ("UniqueName", "Story", "Label", "PropType", "SectProp"),
        [("F1", "Base", "M1", "Slab", "MAT50")],
    )
    slab_defs = _table(
        ("Name", "PropType", "ModelType", "Thickness"),
        [("MAT50", "Mat", "Shell-Thin", str(mat_thickness_m))],
        units={"Thickness": "m"},
    )
    floors = _table(
        ("UniqueName", "Story", "FloorBay", "UniquePt1", "UniquePt2", "UniquePt3", "UniquePt4", "CurvedEdges"),
        [("F1", "Base", "M1", "P1", "P3", "P4", "P5", "0")],
    )
    area_elms = _table(
        ("Story", "ElmName", "ObjType", "ObjName", "ObjLabel", "ElmJt1", "ElmJt2", "ElmJt3", "ElmJt4"),
        [("Base", "A1", "Floor", "F1", "M1", "P1", "P3", "P4", "P5")],
    )
    frame_ass = _table(
        ("UniqueName", "AnalysisSect"),
        [("C1", "COL40x60")],
    )
    rect_secs = _table(
        ("Name", "t2", "t3"),
        [("COL40x60", str(t2_m), str(t3_m))],
        units={"t2": "m", "t3": "m"},
    )
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": points,
                "Area Assignments - Section Properties": area_assignments,
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Slab Property Definitions": slab_defs,
                    "Floor Object Connectivity": floors,
                    "Objects and Elements - Areas": area_elms,
                }
            }
        },
        "geometry_capture": {
            "tables": {
                "FRAME_ASSIGNMENTS": frame_ass,
                "RECTANGULAR_SECTIONS": rect_secs,
            }
        },
    }


def _c29_source(col_rows, *, pt_status="CAPTURED"):
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {"status": pt_status, "rows": []},
            }
        },
        "geometry_capture": {
            "tables": {
                "COLUMN_CONNECTIVITY": {"status": "CAPTURED", "rows": col_rows},
            }
        },
    }


class TestVs5Gap011(unittest.TestCase):
    def test_c29_unrelated_bay_or_id_collision_is_not_applicable(self):
        cases = [
            ("mesa_col_29", [{"UniqueName": "29", "ColumnBay": "C29"}], {}),
            ("tdv_col_412", [{"UniqueName": "412", "ColumnBay": "C29"}], {}),
            (
                "foreign_uid_64_bay_c12",
                [{"UniqueName": "64", "ColumnBay": "C12"}],
                {"64": {"member_id": "64"}},
            ),
        ]
        for name, col_rows, r10_members in cases:
            with self.subTest(name=name):
                detail = evaluate_c29_joint_detail(
                    _c29_source(col_rows),
                    {"r10_live": {"per_member": r10_members}, "beam_r10": {"beams": []}},
                    {"columns": []},
                )
                self.assertEqual(detail["status"], "NOT_APPLICABLE_OUTSIDE_C29_STACK")
                self.assertIs(detail["applicability_proven"], True)
                self.assertEqual(detail["reason"], "MODEL_HAS_NO_C29_STACK")

    def test_c29_genuine_stack_incomplete_still_fails_closed(self):
        detail = evaluate_c29_joint_detail(
            _c29_source([{"UniqueName": "225", "ColumnBay": "C29"}]),
            {"r10_live": {"per_member": {}}, "beam_r10": {"beams": []}},
            {"columns": []},
        )
        self.assertEqual(detail["status"], "C29_GEOMETRY_OR_CAGE_UNBOUND")
        self.assertIs(detail["applicability_proven"], False)
        self.assertEqual(detail["reason"], "C29_R10_COLUMNS_INCOMPLETE:225,142,64")

    def test_independent_mat_continuation_sufficient_keeps_hold_and_populates_supports(self):
        source = _mat_source(mat_thickness_m=0.5, t2_m=0.4, t3_m=0.6)
        columns = {"C1": {"ColumnBay": "C1", "Story": "Story1", "UniquePtI": "P1", "UniquePtJ": "P2"}}
        stages = {"r10_live": {"per_member": {"C1": {"confinement_regions": {"status": "HOLD", "reason": "MODEL_CLEAR_LENGTH_UNRESOLVED"}}}}}

        fc = frame_confinement(source, columns, {}, stages)
        col = fc["columns"][0]
        self.assertEqual(col["status"], "HOLD")
        self.assertEqual(col["reason"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        cont = col["foundation_continuation"]
        self.assertEqual(cont["basis"], "INDEPENDENT_MAT_MESH_CONTACT")
        self.assertEqual(cont["required_mm"], 400.0)
        self.assertEqual(cont["model_depth_mm"], 500.0)
        self.assertTrue(cont["gross_depth_sufficient"])
        self.assertEqual(len(cont["interfaces"]), 1)

        detail = {"status": "NOT_APPLICABLE_OUTSIDE_C29_STACK", "applicability_proven": True}
        sd = support_dispositions(None, fc, detail, {"input_sha256": "abc"})
        self.assertEqual(sd["status"], HOLD)
        self.assertEqual(len(sd["supports"]), 1)
        self.assertEqual(sd["supports"][0]["continuation_status"], PASS)
        self.assertEqual(sd["supports"][0]["status"], HOLD)

    def test_independent_mat_continuation_insufficient_escalates_and_propagates_fail(self):
        source = _mat_source(mat_thickness_m=0.5, t2_m=0.6, t3_m=0.8)
        columns = {"C1": {"ColumnBay": "C1", "Story": "Story1", "UniquePtI": "P1", "UniquePtJ": "P2"}}
        stages = {"r10_live": {"per_member": {"C1": {"confinement_regions": {"status": "HOLD", "reason": "MODEL_CLEAR_LENGTH_UNRESOLVED"}}}}}

        fc = frame_confinement(source, columns, {}, stages)
        col = fc["columns"][0]
        self.assertEqual(col["status"], "NUMERICAL_EXCEEDANCE")
        self.assertEqual(col["reason"], "FOUNDATION_DEPTH_BELOW_CONTINUATION")
        self.assertEqual(col["tie_schedule_hold_reason"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        self.assertFalse(col["foundation_continuation"]["gross_depth_sufficient"])

        detail = {"status": "NOT_APPLICABLE_OUTSIDE_C29_STACK", "applicability_proven": True}
        sd = support_dispositions(None, fc, detail, {"input_sha256": "abc"})
        self.assertEqual(sd["status"], FAIL)
        self.assertEqual(sd["supports"][0]["continuation_status"], FAIL)
        self.assertEqual(sd["supports"][0]["status"], FAIL)

    def test_sloped_mat_is_rejected_fail_closed(self):
        source = _mat_source(mat_thickness_m=0.5, sloped_mat=True, t2_m=0.4, t3_m=0.6)
        columns = {"C1": {"ColumnBay": "C1", "Story": "Story1", "UniquePtI": "P1", "UniquePtJ": "P2"}}
        stages = {"r10_live": {"per_member": {"C1": {"confinement_regions": {"status": "HOLD", "reason": "MODEL_CLEAR_LENGTH_UNRESOLVED"}}}}}

        fc = frame_confinement(source, columns, {}, stages)
        self.assertNotIn("foundation_continuation", fc["columns"][0])
        self.assertEqual(fc["columns"][0]["status"], "HOLD")

    def test_wall_coupled_and_existing_continuation_are_preserved(self):
        source = _mat_source(mat_thickness_m=0.3, t2_m=0.6, t3_m=0.8)
        existing = {"required_mm": 600.0, "model_depth_mm": 700.0, "gross_depth_sufficient": True, "interfaces": []}
        columns = {
            "C_WALL": {"ColumnBay": "CW", "Story": "Story1", "UniquePtI": "P1", "UniquePtJ": "P2"},
            "C_EXIST": {"ColumnBay": "CE", "Story": "Story1", "UniquePtI": "P1", "UniquePtJ": "P2"},
        }
        stages = {
            "r10_live": {
                "per_member": {
                    "C_WALL": {"confinement_regions": {"status": "HOLD", "reason": "ETABS_WALL_COUPLED_COLUMN_MESH"}},
                    "C_EXIST": {"confinement_regions": {"status": "SCHEDULE_CALCULATED", "foundation_continuation": existing}},
                }
            }
        }
        fc = frame_confinement(source, columns, {}, stages)
        by_id = {c["member_id"]: c for c in fc["columns"]}
        self.assertNotIn("foundation_continuation", by_id["C_WALL"])
        self.assertEqual(by_id["C_EXIST"]["foundation_continuation"], existing)
        self.assertEqual(by_id["C_EXIST"]["status"], "SCHEDULE_CALCULATED")

    def test_engineer_summary_and_docx_project_anchorage_and_foundation_continuation(self):
        report = {
            "run_id": "RUN-VS5-TEST",
            "model": "TEST.EDB",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "building_design": {
                "beam_count": 2,
                "beam_independent_design": {
                    "beam_count": 2,
                    "qualified_beam_count": 1,
                    "end_anchorage_counts": {
                        "CONTINUOUS_THROUGH_COLUMN_OK": 1,
                        "HEADED_BAR_REQUIRED_IN_COLUMN": 2,
                        "JOINT_BAR_DIAMETER_EXCEEDS_HK_OVER_20": 1,
                    },
                    "end_topology_counts": {"COLUMN_FACE": 4},
                    "beams": [],
                },
                "frame_confinement": {
                    "columns": [
                        {
                            "member_id": "C1",
                            "foundation_continuation": {
                                "required_mm": 400.0,
                                "model_depth_mm": 500.0,
                                "gross_depth_sufficient": True,
                                "interfaces": [{"sufficient": True}, {"sufficient": True}],
                            },
                        },
                        {
                            "member_id": "C2",
                            "foundation_continuation": {
                                "required_mm": 600.0,
                                "model_depth_mm": 500.0,
                                "gross_depth_sufficient": False,
                                "interfaces": [{"sufficient": False}],
                            },
                        },
                    ],
                    "beams": [
                        {"status": "SCHEDULE_CALCULATED"},
                        {"status": "HOLD"},
                    ],
                },
                "c29_joint_detail": {
                    "status": "NOT_APPLICABLE_OUTSIDE_C29_STACK",
                    "applicability_proven": True,
                },
            },
        }
        summary = build_engineer_summary(report)
        self.assertEqual(summary["beams"]["special_anchorage_required_ends"], 3)
        self.assertEqual(summary["beams"]["confinement_schedule_counts"], {"total": 2, "scheduled": 1, "exceedance": 0, "hold": 1})
        cont = summary["slabs_and_supports"]["foundation_continuation"]
        self.assertEqual(cont["evaluated_columns"], 2)
        self.assertEqual(cont["sufficient_columns"], 1)
        self.assertEqual(cont["failed_columns"], 1)
        self.assertEqual(cont["total_interfaces"], 3)
        self.assertEqual(cont["failed_interfaces"], 1)
        self.assertEqual(cont["min_margin_mm"], -100.0)

        html = render_engineer_summary_html(summary)
        self.assertIn("Beam-End Anchorage", html)
        self.assertIn("HEADED_BAR_REQUIRED_IN_COLUMN", html)
        self.assertIn("Foundation continuation (TBDY 7.3.4.1)", html)

        try:
            from docx import Document
        except ModuleNotFoundError:
            self.skipTest("optional python-docx extra not installed")

        with tempfile.TemporaryDirectory() as tmp:
            tpl = Path(tmp) / "tpl.docx"
            out = Path(tmp) / "out.docx"
            doc = Document()
            doc.add_heading("Test Template", level=1)
            doc.save(tpl)
            res = render_docx_projection(summary, tpl, out)
            self.assertIn("walls_and_joints_summary", res["tables_populated"])
            generated = Document(out)
            joined = "\n".join(c.text for t in generated.tables for r in t.rows for c in r.cells)
            self.assertIn("Özel Mesnet Ankrajı / Donatı Detayı Gereken Uç", joined)
            self.assertIn("3 / 4", joined)
            self.assertIn("Temel Sürekliliği (TBDY 7.3.4.1)", joined)
            self.assertIn("1 / 2 kolon (1 aşım, 3 arayüz)", joined)


if __name__ == "__main__":
    unittest.main()
