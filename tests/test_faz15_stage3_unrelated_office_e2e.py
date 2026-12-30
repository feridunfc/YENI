"""Faz 15: Stage-3 unrelated third-party RC office building single-command E2E."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import inspect
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tbdy_next import cli
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.model_audit_gate import GENERIC_PROFILE_ID
from tbdy_next.etabs_source_gateway_windows import seal
from tbdy_next.live_etabs import read_quick_suite_from_running_etabs
from tbdy_next.model_profile import ModelProfileError, derive_generic_runtime_profile
from tbdy_next.preflight_capture import build_preflight_snapshot_from_tables


def _office_combos() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = [
        {"Name": "DUS_ULS", "Type": "Linear Add", "LoadName": "OZ_AGIRLIK", "SF": "1.4"},
        {"Name": "DUS_ULS", "Type": "None", "LoadName": "HAREKETLI", "SF": "1.6"},
        {"Name": "DUS_SLS", "Type": "Linear Add", "LoadName": "OZ_AGIRLIK", "SF": "1.0"},
        {"Name": "DUS_SLS", "Type": "None", "LoadName": "HAREKETLI", "SF": "1.0"},
        {"Name": "KUTLE_G_NQ", "Type": "Linear Add", "LoadName": "OZ_AGIRLIK", "SF": "1.0"},
        {"Name": "KUTLE_G_NQ", "Type": "None", "LoadName": "HAREKETLI", "SF": "0.3"},
    ]
    idx = 1
    for sx in (1, -1):
        for sy in (1, -1):
            nx = f"DEP_X_{idx}"
            rows.extend([
                {"Name": nx, "Type": "Linear Add", "LoadName": "OZ_AGIRLIK", "SF": "1.0" if idx <= 2 else "0.9"},
                *([] if idx > 2 else [{"Name": nx, "Type": "None", "LoadName": "HAREKETLI", "SF": "0.3"}]),
                {"Name": nx, "Type": "None", "LoadName": "DEPREM_X", "SF": f"{sx}"},
                {"Name": nx, "Type": "None", "LoadName": "DEPREM_Y", "SF": f"{0.3 * sy:g}"},
            ])
            ny = f"DEP_Y_{idx}"
            rows.extend([
                {"Name": ny, "Type": "Linear Add", "LoadName": "OZ_AGIRLIK", "SF": "1.0" if idx <= 2 else "0.9"},
                *([] if idx > 2 else [{"Name": ny, "Type": "None", "LoadName": "HAREKETLI", "SF": "0.3"}]),
                {"Name": ny, "Type": "None", "LoadName": "DEPREM_X", "SF": f"{0.3 * sx:g}"},
                {"Name": ny, "Type": "None", "LoadName": "DEPREM_Y", "SF": f"{sy}"},
            ])
            idx += 1
    return rows


def _office_table_kwargs() -> dict:
    return {
        "load_patterns": ["OZ_AGIRLIK", "HAREKETLI"],
        "load_cases": ["OZ_AGIRLIK", "HAREKETLI", "MODAL_OFIS", "DEPREM_X", "DEPREM_Y"],
        "load_pattern_rows": [
            {"Name": "OZ_AGIRLIK", "Type": "Dead"},
            {"Name": "HAREKETLI", "Type": "Live"},
        ],
        "mass_source_rows": [
            {
                "Name": "OfisKutleKaynagi",
                "IsDefault": "Yes",
                "SourceSelf": "Yes",
                "SourceLoads": "Yes",
                "LoadPattern": "HAREKETLI",
                "Multiplier": "0.3",
            }
        ],
        "stories_rows": [
            {"Story": "BODRUM_1", "Height": "3.2"},
            {"Story": "ZEMIN", "Height": "3.6"},
            {"Story": "KAT_1", "Height": "3.0"},
            {"Story": "KAT_2", "Height": "3.0"},
        ],
        "tower_rows": [{"BSName": "TEMEL"}],
        "spectrum_def_rows": [
            {"Name": "DEPREM_X", "LoadName": "U1", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
            {"Name": "DEPREM_Y", "LoadName": "U2", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
        ],
        "spectrum_function_rows": [
            {"Name": "OFIS_DD2", "Period": "0.0", "Value": "0.40", "SDS": "1.0", "SD1": "0.45", "R": "1.0"},
            {"Name": "OFIS_DD2", "Period": "0.1", "Value": "1.00"},
            {"Name": "OFIS_DD2", "Period": "0.4", "Value": "1.00"},
            {"Name": "OFIS_DD2", "Period": "1.0", "Value": "0.45"},
        ],
        "combo_rows": _office_combos(),
        "section_summary_rows": [
            {"Name": "KOL_50x50", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70", "AMod": "1.0", "JMod": "1.0"},
            {"Name": "KIR_30x60", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1.0", "JMod": "1.0"},
        ],
        "rect_section_rows": [],
        "section_assignment_rows": [
            {"UniqueName": "K1", "SectProp": "KOL_50x50"},
            {"UniqueName": "B1", "SectProp": "KIR_30x60"},
        ],
        "column_connectivity_rows": [{"UniqueName": "K1"}],
        "beam_connectivity_rows": [{"UniqueName": "B1"}],
        "wall_property_rows": [{"Name": "PRD_25"}],
        "slab_property_rows": [{"Name": "DOS_15"}],
        "area_assignment_rows": [
            {"UniqueName": "A1", "SectProp": "PRD_25"},
            {"UniqueName": "A2", "SectProp": "DOS_15"},
        ],
        "area_modifiers_by_name": {
            "PRD_25": [0.50, 0.50, 0.50, 0.25, 0.25, 0.25],
            "DOS_15": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25],
        },
        "modal_mass_rows": [{"Case": "MODAL_OFIS", "Mode": "1", "Period": "0.48", "UX": "0.97", "UY": "0.96", "SumUX": "0.97", "SumUY": "0.96"}],
        "active_modal_case": "MODAL_OFIS",
        "model_locked": True,
        "units": 6,
        "generation_proof": {
            "status": "SINGLE_SESSION_GENERATION_PROVEN",
            "analysis_generation_proven": True,
        },
        "base_shear_scaling": {"beta_x": 1.0, "beta_y": 1.0},
    }


def _office_r08_source(model_name: str, runtime_prof: dict) -> dict:
    def _tbl(key: str, fields: list[str], rows: list[dict[str, str]], units: dict[str, str] | None = None) -> dict:
        return {
            "table_key": key,
            "status": "CAPTURED",
            "fields": fields,
            "row_count": len(rows),
            "rows": rows,
            "field_metadata": {
                "status": "OK",
                "field_count": len(fields),
                "field_keys": fields,
                "units_by_field": units or {f: "" for f in fields},
            },
        }

    def _wrap(tables: dict) -> dict:
        return seal({
            "schema": "tbdy.next.etabs.generic-source-capture.v1",
            "action": "capture",
            "status": "CAPTURED",
            "model": model_name,
            "model_locked": True,
            "model_units_code": 6,
            "model_units_unchanged": True,
            "selection_restored": True,
            "analysis_generation_proven": False,
            "table_reads": tables,
        })

    stories = [
        {"Story": "BODRUM_1", "Tower": "T1", "Height": "3.2"},
        {"Story": "ZEMIN", "Tower": "T1", "Height": "3.6"},
        {"Story": "KAT_1", "Tower": "T1", "Height": "3.0"},
        {"Story": "KAT_2", "Tower": "T1", "Height": "3.0"},
    ]
    w_combo_rows = [
        {"Name": "KUTLE_G_NQ", "Type": "Linear Add", "LoadName": "OZ_AGIRLIK", "SF": "1.0"},
        {"Name": "KUTLE_G_NQ", "Type": "None", "LoadName": "HAREKETLI", "SF": "0.3"},
    ]
    s_forces = []
    s_drifts = []
    w_forces = []
    for st in ("BODRUM_1", "ZEMIN", "KAT_1", "KAT_2"):
        s_forces.extend([
            {"Story": st, "OutputCase": "DEPREM_X", "CaseType": "LinRespSpec", "Location": "Bottom", "VX": "1200", "VY": "0"},
            {"Story": st, "OutputCase": "DEPREM_Y", "CaseType": "LinRespSpec", "Location": "Bottom", "VX": "0", "VY": "1150"},
        ])
        s_drifts.extend([
            {"Story": st, "OutputCase": "DEPREM_X", "CaseType": "LinRespSpec", "Direction": "X", "Avg Drift": "0.004"},
            {"Story": st, "OutputCase": "DEPREM_Y", "CaseType": "LinRespSpec", "Direction": "Y", "Avg Drift": "0.004"},
        ])
        w_forces.append({"Story": st, "OutputCase": "KUTLE_G_NQ", "CaseType": "Combination", "Location": "Bottom", "P": "-6000"})

    rs_tables = {
        "Load Combination Definitions": _tbl("Load Combination Definitions", ["Name", "Type", "LoadName", "SF"], w_combo_rows),
        "Story Definitions": _tbl("Story Definitions", ["Story", "Tower", "Height"], stories, {"Height": "m"}),
        "Tower and Base Story Definitions": _tbl("Tower and Base Story Definitions", ["Tower", "BSName", "BSElev"], [{"Tower": "T1", "BSName": "TEMEL", "BSElev": "0"}], {"BSElev": "m"}),
        "Story Forces": _tbl("Story Forces", ["Story", "OutputCase", "CaseType", "Location", "VX", "VY"], s_forces, {"VX": "kN", "VY": "kN"}),
        "Story Max Over Avg Drifts": _tbl("Story Max Over Avg Drifts", ["Story", "OutputCase", "CaseType", "Direction", "Avg Drift"], s_drifts, {"Avg Drift": "m"}),
        "Base Reactions": _tbl("Base Reactions", ["OutputCase", "CaseType", "StepType"], [
            {"OutputCase": "DEPREM_X", "CaseType": "LinRespSpec", "StepType": "Max"},
            {"OutputCase": "DEPREM_Y", "CaseType": "LinRespSpec", "StepType": "Max"},
        ]),
    }
    w_tables = {
        "Story Forces": _tbl("Story Forces", ["Story", "OutputCase", "CaseType", "Location", "P"], w_forces, {"P": "kN"}),
        "Base Reactions": _tbl("Base Reactions", ["OutputCase", "CaseType", "FZ"], [
            {"OutputCase": "KUTLE_G_NQ", "CaseType": "Combination", "FZ": "6000"},
        ], {"FZ": "kN"}),
    }
    return {
        "schema": "tbdy.next.r08.story-pdelta-capture.v1",
        "status": "CAPTURED",
        "same_sapmodel_session": True,
        "combination_selection_restored": True,
        "analysis_generation_proven": False,
        "configuration_approved": False,
        "model": model_name,
        "model_profile": GENERIC_PROFILE_ID,
        "generic_runtime_profile": runtime_prof,
        "case_roles": dict(runtime_prof["case_roles"]),
        "configuration": {
            "x_case": "DEPREM_X",
            "y_case": "DEPREM_Y",
            "weight_combo": "KUTLE_G_NQ",
            "R": "7",
            "D": "2.5",
            "Ch": "0.5",
            "live_model_basename": Path(model_name).name,
        },
        "spectrum_source": _wrap(rs_tables),
        "weight_source": _wrap(w_tables),
    }


def _office_live_payload() -> dict:
    snap = build_preflight_snapshot_from_tables(**_office_table_kwargs())
    runtime_prof = derive_generic_runtime_profile(snap)
    model_name = "C:\\synthetic\\KuzeyOfis_3Kat.EDB"
    return {
        "schema": "tbdy.next.modal.capture.v1",
        "source_mode": "LIVE_ETABS",
        "table": {
            "table_key": "Modal Participating Mass Ratios",
            "fields": ["Case", "Mode", "Period", "UX", "UY", "SumUX", "SumUY"],
            "row_count": 1,
            "rows": [{"Case": "MODAL_OFIS", "Mode": "1", "Period": "0.48", "UX": "0.97", "UY": "0.96", "SumUX": "0.97", "SumUY": "0.96"}],
        },
        "capture_metadata": {
            "model_filename": model_name,
            "display_selection_restored": True,
            "model_locked": True,
            "units": 6,
            "analysis_generation_proven": True,
            "generation_proof": snap["capture_metadata"]["generation_proof"],
        },
        "geometry_capture": snap["geometry_capture"],
        "preflight_inputs": snap["preflight_inputs"],
        "r08_second_order_source": _office_r08_source(model_name, runtime_prof),
    }


class _FakeDb:
    def __init__(self, tables: dict):
        self._tables = tables

    def GetTableForDisplayArray(self, key, *_args):
        if key not in self._tables:
            return ("", 0, [], 0, [], 0, 1)
        fields, rows, _ = self._tables[key]
        return (key, 1, fields, len(rows), [str(r.get(f, "")) for r in rows for f in fields], 0, 0)

    def GetAllFieldsInTable(self, key):
        if key not in self._tables:
            return (1, 0, [], [], [], [], [], 1)
        fields, _, units = self._tables[key]
        return (1, len(fields), fields, fields, fields, [units.get(f, "") for f in fields], [False] * len(fields), 0)


class _FakeNames:
    def __init__(self, names: list[str]):
        self._names = names

    def GetNameList(self):
        return (len(self._names), list(self._names), 0)


class _FakePropArea:
    def __init__(self, mods: dict[str, list[float]]):
        self._mods = mods

    def GetModifiers(self, name: str):
        return (list(self._mods[name]), 0)


class _FakeAnalyze:
    def __init__(self, statuses: dict[str, int]):
        self._statuses = statuses

    def GetCaseStatus(self):
        ks = list(self._statuses)
        return (len(ks), ks, [self._statuses[k] for k in ks], 0)


class _FakeSap:
    def __init__(self, model_path: str, spec_rows: list[dict[str, str]] | None = None):
        self._path = model_path
        s_rows = spec_rows if spec_rows is not None else [
            {"Name": "DEPREM_X", "LoadName": "U1", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
            {"Name": "DEPREM_Y", "LoadName": "U2", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
        ]
        tables = {
            "Story Definitions": (["Story", "Height"], [{"Story": "ZEMIN", "Height": "3.6"}], {"Height": "m"}),
            "Tower and Base Story Definitions": (["BSName"], [{"BSName": "TEMEL"}], {}),
            "Load Pattern Definitions": (["Name", "Type"], [{"Name": "OZ_AGIRLIK", "Type": "Dead"}, {"Name": "HAREKETLI", "Type": "Live"}], {}),
            "Mass Source Definition": (
                ["Name", "IsDefault", "SourceSelf", "SourceLoads", "LoadPattern", "Multiplier"],
                [{"Name": "OfisKutleKaynagi", "IsDefault": "Yes", "SourceSelf": "Yes", "SourceLoads": "Yes", "LoadPattern": "HAREKETLI", "Multiplier": "0.3"}],
                {},
            ),
            "Load Case Definitions - Response Spectrum": (["Name", "LoadName", "Function", "TransAccSF", "EccenRatio", "ModalCase"], s_rows, {}),
            "Functions - Response Spectrum - TSC-2018": (
                ["Name", "Period", "Value", "SDS", "SD1", "R"],
                [
                    {"Name": "OFIS_DD2", "Period": "0.0", "Value": "0.40", "SDS": "1.0", "SD1": "0.45", "R": "1.0"},
                    {"Name": "OFIS_DD2", "Period": "0.4", "Value": "1.00", "SDS": "None", "SD1": "None", "R": "None"},
                    {"Name": "OFIS_DD2", "Period": "1.0", "Value": "0.45", "SDS": "None", "SD1": "None", "R": "None"},
                ],
                {},
            ),
            "Load Combination Definitions": (["Name", "Type", "LoadName", "SF"], _office_combos(), {}),
            "Frame Section Property Definitions - Summary": (
                ["Name", "Shape", "I2Mod", "I3Mod", "AMod", "JMod"],
                [
                    {"Name": "KOL_50x50", "Shape": "Concrete Rectangular", "I2Mod": "0.70", "I3Mod": "0.70", "AMod": "1.0", "JMod": "1.0"},
                    {"Name": "KIR_30x60", "Shape": "Concrete Rectangular", "I2Mod": "0.35", "I3Mod": "0.35", "AMod": "1.0", "JMod": "1.0"},
                ],
                {},
            ),
            "Frame Section Property Definitions - Concrete Rectangular": (["Name", "DesignType"], [], {}),
            "Frame Assignments - Section Properties": (["UniqueName", "SectProp"], [{"UniqueName": "K1", "SectProp": "KOL_50x50"}, {"UniqueName": "B1", "SectProp": "KIR_30x60"}], {}),
            "Column Object Connectivity": (["UniqueName"], [{"UniqueName": "K1"}], {}),
            "Beam Object Connectivity": (["UniqueName"], [{"UniqueName": "B1"}], {}),
            "Wall Property Definitions - Specified": (["Name"], [{"Name": "PRD_25"}], {}),
            "Slab Property Definitions": (["Name"], [{"Name": "DOS_15"}], {}),
            "Area Assignments - Section Properties": (["UniqueName", "SectProp"], [{"UniqueName": "A1", "SectProp": "PRD_25"}, {"UniqueName": "A2", "SectProp": "DOS_15"}], {}),
            "Area Assignments - Property Modifiers": (["UniqueName", "F11Mod", "F22Mod", "F12Mod", "M11Mod", "M22Mod", "M12Mod"], [], {}),
            "Modal Participating Mass Ratios": (["Case", "SumUX", "SumUY"], [{"Case": "MODAL_OFIS", "SumUX": "0.97", "SumUY": "0.96"}], {}),
        }
        self.DatabaseTables = _FakeDb(tables)
        self.LoadPatterns = _FakeNames(["OZ_AGIRLIK", "HAREKETLI"])
        lc = ["OZ_AGIRLIK", "HAREKETLI", "MODAL_OFIS", "DEPREM_X", "DEPREM_Y"]
        self.LoadCases = _FakeNames(lc)
        self.PropArea = _FakePropArea({"PRD_25": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25], "DOS_15": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25]})
        self.Analyze = _FakeAnalyze({c: 4 for c in lc})

    def GetModelFilename(self, _full: bool = True):
        return self._path

    def GetModelIsLocked(self):
        return True

    def GetPresentUnits(self):
        return 6

    def SetPresentUnits(self, code: int):
        return 0 if code == 6 else 1


class Faz15Stage3UnrelatedOfficeE2ETests(unittest.TestCase):
    def test_stage3_unmocked_audit_run_project_and_reopen_unrelated_office(self) -> None:
        payload = _office_live_payload()
        try:
            import docx
        except ImportError:
            docx = None

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "KuzeyOfis_3Kat.source"
            src.write_text(json.dumps(payload), encoding="utf-8")

            audit_out = root / "audit.json"
            audit_html = root / "audit.html"
            buf_a = io.StringIO()
            with redirect_stdout(buf_a):
                rc_a = cli.main([
                    "audit-model",
                    "--input", str(src),
                    "--mode", "coefficient",
                    "--occupancy-class", "office",
                    "--sds", "1.0",
                    "--sd1", "0.45",
                    "--out", str(audit_out),
                    "--html", str(audit_html),
                ])
            self.assertEqual(rc_a, 0, buf_a.getvalue())
            audit_summary = json.loads(buf_a.getvalue())
            self.assertEqual(audit_summary["profile_id"], GENERIC_PROFILE_ID)
            self.assertEqual(audit_summary["status_counts"], {"PASS": 7})
            self.assertTrue(audit_html.is_file())
            self.assertIn(">Check<", audit_html.read_text(encoding="utf-8"))
            self.assertNotIn("Biomarker", audit_html.read_text(encoding="utf-8"))
            self.assertIn("QUALIFIED_FOR_CALCULATION", audit_html.read_text(encoding="utf-8"))

            run_out = root / "receipts"
            sum_html = root / "summary.html"
            sum_json = root / "summary.json"
            argv = [
                "run-project",
                "--source", str(src),
                "--case", "MODAL_OFIS",
                "--profile", "auto",
                "--occupancy-class", "office",
                "--project-sds", "1.0",
                "--r08-r", "7",
                "--r08-d", "2.5",
                "--r08-ch", "0.5",
                "--out", str(run_out),
                "--summary-html", str(sum_html),
                "--summary-json", str(sum_json),
            ]
            docx_out = None
            if docx is not None:
                tpl = root / "tpl.docx"
                d = docx.Document()
                d.add_paragraph("Proje: [PROJE ADI] / Blok: [BLOK ADI]")
                d.save(str(tpl))
                docx_out = root / "rapor.docx"
                argv.extend(["--docx-template", str(tpl), "--docx-out", str(docx_out)])

            buf_r = io.StringIO()
            with redirect_stdout(buf_r):
                rc_r = cli.main(argv)
            self.assertEqual(rc_r, 0, buf_r.getvalue())
            manifest = json.loads(buf_r.getvalue())
            self.assertEqual(manifest["profile_id"], GENERIC_PROFILE_ID)
            self.assertEqual(manifest["preflight_gate_decision"], "QUALIFIED_FOR_CALCULATION")
            self.assertEqual(manifest["r08_status"], "NUMERIC_PRECHECK_UNAPPROVED")
            self.assertEqual(manifest["formal_compliance"], "NOT_PROVEN")
            self.assertEqual(manifest["engineering_release"], "NOT_READY")
            run_dir = Path(manifest["run_dir"])
            self.assertTrue((run_dir / "project_manifest.json").is_file())
            self.assertTrue((run_dir / "report.html").is_file())
            self.assertTrue(sum_json.is_file())
            self.assertTrue(sum_html.is_file())
            if docx_out is not None:
                self.assertTrue(docx_out.is_file())

            # Reopen and verify the sealed suite run through the production report loader
            # (whole-building reopen-pipeline intentionally requires a building-design stage).
            from hashlib import sha256
            from tbdy_next.reporting import build_complete_report

            self.assertEqual(
                sha256((run_dir / "input.source").read_bytes()).hexdigest(),
                manifest["input_sha256"],
            )
            reopened = build_complete_report(run_out, manifest["run_id"])
            self.assertEqual(reopened["run_id"], manifest["run_id"])
            self.assertEqual(reopened["r08_second_order"]["status"], "NUMERIC_PRECHECK_UNAPPROVED")

    def test_stage3_fail_closed_rejections_occupancy_and_missing_mass_source(self) -> None:
        payload = _office_live_payload()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "office.source"
            src.write_text(json.dumps(payload), encoding="utf-8")

            # School occupancy requires n >= 0.60; 0.30 office model must FAIL (exit 3)
            buf_a = io.StringIO()
            with redirect_stdout(buf_a):
                rc_a = cli.main([
                    "audit-model", "--input", str(src), "--mode", "coefficient",
                    "--occupancy-class", "school", "--sds", "1.0", "--out", str(root / "school_audit.json"),
                ])
            self.assertEqual(rc_a, 3)

            out_school = root / "out_school"
            buf_r = io.StringIO()
            with redirect_stdout(buf_r):
                rc_r = cli.main([
                    "run-project", "--source", str(src), "--case", "MODAL_OFIS",
                    "--profile", "auto", "--occupancy-class", "school",
                    "--project-sds", "1.0", "--out", str(out_school),
                ])
            self.assertEqual(rc_r, 3)
            self.assertEqual(json.loads(buf_r.getvalue())["status"], "PREFLIGHT_BLOCKED")
            self.assertFalse(any(p.name.startswith("RUN-") for p in out_school.glob("*")) if out_school.exists() else False)

            # Missing mass source -> HOLD (exit 2)
            missing_ms = deepcopy(payload)
            del missing_ms["preflight_inputs"]["mass_source"]
            src_hold = root / "hold.source"
            src_hold.write_text(json.dumps(missing_ms), encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                rc_ah = cli.main([
                    "audit-model", "--input", str(src_hold), "--mode", "coefficient",
                    "--sds", "1.0", "--out", str(root / "hold_audit.json"),
                ])
            self.assertEqual(rc_ah, 2)
            out_hold = root / "out_hold"
            buf_rh = io.StringIO()
            with redirect_stdout(buf_rh):
                rc_rh = cli.main([
                    "run-project", "--source", str(src_hold), "--case", "MODAL_OFIS",
                    "--profile", "auto", "--project-sds", "1.0", "--out", str(out_hold),
                ])
            self.assertEqual(rc_rh, 2)
            self.assertEqual(json.loads(buf_rh.getvalue())["status"], "PREFLIGHT_BLOCKED")

    def test_live_quick_suite_auto_unmatched_and_coefficient_derivation_stub(self) -> None:
        from tbdy_next.preflight_capture import capture_preflight_on_sap as real_cap_pf

        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "KuzeyOfis_3Kat.EDB"
            edb.write_bytes(b"office-edb")
            sap = _FakeSap(str(edb))
            modal_payload = {
                "schema": "tbdy.next.modal.capture.v1",
                "source_mode": "LIVE_ETABS",
                "table": {"table_key": "Modal Participating Mass Ratios", "fields": ["Case", "SumUX", "SumUY"], "row_count": 1, "rows": [{"Case": "MODAL_OFIS", "SumUX": "0.97", "SumUY": "0.96"}]},
                "capture_metadata": {"model_filename": str(edb), "display_selection_restored": True},
            }
            for requested in ("auto", "coefficient"):
                pf_calls = []

                def _spy_pf(*args, **kwargs):
                    pf_calls.append(kwargs.get("mode"))
                    return real_cap_pf(*args, **kwargs)

                with patch("tbdy_next.live_etabs.sys.platform", "win32"), \
                     patch("tbdy_next.live_etabs._capture_on_connected_model", side_effect=lambda _pid, fn, **kw: fn(sap)), \
                     patch("tbdy_next.live_etabs.capture_modal", return_value=deepcopy(modal_payload)), \
                     patch("tbdy_next.etabs_geometry.capture_geometry", return_value={"stage": "QUICK_GEOMETRY_SCREENING"}), \
                     patch("tbdy_next.next_capture.capture_next_facts", return_value={"schema": "tbdy.next.vs03.capture.v1"}), \
                     patch("tbdy_next.analysis_sources.capture_analysis_sources", return_value={"schema": "tbdy.next.vs04.analysis-sources.v1"}), \
                     patch("tbdy_next.basis_probe.capture_basis_probe", return_value={"schema": "tbdy.next.vs04e.basis-source-probe.v1", "table_reads": {"Functions - Response Spectrum - TSC-2018": {"status": "CAPTURED", "rows": [{"R": "7", "D": "2.5"}]}}}), \
                     patch("tbdy_next.diaphragm_probe.capture_diaphragm_modal_probe", return_value={"schema": "tbdy.next.vs04g.diaphragm-modal-probe.v1"}), \
                     patch("tbdy_next.etabs_source_gateway_windows.capture", return_value=seal({"schema": "tbdy.next.etabs.generic-source-capture.v1", "action": "capture", "status": "CAPTURED", "model": str(edb), "table_reads": {}})), \
                     patch("tbdy_next.story_second_order_capture.capture_story_second_order", return_value={"schema": "tbdy.next.r08.story-pdelta-capture.v1", "status": "CAPTURED"}), \
                     patch("tbdy_next.preflight_capture.capture_preflight_on_sap", side_effect=_spy_pf):
                    out = read_quick_suite_from_running_etabs("MODAL_OFIS", with_vs04=True, process_id=77, model_profile=requested, include_preflight=True)

                self.assertEqual(pf_calls, ["coefficient"])
                self.assertEqual(out["model_profile"], GENERIC_PROFILE_ID)
                self.assertEqual(out["case_roles"]["spectrum_case_x"], "DEPREM_X")
                self.assertEqual(out["case_roles"]["spectrum_case_y"], "DEPREM_Y")
                self.assertEqual(out["case_roles"]["gravity_ultimate_combination"], "DUS_ULS")
                self.assertEqual(out["generic_runtime_profile"]["id"], GENERIC_PROFILE_ID)
                self.assertEqual(out["r08_second_order_source"]["generic_runtime_profile"]["id"], GENERIC_PROFILE_ID)

            # Ambiguous U1 spectra fail closed
            ambig_sap = _FakeSap(str(edb), spec_rows=[
                {"Name": "DEP_X_A", "LoadName": "U1", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
                {"Name": "DEP_X_B", "LoadName": "U1", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
                {"Name": "DEP_Y", "LoadName": "U2", "Function": "OFIS_DD2", "TransAccSF": "9.81", "EccenRatio": "0.05", "ModalCase": "MODAL_OFIS"},
            ])
            with patch("tbdy_next.live_etabs.sys.platform", "win32"), \
                 patch("tbdy_next.live_etabs._capture_on_connected_model", side_effect=lambda _pid, fn, **kw: fn(ambig_sap)):
                with self.assertRaisesRegex(ModelProfileError, "GENERIC_RUNTIME_PROFILE_SPECTRUM_AXES_UNRESOLVED"):
                    read_quick_suite_from_running_etabs("MODAL_OFIS", with_vs04=True, process_id=77, model_profile="coefficient")

    def test_derive_generic_runtime_profile_unit_and_negative_boundaries(self) -> None:
        snap = build_preflight_snapshot_from_tables(**_office_table_kwargs())
        prof = derive_generic_runtime_profile(snap)
        self.assertEqual(prof["id"], GENERIC_PROFILE_ID)
        self.assertEqual(prof["mode"], "MODE_B_GENERAL")
        self.assertEqual(prof["dead_load_patterns"], ["OZ_AGIRLIK"])
        self.assertEqual(prof["weight_combination"], "KUTLE_G_NQ")
        self.assertEqual(prof["case_roles"]["gravity_ultimate_combination"], "DUS_ULS")
        self.assertEqual(prof["case_roles"]["gravity_service_combination"], "DUS_SLS")
        self.assertEqual(len(prof["combo_book_profile"]["families"]["ductile"]["names"]), 8)

        with self.assertRaisesRegex(ModelProfileError, "GENERIC_RUNTIME_PROFILE_INPUTS_MISSING"):
            derive_generic_runtime_profile({})

        bad_spec = deepcopy(snap)
        bad_spec["preflight_inputs"]["spectrum_definitions"]["DEPREM_X2"] = {"axis": "U1", "function": "OFIS_DD2", "sf": 9.81}
        with self.assertRaisesRegex(ModelProfileError, "GENERIC_RUNTIME_PROFILE_SPECTRUM_AXES_UNRESOLVED"):
            derive_generic_runtime_profile(bad_spec)

        bad_live = deepcopy(snap)
        del bad_live["preflight_inputs"]["live_patterns"]
        with self.assertRaisesRegex(ModelProfileError, "GENERIC_RUNTIME_PROFILE_LOAD_PATTERNS_UNRESOLVED"):
            derive_generic_runtime_profile(bad_live)

        bad_combo = deepcopy(snap)
        bad_combo["preflight_inputs"]["combination_rows"] = [
            r for r in bad_combo["preflight_inputs"]["combination_rows"] if r["Name"] != "DUS_ULS"
        ]
        with self.assertRaisesRegex(ModelProfileError, "GENERIC_RUNTIME_PROFILE_GRAVITY_COMBOS_UNRESOLVED"):
            derive_generic_runtime_profile(bad_combo)

    def test_faz15_files_outside_g2_fingerprint_list(self) -> None:
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "model_profile.py",
            "preflight_capture.py",
            "live_etabs.py",
            "phase2_capture.py",
            "story_second_order.py",
            "engineering/analysis_setup.py",
            "project_runner.py",
            "cli.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
