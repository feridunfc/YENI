"""Reconcile archived ETABS initial stiffness and solved case order in R03."""

from base64 import b64decode
from binascii import Error as Base64Error
from hashlib import sha256
from ntpath import normcase, splitext
import re
from collections.abc import Mapping

from ..vs05_d4_source_authority import SPECTRUM, _case_summary, _source_table

SCHEMA = "tbdy.next.etabs-solver-archive.v1"
ZERO = "USING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS"
STATIC = "L I N E A R   S T A T I C   C A S E S"
MODAL = r"(?:R I T Z|E I G E N)   M O D A L   A N A L Y S I S"
SPECTRAL = "R E S P O N S E - S P E C T R U M   A N A L Y S I S"
NONLINEAR_STATIC = "N O N L I N E A R   S T A T I C   A N A L Y S I S"
COMPLETE = "A N A L Y S I S   C O M P L E T E"
_CASE = r"(?m)^\s*CASE:\s+([^\r\n]+?)\s*$"
_MODAL_KINDS = {"Modal", "Modal - Ritz", "Modal - Eigen"}
_STAGED_KIND = "Nonlinear Static Staged Construction"


def _decode_export(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _decode_log(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1254"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _case_key(name: str) -> str:
    return name.replace("İ", "I").replace("ı", "I").upper()


def _archive_bytes(value, limit):
    if not isinstance(value, str) or len(value) > (limit + 2) // 3 * 4:
        raise ValueError("SOLVER_ARCHIVE_ARTIFACT_INVALID")
    try:
        raw = b64decode(value, validate=True)
    except Base64Error as exc:
        raise ValueError("SOLVER_ARCHIVE_ARTIFACT_INVALID") from exc
    if not 0 < len(raw) <= limit:
        raise ValueError("SOLVER_ARCHIVE_ARTIFACT_INVALID")
    return raw


def normalize_solver_archive(raw, *, source_data_sha256):
    keys = {"schema", "source_data_sha256", "observed_edb_sha256", "log_base64", "model_export_base64"}
    if (not isinstance(raw, Mapping) or set(raw) != keys or raw["schema"] != SCHEMA
            or raw["source_data_sha256"] != source_data_sha256
            or not isinstance(raw["observed_edb_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", raw["observed_edb_sha256"])):
        raise ValueError("SOLVER_ARCHIVE_SOURCE_BINDING_INVALID")
    _archive_bytes(raw["log_base64"], 1_000_000)
    _archive_bytes(raw["model_export_base64"], 2_000_000)
    return dict(raw)


def reconcile_archived_order(source, analysis_setup):
    """Check actual log blocks, export settings and same-source native inventories."""
    record = source["analysis_archive"]
    log_bytes = _archive_bytes(record["log_base64"], 1_000_000)
    export_bytes = _archive_bytes(record["model_export_base64"], 2_000_000)
    log = _decode_log(log_bytes)
    export = _decode_export(export_bytes)
    tables = source["vs04_basis_probe"]["table_reads"]
    cases = _case_summary(tables, require_key=True)
    filename = splitext(source["capture_metadata"]["model_filename"])[0] + ".LOG"
    log_paths = re.findall(r"(?m)^\s*File:\s*([^\r\n]+?)\s*$", log)
    if (analysis_setup.get("source_capture_scope") != "SAME_CAPTURE"
            or not analysis_setup.get("definition_coverage_known")
            or not log_paths or set(map(normcase, log_paths)) != {normcase(filename)}
            or re.findall(r'(?m)^\s*PDELTA\s+METHOD\s+"([^"]+)"\s*$', export) != ["NONE"]):
        raise ValueError("SOLVER_ARCHIVE_MODEL_OR_PRESET_UNRESOLVED")

    definitions = re.findall(r'(?m)^\s*LOADCASE\s+"([^"]+)"\s+TYPE\s+"([^"]+)"\s+'
                             r'(INITCOND|MODALCASE)\s+"([^"]+)"', export)
    configured = {name: (kind, field, value) for name, kind, field, value in definitions}
    names = {_case_key(name): name for name in cases}
    if (len(configured) != len(definitions) or set(configured) != set(cases)
            or any(case["type"] != configured[name][0] for name, case in cases.items())
            or len(names) != len(cases)):
        raise ValueError("SOLVER_ARCHIVE_CASE_DEFINITIONS_MISMATCH")
    settings = {row["case"]: row for row in analysis_setup["linear_static_settings"]}
    staged_cases = set()
    for name, (kind, field, value) in configured.items():
        if kind == _STAGED_KIND:
            if (field, value) != ("INITCOND", "NONE"):
                raise ValueError("SOLVER_ARCHIVE_STAGED_INITCOND_UNSUPPORTED:" + name)
            staged_cases.add(name)
    solved = set()
    staged_solved = set()
    modal_staged_initcond = {}
    parents = {}
    mode_counts = {}
    for name, (kind, field, value) in configured.items():
        if kind == "Linear Static":
            row = settings[name]
            expected = {"PRESET": {"P-Delta"}, "NONE": {"Unstressed", "Zero Initial Conditions", "Nonlinear Case"}}
            if (field != "INITCOND" or row["stiffness_setting"] not in expected.get(value, ())
                    or row["nonlinear_case"] not in (None, "", "None")):
                raise ValueError("SOLVER_ARCHIVE_STATIC_STIFFNESS_MISMATCH:" + name)
        elif kind in _MODAL_KINDS:
            if field != "INITCOND" or value not in ({"NONE", "PRESET"} | staged_cases):
                raise ValueError("SOLVER_ARCHIVE_MODAL_STIFFNESS_UNSUPPORTED:" + name)
            if value in staged_cases:
                modal_staged_initcond[name] = value
        elif kind == "Response Spectrum":
            if field != "MODALCASE" or cases.get(value, {}).get("type") not in _MODAL_KINDS:
                raise ValueError("SOLVER_ARCHIVE_SPECTRAL_PARENT_UNRESOLVED:" + name)
            parents[name] = value
    native_parents = _source_table(tables, SPECTRUM, {"Name", "ModalCase"}, require_key=True)
    if {(row["Name"], row["ModalCase"]) for row in native_parents} != set(parents.items()):
        raise ValueError("SOLVER_ARCHIVE_SPECTRAL_PARENT_MISMATCH")

    period_rows = source["analysis_sources"]["tables"]["Modal Periods And Frequencies"]["rows"]
    all_modal_cases = {name for name, case in cases.items() if case["type"] in _MODAL_KINDS}
    expected_modes = {name: {int(row["Mode"]) for row in period_rows if row["Case"] == name}
                      for name in all_modal_cases}
    spectral_parents = set(parents.values())
    expected_frames = source["column_axial"]["r10_source"]["table_reads"]["Objects and Elements - Frames"]["row_count"]
    runs = log.split("B E G I N   A N A L Y S I S")[1:]
    if len(runs) != len(log_paths):
        raise ValueError("SOLVER_ARCHIVE_RUN_BOUNDARY_MISMATCH")
    seen_zero_forming = False
    for run in runs:
        zero_forming_count = run.count("FORMING STIFFNESS AT ZERO (UNSTRESSED) INITIAL CONDITIONS")
        if (run.count(COMPLETE) != 1
                or re.findall(r"NUMBER OF FRAME/TENDON ELEMENTS\s*=\s*(\d+)", run) != [str(expected_frames)]
                or zero_forming_count not in (0, 1)):
            raise ValueError("SOLVER_ARCHIVE_RUN_NOT_COMPLETE_AT_ZERO_STIFFNESS")
        if zero_forming_count == 1:
            seen_zero_forming = True
        elif not seen_zero_forming:
            raise ValueError("SOLVER_ARCHIVE_RUN_NOT_COMPLETE_AT_ZERO_STIFFNESS")
        sections = re.split(f"({STATIC}|{MODAL}|{SPECTRAL}|{NONLINEAR_STATIC})", run.split(COMPLETE, 1)[0])
        for offset in range(1, len(sections), 2):
            header, section = sections[offset:offset + 2]
            if zero_forming_count == 0 and ZERO in section:
                raise ValueError("SOLVER_ARCHIVE_RUN_NOT_COMPLETE_AT_ZERO_STIFFNESS")
            raw_cases = re.findall(_CASE, section)
            listed = [names[_case_key(case)] for case in raw_cases if not case.startswith("~")]
            if header == NONLINEAR_STATIC:
                unique = list(dict.fromkeys(listed))
                if len(unique) != 1 or unique[0] not in staged_cases:
                    raise ValueError("SOLVER_ARCHIVE_STAGED_NONLINEAR_UNSUPPORTED:" + ",".join(unique))
                case = unique[0]
                end_formed = re.findall(r"(?m)^\s*FORMING STIFFNESS AT THE END OF CASE:\s*([^\r\n]+?)\s*$", section)
                if (not re.search(r"TYPE OF GEOMETRIC NONLINEARITY\s*=\s*NONE\b", section)
                        or not re.search(r"NUMBER OF NEGATIVE EIGENVALUES\s*=\s*0\b", section)
                        or len(end_formed) != 1 or _case_key(end_formed[0]) != _case_key(case)):
                    raise ValueError("SOLVER_ARCHIVE_STAGED_NONLINEAR_UNSUPPORTED:" + case)
                staged_solved.add(case)
                solved.add(case)
                continue
            if header == SPECTRAL:
                case, = listed
                parent = parents[case]
                counts = re.findall(r"NUMBER OF DYNAMIC MODES TO BE USED\s*=\s*(\d+)", section)
                actual_parent = re.findall(r"(?m)^\s*USING MODES FROM CASE:\s*([^\r\n]+?)\s*$", section)
                if (counts != [str(mode_counts.get(parent))]
                        or len(actual_parent) != 1 or _case_key(actual_parent[0]) != _case_key(parent)):
                    raise ValueError("SOLVER_ARCHIVE_SPECTRAL_MODE_USE_MISMATCH:" + case)
            elif header != STATIC:
                case, = listed
                if case in modal_staged_initcond:
                    used_end = re.findall(r"(?m)^\s*USING STIFFNESS AT THE END OF CASE:\s*([^\r\n]+?)\s*$", section)
                    expected_staged = modal_staged_initcond[case]
                    if (expected_staged not in staged_solved
                            or len(used_end) != 1 or _case_key(used_end[0]) != _case_key(expected_staged)):
                        raise ValueError("SOLVER_ARCHIVE_MODAL_STAGED_STIFFNESS_UNPROVEN:" + case)
                elif ZERO not in section:
                    raise ValueError("SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN")
                count, = re.findall(r"NUMBER OF (?:RITZ|EIGEN) MODES FOUND\s*=\s*(\d+)", section)
                modes = expected_modes.get(case, set())
                if cases[case]["type"] not in _MODAL_KINDS or int(count) <= 0:
                    raise ValueError("SOLVER_ARCHIVE_MODAL_POPULATION_MISMATCH:" + case)
                if (case in spectral_parents or modes) and (
                        int(count) != len(modes) or not modes or modes != set(range(1, len(modes) + 1))):
                    raise ValueError("SOLVER_ARCHIVE_MODAL_POPULATION_MISMATCH:" + case)
                mode_counts[case] = int(count)
            else:
                if ZERO not in section:
                    used_end = re.findall(
                        r"(?m)^\s*USING STIFFNESS AT THE END OF CASE:\s*([^\r\n]+?)\s*$",
                        section,
                    )
                    solved_staged_keys = {_case_key(sc) for sc in staged_solved}
                    torsion_helper_ok = (
                        bool(raw_cases)
                        and not listed
                        and all(_case_key(c).startswith("~TORSION") for c in raw_cases)
                        and len(used_end) == 1
                        and _case_key(used_end[0]) in solved_staged_keys
                    )
                    if not torsion_helper_ok:
                        raise ValueError("SOLVER_ARCHIVE_CASE_ZERO_STIFFNESS_UNPROVEN")
                if any(case not in settings for case in listed):
                    raise ValueError("SOLVER_ARCHIVE_LINEAR_CASE_MISMATCH")
            solved.update(listed)
    if solved != set(cases):
        raise ValueError("SOLVER_ARCHIVE_SOLVED_CASE_POPULATION_MISMATCH")
    result = {
        "status": "ARCHIVED_SOLVER_FIRST_ORDER_MATCHED",
        "source_analysis_order": "FIRST_ORDER",
        "source_data_sha256": record["source_data_sha256"],
        "solved_case_guids": {name: cases[name]["guid"] for name in sorted(solved)},
        "configured_static_initial_conditions": {name: configured[name][2] for name in sorted(settings)},
        "spectrum_modal_parents": parents,
        "modal_mode_counts": mode_counts,
        "solver_log_sha256": sha256(log_bytes).hexdigest(),
        "model_export_sha256": sha256(export_bytes).hexdigest(),
        "observed_edb_sha256": record["observed_edb_sha256"],
    }
    if modal_staged_initcond:
        result["staged_construction_modal_initconds"] = dict(sorted(modal_staged_initcond.items()))
    return result
