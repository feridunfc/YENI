"""Faz 3.1 unit & negative tests: top-story roof scope, S8 DOCX metadata/tables, DSG3 soil gravity, run-project CLI."""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stdout
from unittest import mock

import docx

from tbdy_next import cli
from tbdy_next.model_profile import resolve_model_profile
from tbdy_next.phase2_capture import build_profile_design_assignment
from tbdy_next.project_runner import merge_report_metadata, parse_story_breakdown
from tbdy_next.reporting_docx import render_docx_projection, token_map
from tbdy_next.soft_story_b2 import bind_soft_story_b2
from tbdy_next.story_geometry import STORIES, read_story_levels
from tests.test_vs07_soft_story_b2 import b2_source, reseal


def _basis_probe_for_profile(profile_id: str) -> dict:
    from importlib.resources import files
    from tbdy_next.engineering.design_assignments import NAMED_COMBO_BOOKS

    prof = resolve_model_profile(profile_id)
    cb_id = prof["combo_book_profile"]
    cb = json.loads(files("tbdy_next").joinpath("config", *NAMED_COMBO_BOOKS[cb_id].split("/")).read_bytes())
    case_rows = [
        {"Name": "G", "Type": "Linear Static", "GUID": "c1"},
        {"Name": "Q", "Type": "Linear Static", "GUID": "c2"},
        {"Name": "H", "Type": "Linear Static", "GUID": "c3"},
        {"Name": "T", "Type": "Linear Static", "GUID": "c4"},
        {"Name": "EQZ", "Type": "Linear Static", "GUID": "c5"},
        {"Name": "EX", "Type": "Response Spectrum", "GUID": "c6"},
        {"Name": "EY", "Type": "Response Spectrum", "GUID": "c7"},
    ]
    combo_rows = []
    seen = set()
    gi = 1
    for fam in cb["families"].values():
        is_spec = fam["spectrum"]
        for name in fam["names"]:
            if name in seen:
                continue
            seen.add(name)
            combo_rows.append({"Name": name, "Type": "Linear Add", "IsAuto": "No", "LoadName": "G", "SF": "1", "GUID": f"g{gi}"})
            gi += 1
            if is_spec:
                combo_rows.append({"Name": name, "Type": "None", "IsAuto": "No", "LoadName": "EX", "SF": "1", "GUID": "None"})
    return {
        "schema": "tbdy.next.etabs.vs04-basis-probe.v1",
        "table_reads": {
            "Load Case Definitions - Summary": {
                "status": "CAPTURED",
                "table_key": "Load Case Definitions - Summary",
                "fields": ["Name", "Type", "GUID"],
                "field_metadata": {"status": "OK", "field_keys": ["Name", "Type", "GUID"], "units_by_field": {}},
                "row_count": len(case_rows),
                "rows": case_rows,
            },
            "Load Combination Definitions": {
                "status": "CAPTURED",
                "table_key": "Load Combination Definitions",
                "fields": ["Name", "Type", "IsAuto", "LoadName", "SF", "GUID"],
                "field_metadata": {"status": "OK", "field_keys": ["Name", "Type", "IsAuto", "LoadName", "SF", "GUID"], "units_by_field": {}},
                "row_count": len(combo_rows),
                "rows": combo_rows,
            },
            "Concrete Frame Design Load Combination Data": {
                "status": "CAPTURED",
                "table_key": "Concrete Frame Design Load Combination Data",
                "fields": ["ComboName", "ComboType"],
                "field_metadata": {"status": "OK", "field_keys": ["ComboName", "ComboType"], "units_by_field": {}},
                "row_count": 0,
                "rows": [],
            },
            "Load Case Definitions - Linear Static": {
                "status": "CAPTURED",
                "table_key": "Load Case Definitions - Linear Static",
                "fields": ["Name", "StiffType"],
                "field_metadata": {"status": "OK", "field_keys": ["Name", "StiffType"], "units_by_field": {}},
                "row_count": 5,
                "rows": [{"Name": n, "StiffType": "Zero Initial Conditions"} for n in ("G", "Q", "H", "T", "EQZ")],
            },
        },
    }


