"""Tests for Milestone A (S6 Mode B End-to-End Live Suite Pipeline & Reports)."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
import hashlib
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tbdy_next import cli
from tbdy_next.analysis_sources import capture_analysis_sources
from tbdy_next.diaphragm_probe import capture_diaphragm_modal_probe
from tbdy_next.engineer_summary_report import build_engineer_summary, render_engineer_summary_html
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.pipeline import EnginePipelineRunner
from tbdy_next.etabs_modal import ModalCaptureError
from tbdy_next.etabs_source_gateway_windows import capture as gateway_capture, seal
from tbdy_next.live_etabs import _derive_mode_b_r08_config, read_quick_suite_from_running_etabs
from tbdy_next.model_profile import resolve_model_profile
from tbdy_next.next_capture import capture_next_facts
from tbdy_next.preflight_capture import capture_live_preflight_snapshot, capture_preflight_on_sap
from tbdy_next.receipts import ReceiptRun
from tbdy_next.reporting import build_complete_report, build_printable_html
from tbdy_next.reporting_docx import render_docx_projection
from tbdy_next.story_delta import DeltaSourceError
from tbdy_next.story_drift_binding import _verify_generic_capture
from tbdy_next.story_second_order import _combo_terms, _weight_terms
from tbdy_next.story_second_order_capture import StorySecondOrderCaptureError, capture_story_second_order


def _table_raw(fields: list[str], rows: list[dict[str, str]]):
    flat = []
    for r in rows:
        for f in fields:
            flat.append(str(r.get(f, "")))
    return (len(fields), 1, fields, len(rows), flat, 0)


def _meta_raw(fields: list[str], units: dict[str, str] | None = None):
    u = [str((units or {}).get(f, "")) for f in fields]
    return (1, len(fields), fields, fields, [""] * len(fields), u, [True] * len(fields), 0)


class _ReversingDB:
    """Stub ETABS DatabaseTables that returns selected cases/combos in reversed order."""

    def __init__(self, tables: dict[str, tuple[list[str], list[dict[str, str]], dict[str, str]]]):
        self._tables = tables
        self._cases: tuple[str, ...] = ("INIT_A", "INIT_B")
        self._combos: tuple[str, ...] = ("C_INIT",)
        self.tamper_set_cases = False
        self.tamper_set_combos = False

    def GetLoadCasesSelectedForDisplay(self):
        return (len(self._cases), list(self._cases), 0)

    def SetLoadCasesSelectedForDisplay(self, req):
        if self.tamper_set_cases:
            self._cases = ("WRONG_CASE",)
        else:
            vals = [x for x in req if x]
            # Simulate ETABS 23.2 returning selected cases in internal reversed order.
            self._cases = tuple(reversed(vals))
        return 0

    def GetLoadCombinationsSelectedForDisplay(self):
        return (len(self._combos), list(self._combos), 0)

    def SetLoadCombinationsSelectedForDisplay(self, req):
        if self.tamper_set_combos:
            self._combos = ("WRONG_COMBO",)
        else:
            vals = [x for x in req if x]
            self._combos = tuple(reversed(vals))
        return 0

    def GetAvailableTables(self):
        keys = list(self._tables.keys())
        return (len(keys), keys, keys, [0] * len(keys), 0)

    def GetAllFieldsInTable(self, key: str):
        if key not in self._tables:
            return (0, 0, [], [], [], [], [], 1)
        fields, _, units = self._tables[key]
        return _meta_raw(fields, units)

    def GetTableForDisplayArray(self, key, *_args):
        if key not in self._tables:
            return (0, 0, [], 0, [], 1)
        fields, rows, _ = self._tables[key]
        return _table_raw(fields, rows)

    def GetTableForDisplayXMLString(self, key, *_args):
        return ([], 0, "<table/>", 0)


class _StubApiList:
    def __init__(self, names: list[str]):
        self._names = names

    def GetNameList(self):
        return (len(self._names), list(self._names), 0)


class _StubPropArea:
    def __init__(self, mods: dict[str, list[float]]):
        self._mods = mods

    def GetModifiers(self, name: str):
        return (list(self._mods[name]), 0)


class _StubAnalyze:
    def __init__(self, statuses: dict[str, int]):
        self._statuses = statuses

    def GetCaseStatus(self):
        names = list(self._statuses.keys())
        vals = [self._statuses[n] for n in names]
        return (len(names), names, vals, 0)


class _StubSap:
    def __init__(self, model_path: str, db: _ReversingDB, *, lp=(), lc=(), mods=None, statuses=None):
        self._model_path = model_path
        self.DatabaseTables = db
        self.LoadPatterns = _StubApiList(list(lp))
        self.LoadCases = _StubApiList(list(lc))
        self.PropArea = _StubPropArea(mods or {})
        self.Analyze = _StubAnalyze(statuses or {})

    def GetModelFilename(self, _full: bool = True):
        return self._model_path

    def GetModelIsLocked(self):
        return True

    def GetPresentUnits(self):
        return 6

    def SetPresentUnits(self, code: int):
        return 0 if code == 6 else 1


def _make_preflight_stub(model_path: str):
    tables = {
        "Story Definitions": (["Story", "Height", "Tower"], [{"Story": "+4.50", "Height": "4.5", "Tower": "T1"}], {"Height": "m"}),
        "Tower and Base Story Definitions": (["BSName"], [{"BSName": "Base"}], {}),
        "Load Case Definitions - Response Spectrum": (
            ["Name", "LoadName", "Function", "TransAccSF"],
            [
                {"Name": "SPECX_UST", "LoadName": "U1", "Function": "SPECT_UST_X", "TransAccSF": "15.0"},
                {"Name": "SPECY_UST", "LoadName": "U2", "Function": "SPECT_UST_Y", "TransAccSF": "14.0"},
            ],
            {},
        ),
        "Load Combination Definitions": (
            ["Name", "Type", "LoadName", "SF"],
            [
                {"Name": "G+nQ", "Type": "Linear Add", "LoadName": "DL", "SF": "1"},
                {"Name": "G+nQ", "Type": "None", "LoadName": "SDL", "SF": "1"},
                {"Name": "G+nQ", "Type": "None", "LoadName": "WDL", "SF": "1"},
                {"Name": "G+nQ", "Type": "None", "LoadName": "LL", "SF": "0.6"},
                {"Name": "G+nQ", "Type": "None", "LoadName": "Snow", "SF": "0.6"},
            ],
            {},
        ),
        "Frame Section Property Definitions - Summary": (
            ["Name", "Shape"],
            [{"Name": "C60x60", "Shape": "Concrete Rectangular"}],
            {},
        ),
        "Frame Section Property Definitions - Concrete Rectangular": (
            ["Name", "I2Mod", "I3Mod"],
            [{"Name": "C60x60", "I2Mod": "0.7", "I3Mod": "0.7"}],
            {},
        ),
        "Frame Assignments - Section Properties": (
            ["UniqueName", "SectProp"],
            [{"UniqueName": "C1", "SectProp": "C60x60"}],
            {},
        ),
        "Column Object Connectivity": (["UniqueName", "Story"], [{"UniqueName": "C1", "Story": "+4.50"}], {}),
        "Beam Object Connectivity": (["UniqueName", "Story"], [], {}),
        "Wall Property Definitions - Specified": (["Name"], [{"Name": "W25"}], {}),
        "Slab Property Definitions": (["Name"], [{"Name": "S15"}], {}),
        "Area Assignments - Property Modifiers": (["UniqueName", "F11Mod", "F22Mod", "F12Mod", "M11Mod", "M22Mod", "M12Mod"], [], {}),
        "Modal Participating Mass Ratios": (
            ["Case", "Mode", "Period", "UX", "UY", "SumUX", "SumUY"],
            [{"Case": "Modal", "Mode": "1", "Period": "0.52", "UX": "0.96", "UY": "0.97", "SumUX": "0.96", "SumUY": "0.97"}],
            {},
        ),
    }
    db = _ReversingDB(tables)
    lp = ["DL", "SDL", "WDL", "LL", "Snow"]
    lc = ["DL", "SDL", "WDL", "LL", "Modal", "SPECX_UST", "SPECY_UST", "EDZ"]
    mods = {
        "W25": [0.5, 0.5, 0.5, 0.25, 0.25, 0.25],
        "S15": [0.25, 0.25, 0.25, 0.25, 0.25, 0.25],
    }
    statuses = {c: 4 for c in lc}
    return _StubSap(model_path, db, lp=lp, lc=lc, mods=mods, statuses=statuses)


class PreflightCaptureOnSapTests(unittest.TestCase):
    def test_parity_with_capture_live_preflight_snapshot(self):
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "B-BLOK_E226_R1.EDB"
            edb.write_bytes(b"synthetic-edb-bytes")
            prof = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")
            sap = _make_preflight_stub(str(edb))
            direct = capture_preflight_on_sap(sap, prof=prof, scope="upper", process_id=42)
            with patch("tbdy_next.preflight_capture._with_etabs", side_effect=lambda _pid, fn: fn(sap)):
                wrapped = capture_live_preflight_snapshot(42, profile="ETEX_TBDY2018_SINGLE_STAGE_V1", scope="upper")
            self.assertEqual(direct["snapshot"], wrapped["snapshot"])
            self.assertEqual(direct["preflight_audit"], wrapped["preflight_audit"])
            self.assertEqual(direct["generation_proof"], wrapped["generation_proof"])
            self.assertTrue(direct["analysis_generation_proven"])


class OutOfOrderSelectionTests(unittest.TestCase):
    def _base_db(self):
        return _ReversingDB({
            "Material Properties - Concrete Data": (["Material", "Fc"], [{"Material": "C30", "Fc": "30000"}], {"Fc": "kN/m2"}),
            "Story Max Over Avg Drifts": (["Story", "OutputCase", "CaseType", "StepType", "Direction", "Max Drift", "Avg Drift", "Ratio"], [{"Story": "+4.50", "OutputCase": "SPECX_UST", "CaseType": "LinRespSpec", "StepType": "Max", "Direction": "X", "Max Drift": "0.01", "Avg Drift": "0.01", "Ratio": "1.0"}], {"Max Drift": "m", "Avg Drift": "m", "Ratio": ""}),
            "Modal Periods And Frequencies": (["Case", "Mode", "Period", "Frequency", "CircFreq", "Eigenvalue"], [{"Case": "Modal", "Mode": "1", "Period": "0.5", "Frequency": "2", "CircFreq": "12.566", "Eigenvalue": "157.9"}], {"Period": "sec", "Frequency": "cyc/sec", "CircFreq": "rad/sec", "Eigenvalue": "rad2/sec2"}),
            "Base Reactions": (["OutputCase", "CaseType", "StepType", "StepNumber", "FX", "FY", "FZ", "MX", "MY", "MZ", "X", "Y", "Z"], [{"OutputCase": "SPECX_UST", "CaseType": "LinRespSpec", "StepType": "Max", "StepNumber": "0", "FX": "100", "FY": "0", "FZ": "0", "MX": "0", "MY": "0", "MZ": "0", "X": "0", "Y": "0", "Z": "0"}], {"FX": "kN", "FY": "kN", "FZ": "kN", "MX": "kN-m", "MY": "kN-m", "MZ": "kN-m", "X": "m", "Y": "m", "Z": "m"}),
            "Story Drifts": (["Story", "OutputCase", "CaseType", "StepType", "StepNumber", "Direction", "Drift", "Drift/", "Label", "X", "Y", "Z"], [{"Story": "+4.50", "OutputCase": "SPECX_UST", "CaseType": "LinRespSpec", "StepType": "Max", "StepNumber": "0", "Direction": "X", "Drift": "0.002", "Drift/": "1/500", "Label": "1", "X": "0", "Y": "0", "Z": "0"}], {"Drift": "", "Drift/": "", "X": "m", "Y": "m", "Z": "m"}),
            "Diaphragm Definitions": (["Diaphragm"], [{"Diaphragm": "D1"}], {}),
            "Area Assignments - Diaphragms": (["UniqueName"], [{"UniqueName": "A1"}], {}),
            "Joint Assignments - Diaphragms": (["UniqueName"], [{"UniqueName": "J1"}], {}),
            "Response Spectrum Modal Info": (["OutputCase"], [{"OutputCase": "SPECX_UST"}], {}),
            "Story Forces": (["Story", "OutputCase", "CaseType", "Location", "VX", "VY", "P"], [{"Story": "+4.50", "OutputCase": "SPECX_UST", "CaseType": "LinRespSpec", "Location": "Bottom", "VX": "100", "VY": "0", "P": "0"}], {"VX": "kN", "VY": "kN", "P": "kN"}),
            "Story Definitions": (["Story", "Height", "Tower"], [{"Story": "+4.50", "Height": "4.5", "Tower": "T1"}], {"Height": "m"}),
            "Tower and Base Story Definitions": (["BSName"], [{"BSName": "Base"}], {}),
            "Mass Summary by Story": (["Story", "UX", "UY"], [{"Story": "+4.50", "UX": "100", "UY": "100"}], {"UX": "ton", "UY": "ton"}),
            "Mass Source Definition": (["Name"], [{"Name": "MsSrc1"}], {}),
            "Load Combination Definitions": (["Name", "Type", "LoadName", "SF"], [{"Name": "G+nQ", "Type": "Linear Add", "LoadName": "DL", "SF": "1"}], {}),
            "Load Case Definitions - Summary": (["Name"], [{"Name": "Modal"}], {}),
        })

    def test_reversed_order_succeeds_and_wrong_selection_fails(self):
        db = self._base_db()
        sap = _StubSap("C:\\tmp\\B-BLOK_E226_R1.EDB", db)

        r_next = capture_next_facts(sap, x_case="SPECX_UST", y_case="SPECY_UST")
        self.assertTrue(r_next["case_selection_restored"])
        self.assertEqual(set(db._cases), {"INIT_A", "INIT_B"})

        r_vs04 = capture_analysis_sources(sap, modal_case="Modal", x_case="SPECX_UST", y_case="SPECY_UST")
        self.assertTrue(r_vs04["display_selection_restored"])

        r_diaph = capture_diaphragm_modal_probe(sap, spectrum_cases=("SPECX_UST", "SPECY_UST"))
        self.assertTrue(r_diaph["display_selection_restored"])

        cfg = {
            "x_case": "SPECX_UST", "y_case": "SPECY_UST", "weight_combo": "G+nQ",
            "R": "7", "D": "2.5", "Ch": "0.5", "live_model_basename": "B-BLOK_E226_R1.EDB",
        }
        r_r08 = capture_story_second_order(sap, configuration=cfg)
        self.assertTrue(r_r08["combination_selection_restored"])

        # Negative tests: wrong selection MUST fail closed.
        db.tamper_set_cases = True
        with self.assertRaises(ModalCaptureError):
            capture_next_facts(sap, x_case="SPECX_UST", y_case="SPECY_UST")
        with self.assertRaises(ModalCaptureError):
            capture_analysis_sources(sap, modal_case="Modal", x_case="SPECX_UST", y_case="SPECY_UST")
        with self.assertRaises(ModalCaptureError):
            capture_diaphragm_modal_probe(sap, spectrum_cases=("SPECX_UST", "SPECY_UST"))
        db.tamper_set_cases = False
        db.tamper_set_combos = True
        with self.assertRaises(StorySecondOrderCaptureError):
            capture_story_second_order(sap, configuration=cfg)


class GatewayCaseRolesSealTests(unittest.TestCase):
    def test_case_roles_included_before_seal_and_omitted_for_mode_a(self):
        db = _ReversingDB({"Story Definitions": (["Story", "Height", "Tower"], [{"Story": "+4.50", "Height": "4.5", "Tower": "T1"}], {"Height": "m"})})
        sap = _StubSap("C:\\tmp\\B-BLOK_E226_R1.EDB", db)
        roles = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")["case_roles"]
        rec_b = gateway_capture(sap, action="capture", exact=("Story Definitions",), case_roles=roles)
        self.assertEqual(rec_b["case_roles"], roles)
        _verify_generic_capture(rec_b)  # raises if seal mismatch

        rec_a = gateway_capture(sap, action="capture", exact=("Story Definitions",))
        self.assertNotIn("case_roles", rec_a)
        _verify_generic_capture(rec_a)


class ModeBWeightComboTests(unittest.TestCase):
    def _src(self, combo_name: str, items: list[tuple[str, str, str]]):
        rows = [{"Name": combo_name, "Type": op, "LoadName": pat, "SF": sf} for op, pat, sf in items]
        return {
            "table_reads": {
                "Load Combination Definitions": {
                    "table_key": "Load Combination Definitions",
                    "status": "CAPTURED",
                    "fields": ["Name", "Type", "LoadName", "SF"],
                    "row_count": len(rows),
                    "rows": rows,
                    "field_metadata": {"status": "OK", "field_keys": ["Name", "Type", "LoadName", "SF"]},
                }
            }
        }

    def test_mode_b_accepts_tbdy_table_4_3_and_rejects_invalid(self):
        prof_b = resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")
        roles_b = prof_b["case_roles"]

        src1 = self._src("G+nQ", [
            ("Linear Add", "DL", "1"), ("None", "SDL", "1"), ("None", "WDL", "1"),
            ("None", "LL", "0.6"), ("None", "Snow", "0.6"),
        ])
        got1 = _combo_terms(src1, roles_b, prof_b)
        self.assertEqual(got1["LL"], Decimal("0.6"))
        self.assertEqual(got1["Snow"], Decimal("0.6"))

        src2 = self._src("G+nQ", [
            ("Linear Add", "DL", "1"), ("None", "SDL", "1"), ("None", "WDL", "1"),
            ("None", "DDL", "1"), ("None", "LL", "0.3"),
        ])
        got2 = _combo_terms(src2, roles_b, prof_b)
        self.assertEqual(got2["DDL"], Decimal("1"))
        self.assertEqual(got2["LL"], Decimal("0.3"))

        with self.assertRaises(DeltaSourceError):
            _combo_terms(self._src("G+nQ", [
                ("Linear Add", "DL", "1"), ("None", "SDL", "1"), ("None", "WDL", "1"),
                ("None", "LL", "0.45"),
            ]), roles_b, prof_b)

        with self.assertRaises(DeltaSourceError):
            _combo_terms(self._src("G+nQ", [
                ("Linear Add", "DL", "1"), ("None", "SDL", "1"), ("None", "WDL", "1"),
                ("None", "LL", "0.3"), ("None", "UNKNOWN_PAT", "1"),
            ]), roles_b, prof_b)

        # Mode A remains strictly unchanged.
        prof_a = resolve_model_profile("YENI_TEMPLATE_V1")
        roles_a = prof_a["case_roles"]
        expected_a = _weight_terms(roles_a, prof_a)
        items_a = [("Linear Add" if i == 0 else "None", k, str(v)) for i, (k, v) in enumerate(expected_a.items())]
        self.assertEqual(_combo_terms(self._src(prof_a["weight_combination"], items_a), roles_a, prof_a), expected_a)
        with self.assertRaises(DeltaSourceError):
            bad_a = [(op, k, "0.6" if k == roles_a["live_load_pattern"] else sf) for op, k, sf in items_a]
            _combo_terms(self._src(prof_a["weight_combination"], bad_a), roles_a, prof_a)


class ModeBLiveSuiteAndCliTests(unittest.TestCase):
    def test_derive_r08_config_from_basis_probe(self):
        probe = {
            "table_reads": {
                "Functions - Response Spectrum - TSC-2018": {
                    "status": "CAPTURED",
                    "rows": [{"Name": "RESP_YATAY", "R": "7", "D": "2.5"}],
                }
            }
        }
        cfg = _derive_mode_b_r08_config(
            probe, x_case="SPECX_UST", y_case="SPECY_UST",
            weight_combo="G+nQ", model_basename="B-BLOK_E226_R1.EDB",
        )
        self.assertEqual(cfg, {
            "x_case": "SPECX_UST", "y_case": "SPECY_UST", "weight_combo": "G+nQ",
            "R": "7", "D": "2.5", "Ch": "0.5", "live_model_basename": "B-BLOK_E226_R1.EDB",
        })
        self.assertIsNone(_derive_mode_b_r08_config(
            {"table_reads": {}}, x_case="SPECX_UST", y_case="SPECY_UST",
            weight_combo="G+nQ", model_basename="B-BLOK_E226_R1.EDB",
        ))

    def test_read_quick_suite_mode_b_stub(self):
        with TemporaryDirectory() as tmp:
            edb = Path(tmp) / "B-BLOK_E226_R1.EDB"
            edb.write_bytes(b"edb-content")
            sap = _make_preflight_stub(str(edb))
            modal_payload = {
                "schema": "tbdy.next.modal.capture.v1",
                "source_mode": "LIVE_ETABS",
                "table": {"table_key": "Modal Participating Mass Ratios", "fields": ["Case", "Mode", "Period", "UX", "UY", "SumUX", "SumUY"], "row_count": 1, "rows": [{"Case": "Modal", "Mode": "1", "Period": "0.52", "UX": "0.96", "UY": "0.97", "SumUX": "0.96", "SumUY": "0.97"}]},
                "capture_metadata": {"model_filename": str(edb), "display_selection_restored": True},
            }
            seen = {}

            def _fake_next(_sap, *, x_case, y_case):
                seen["next"] = (x_case, y_case)
                return {"schema": "tbdy.next.vs03.capture.v1", "x_case": x_case, "y_case": y_case}

            def _fake_vs04(_sap, *, modal_case, x_case, y_case):
                seen["vs04"] = (modal_case, x_case, y_case)
                return {"schema": "tbdy.next.vs04.analysis-sources.v1", "requested_cases": {"modal": modal_case, "x_candidate": x_case, "y_candidate": y_case}}

            def _fake_diaph(_sap, *, spectrum_cases, capture_spectrum_evidence=False):
                seen["diaph"] = spectrum_cases
                return {"schema": "tbdy.next.vs04g.diaphragm-modal-probe.v1"}

            def _fake_basis(_sap):
                return {"schema": "tbdy.next.vs04e.basis-source-probe.v1", "table_reads": {"Functions - Response Spectrum - TSC-2018": {"status": "CAPTURED", "rows": [{"R": "7", "D": "2.5"}]}}}

            def _fake_gw(_sap, **kwargs):
                if kwargs.get("preset") == "delta":
                    seen["delta_cases"] = kwargs.get("cases")
                    seen["delta_roles"] = kwargs.get("case_roles")
                return seal({"schema": "tbdy.next.etabs.generic-source-capture.v1", "action": "capture", "status": "CAPTURED", "model": str(edb), "table_reads": {}, **({"case_roles": dict(kwargs["case_roles"])} if kwargs.get("case_roles") else {})})

            def _fake_r08(_sap, *, configuration=None):
                seen["r08_cfg"] = configuration
                return {"schema": "tbdy.next.r08.story-pdelta-capture.v1", "status": "CAPTURED"}

            with patch("tbdy_next.live_etabs.sys.platform", "win32"), \
                 patch("tbdy_next.live_etabs._capture_on_connected_model", side_effect=lambda _pid, fn, **kw: fn(sap)), \
                 patch("tbdy_next.live_etabs.capture_modal", return_value=modal_payload), \
                 patch("tbdy_next.etabs_geometry.capture_geometry", return_value={"stage": "QUICK_GEOMETRY_SCREENING"}), \
                 patch("tbdy_next.next_capture.capture_next_facts", side_effect=_fake_next), \
                 patch("tbdy_next.analysis_sources.capture_analysis_sources", side_effect=_fake_vs04), \
                 patch("tbdy_next.basis_probe.capture_basis_probe", side_effect=_fake_basis), \
                 patch("tbdy_next.diaphragm_probe.capture_diaphragm_modal_probe", side_effect=_fake_diaph), \
                 patch("tbdy_next.etabs_source_gateway_windows.capture", side_effect=_fake_gw), \
                 patch("tbdy_next.story_second_order_capture.capture_story_second_order", side_effect=_fake_r08):
                out = read_quick_suite_from_running_etabs(
                    "Modal", with_vs04=True, process_id=99, model_profile="ETEX_TBDY2018_SINGLE_STAGE_V1", include_preflight=True,
                )
            self.assertEqual(seen["next"], ("SPECX_UST", "SPECY_UST"))
            self.assertEqual(seen["vs04"], ("Modal", "SPECX_UST", "SPECY_UST"))
            self.assertEqual(seen["diaph"], ("SPECX_UST", "SPECY_UST"))
            self.assertEqual(seen["delta_cases"], ("Modal", "SPECX_UST", "SPECY_UST"))
            self.assertEqual(seen["delta_roles"]["spectrum_case_x"], "SPECX_UST")
            self.assertEqual(seen["r08_cfg"]["weight_combo"], "G+nQ")
            self.assertEqual(out["model_profile"], "ETEX_TBDY2018_SINGLE_STAGE_V1")
            self.assertEqual(out["r08_second_order_source"]["model_profile"], "ETEX_TBDY2018_SINGLE_STAGE_V1")
            self.assertIn("preflight_inputs", out)
            self.assertTrue(out["capture_metadata"]["analysis_generation_proven"])

    def test_cli_run_live_suite_and_docx_projection(self):
        import docx
        from test_model_audit_gate import _valid_snapshot

        snap = _valid_snapshot("ETEX_TBDY2018_SINGLE_STAGE_V1")
        payload = {
            "schema": "tbdy.next.modal.capture.v1",
            "source_mode": "LIVE_ETABS",
            "model_profile": "ETEX_TBDY2018_SINGLE_STAGE_V1",
            "case_roles": resolve_model_profile("ETEX_TBDY2018_SINGLE_STAGE_V1")["case_roles"],
            "combo_book_profile": "ETEX_TBDY2018_V1",
            "table": {
                "table_key": "Modal Participating Mass Ratios",
                "fields": ["Case", "Mode", "Period", "UX", "UY", "SumUX", "SumUY"],
                "row_count": 1,
                "rows": [{"Case": "Modal", "Mode": "1", "Period": "0.522", "UX": "0.96", "UY": "0.97", "SumUX": "0.96", "SumUY": "0.97"}],
            },
            "capture_metadata": {
                "model_filename": "C:\\tmp\\B-BLOK_E226_R1.EDB",
                "display_selection_restored": True,
                "model_locked": True,
                "units": 6,
                "analysis_generation_proven": True,
                "generation_proof": snap["capture_metadata"].get("generation_proof"),
            },
            "geometry_capture": snap["geometry_capture"],
            "preflight_inputs": snap["preflight_inputs"],
        }
        with TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            tpl = tdir / "tpl.docx"
            doc = docx.Document()
            doc.add_paragraph("Proje: [PROJE ADI] / Blok: [BLOK ADI] / [Henüz Çözüm Yok]")
            doc.save(str(tpl))

            out_root = tdir / "receipts"
            sum_html = tdir / "summary.html"
            sum_json = tdir / "summary.json"
            docx_out = tdir / "out.docx"
            with patch("tbdy_next.live_etabs.read_quick_suite_from_running_etabs", return_value=deepcopy(payload)):
                rc = cli.main([
                    "run-live-suite",
                    "--etabs-pid", "1234",
                    "--case", "Modal",
                    "--profile", "ETEX_TBDY2018_SINGLE_STAGE_V1",
                    "--out", str(out_root),
                    "--summary-html", str(sum_html),
                    "--summary-json", str(sum_json),
                    "--docx-template", str(tpl),
                    "--docx-out", str(docx_out),
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(sum_html.is_file())
            self.assertTrue(sum_json.is_file())
            self.assertTrue(docx_out.is_file())
            out_doc = docx.Document(str(docx_out))
            self.assertIn("B-BLOK_E226_R1", out_doc.paragraphs[0].text)
            self.assertIn("[Henüz Çözüm Yok]", out_doc.paragraphs[0].text)


class EmptyAutoComboTests(unittest.TestCase):
    def _tables(self, combo_rows):
        fields = ["Name", "Type", "LoadName", "SF", "GUID", "IsAuto"]
        return {
            "Load Combination Definitions": {
                "table_key": "Load Combination Definitions",
                "status": "CAPTURED",
                "fields": fields,
                "row_count": len(combo_rows),
                "rows": combo_rows,
                "field_metadata": {
                    "status": "OK",
                    "field_count": len(fields),
                    "field_keys": fields,
                    "units_by_field": {f: "" for f in fields},
                },
            }
        }

    def test_empty_auto_combo_allowed_and_non_auto_or_partial_rejected(self):
        from tbdy_next.vs05_d4_source_authority import SourceContractError, _combo_source

        cases = {"DL": {"type": "Linear Static"}}
        valid_rows = [
            {"Name": "G", "Type": "Linear Add", "LoadName": "DL", "SF": "1", "GUID": "g1", "IsAuto": "No"},
            {"Name": "DWalS1", "Type": "Linear Add", "LoadName": "None", "SF": "None", "GUID": "g2", "IsAuto": "Yes"},
        ]
        res = _combo_source(self._tables(valid_rows), cases)
        self.assertTrue(res["candidate_operator_reference_shape_observed"])
        self.assertEqual(res["empty_auto_combinations"], ["DWalS1"])

        clean = _combo_source(self._tables(valid_rows[:1]), cases)
        self.assertNotIn("empty_auto_combinations", clean)

        with self.assertRaises(SourceContractError):
            _combo_source(self._tables([
                {"Name": "BAD1", "Type": "Linear Add", "LoadName": "None", "SF": "None", "GUID": "g3", "IsAuto": "No"},
            ]), cases)
        with self.assertRaises(SourceContractError):
            _combo_source(self._tables([
                {"Name": "BAD2", "Type": "Linear Add", "LoadName": "DL", "SF": "None", "GUID": "g4", "IsAuto": "Yes"},
            ]), cases)


class ModeBRDFallbackTests(unittest.TestCase):
    def _capture(self, model_name: str, prof_id: str, weight_items: list[tuple[str, str, str]], x_case: str, y_case: str, weight_combo: str):
        def _t(key, fields, rows, units=None):
            return {
                "table_key": key, "status": "CAPTURED", "fields": fields,
                "row_count": len(rows), "rows": rows,
                "field_metadata": {"status": "OK", "field_count": len(fields), "field_keys": fields, "units_by_field": units or {f: "" for f in fields}},
            }

        def _wrap(tables):
            return seal({
                "schema": "tbdy.next.etabs.generic-source-capture.v1",
                "action": "capture", "status": "CAPTURED", "model": model_name,
                "model_locked": True, "model_units_code": 6, "model_units_unchanged": True,
                "selection_restored": True, "analysis_generation_proven": False,
                "table_reads": tables,
            })

        combo_rows = [{"Name": weight_combo, "Type": op, "LoadName": pat, "SF": sf} for op, pat, sf in weight_items]
        rs_tables = {
            "Load Combination Definitions": _t("Load Combination Definitions", ["Name", "Type", "LoadName", "SF"], combo_rows),
            "Story Definitions": _t("Story Definitions", ["Story", "Tower", "Height"], [{"Story": "+4.50", "Tower": "T1", "Height": "4.5"}], {"Height": "m"}),
            "Tower and Base Story Definitions": _t("Tower and Base Story Definitions", ["Tower", "BSName", "BSElev"], [{"Tower": "T1", "BSName": "Base", "BSElev": "0"}], {"BSElev": "m"}),
            "Story Forces": _t("Story Forces", ["Story", "OutputCase", "CaseType", "Location", "VX", "VY"], [
                {"Story": "+4.50", "OutputCase": x_case, "CaseType": "LinRespSpec", "Location": "Bottom", "VX": "1000", "VY": "0"},
                {"Story": "+4.50", "OutputCase": y_case, "CaseType": "LinRespSpec", "Location": "Bottom", "VX": "0", "VY": "1000"},
            ], {"VX": "kN", "VY": "kN"}),
            "Story Max Over Avg Drifts": _t("Story Max Over Avg Drifts", ["Story", "OutputCase", "CaseType", "Direction", "Avg Drift"], [
                {"Story": "+4.50", "OutputCase": x_case, "CaseType": "LinRespSpec", "Direction": "X", "Avg Drift": "0.005"},
                {"Story": "+4.50", "OutputCase": y_case, "CaseType": "LinRespSpec", "Direction": "Y", "Avg Drift": "0.005"},
            ], {"Avg Drift": "m"}),
            "Base Reactions": _t("Base Reactions", ["OutputCase", "CaseType", "StepType"], [
                {"OutputCase": x_case, "CaseType": "LinRespSpec", "StepType": "Max"},
                {"OutputCase": y_case, "CaseType": "LinRespSpec", "StepType": "Max"},
            ]),
        }
        w_tables = {
            "Story Forces": _t("Story Forces", ["Story", "OutputCase", "CaseType", "Location", "P"], [
                {"Story": "+4.50", "OutputCase": weight_combo, "CaseType": "Combination", "Location": "Bottom", "P": "-5000"},
            ], {"P": "kN"}),
            "Base Reactions": _t("Base Reactions", ["OutputCase", "CaseType", "FZ"], [
                {"OutputCase": weight_combo, "CaseType": "Combination", "FZ": "5000"},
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
            "model_profile": prof_id,
            "case_roles": resolve_model_profile(prof_id)["case_roles"],
            "configuration": {
                "x_case": x_case, "y_case": y_case, "weight_combo": weight_combo,
                "R": "7", "D": "2.5", "Ch": "0.5", "live_model_basename": Path(model_name).name,
            },
            "spectrum_source": _wrap(rs_tables),
            "weight_source": _wrap(w_tables),
        }

    def test_mode_b_falls_back_to_cfg_rd_when_profile_value_none_and_mode_a_fails(self):
        from tbdy_next.story_second_order import bind_story_second_order

        null_profile = {"fields": {"Rx": {"value": None}, "Ry": {"value": None}, "Dx": {"value": None}, "Dy": {"value": None}}}
        cap_b = self._capture(
            "B-BLOK_E226_R1.EDB", "ETEX_TBDY2018_SINGLE_STAGE_V1",
            [("Linear Add", "DL", "1"), ("None", "SDL", "1"), ("None", "WDL", "1"), ("None", "LL", "0.6"), ("None", "Snow", "0.6")],
            "SPECX_UST", "SPECY_UST", "G+nQ",
        )
        res_b = bind_story_second_order(cap_b, project_profile=null_profile)
        self.assertEqual(res_b["status"], "NUMERIC_PRECHECK_UNAPPROVED")
        self.assertEqual(res_b["project_design_parameters"], {"R_X": 7.0, "D_X": 2.5, "R_Y": 7.0, "D_Y": 2.5})

        prof_a = resolve_model_profile("YENI_TEMPLATE_V1")
        roles_a = prof_a["case_roles"]
        expected_a = _weight_terms(roles_a, prof_a)
        items_a = [("Linear Add" if i == 0 else "None", k, str(v)) for i, (k, v) in enumerate(expected_a.items())]
        cap_a = self._capture(
            "MODE_A.EDB", "YENI_TEMPLATE_V1", items_a,
            roles_a["spectrum_case_x"], roles_a["spectrum_case_y"], prof_a["weight_combination"],
        )
        res_a = bind_story_second_order(cap_a, project_profile=null_profile)
        self.assertEqual(res_a["status"], "BLOCKED_SOURCE_INVALID")
        self.assertIn("R08_PROJECT_PARAMETER_REQUIRED:Rx", res_a["reason_codes"])


class MilestoneAG2UnaffectedTests(unittest.TestCase):
    def test_modified_files_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "preflight_capture.py",
            "next_capture.py",
            "analysis_sources.py",
            "diaphragm_probe.py",
            "story_second_order_capture.py",
            "etabs_source_gateway_windows.py",
            "story_second_order.py",
            "vs05_d4_source_authority.py",
            "live_etabs.py",
            "cli.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
