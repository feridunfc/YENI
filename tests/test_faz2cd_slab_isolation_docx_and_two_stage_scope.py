"""Tests for per-panel sloped/offset slab isolation, enriched DOCX executive summary, and two-stage scope selection."""
from __future__ import annotations

import base64
from hashlib import sha256
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineering.slab_thickness import slab_thickness
from tbdy_next.model_profile import load_model_profile
from tools.capture_phase2_full_building import build_profile_design_assignment

HAS_DOCX = importlib.util.find_spec("docx") is not None


def _table(rows, units=None, key=None):
    fields = list(rows[0])
    out = {
        "status": "CAPTURED",
        "fields": fields,
        "rows": rows,
        "row_count": len(rows),
        "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": units or {}},
    }
    if key is not None:
        out["table_key"] = key
    return out


def _slab_with_extra(extra_nodes: dict[str, tuple], extra_offs: tuple[int, int, int, int], *, overlap: bool = False):
    coords = {
        "A": (0, 0), "B": (4, 0), "C": (4, 4), "D": (0, 4),
        **extra_nodes,
    }
    ext_keys = list(extra_nodes.keys())
    beams = list(zip("wxyz", ("A B", "B C", "C D", "D A")))
    sections = {
        "CONTROLS": ["UNITS KN M C"],
        "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3", "STORY Base ELEV 0"],
        "FRAME SECTIONS": ['FRAMESECTION R SHAPE "Concrete Rectangular" D 0.6 B 0.5'],
        "POINT COORDINATES": [
            f"POINT {k} {v[0]} {v[1]}" + (f" {v[2]}" if len(v) == 3 else "")
            for k, v in coords.items()
        ],
        "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
        "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams],
        "AREA CONNECTIVITIES": [
            "AREA P FLOOR 4 A B C D 0 0 0 0",
            f"AREA S FLOOR 4 {' '.join(ext_keys)} {' '.join(map(str, extra_offs))}",
        ],
        "AREA ASSIGNS": [
            "AREAASSIGN P Level SECTION Plate CARDINALPOINT TOP",
            "AREAASSIGN S Level SECTION Plate CARDINALPOINT TOP",
        ],
        "SLAB PROPERTIES": ["SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS 0.1"],
        "SHELL OBJECT LOADS": ["AREALOAD P Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0"],
        "POINT OBJECT LOADS": [],
        "END OF MODEL FILE": [],
    }
    objects = [
        dict(UniqueName="71", Label="P", Story="Level", PropType="Slab", SectProp="Plate"),
        dict(UniqueName="72", Label="S", Story="Level", PropType="Slab", SectProp="Plate"),
    ]
    raw = "\n".join(f"$ {name}\n" + "\n".join(rows) for name, rows in sections.items()).encode()
    frames = [
        dict(UniqueName=str(500 + i), Label=k, Story="Level", Type="Beam", AnalysisSect="R", AxisAngle="0")
        for i, (k, _) in enumerate(beams)
    ]
    source = {
        "analysis_archive": {
            "model_export_base64": base64.b64encode(raw).decode(),
            "observed_edb_sha256": "a" * 64,
            "source_data_sha256": "b" * 64,
        },
        "vs06_b1_geometry_source": {"table_reads": {"Area Assignments - Section Properties": _table(objects)}},
        "geometry_capture": {"tables": {
            "RECTANGULAR_SECTIONS": _table([dict(Name="R", DesignType="Beam", t2="0.5")], {"t2": "m"}),
            "FRAME_ASSIGNMENTS": _table(frames, {"AxisAngle": "deg"}),
        }},
        "column_axial": {"r10_source": {"table_reads": {"Slab Property Definitions": _table(
            [dict(Name="Plate", PropType="Slab", ModelType="Shell-Thin", Thickness="0.1")], {"Thickness": "m"}
        )}}},
    }
    order = {k: source["analysis_archive"][k] for k in ("observed_edb_sha256", "source_data_sha256")}
    return source, {**order, "model_export_sha256": sha256(raw).hexdigest()}