def _make_docx_template(path: Path) -> str:
    doc = docx.Document()
    doc.add_paragraph("Proje: [PROJE ADI] | No: [PROJE NO] | HN: [X.XX]")
    doc.add_paragraph("Koordinat: [LAT] / [LON]")
    doc.add_paragraph("Kat: [X] B + [Y] N + [Z] C")
    doc.add_paragraph("Zemin: [28.0] / [2000]")
    doc.add_paragraph("Eksik: [Henüz Çözüm Yok]")
    tbl = doc.add_table(rows=4, cols=5)
    tbl.cell(0, 0).text = "Düzensizlik"
    tbl.cell(1, 0).text = "A1 – Burulma"
    tbl.cell(2, 0).text = "B1 – Zayıf Kat"
    tbl.cell(3, 0).text = "B2 – Yumuşak Kat"
    doc.save(str(path))
    return sha256(path.read_bytes()).hexdigest()


class TopStoryRoofScopeTests(unittest.TestCase):
    def test_zero_above_top_points_keeps_exact_metadata_keys(self):
        source = b2_source()
        levels, meta = read_story_levels(source)
        self.assertEqual(len(levels), 3)
        self.assertNotIn("above_top_story_point_count", meta)

    def test_top_story_above_roof_points_allowed_with_at_level_anchor(self):
        source = b2_source()
        pts = source["table_reads"]["Point Object Connectivity"]
        pts["rows"].append({"UniqueName": "ROOF_PARAPET_1", "Story": "Roof", "X": "0", "Y": "0", "Z": "9.7"})
        pts["rows"].append({"UniqueName": "ROOF_PARAPET_2", "Story": "Roof", "X": "5", "Y": "0", "Z": "8.6"})
        pts["row_count"] = len(pts["rows"])
        sealed = reseal(source)

        levels, meta = read_story_levels(sealed)
        self.assertEqual(len(levels), 3)
        self.assertEqual(meta["above_top_story_point_count"], 2)
        self.assertIn("Roof", meta["point_elevation_confirmed_stories"])

        b2 = bind_soft_story_b2(sealed)
        self.assertNotEqual(b2["status"], "BLOCKED_SOURCE")
        self.assertEqual(b2["comparison_coverage"]["resolved"], 8)
        self.assertEqual(b2["story_order"]["above_top_story_point_count"], 2)

    def test_top_story_above_roof_without_at_level_point_fails_closed(self):
        source = b2_source()
        pts = source["table_reads"]["Point Object Connectivity"]
        for row in pts["rows"]:
            if row["Story"] == "Roof":
                row["Z"] = "9.5"
        sealed = reseal(source)
        with self.assertRaises(ValueError) as ctx:
            read_story_levels(sealed)
        self.assertEqual(str(ctx.exception), "B2_STORY_ORDER_POINT_ELEVATION_CONFLICT:Roof")

    def test_interior_story_above_upper_and_below_lower_still_fail_closed(self):
        source = b2_source()
        pts = source["table_reads"]["Point Object Connectivity"]
        pts["rows"].append({"UniqueName": "BAD_MID", "Story": "Middle", "X": "0", "Y": "0", "Z": "3.5"})
        pts["row_count"] = len(pts["rows"])
        with self.assertRaises(ValueError) as ctx:
            read_story_levels(reseal(source))
        self.assertEqual(str(ctx.exception), "B2_STORY_ORDER_POINT_ELEVATION_CONFLICT:Middle")

        source2 = b2_source()
        pts2 = source2["table_reads"]["Point Object Connectivity"]
        pts2["rows"].append({"UniqueName": "BAD_ROOF_LOW", "Story": "Roof", "X": "0", "Y": "0", "Z": "2.5"})
        pts2["row_count"] = len(pts2["rows"])
        with self.assertRaises(ValueError) as ctx2:
            read_story_levels(reseal(source2))
        self.assertEqual(str(ctx2.exception), "B2_STORY_ORDER_POINT_ELEVATION_CONFLICT:Roof")

        source3 = b2_source()
        source3["table_reads"][STORIES]["rows"].reverse()
        b2_rev = bind_soft_story_b2(reseal(source3))
        self.assertEqual(b2_rev["status"], "BLOCKED_SOURCE")
        self.assertIn("B2_STORY_ORDER_POINT_ELEVATION_CONFLICT", b2_rev["reason_codes"][0])


