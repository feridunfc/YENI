"""Tests for N-MM-C export normalization, UTF-8/cp1254 Turkish names, and staged-construction modal initcond."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
import unittest

from tbdy_next.engineering.analysis_archive import reconcile_archived_order
from tbdy_next.engineering.analysis_setup import audit_model_analysis_setup
from tbdy_next.engineering.slab_thickness import _sections
from tbdy_next.engineering.wall_boundary import wall_boundaries


def _tbl(key: str, fields: list[str], rows: list[dict[str, str]]) -> dict:
    return {
        "table_key": key,
        "status": "CAPTURED",
        "fields": fields,
        "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": {}},
        "row_count": len(rows),
        "rows": rows,
    }


def _staged_fixture(
    *,
    geom_nonlin: str = "NONE",
    neg_eigen: int = 0,
    include_using_end: bool = True,
    static_zero: bool = True,
):
    model_path = r"C:\tmp\SAMPLE_STAGE.EDB"
    log_path = r"C:\tmp\SAMPLE_STAGE.LOG"
    export = (
        'UNITS  "N"  "MM"  "C"\n'
        'PDELTA  METHOD  "NONE"\n'
        'LOADCASE "DL"  TYPE  "Linear Static"  INITCOND  "PRESET"\n'
        'LOADCASE "Modal"  TYPE  "Modal - Eigen"  INITCOND  "PRESET"\n'
        'LOADCASE "NSC_ÜstYapı"  TYPE  "Nonlinear Static Staged Construction"  INITCOND  "NONE"\n'
        'LOADCASE "Modal_ÜstYapı"  TYPE  "Modal - Ritz"  INITCOND  "NSC_ÜstYapı"\n'
        'LOADCASE "SPEC_X"  TYPE  "Response Spectrum"  MODALCASE  "Modal_ÜstYapı"\n'
    )
    using_line = (
        "USING STIFFNESS AT THE END OF CASE: NSC_ÜSTYAPı\n"
        if include_using_end
        else "USING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS\n"
    )
    zero_static = "USING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS\n" if static_zero else ""
    log_run0 = (
        f"File: {log_path}\n"
        "B E G I N   A N A L Y S I S\n"
        "NUMBER OF FRAME/TENDON ELEMENTS = 12\n"
        "FORMING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS\n"
        "L I N E A R   S T A T I C   C A S E S\n"
        f"{zero_static}"
        "CASE: DL\n"
        "E I G E N   M O D A L   A N A L Y S I S\n"
        "CASE: MODAL\n"
        "USING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS\n"
        "NUMBER OF EIGEN MODES FOUND = 6\n"
        "N O N L I N E A R   S T A T I C   A N A L Y S I S\n"
        "CASE: NSC_ÜSTYAPı\n"
        f"TYPE OF GEOMETRIC NONLINEARITY = {geom_nonlin}\n"
        "CASE: NSC_ÜSTYAPı\n"
        f"NUMBER OF NEGATIVE EIGENVALUES = {neg_eigen}, OK.\n"
        "FORMING STIFFNESS AT THE END OF CASE: NSC_ÜSTYAPı\n"
        "R I T Z   M O D A L   A N A L Y S I S\n"
        "CASE: MODAL_ÜSTYAPı\n"
        f"{using_line}"
        "NUMBER OF RITZ MODES FOUND = 3\n"
        "R E S P O N S E - S P E C T R U M   A N A L Y S I S\n"
        "CASE: SPEC_X\n"
        "USING MODES FROM CASE: MODAL_ÜSTYAPı\n"
        "NUMBER OF DYNAMIC MODES TO BE USED = 3\n"
        "A N A L Y S I S   C O M P L E T E\n"
    )
    log_run1 = (
        f"File: {log_path}\n"
        "B E G I N   A N A L Y S I S\n"
        "NUMBER OF FRAME/TENDON ELEMENTS = 12\n"
        "FORMING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS\n"
        "L I N E A R   S T A T I C   C A S E S\n"
        "USING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS\n"
        "CASE: ~STATICSPEC_X\n"
        "A N A L Y S I S   C O M P L E T E\n"
    )
    log_bytes = (log_run0 + log_run1).encode("cp1254")
    export_bytes = export.encode("utf-8")
    src_sha = "a" * 64
    source = {
        "capture_metadata": {"model_filename": model_path},
        "analysis_archive": {
            "schema": "tbdy.next.etabs-solver-archive.v1",
            "source_data_sha256": src_sha,
            "observed_edb_sha256": "b" * 64,
            "log_base64": b64encode(log_bytes).decode("ascii"),
            "model_export_base64": b64encode(export_bytes).decode("ascii"),
        },
        "vs04_basis_probe": {
            "table_reads": {
                "Load Case Definitions - Summary": _tbl("Load Case Definitions - Summary", ["Name", "Type", "GUID"], [
                    {"Name": "DL", "Type": "Linear Static", "GUID": "g1"},
                    {"Name": "Modal", "Type": "Modal - Eigen", "GUID": "g2"},
                    {"Name": "NSC_ÜstYapı", "Type": "Nonlinear Static Staged Construction", "GUID": "g3"},
                    {"Name": "Modal_ÜstYapı", "Type": "Modal - Ritz", "GUID": "g4"},
                    {"Name": "SPEC_X", "Type": "Response Spectrum", "GUID": "g5"},
                ]),
                "Load Case Definitions - Response Spectrum": _tbl("Load Case Definitions - Response Spectrum", ["Name", "ModalCase"], [
                    {"Name": "SPEC_X", "ModalCase": "Modal_ÜstYapı"},
                ]),
            }
        },
        "analysis_sources": {
            "tables": {
                "Modal Periods And Frequencies": {
                    "rows": [
                        {"Case": "Modal_ÜstYapı", "Mode": "1"},
                        {"Case": "Modal_ÜstYapı", "Mode": "2"},
                        {"Case": "Modal_ÜstYapı", "Mode": "3"},
                    ]
                }
            }
        },
        "column_axial": {
            "r10_source": {
                "table_reads": {
                    "Objects and Elements - Frames": {"row_count": 12},
                }
            }
        },
    }
    setup = {
        "source_capture_scope": "SAME_CAPTURE",
        "definition_coverage_known": True,
        "linear_static_settings": [
            {"case": "DL", "stiffness_setting": "P-Delta", "nonlinear_case": "None"},
        ],
    }
    return source, setup


def _deck_bytes(units_line: str, pt_coords: str, b: str, d: str, slab_t: str) -> bytes:
    text = (
        "$ CONTROLS\n"
        f"{units_line}\n"
        "$ STORIES - IN SEQUENCE FROM TOP\n"
        'STORY "S1" HEIGHT 3\n'
        "$ FRAME SECTIONS\n"
        f'FRAMESECTION "B1" MATERIAL "C30" SHAPE "Concrete Rectangular" D {d} B {b}\n'
        "$ POINT COORDINATES\n"
        f'POINT "P1" {pt_coords}\n'
        "$ LINE CONNECTIVITIES\n"
        'LINE "L1" BEAM "P1" "P1" 0\n'
        "$ LINE ASSIGNS\n"
        'LINEASSIGN "L1" "S1" SECTION "B1"\n'
        "$ AREA CONNECTIVITIES\n"
        'AREA "A1" FLOOR 4 "P1" "P1" "P1" "P1" 0 0 0 0\n'
        "$ AREA ASSIGNS\n"
        'AREAASSIGN "A1" "S1" SECTION "D1"\n'
        "$ SLAB PROPERTIES\n"
        f'SHELLPROP "D1" PROPTYPE "Slab" MATERIAL "C30" SLABTHICKNESS {slab_t}\n'
        "$ SHELL OBJECT LOADS\n"
        "$ POINT OBJECT LOADS\n"
        "$ END OF MODEL FILE\n"
    )
    return text.encode("utf-8")


class TestFaz2bArchiveNmmStagedAndTurkish(unittest.TestCase):
    def test_reconcile_accepts_first_order_staged_modal_and_turkish_cp1254_log(self) -> None:
        source, setup = _staged_fixture()
        out = reconcile_archived_order(source, setup)
        self.assertEqual(out["status"], "ARCHIVED_SOLVER_FIRST_ORDER_MATCHED")
        self.assertEqual(out["source_analysis_order"], "FIRST_ORDER")
        self.assertEqual(out["staged_construction_modal_initconds"], {"Modal_ÜstYapı": "NSC_ÜstYapı"})
        self.assertEqual(out["modal_mode_counts"], {"Modal": 6, "Modal_ÜstYapı": 3})

    def test_reconcile_rejects_pdelta_staged_case(self) -> None:
        source, setup = _staged_fixture(geom_nonlin="P-DELTA")
        with self.assertRaisesRegex(ValueError, "SOLVER_ARCHIVE_STAGED_NONLINEAR_UNSUPPORTED"):
            reconcile_archived_order(source, setup)

    def test_reconcile_rejects_negative_eigenvalue_staged_case(self) -> None:
        source, setup = _staged_fixture(neg_eigen=1)
        with self.assertRaisesRegex(ValueError, "SOLVER_ARCHIVE_STAGED_NONLINEAR_UNSUPPORTED"):
            reconcile_archived_order(source, setup)

    def test_reconcile_rejects_modal_without_matching_end_stiffness(self) -> None:
        source, setup = _staged_fixture(include_using_end=False)
        with self.assertRaisesRegex(ValueError, "SOLVER_ARCHIVE_MODAL_STAGED_STIFFNESS_UNPROVEN"):
            reconcile_archived_order(source, setup)

    def test_reconcile_rejects_linear_static_without_zero_stiffness(self) -> None:
        source, setup = _staged_fixture(static_zero=False)
        with self.assertRaisesRegex(ValueError, "SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN"):
            reconcile_archived_order(source, setup)

    def test_sections_normalizes_nmm_to_meters_with_exact_decimal(self) -> None:
        kn_m = _sections(_deck_bytes('UNITS "KN" "M" "C"', "25.9606 22.1326 1.45", "0.6", "0.4", "0.2"))
        n_mm = _sections(_deck_bytes('UNITS "N" "MM" "C"', "25960.6 22132.6 1450", "600", "400", "200"))
        self.assertEqual(n_mm["POINT COORDINATES"], kn_m["POINT COORDINATES"])
        self.assertEqual(n_mm["FRAME SECTIONS"], kn_m["FRAME SECTIONS"])
        self.assertEqual(n_mm["SLAB PROPERTIES"], kn_m["SLAB PROPERTIES"])

    def test_sections_rejects_unsupported_or_conflicting_units(self) -> None:
        with self.assertRaises(ValueError):
            _sections(_deck_bytes('UNITS "TON" "M" "C"', "1 2 3", "0.6", "0.4", "0.2"))
        with self.assertRaises(ValueError):
            _sections(_deck_bytes('UNITS "KN" "M" "C"\nUNITS "N" "MM" "C"', "1 2 3", "0.6", "0.4", "0.2"))

    def test_wall_boundaries_decodes_utf8_turkish_story_names(self) -> None:
        export = 'AREAASSIGN "W1" "Çatı" SECTION "P30" PIER "P1"\n'.encode("utf-8")
        source = {
            "analysis_archive": {"model_export_base64": b64encode(export).decode("ascii")},
        }
        stages = {
            "analysis_setup_reconciliation": {
                "archived_analysis_order": {
                    "status": "ARCHIVED_SOLVER_FIRST_ORDER_MATCHED",
                    "model_export_sha256": sha256(export).hexdigest(),
                }
            }
        }
        out = wall_boundaries(source, stages, {}, {"10": {"Label": "W1", "Story": "Çatı", "SectProp": "P30"}})
        self.assertEqual(out["walls"][0].get("pier"), "P1")

    def test_audit_accepts_omitted_nonlin_case_column_for_preset_or_zero(self) -> None:
        probe = {
            "table_reads": {
                "Load Case Definitions - Summary": _tbl("Load Case Definitions - Summary", ["Name", "Type", "GUID"], [
                    {"Name": "DL", "Type": "Linear Static", "GUID": "g1"},
                    {"Name": "SDL", "Type": "Linear Static", "GUID": "g2"},
                ]),
                "Load Combination Definitions": _tbl("Load Combination Definitions", ["Name", "Type", "LoadName", "SF", "GUID"], [
                    {"Name": "C1", "Type": "Linear Add", "LoadName": "DL", "SF": "1", "GUID": "c1"},
                ]),
                "Concrete Frame Design Load Combination Data": _tbl("Concrete Frame Design Load Combination Data", ["ComboName", "ComboType"], []),
                "Load Case Definitions - Linear Static": _tbl("Load Case Definitions - Linear Static", ["Name", "StiffType"], [
                    {"Name": "DL", "StiffType": "P-Delta"},
                    {"Name": "SDL", "StiffType": "Zero Initial Conditions"},
                ]),
            }
        }
        setup = audit_model_analysis_setup(probe)
        self.assertNotIn("LINEAR_STATIC_SETTINGS_NOT_OBSERVED", setup["blocker_codes"])
        self.assertEqual(
            setup["linear_static_settings"],
            [
                {"case": "DL", "stiffness_setting": "P-Delta", "nonlinear_case": None},
                {"case": "SDL", "stiffness_setting": "Zero Initial Conditions", "nonlinear_case": None},
            ],
        )

    def test_audit_rejects_omitted_nonlin_case_for_nonlinear_case_stiffness(self) -> None:
        probe = {
            "table_reads": {
                "Load Case Definitions - Summary": _tbl("Load Case Definitions - Summary", ["Name", "Type", "GUID"], [
                    {"Name": "DL", "Type": "Linear Static", "GUID": "g1"},
                ]),
                "Load Combination Definitions": _tbl("Load Combination Definitions", ["Name", "Type", "LoadName", "SF", "GUID"], [
                    {"Name": "C1", "Type": "Linear Add", "LoadName": "DL", "SF": "1", "GUID": "c1"},
                ]),
                "Concrete Frame Design Load Combination Data": _tbl("Concrete Frame Design Load Combination Data", ["ComboName", "ComboType"], []),
                "Load Case Definitions - Linear Static": _tbl("Load Case Definitions - Linear Static", ["Name", "StiffType"], [
                    {"Name": "DL", "StiffType": "Nonlinear Case"},
                ]),
            }
        }
        setup = audit_model_analysis_setup(probe)
        self.assertIn("LINEAR_STATIC_SETTINGS_NOT_OBSERVED", setup["blocker_codes"])


if __name__ == "__main__":
    unittest.main()