class TestFaz2cdSlabIsolationDocxAndTwoStageScope(unittest.TestCase):
    def test_isolated_sloped_slab_does_not_block_separate_flat_slab(self) -> None:
        src, order = _slab_with_extra(
            {"E": (10, 0, 1.0), "F": (14, 0, 1.0), "G": (14, 4, 0.5), "H": (10, 4, 0.5)},
            (0, 0, 0, 0),
        )
        data = slab_thickness(src, order)
        by_lbl = {r["label"]: r for r in data["rows"]}
        self.assertEqual(data["evaluated"], 1)
        self.assertEqual(by_lbl["P"]["status"], "Meets minimum")
        self.assertEqual(by_lbl["S"]["status"], "Missing input")
        self.assertIn("Sloped or vertically offset panel geometry at S", by_lbl["S"]["reason"])

    def test_flat_slab_touching_sloped_neighbor_fails_closed(self) -> None:
        src, order = _slab_with_extra(
            {"E": (4, 0, 0.5), "F": (8, 0, 0.5), "G": (8, 4, 0.5), "H": (4, 4, 0.5)},
            (0, 0, 0, 0),
        )
        data = slab_thickness(src, order)
        by_lbl = {r["label"]: r for r in data["rows"]}
        self.assertEqual(data["evaluated"], 0)
        self.assertEqual(by_lbl["P"]["status"], "Missing input")
        self.assertIn("Sloped or vertically offset neighbor S needs qualification", by_lbl["P"]["reason"])

    def test_flat_slab_overlapped_by_sloped_slab_fails_closed(self) -> None:
        src, order = _slab_with_extra(
            {"E": (1, 1, 1.0), "F": (3, 1, 1.0), "G": (3, 3, 1.0), "H": (1, 3, 1.0)},
            (0, 0, 0, 0),
        )
        data = slab_thickness(src, order)
        by_lbl = {r["label"]: r for r in data["rows"]}
        self.assertEqual(data["evaluated"], 0)
        self.assertEqual(by_lbl["P"]["status"], "Missing input")
        self.assertIn("Overlapping sloped or vertically offset panel S", by_lbl["P"]["reason"])

    @unittest.skipUnless(HAS_DOCX, "optional docx-report dependency not installed")
    def test_docx_executive_summary_appends_seismic_axial_and_beam_counts(self) -> None:
        import docx
        from tbdy_next.reporting_docx import render_docx_projection

        summary = {
            "run_id": "RUN-faz2cd",
            "model": r"C:\models\SAMPLE_TOWER.EDB",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "provenance": {"results_sha256": "c" * 64},
            "seismic_and_modal": {
                "seismic_params": [
                    {"key": "BKS", "value": 3},
                    {"key": "DTS", "value": "2"},
                    {"key": "BYS", "value": 5},
                    {"key": "Rx", "value": 6.0},
                    {"key": "Dx", "value": 2.5},
                    {"key": "I", "value": 1.0},
                    {"key": "SDS", "value": 0.528},
                    {"key": "SiteClass", "value": "ZD"},
                    {"key": "HN", "value": 27.3},
                ]
            },
            "columns": {
                "expected_count": 10,
                "status_counts": {"hold": 8, "failed": 2},
                "column_engineering": {"axial": {"total": 10, "exceedances": 0, "max_use_pct": 81.2}},
            },
            "beams": {
                "beam_count": 20,
                "qualified_beam_count": 0,
                "status_counts": {"CONDITIONAL_DESIGN_CALCULATED": 18, "HOLD": 2},
            },
        }
        with TemporaryDirectory() as tmp:
            tpl = Path(tmp) / "tpl.docx"
            out = Path(tmp) / "out.docx"
            d = docx.Document()
            d.add_paragraph("Proje: [PROJE ADI] — [LAT]")
            d.save(str(tpl))
            before = tpl.read_bytes()
            rep = render_docx_projection(summary, tpl, out)
            self.assertEqual(tpl.read_bytes(), before)
            self.assertEqual(rep["unfilled"], {"[LAT]": 1})
            out_doc = docx.Document(str(out))
            table_text = "\n".join(c.text for r in out_doc.tables[-1].rows for c in r.cells)
            self.assertIn("BKS=3, DTS=2, BYS=5", table_text)
            self.assertIn("10 kolon, 0 aşım, maks. oran %81.2", table_text)
            self.assertIn("CONDITIONAL_DESIGN_CALCULATED", table_text)

    def test_build_profile_design_assignment_two_stage_scopes(self) -> None:
        from test_stage3_two_stage_preflight import _synthetic_two_stage_combo_rows
        from test_stage3_single_stage_v2_and_r08_modal import _synthetic_single_stage_50_combo_rows

        def _make_probe(combo_rows, case_names):
            return {
                "table_reads": {
                    "Load Case Definitions - Summary": _table([
                        {"Name": nm, "Type": "Response Spectrum" if "SPEC" in nm else "Linear Static", "GUID": f"c{i}"}
                        for i, nm in enumerate(case_names)
                    ], key="Load Case Definitions - Summary"),
                    "Load Combination Definitions": _table([
                        {**r, "GUID": f"g{i}" if r["Type"] != "None" else "None"}
                        for i, r in enumerate(combo_rows)
                    ], key="Load Combination Definitions"),
                    "Concrete Frame Design Load Combination Data": {
                        "table_key": "Concrete Frame Design Load Combination Data",
                        "status": "CAPTURED", "fields": ["ComboName", "ComboType"],
                        "field_metadata": {"status": "OK", "field_keys": ["ComboName", "ComboType"], "units_by_field": {}},
                        "row_count": 0, "rows": [],
                    },
                    "Load Case Definitions - Linear Static": _table([
                        {"Name": nm, "StiffType": "Zero Initial Conditions"}
                        for nm in case_names if "SPEC" not in nm
                    ], key="Load Case Definitions - Linear Static"),
                }
            }

        two_cases = ("DL", "SDL", "WDL", "DL_Temel", "DLALT", "SDLALT", "WDLALT", "LL", "LLALT", "Snow", "Ho", "Hd", "T", "SPECUSTX", "SPECUSTY", "SPECALTX", "SPECALTY")
        two_probe = _make_probe(_synthetic_two_stage_combo_rows(), two_cases)
        two_prof = load_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")

        up, _ = build_profile_design_assignment(two_probe, model_profile=two_prof, scope="upper")
        lo, _ = build_profile_design_assignment(two_probe, model_profile=two_prof, scope="lower")
        al, _ = build_profile_design_assignment(two_probe, model_profile=two_prof, scope="all")
        self.assertEqual((up["scope"], len(up["groups"]["ductile"]), len(up["groups"]["gravity"])), ("upper", 8, 2))
        self.assertEqual((lo["scope"], len(lo["groups"]["ductile"]), len(lo["groups"]["gravity"])), ("lower", 8, 2))
        self.assertEqual((al["scope"], len(al["groups"]["ductile"]), len(al["groups"]["gravity"])), ("all", 16, 2))

        one_cases = ("DL", "SDL", "WDL", "DL_Temel", "LL", "Snow", "Ho", "Hd", "T", "SPECUSTX", "SPECUSTY")
        one_probe = _make_probe(_synthetic_single_stage_50_combo_rows(), one_cases)
        one_prof = load_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V2")
        for bad_scope in ("lower", "all"):
            with self.assertRaisesRegex(ValueError, "PROFILE_DESIGN_GROUPS_INCOMPLETE"):
                build_profile_design_assignment(one_probe, model_profile=one_prof, scope=bad_scope)
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_DESIGN_SCOPE"):
            build_profile_design_assignment(one_probe, model_profile=one_prof, scope="roof")

    def test_offset_opening_blocks_only_intersecting_slab(self) -> None:
        def _with_opening(op_nodes):
            src, order = _slab_with_extra(op_nodes, (0, 0, 0, 0))
            raw = base64.b64decode(src["analysis_archive"]["model_export_base64"]).decode()
            raw = raw.replace("AREA S FLOOR", "AREA S AREA")
            raw = raw.replace("AREAASSIGN S Level SECTION Plate CARDINALPOINT TOP", "AREAASSIGN S Level OPENING Yes")
            raw_b = raw.encode()
            src["analysis_archive"]["model_export_base64"] = base64.b64encode(raw_b).decode()
            src["vs06_b1_geometry_source"]["table_reads"]["Area Assignments - Section Properties"]["rows"][1]["PropType"] = "Opening"
            order["model_export_sha256"] = sha256(raw_b).hexdigest()
            return src, order

        # Disjoint offset opening -> flat slab P still evaluates!
        s_far, o_far = _with_opening({"E": (10, 0, -1.7), "F": (12, 0, -1.7), "G": (12, 2, -1.7), "H": (10, 2, -1.7)})
        d_far = slab_thickness(s_far, o_far)
        self.assertEqual(d_far["evaluated"], 1)
        self.assertEqual(d_far["rows"][0]["status"], "Meets minimum")

        # Intersecting offset opening -> slab P still fails closed!
        s_hit, o_hit = _with_opening({"E": (1, 1, -1.7), "F": (3, 1, -1.7), "G": (3, 3, -1.7), "H": (1, 3, -1.7)})
        d_hit = slab_thickness(s_hit, o_hit)
        self.assertEqual(d_hit["evaluated"], 0)
        self.assertIn("An explicit opening intersects the panel", d_hit["rows"][0]["reason"])

    def test_project_role_catalog_supports_scope_all(self) -> None:
        from tbdy_next.engineering.analysis_setup import audit_model_analysis_setup
        from tbdy_next.engineering.design_assignments import project_role_catalog
        from test_stage3_two_stage_preflight import _synthetic_two_stage_combo_rows

        two_cases = ("DL", "SDL", "WDL", "DL_Temel", "DLALT", "SDLALT", "WDLALT", "LL", "LLALT", "Snow", "Ho", "Hd", "T", "SPECUSTX", "SPECUSTY", "SPECALTX", "SPECALTY")
        probe = {
            "table_reads": {
                "Load Case Definitions - Summary": _table([
                    {"Name": nm, "Type": "Response Spectrum" if "SPEC" in nm else "Linear Static", "GUID": f"c{i}"}
                    for i, nm in enumerate(two_cases)
                ], key="Load Case Definitions - Summary"),
                "Load Combination Definitions": _table([
                    {**r, "GUID": f"g{i}" if r["Type"] != "None" else "None"}
                    for i, r in enumerate(_synthetic_two_stage_combo_rows())
                ], key="Load Combination Definitions"),
                "Concrete Frame Design Load Combination Data": {
                    "table_key": "Concrete Frame Design Load Combination Data",
                    "status": "CAPTURED", "fields": ["ComboName", "ComboType"],
                    "field_metadata": {"status": "OK", "field_keys": ["ComboName", "ComboType"], "units_by_field": {}},
                    "row_count": 0, "rows": [],
                },
                "Load Case Definitions - Linear Static": _table([
                    {"Name": nm, "StiffType": "Zero Initial Conditions"}
                    for nm in two_cases if "SPEC" not in nm
                ], key="Load Case Definitions - Linear Static"),
            }
        }
        setup = audit_model_analysis_setup(probe)
        cat = project_role_catalog(setup, scope="all", profile="ETEX_TBDY2018_TWO_STAGE_V2")
        self.assertEqual(cat["scope"], "all")
        self.assertIn("ductile_upper", cat["available_groups"])
        self.assertIn("ductile_lower", cat["available_groups"])
        self.assertIn("ductile_upper", cat["active_families"])
        self.assertIn("ductile_lower", cat["active_families"])


if __name__ == "__main__":
    unittest.main()