class ReportingDocxFaz31Tests(unittest.TestCase):
    def test_metadata_tokens_and_element_summary_tables(self):
        summary = {
            "run_id": "RUN-0123456789abcdef0123456789abcdef",
            "model": "C:/models/SampleBuilding.EDB",
            "engineering_release": "NOT_READY",
            "formal_compliance": "NOT_PROVEN",
            "physical_scope": {"story_count": 4, "stories": [], "object_counts": {}},
            "seismic_and_modal": {"seismic_params": [{"key": "HN", "value": 12.5}]},
            "irregularities": {"b2": {"status": "REVIEW", "evaluated_count": 8, "threshold_exceeded_comparisons": 2}},
            "columns": {
                "expected_count": 2,
                "status_counts": {"HOLD": 2},
                "critical_schedule_rows": [
                    {
                        "member_id": "C1",
                        "label": "S1",
                        "story": "Story1",
                        "section": "60x60",
                        "rho_percent": 1.25,
                        "pmm_max_utilization": 0.452,
                        "magnified_pmm_utilization": 0.511,
                        "selection_status": "SELECTED",
                    }
                ],
            },
            "beams": {
                "beam_count": 1,
                "qualified_beam_count": 1,
                "top_governing_beams": [
                    {
                        "member_id": "B1",
                        "label": "K1",
                        "story": "Story1",
                        "section_name": "30x60",
                        "uls_status": "ULS_QUALIFIED",
                        "governing_ratio": 0.723,
                        "torsion_classification": "NEGLIGIBLE",
                    }
                ],
            },
            "walls_and_joints": {
                "wall_capacity_shear_status": "SCOPED",
                "wall_sections_summary": {
                    "physical_walls": 4,
                    "evaluated_axial": 16,
                    "axial_limit_exceedances": 0,
                    "evaluated_capacity_shear": 16,
                    "satisfied_capacity_shear": 15,
                    "multi_panel_walls": 8,
                    "multi_panel_scheduled": 0,
                },
                "c29_joint_detail_status": "CANDIDATE",
            },
            "joints_and_scwb": {
                "joint_shear": {"total": 12, "exceedances": 0, "max_pct": 64.5},
                "scwb": {"total": 10, "satisfied_count": 10, "min_ratio_non_exempt": 1.21},
            },
        }
        meta = {
            "latitude": 41.0082,
            "longitude": 28.9784,
            "basement_stories": 1,
            "normal_stories": 3,
            "roof_stories": 0,
            "soil_bearing_t_m2": 32.5,
            "subgrade_modulus_t_m3": 2500,
        }
        with TemporaryDirectory() as tmp:
            tpl = Path(tmp) / "template.docx"
            out = Path(tmp) / "out.docx"
            tpl_sha = _make_docx_template(tpl)
            report = render_docx_projection(summary, tpl, out, project_metadata=meta)
            self.assertEqual(sha256(tpl.read_bytes()).hexdigest(), tpl_sha)
            self.assertEqual(report["filled"]["[LAT]"], "41.0082")
            self.assertEqual(report["filled"]["[LON]"], "28.9784")
            self.assertEqual(report["filled"]["[X]"], "1")
            self.assertEqual(report["filled"]["[Y]"], "3")
            self.assertEqual(report["filled"]["[Z]"], "0")
            self.assertEqual(report["filled"]["[28.0]"], "32.5")
            self.assertEqual(report["filled"]["[2000]"], "2500")
            self.assertIn("[Henüz Çözüm Yok]", report["unfilled"])
            for key in (
                "preflight_and_sealed_summary",
                "critical_columns_summary",
                "governing_beams_summary",
                "walls_and_joints_summary",
            ):
                self.assertIn(key, report["tables_populated"])
            rendered = docx.Document(str(out))
            all_text = "\n".join(p.text for p in rendered.paragraphs)
            for t in rendered.tables:
                for row in t.rows:
                    all_text += "\n" + " | ".join(c.text for c in row.cells)
            self.assertIn("Fiziksel Kat Sayısı", all_text)
            self.assertIn("B2 Yumuşak Kat Özeti", all_text)
            self.assertIn("S1 (C1)", all_text)
            self.assertIn("K1 (B1)", all_text)
            self.assertIn("15 / 16", all_text)

    def test_invalid_metadata_values_ignored_fail_closed(self):
        summary = {"model": "Sample.EDB"}
        bad_meta = {
            "latitude": 120.0,
            "longitude": float("nan"),
            "basement_stories": True,
            "normal_stories": -1,
            "roof_stories": 1.5,
            "soil_bearing_t_m2": 0.0,
            "subgrade_modulus_t_m3": "",
        }
        mapping = token_map(summary, project_metadata=bad_meta)
        for tok in ("[LAT]", "[LON]", "[X]", "[Y]", "[Z]", "[28.0]", "[2000]"):
            self.assertNotIn(tok, mapping)


