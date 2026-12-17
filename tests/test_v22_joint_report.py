"""V22 / CHK-128 report, card accounting and 6.1–6.3 table parity tests."""
from base64 import b64encode
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.analysis_sources import CAPTURE_SCHEMA as VS04_CAPTURE_SCHEMA
from tbdy_next.cli import main
from tbdy_next.column_engine.native_archive import digest
from tbdy_next.engineering.analysis_archive import COMPLETE, SCHEMA as ARCHIVE_SCHEMA, SPECTRAL, STATIC, ZERO
from tbdy_next.engineering.design_scenario import _digest, _source_data
from tbdy_next.engineering.report_card_coverage import report_card_coverage
from tbdy_next.reporting import _joint_shear_tables, build_complete_report, build_printable_html
from tbdy_next.vs05_d4_source_authority import SPECTRUM, SUMMARY
from vertical_slice_fixture import MODEL, generic, source_and_request, table


def _fixture_with_archive(*, wall_at_roof=False):
    raw, request = source_and_request()
    source = json.loads(raw)
    b1 = source["vs06_b1_geometry_source"]
    pts = b1["table_reads"]["Point Object Connectivity"]
    pts["fields"].append("PointBay")
    pts["field_metadata"]["field_keys"].append("PointBay")
    pts["field_metadata"]["units_by_field"]["PointBay"] = ""
    bays = {"P0": "P1", "P1": "P1", "P2": "P2", "P3": "P3",
            "S0": "S0", "S1": "S1", "S2": "S2", "S3": "S3"}
    for row in pts["rows"]:
        row["PointBay"] = bays[row["UniqueName"]]
    b1["payload_sha256"] = digest({k: v for k, v in b1.items() if k != "payload_sha256"})
    drift_reads = deepcopy(source["vs05_delta_source"]["table_reads"])
    drift_reads["Point Object Connectivity"] = deepcopy(pts)
    source["vs05_delta_source"] = generic(drift_reads)

    basis_reads = source["vs04_basis_probe"]["table_reads"]
    sp_tab = basis_reads[SPECTRUM]
    sp_tab["fields"].append("ModalCase")
    sp_tab["field_metadata"]["field_keys"].append("ModalCase")
    sp_tab["field_metadata"]["units_by_field"]["ModalCase"] = ""
    for row in sp_tab["rows"]:
        row["ModalCase"] = "Modal"

    def _vs04_tab(key, fields, rows, units):
        t = table(key, fields, rows, units)
        t["field_metadata"]["field_count"] = len(t["fields"])
        return t

    omega = 2.0 * 3.141592653589793
    mode_count = len(source["table"]["rows"])
    source["analysis_sources"] = {
        "schema": VS04_CAPTURE_SCHEMA,
        "source_mode": "LIVE_ETABS",
        "display_selection_restored": True,
        "units_before": 6,
        "units_after": 6,
        "analysis_generation_proven": False,
        "combination_roles_approved": False,
        "requested_cases": {"modal": "Modal", "x_candidate": "RSX", "y_candidate": "RSY"},
        "tables": {
            "Modal Periods And Frequencies": _vs04_tab(
                "Modal Periods And Frequencies",
                ["Case", "Mode", "Period", "Frequency", "CircFreq", "Eigenvalue"],
                [("Modal", str(i + 1), "1.0", "1.0", f"{omega:.12f}", f"{omega * omega:.12f}")
                 for i in range(mode_count)],
                {"Period": "sec", "Frequency": "cyc/sec", "CircFreq": "rad/sec", "Eigenvalue": "rad2/sec2"},
            ),
            "Base Reactions": _vs04_tab(
                "Base Reactions",
                ["OutputCase", "CaseType", "StepType", "StepNumber", "FX", "FY", "FZ", "MX", "MY", "MZ", "X", "Y", "Z"],
                [("RSX", "LinRespSpec", "Max", "0", "25", "0", "0", "0", "75", "0", "0", "0", "0"),
                 ("RSY", "LinRespSpec", "Max", "0", "0", "20", "0", "60", "0", "0", "0", "0", "0")],
                {**dict.fromkeys(("FX", "FY", "FZ"), "kN"), **dict.fromkeys(("MX", "MY", "MZ"), "kN-m"),
                 **dict.fromkeys(("X", "Y", "Z"), "m")},
            ),
            "Story Drifts": _vs04_tab(
                "Story Drifts",
                ["Story", "OutputCase", "CaseType", "StepType", "StepNumber", "Direction", "Drift", "Drift/", "Label", "X", "Y", "Z"],
                [("S1", "RSX", "LinRespSpec", "Max", "0", "X", "0.001", "1000", "P1", "0", "0", "3"),
                 ("S1", "RSY", "LinRespSpec", "Max", "0", "Y", "0.001", "1000", "P1", "0", "0", "3")],
                {"Drift": "", "Drift/": "", "X": "m", "Y": "m", "Z": "m"},
            ),
        },
    }
    frame_count = source["column_axial"]["r10_source"]["table_reads"]["Objects and Elements - Frames"]["row_count"]
    cases = basis_reads[SUMMARY]["rows"]
    static_names = [r["Name"] for r in cases if r["Type"] == "Linear Static"]

    area_conn = ["$ AREA CONNECTIVITIES"]
    area_asg = ["$ AREA ASSIGNS"]
    if wall_at_roof:
        area_conn.append("AREA W1 PANEL 4 P1 P2 P2 P1 1 1 0 0")
        area_asg.append('AREAASSIGN W1 "S1" SECTION Wall_40cm')

    loadcase_lines = [f'LOADCASE "{name}" TYPE "Linear Static" INITCOND "NONE"' for name in static_names]
    loadcase_lines.append('LOADCASE "Modal" TYPE "Modal - Ritz" INITCOND "NONE"')
    loadcase_lines.extend(f'LOADCASE "{sp}" TYPE "Response Spectrum" MODALCASE "Modal"' for sp in ("RSX", "RSY"))

    export = "\n".join([
        "$ CONTROLS", "UNITS KN M C",
        'PDELTA  METHOD "NONE"',
        *loadcase_lines,
        "$ STORIES - IN SEQUENCE FROM TOP", 'STORY "S1" 3', 'STORY "Base" 0',
        "$ FRAME SECTIONS",
        'FRAMESECTION "C80" MATERIAL "C35/45" SHAPE "Concrete Rectangular" D 0.8 B 0.8',
        'FRAMESECTION "B60x50" MATERIAL "C35/45" SHAPE "Concrete Rectangular" D 0.5 B 0.6',
        "$ POINT COORDINATES",
        "POINT P1 0 0", "POINT P2 5 0", "POINT P3 0 5",
        "POINT S0 -1 -1", "POINT S1 1 -1", "POINT S2 1 1", "POINT S3 -1 1",
        "$ LINE CONNECTIVITIES",
        "LINE C1 COLUMN P1 P1 1", "LINE B1 BEAM P1 P2 0", "LINE B2 BEAM P1 P3 0",
        "$ LINE ASSIGNS",
        'LINEASSIGN C1 "S1" SECTION C80',
        'LINEASSIGN B1 "S1" SECTION B60x50 CARDINALPT 8',
        'LINEASSIGN B2 "S1" SECTION B60x50 CARDINALPT 8',
        *area_conn, *area_asg,
        "$ SLAB PROPERTIES", "$ SHELL OBJECT LOADS", "$ POINT OBJECT LOADS", "$ END OF MODEL FILE", "",
    ])
    log_path = MODEL[:-4] + ".LOG"
    log = "\n".join([
        f"File: {log_path}",
        "B E G I N   A N A L Y S I S",
        f"NUMBER OF FRAME/TENDON ELEMENTS = {frame_count}",
        "FORMING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS",
        STATIC, ZERO, *(f"CASE: {name.upper()}" for name in static_names),
        "R I T Z   M O D A L   A N A L Y S I S", "CASE: MODAL", ZERO, f"NUMBER OF RITZ MODES FOUND = {mode_count}",
        SPECTRAL, "CASE: RSX", "USING MODES FROM CASE: MODAL", f"NUMBER OF DYNAMIC MODES TO BE USED = {mode_count}",
        SPECTRAL, "CASE: RSY", "USING MODES FROM CASE: MODAL", f"NUMBER OF DYNAMIC MODES TO BE USED = {mode_count}",
        COMPLETE,
    ])
    native_sha = _digest(_source_data(source))
    raw_out = json.dumps(source, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    req = deepcopy(request)
    req["parent_input_sha256"] = sha256(raw_out).hexdigest()
    for key in ("analysis_basis", "second_order_basis"):
        req[key]["source_data_sha256"] = native_sha
    req["analysis_archive"] = {
        "schema": ARCHIVE_SCHEMA,
        "source_data_sha256": native_sha,
        "observed_edb_sha256": "c" * 64,
        "model_export_base64": b64encode(export.encode("utf-8")).decode("ascii"),
        "log_base64": b64encode(log.encode("utf-8")).decode("ascii"),
    }
    return raw_out, req


def _run_whole_building(root: Path, raw: bytes, request: dict):
    root.mkdir(parents=True, exist_ok=True)
    (root / "input.json").write_bytes(raw)
    (root / "scenario.json").write_text(json.dumps(request), encoding="utf-8")
    stream = io.StringIO()
    with redirect_stdout(stream):
        code = main(["run-pipeline", "--source", str(root / "input.json"), "--case", "Modal",
                     "--out", str(root / "runs"), "--design-scenario", str(root / "scenario.json"),
                     "--whole-building"])
    if code != 0:
        raise AssertionError(stream.getvalue())
    summary = json.loads(stream.getvalue())
    run_dir = Path(summary["run_dir"])
    report = build_complete_report(run_dir.parent, run_dir.name)
    return report, build_printable_html(report)


class V22JointReportTests(unittest.TestCase):
    def test_unarchived_run_holds_v22_while_reconciled_e2k_delivers_roof_joint_and_print_tables(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_no_arch, req_no_arch = source_and_request()
            rep_no_arch, html_no_arch = _run_whole_building(root / "no_arch", raw_no_arch, req_no_arch)
            cards_no_arch = {r["card"]: r for r in rep_no_arch["v01_v36_accounting"]["cards"]}
            self.assertEqual(cards_no_arch["V22"]["evaluated"], 0)
            self.assertEqual(cards_no_arch["V22"]["expected"], 2)
            self.assertEqual(cards_no_arch["V22"]["disposition"], "HOLD_MISSING_INPUT")
            self.assertIn("Assumed centered", rep_no_arch["joint_shear_table"]["rows"][0][6])
            self.assertIn('id="joint-confinement"', html_no_arch)
            self.assertIn('id="beam-column-joint-shear"', html_no_arch)

            raw_arch, req_arch = _fixture_with_archive(wall_at_roof=False)
            rep_arch, html_arch = _run_whole_building(root / "with_arch", raw_arch, req_arch)
            cards_arch = {r["card"]: r for r in rep_arch["v01_v36_accounting"]["cards"]}
            self.assertEqual(cards_arch["V22"]["evaluated"], 2)
            self.assertEqual(cards_arch["V22"]["expected"], 2)
            self.assertEqual(cards_arch["V22"]["disposition"], "DELIVERED_SCOPED_RESULT")
            conf_rows = rep_arch["joint_confinement_table"]["rows"]
            shear_rows = rep_arch["joint_shear_table"]["rows"]
            self.assertEqual(len(conf_rows), 1)
            self.assertEqual(conf_rows[0][-1], "Proven (.e2k centered faces)")
            self.assertEqual(len(shear_rows), 2)
            for row in shear_rows:
                self.assertEqual(row[6], "Proven (.e2k)")
                self.assertEqual(row[-1], "Within Vmax · proven geometry & Vkol")
                self.assertIn(row[2], html_arch)

            raw_wall, req_wall = _fixture_with_archive(wall_at_roof=True)
            rep_wall, _ = _run_whole_building(root / "wall_arch", raw_wall, req_wall)
            cards_wall = {r["card"]: r for r in rep_wall["v01_v36_accounting"]["cards"]}
            self.assertEqual(cards_wall["V22"]["evaluated"], 0)
            self.assertEqual(cards_wall["V22"]["expected"], 2)
            self.assertEqual(cards_wall["V22"]["disposition"], "HOLD_MISSING_INPUT")
            self.assertEqual(rep_wall["joint_confinement_table"]["rows"][0][-1], "Hold · wall panel at joint")
            self.assertTrue(all("wall panel at joint" in r[-1] for r in rep_wall["joint_shear_table"]["rows"]))

    def test_c29_bar_clash_hold_and_incomplete_vkol_stay_visible_in_joint_shear_table(self):
        r10 = {
            "per_member": {
                "64": {
                    "member_joint_ends": [{
                        "member_id": "64", "label": "C29", "story": "+9.00", "end": "J", "point_id": "25",
                        "status": "JOINT_GEOMETRIC_REFERENCES_CALCULATED", "enclosure_scenario": "UNENCLOSED",
                        "faces": {"2+": {"frame_id": "340", "native_end": "J", "beam_width_mm": 600.0}},
                        "missing_faces": ["2-", "3+", "3-"], "narrow_faces": [],
                        "axes": [{
                            "axis": "V2",
                            "calculation": {"b_mm": 800.0, "h_mm": 800.0, "bj_mm": 800.0,
                                            "geometric_limit_kn": 3786.291, "physical_geometry_proven": True},
                            "joint_shear_ve": {
                                "sway_a_ve_kn": 600.0, "sway_b_ve_kn": 600.0, "governing_ve_kn": 600.0,
                                "geometric_limit_kn": 3786.291, "utilization": 600.0 / 3786.291,
                                "within_geometric_limit": True, "v_kol_used_kn": 0.0,
                                "v_kol_basis": "ROOF_JOINT_NO_UPPER_COLUMN_VKOL_ZERO",
                                "column_shear_scope_complete": True,
                                "expected_seismic_combinations": ["E1"], "missing_column_shear_combinations": [],
                            },
                        }],
                    }]
                }
            }
        }
        c29 = {"joints": [{"joint_id": "25", "registered_3d_collision_free": True,
                           "fabrication_trial": {"outstanding": ["straight_interference"]}}]}
        tables = _joint_shear_tables(r10, c29)
        self.assertIn("C29 bar-clash hold", tables["joint_shear_table"]["rows"][0][-1])
        coverage = report_card_coverage({"building_design": {}, "r10_live": r10}, {}, ())
        v22 = next(c for c in coverage["cards"] if c["card"] == "V22")
        self.assertEqual((v22["evaluated"], v22["expected"]), (1, 1))

    def test_v22_counts_explicit_conservative_zero_vkol_with_transparent_label(self):
        r10 = {
            "per_member": {
                "100": {
                    "member_joint_ends": [{
                        "axes": [{
                            "axis": "V2",
                            "calculation": {"physical_geometry_proven": True},
                            "joint_shear_ve": {
                                "governing_ve_kn": 900.0,
                                "geometric_limit_kn": 3500.0,
                                "column_shear_scope_complete": False,
                                "v_kol_basis": "CONSERVATIVE_ZERO_VKOL_INCOMPLETE_SEISMIC_SHEAR",
                                "v_kol_used_kn": 0.0,
                            },
                        }]
                    }]
                }
            }
        }
        coverage = report_card_coverage({"building_design": {}, "r10_live": r10}, {}, ())
        v22 = next(c for c in coverage["cards"] if c["card"] == "V22")
        self.assertEqual((v22["evaluated"], v22["expected"]), (1, 1))
        self.assertIn("conservative Vkol=0", v22["detail"])


if __name__ == "__main__":
    unittest.main()
