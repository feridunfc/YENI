"""VS-D tests: collinear slab rectangle simplification, reason categories, project_basis seal/runner wiring, and clear-length diagnostics."""
from __future__ import annotations

import base64
from hashlib import sha256
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.project_basis import (
    compute_bys,
    compute_dts,
    extract_runner_inputs_from_project_basis,
    validate_and_seal_project_basis,
    verify_project_basis_record,
)
from tbdy_next.engineering.seismic_profile import FIELDS as SEISMIC_FIELDS, normalize_values
from tbdy_next.engineering.slab_thickness import _classify_slab_thickness_reason, slab_thickness
from tbdy_next.project_runner import merge_project_parameters


def _table(table_key, rows, units=None):
    fields = list(rows[0].keys()) if rows else []
    return {
        "status": "CAPTURED",
        "table_key": table_key,
        "fields": fields,
        "row_count": len(rows),
        "rows": rows,
        "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": units or {}},
    }


def _build_slab_source(area_nodes: str, coords: dict[str, tuple[float, float]], beams: list[tuple[str, str]],
                       *, cardinal: str = "TOP", thickness: str = "0.12"):
    n = len(area_nodes.split())
    sections = {
        "CONTROLS": ["UNITS KN M C"],
        "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3", "STORY Base ELEV 0"],
        "FRAME SECTIONS": ['FRAMESECTION R SHAPE "Concrete Rectangular" D 0.6 B 0.5'],
        "POINT COORDINATES": [f"POINT {k} {x} {y}" for k, (x, y) in coords.items()],
        "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
        "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams],
        "AREA CONNECTIVITIES": [f"AREA P FLOOR {n} {area_nodes}" + " 0" * n],
        "AREA ASSIGNS": [f"AREAASSIGN P Level SECTION Plate CARDINALPOINT {cardinal}"],
        "SLAB PROPERTIES": [f"SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS {thickness}"],
        "SHELL OBJECT LOADS": ["AREALOAD P Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0"],
        "POINT OBJECT LOADS": [],
        "END OF MODEL FILE": [],
    }
    raw = "\n".join(f"$ {k}\n" + "\n".join(v) for k, v in sections.items()).encode()
    frames = [
        {"UniqueName": str(500 + i), "Label": k, "Story": "Level", "Type": "Beam", "AnalysisSect": "R", "AxisAngle": "0"}
        for i, (k, _) in enumerate(beams)
    ]
    source = {
        "analysis_archive": {
            "model_export_base64": base64.b64encode(raw).decode(),
            "observed_edb_sha256": "a" * 64,
            "source_data_sha256": "b" * 64,
        },
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Area Assignments - Section Properties": _table(
                    "Area Assignments - Section Properties",
                    [{"UniqueName": "71", "Label": "P", "Story": "Level", "PropType": "Slab", "SectProp": "Plate"}],
                )
            }
        },
        "geometry_capture": {
            "tables": {
                "RECTANGULAR_SECTIONS": _table("RECTANGULAR_SECTIONS", [{"Name": "R", "DesignType": "Beam", "t2": "0.5"}], {"t2": "m"}),
                "FRAME_ASSIGNMENTS": _table("FRAME_ASSIGNMENTS", frames, {"AxisAngle": "deg"}),
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Slab Property Definitions": _table(
                        "Slab Property Definitions",
                        [{"Name": "Plate", "PropType": "Slab", "ModelType": "Shell-Thin", "Thickness": thickness}],
                        {"Thickness": "m"},
                    )
                }
            }
        },
    }
    order = {
        "observed_edb_sha256": "a" * 64,
        "source_data_sha256": "b" * 64,
        "model_export_sha256": sha256(raw).hexdigest(),
    }
    return source, order