class SoilGravityOptionTests(unittest.TestCase):
    def test_include_soil_gravity_adds_dsg3_dsg4_when_enabled(self):
        for profile_id, scope in (
            ("ETEX_TBDY2018_SINGLE_STAGE_V2", "upper"),
            ("ETEX_TBDY2018_TWO_STAGE_V2", "lower"),
            ("ETEX_TBDY2018_TWO_STAGE_V2", "all"),
        ):
            prof = resolve_model_profile(profile_id)
            probe = _basis_probe_for_profile(profile_id)
            a_default, _ = build_profile_design_assignment(probe, model_profile=prof, scope=scope)
            self.assertNotIn("DSG3. 1.4G+1.6Q+1.6Ho", a_default["groups"]["gravity"])

            a_soil, _ = build_profile_design_assignment(
                probe, model_profile=prof, scope=scope, include_soil_gravity=True
            )
            self.assertIn("DSG3. 1.4G+1.6Q+1.6Ho", a_soil["groups"]["gravity"])
            self.assertIn("DSG4. 0.9G+1.6Ho", a_soil["groups"]["gravity"])

        # Two-stage upper scope does not carry soil combinations -> fails closed.
        two_prof = resolve_model_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        two_probe = _basis_probe_for_profile("ETEX_TBDY2018_TWO_STAGE_V2")
        with self.assertRaises(ValueError) as ctx:
            build_profile_design_assignment(two_probe, model_profile=two_prof, scope="upper", include_soil_gravity=True)
        self.assertEqual(str(ctx.exception), "PROFILE_SOIL_GROUP_MISSING")

    def test_include_soil_gravity_rejects_profiles_without_soil_group(self):
        for profile_id in ("YENI_TEMPLATE_V1", "ETEX_TBDY2018_V1"):
            prof = resolve_model_profile(profile_id)
            probe = _basis_probe_for_profile(profile_id) if profile_id != "YENI_TEMPLATE_V1" else {"table_reads": {}}
            with self.assertRaises(ValueError) as ctx:
                build_profile_design_assignment(probe, model_profile=prof, include_soil_gravity=True)
            self.assertEqual(str(ctx.exception), "PROFILE_SOIL_GROUP_MISSING")