class VsdTests(unittest.TestCase):
    def test_collinear_six_node_rectangle_evaluates_and_l_shape_fails_closed(self) -> None:
        coords_rect = {
            "A": (0, 0), "M1": (2, 0), "B": (4, 0),
            "C": (4, 4), "M2": (2, 4), "D": (0, 4),
        }
        beams_rect = [
            ("b1", "A M1"), ("b2", "M1 B"), ("b3", "B C"),
            ("b4", "C M2"), ("b5", "M2 D"), ("b6", "D A"),
        ]
        src, order = _build_slab_source("A M1 B C M2 D", coords_rect, beams_rect, thickness="0.12")
        res = slab_thickness(src, order)
        self.assertEqual(res["evaluated"], 1)
        self.assertEqual(res["rows"][0]["status"], "Meets minimum")
        self.assertEqual(res["reason_category_counts"], {"evaluated_meets_minimum": 1})

        # True 6-node L-shape must stay fail-closed
        coords_l = {
            "A": (0, 0), "B": (4, 0), "C": (4, 2),
            "D": (2, 2), "E": (2, 4), "F": (0, 4),
        }
        beams_l = [
            ("b1", "A B"), ("b2", "B C"), ("b3", "C D"),
            ("b4", "D E"), ("b5", "E F"), ("b6", "F A"),
        ]
        src_l, order_l = _build_slab_source("A B C D E F", coords_l, beams_l)
        res_l = slab_thickness(src_l, order_l)
        self.assertEqual(res_l["evaluated"], 0)
        self.assertEqual(res_l["rows"][0]["reason"], "Requires one rectangular physical bay")
        self.assertEqual(res_l["reason_category_counts"], {"non_rectangular_or_multibay": 1})

    def test_slab_thickness_reason_categories_cover_key_buckets(self) -> None:
        self.assertEqual(
            _classify_slab_thickness_reason({"status": "Missing input", "reason": "Sloped or vertically offset panel geometry at P1"}),
            "sloped_or_vertically_offset",
        )
        self.assertEqual(
            _classify_slab_thickness_reason({"status": "Missing input", "reason": "Requires a horizontal flexural slab with an unshifted top face"}),
            "cardinal_point_not_top_or_offset",
        )
        self.assertEqual(
            _classify_slab_thickness_reason({"status": "Missing input", "reason": "Requires one rectangular physical bay"}),
            "non_rectangular_or_multibay",
        )
        self.assertEqual(
            _classify_slab_thickness_reason({"status": "Below minimum"}),
            "evaluated_below_minimum",
        )

    def test_project_basis_tbdy_tables_seal_verification_and_runner_mapping(self) -> None:
        # TBDY Table 3.2: 'a' suffix ONLY when BKS == 1
        self.assertEqual(compute_dts(0.85, 1), "1a")
        self.assertEqual(compute_dts(0.85, 2), "1")
        self.assertEqual(compute_dts(0.85, 3), "1")
        self.assertEqual(compute_dts(0.40, 1), "3a")
        self.assertEqual(compute_dts(0.40, 2), "3")
        self.assertEqual(compute_dts(0.20, 1), "4a")
        self.assertEqual(compute_dts(0.20, 3), "4")

        # TBDY Table 3.3: DTS=4 boundaries 56 / 91 / 105
        self.assertEqual(compute_bys("4", 56.0), 4)
        self.assertEqual(compute_bys("4", 56.1), 3)
        self.assertEqual(compute_bys("4", 91.0), 3)
        self.assertEqual(compute_bys("4", 91.1), 2)
        self.assertEqual(compute_bys("4", 105.0), 2)
        self.assertEqual(compute_bys("4", 105.1), 1)

        sealed = validate_and_seal_project_basis({
            "sds": 0.85, "sd1": 0.32, "ss": 0.70, "s1": 0.25,
            "soil_class": "ZC", "bks": 2, "occupancy_class": "school_public",
            "hn_m": 24.0, "rx": 6.0, "ry": 7.0, "dx": 2.5, "dy": 2.5,
            "lambda_drift": 0.44, "drift_limit_class": "0.008", "verified_by": "Lead Eng",
        })
        self.assertEqual(sealed["derived"]["dts"], "1")
        verify_project_basis_record(sealed)

        tampered = dict(sealed)
        tampered["verified_by"] = "Tampered"
        with self.assertRaisesRegex(ValueError, "PROJECT_BASIS_SEAL_MISMATCH"):
            verify_project_basis_record(tampered)

        extracted = extract_runner_inputs_from_project_basis(sealed)
        seismic_params = extracted["seismic_parameters"]
        self.assertTrue(set(seismic_params).issubset(set(SEISMIC_FIELDS)))
        normalized = normalize_values(seismic_params)
        self.assertEqual(normalized["Rx"], 6.0)
        self.assertEqual(normalized["Ry"], 7.0)
        self.assertEqual(normalized["HN"], 24.0)
        self.assertEqual(extracted["occupancy_class"], "school_public")
        self.assertEqual(extracted["occupancy_min_n"], 0.60)
        self.assertEqual(extracted["drift_basis"]["lambda_drift"], 0.44)

        with TemporaryDirectory() as tmp:
            basis_path = Path(tmp) / "project_basis.verified.json"
            basis_path.write_text(json.dumps(sealed), encoding="utf-8")
            merged, r08, recorded = merge_project_parameters(project_basis_path=basis_path, project_sds=0.90)
            self.assertEqual(merged["SDS"], 0.85)
            self.assertEqual(recorded["SDS"], {"sealed": 0.85, "attempted": 0.90})
            self.assertEqual(merged["Rx"], 6.0)
            self.assertEqual(r08, {"R": 6.0, "D": 2.5})

    def test_summary_renders_clear_length_and_slab_thickness_breakdowns(self) -> None:
        rep = {
            "r10_live": {
                "physical_clear_lengths": {
                    "per_member": {
                        "101": {"status": "MODEL_CLEAR_LENGTH_UNRESOLVED", "reason": "Floor 12 lacks an unshifted Top face"},
                        "102": {"status": "MODEL_CLEAR_LENGTH_UNRESOLVED", "reason": "Floor 99 lacks an unshifted Top face"},
                        "103": {"status": "MODEL_CLEAR_LENGTH_UNRESOLVED", "reason": "Beam 77 lacks a horizontal, unshifted Top Center face"},
                        "104": {"status": "MODEL_FACE_CLEAR_LENGTH", "reason": ""},
                    }
                }
            },
            "building_design": {
                "slab_thickness": {
                    "rows": [
                        {"status": "Missing input", "reason": "Sloped or vertically offset panel geometry at P1"},
                        {"status": "Missing input", "reason": "Requires one rectangular physical bay"},
                        {"status": "Meets minimum"},
                    ]
                }
            },
            "project_basis": {"lambda_drift": 0.45, "drift_limit_class": "0.008"},
            "story_drift": {
                "items": [{
                    "story": "L1", "case": "EQX", "direction": "X", "primary_direction": True,
                    "etabs_story_drift_ratio": 0.001, "etabs_derived_delta_mm": 3.0, "height_m": 3.0,
                }]
            },
            "seismic_project_profile": {"fields": {"Rx": {"value": 6.0}, "Ry": {"value": 6.0}, "I": {"value": 1.0}}},
        }
        summary = build_engineer_summary(rep)
        cl_brk = summary["columns"]["clear_length_reason_breakdown"]
        self.assertEqual(cl_brk["[MODEL_CLEAR_LENGTH_UNRESOLVED] Floor <ID> lacks an unshifted Top face"], 2)
        self.assertEqual(cl_brk["[MODEL_CLEAR_LENGTH_UNRESOLVED] Beam <ID> lacks a horizontal, unshifted Top Center face"], 1)
        self.assertNotIn("[MODEL_FACE_CLEAR_LENGTH]", cl_brk)
        st_cats = summary["slabs_and_supports"]["slab_thickness_reason_categories"]
        self.assertEqual(st_cats["sloped_or_vertically_offset"], 1)
        self.assertEqual(st_cats["non_rectangular_or_multibay"], 1)
        self.assertEqual(st_cats["evaluated_meets_minimum"], 1)
        html = render_engineer_summary_html(summary)
        self.assertIn("Column Clear-Length Atomic Root Causes", html)
        self.assertIn("Slab Thickness Scope &amp; Geometry Breakdown", html)
        self.assertIn("λ=0.450", html)

    def test_vsd_modified_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "engineering/slab_thickness.py",
            "engineering/project_basis.py",
            "project_runner.py",
            "cli.py",
            "engineer_summary_report.py",
            "engineer_summary_superstructure.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