class RunProjectCliTests(unittest.TestCase):
    def test_parse_story_breakdown_and_metadata_validation(self):
        self.assertEqual(
            parse_story_breakdown("2,7,1"),
            {"basement_stories": 2, "normal_stories": 7, "roof_stories": 1},
        )
        for bad in ("2,7", "a,b,c", "-1,3,0", "1,2,3,4"):
            with self.assertRaises(ValueError):
                parse_story_breakdown(bad)
        self.assertEqual(
            merge_report_metadata(lat=41.0, lon=29.0, story_breakdown="1,2,0")["normal_stories"],
            2,
        )

    def test_cli_run_project_invalid_story_breakdown_exits_2(self):
        with TemporaryDirectory() as tmp:
            src = Path(tmp) / "input.source"
            src.write_text("{}", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main([
                    "run-project", "--source", str(src), "--out", str(Path(tmp) / "out"),
                    "--story-breakdown", "bad",
                ])
            self.assertEqual(rc, 2)
            self.assertEqual(json.loads(buf.getvalue())["status"], "REJECTED")

    def test_cli_run_project_offline_e2e_and_strict_preflight(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "input.source"
            src.write_text(json.dumps({"model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V2", "preflight_inputs": {}}), encoding="utf-8")
            tpl = root / "template.docx"
            _make_docx_template(tpl)
            out_dir = root / "receipts"
            run_id = "RUN-00000000000000000000000000000001"
            fake_report = {
                "run_id": run_id,
                "model": "Sample.EDB",
                "engineering_release": "NOT_READY",
                "formal_compliance": "NOT_PROVEN",
                "physical_story_scope": {"physical_story_count": 3, "stories": [], "object_counts": {}},
                "b2_soft_story": {"status": "EVALUATED", "evaluated_count": 4, "threshold_exceeded_comparisons": 0},
            }

            class _FakeRunner:
                def run(self, payload, *, case, run, input_sha, suite):
                    return {
                        "result": {"status": "OK"},
                        "story_drift": {"status": "OK", "evaluated_story_case_direction_count": 12},
                        "r08_second_order": {"status": "OK", "evaluated_story_direction_count": 6, "expected_story_direction_count": 6},
                    }

            fake_prepared = mock.Mock(
                raw=b'{"model_profile":"ETEX_TBDY2018_SINGLE_STAGE_V2"}',
                payload={"model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V2", "geometry_capture": {}},
            )
            fake_prepared.archive_parent = mock.Mock()

            with (
                mock.patch("tbdy_next.project_runner.prepare_pipeline_source", return_value=fake_prepared),
                mock.patch("tbdy_next.project_runner.EnginePipelineRunner", _FakeRunner),
                mock.patch("tbdy_next.reporting.build_complete_report", return_value=fake_report),
                mock.patch("tbdy_next.reporting.build_printable_html", return_value="<html>ok</html>"),
                mock.patch("tbdy_next.project_runner.ReceiptRun") as mock_run_cls,
            ):
                fake_run_dir = out_dir / run_id
                fake_run_dir.mkdir(parents=True, exist_ok=True)
                mock_run = mock.Mock(run_id=run_id, root=fake_run_dir)
                mock_run_cls.return_value = mock_run

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = cli.main([
                        "run-project",
                        "--source", str(src),
                        "--out", str(out_dir),
                        "--docx-template", str(tpl),
                        "--allow-unqualified-preflight",
                        "--lat", "41.0082",
                        "--lon", "28.9784",
                        "--story-breakdown", "1,3,0",
                        "--soil-bearing", "32.5",
                        "--subgrade-k", "2500",
                    ])
                self.assertEqual(rc, 0, buf.getvalue())
                out = json.loads(buf.getvalue())
                self.assertEqual(out["engineering_release"], "NOT_READY")
                self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
                self.assertTrue((fake_run_dir / "project_manifest.json").is_file())
                self.assertTrue((fake_run_dir / "report.html").is_file())
                self.assertTrue((fake_run_dir / "engineer_summary.html").is_file())
                self.assertTrue((fake_run_dir / "engineer_summary.json").is_file())
                self.assertTrue((fake_run_dir / "rapor.docx").is_file())

            # Strict preflight blocks non-qualified models with exit 2 or 3.
            fake_audit = {
                "profile_id": "ETEX_TBDY2018_SINGLE_STAGE_V2",
                "gate_decision": "FAIL_NOT_QUALIFIED",
                "status_counts": {"FAIL": 1},
                "result_sha256": "abc",
            }
            with mock.patch("tbdy_next.project_runner.audit_tbdy_model_preflight", return_value=fake_audit):
                buf2 = io.StringIO()
                with redirect_stdout(buf2):
                    rc2 = cli.main([
                        "run-project", "--source", str(src), "--out", str(out_dir), "--strict-preflight",
                    ])
                self.assertEqual(rc2, 3)
                self.assertEqual(json.loads(buf2.getvalue())["status"], "PREFLIGHT_BLOCKED")


if __name__ == "__main__":
    unittest.main()
