"""Explicit, opt-in ETABS OAPI engineering actions (Section Cuts & TBDY 4.8.3.1 beta scaling).

Unlike read-only capture modules, these actions mutate an ETABS model and
therefore enforce safe-copy-first semantics: the original .EDB is never
overwritten unless ``allow_in_place=True`` (which creates a ``.bak.EDB`` backup
first). All TBDY 4.8.3.1 beta calculations delegate to the single-authority
``eq_4_31_base_scale`` kernel in ``tbdy_next.normative_basis``.
"""

from __future__ import annotations

import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from .etabs_source_gateway_windows import SourceError, capture, model_file, return_code
from .normative_basis import eq_4_31_base_scale

BETA_SCALING_RECEIPT_SCHEMA = "tbdy.next.etabs-beta-scaling.v1"
SECTION_CUTS_RECEIPT_SCHEMA = "tbdy.next.etabs-section-cuts.v1"


def _rc(value: Any, label: str = "ETABS_COM") -> int:
    return int(return_code(value, label))


def _select_case_row(rows: Sequence[Mapping[str, Any]], case: str) -> Mapping[str, Any] | None:
    matching = [row for row in rows if row.get("OutputCase") == case]
    if not matching:
        return None

    preferred = [row for row in matching if row.get("StepType") in (None, "", "Max")]
    if preferred:
        return preferred[0]
    return matching[0]


def _parse_positive_finite(value: Any, case: str) -> float:
    try:
        parsed = abs(float(value))
    except (TypeError, ValueError, KeyError):
        raise SourceError("BASE_SHEAR_CASE_MISSING:" + case) from None

    if not math.isfinite(parsed) or parsed <= 0.0:
        raise SourceError("BASE_SHEAR_CASE_MISSING:" + case)

    return parsed


def extract_base_shears(
    base_reaction_rows: Sequence[Mapping[str, Any]],
    *,
    case_x: str = "RSX",
    case_y: str = "RSY",
    static_x: str = "LC_EQX",
    static_y: str = "LC_EQY",
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}

    for axis, modal_case, static_case, field in (
        ("X", case_x, static_x, "FX"),
        ("Y", case_y, static_y, "FY"),
    ):
        modal_row = _select_case_row(base_reaction_rows, modal_case)
        modal_kn = _parse_positive_finite(modal_row[field] if modal_row else None, modal_case)

        static_row = _select_case_row(base_reaction_rows, static_case)
        equivalent_kn = _parse_positive_finite(static_row[field] if static_row else None, static_case)

        result[axis] = {
            "modal_case": modal_case,
            "static_case": static_case,
            "modal_kn": modal_kn,
            "equivalent_kn": equivalent_kn,
        }

    return result


def extract_story_shears(
    story_force_rows: Sequence[Mapping[str, Any]],
    *,
    cases: Sequence[str] = ("LC_EQX", "LC_EQY", "RSX", "RSY"),
) -> list[dict[str, Any]]:
    case_set = set(cases)
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []

    for row in story_force_rows:
        if row.get("Location") != "Bottom":
            continue

        output_case = row.get("OutputCase")
        if output_case not in case_set:
            continue

        if row.get("StepType") not in (None, "", "Max"):
            continue

        story = row.get("Story")
        if story is None:
            continue

        key = (str(story), str(output_case))
        if key in seen:
            continue

        seen.add(key)

        result.append(
            {
                "story": str(story),
                "output_case": str(output_case),
                "vx_kn": float(row["VX"]),
                "vy_kn": float(row["VY"]),
                "mx_knm": float(row["MX"]),
                "my_knm": float(row["MY"]),
                "p_kn": float(row["P"]),
            }
        )

    return result


def _compute_beta_direction(
    base_shear: Mapping[str, Any],
    *,
    gamma_e_irregular: bool,
) -> dict[str, Any]:
    scale_result = eq_4_31_base_scale(
        equivalent_base_shear_kn=str(base_shear["equivalent_kn"]),
        modal_base_shear_kn=str(base_shear["modal_kn"]),
        irregularity_A1_B2_B3_any=bool(gamma_e_irregular),
        irregularity_inventory_complete=True,
        basement_boundary_qualified=True,
    )

    minimum_modal_base_shear_kn = float(scale_result["minimum_modal_base_shear_kn"])
    beta = float(scale_result["required_scale_factor"])
    raw_req = scale_result["scaling_required"]
    scaling_required = raw_req if isinstance(raw_req, bool) else str(raw_req).strip().lower() == "true"

    return {
        "modal_case": base_shear["modal_case"],
        "static_case": base_shear["static_case"],
        "equivalent_base_shear_kn": base_shear["equivalent_kn"],
        "modal_base_shear_kn": base_shear["modal_kn"],
        "minimum_modal_base_shear_kn": minimum_modal_base_shear_kn,
        "beta": beta,
        "scaling_required": scaling_required,
    }


def compute_beta_from_base_shears(
    base_shears: Mapping[str, Mapping[str, Any]],
    *,
    gamma_e_irregular: bool = True,
) -> dict[str, Any]:
    directions = {
        "X": _compute_beta_direction(
            base_shears["X"],
            gamma_e_irregular=gamma_e_irregular,
        ),
        "Y": _compute_beta_direction(
            base_shears["Y"],
            gamma_e_irregular=gamma_e_irregular,
        ),
    }

    any_scaling_required = any(
        directions[axis]["scaling_required"] for axis in ("X", "Y")
    )

    return {
        "governing_gamma_e": "0.90" if gamma_e_irregular else "0.80",
        "any_scaling_required": any_scaling_required,
        "directions": directions,
    }


def _select_preferred_row(
    rows: Sequence[Mapping[str, Any]],
    predicate: Any,
) -> Mapping[str, Any] | None:
    matching = [row for row in rows if predicate(row)]
    if not matching:
        return None

    preferred = [row for row in matching if row.get("StepType") in (None, "", "Max")]
    return preferred[0] if preferred else matching[0]


def _parse_finite_moment(row: Mapping[str, Any] | None, field: str) -> float | None:
    if row is None:
        return None

    try:
        value = float(row[field])
    except (TypeError, ValueError, KeyError):
        return None

    if not math.isfinite(value):
        return None

    return value


def compute_wall_overturning_alpha_s(
    section_cut_rows: Sequence[Mapping[str, Any]],
    story_force_rows: Sequence[Mapping[str, Any]],
    *,
    wall_cut_name: str = "Etex-Perde",
    base_story: str = "+0.00",
    case_x: str = "RSX",
    case_y: str = "RSY",
) -> dict[str, Any]:
    directions: dict[str, dict[str, Any]] = {}
    captured_directions = 0

    for axis, output_case, moment_key in (("X", case_x, "MY"), ("Y", case_y, "MX")):
        dev_row = _select_preferred_row(
            section_cut_rows,
            lambda row: (row.get("SectionCut") or row.get("Name")) == wall_cut_name
            and row.get("OutputCase") == output_case,
        )

        base_row = _select_preferred_row(
            section_cut_rows,
            lambda row: (row.get("SectionCut") or row.get("Name")) == f"SC_STORY_{base_story}"
            and row.get("OutputCase") == output_case,
        )

        if base_row is None:
            base_row = _select_preferred_row(
                story_force_rows,
                lambda row: row.get("Story") == base_story
                and row.get("Location") == "Bottom"
                and row.get("OutputCase") == output_case,
            )

        m_dev = _parse_finite_moment(dev_row, moment_key)
        m_zero = _parse_finite_moment(base_row, moment_key)

        alpha_s: float | None = None
        classification: str | None = None
        captured = False

        if m_dev is not None and m_zero is not None and abs(m_zero) > 0.0:
            alpha_s = abs(m_dev) / abs(m_zero)
            if alpha_s >= 0.75:
                classification = ">=0.75_WALL_SYSTEM"
            elif alpha_s >= 0.40:
                classification = "0.40_TO_0.75_DUAL_SYSTEM"
            else:
                classification = "<0.40_FRAME_DOMINANT"
            captured = True

        if captured:
            captured_directions += 1

        directions[axis] = {
            "output_case": output_case,
            "moment_key": moment_key,
            "M_dev_knm": m_dev,
            "M_0_knm": m_zero,
            "alpha_s": alpha_s,
            "classification": classification,
            "captured": captured,
        }

    return {
        "status": "CAPTURED" if captured_directions == 2 else "MISSING_INPUT",
        "wall_cut_name": wall_cut_name,
        "base_story": base_story,
        "directions": directions,
    }


def build_section_cut_table_rows(
    existing_fields: Sequence[str],
    existing_data: Sequence[Any],
    new_cuts: Sequence[Mapping[str, Any]],
) -> tuple[int, list[str]]:
    if "Name" not in existing_fields:
        raise SourceError("SECTION_CUT_NAME_FIELD_MISSING")

    fields = list(existing_fields)
    width = len(fields)
    name_idx = fields.index("Name")

    rows: list[list[str]] = []
    for i in range(0, len(existing_data), width):
        chunk = list(existing_data[i : i + width])
        if len(chunk) < width:
            chunk += [""] * (width - len(chunk))
        rows.append(["" if value is None else str(value) for value in chunk])

    for cut in new_cuts:
        cut_name = cut.get("Name")
        cut_name_str = str(cut_name) if cut_name is not None else None

        target_idx: int | None = None
        if cut_name_str is not None:
            for idx, row in enumerate(rows):
                if row[name_idx] == cut_name_str:
                    target_idx = idx
                    break

        if target_idx is None:
            rows.append([""] * width)
            target_idx = len(rows) - 1

        row = rows[target_idx]
        for field in fields:
            if field in cut:
                row[fields.index(field)] = str(cut[field])

    flat_strings: list[str] = []
    for row in rows:
        flat_strings.extend(row)

    return len(rows), flat_strings


def _ensure_safe_copy(
    sap: Any,
    *,
    save_as: Path | None,
    allow_in_place: bool,
) -> dict[str, str]:
    """Create a safe working copy of the active model before mutation."""
    orig = Path(model_file(sap))

    if save_as is not None:
        save_path = Path(save_as)
        if save_path.resolve() == orig.resolve() and not allow_in_place:
            raise SourceError("SAVE_AS_MUST_DIFFER_FROM_ORIGINAL_EDB")
        save_path.parent.mkdir(parents=True, exist_ok=True)
        res = sap.File.Save(str(save_path))
        if _rc(res, "File.Save") != 0:
            raise SourceError("ETABS_SAVE_COPY_FAILED")
        return {
            "original_edb": str(orig),
            "active_edb": str(save_path),
            "backup_edb": "",
        }

    if not allow_in_place:
        raise SourceError("SAVE_AS_REQUIRED_FOR_MODEL_MUTATION")

    backup = orig.with_name(orig.stem + ".bak.EDB")
    shutil.copy2(orig, backup)
    return {
        "original_edb": str(orig),
        "active_edb": str(orig),
        "backup_edb": str(backup),
    }


def read_response_spectrum_loads(sap: Any, case: str) -> dict[str, Any]:
    """Read load assignments for a response-spectrum load case."""
    raw = sap.LoadCases.ResponseSpectrum.GetLoads(case, 0, [], [], [], [], [])
    n, load_names, funcs, sfs, csys, angs, ret = raw

    if ret != 0 or n <= 0 or len(sfs) != n:
        raise SourceError("RESPONSE_SPECTRUM_GET_LOADS_FAILED:" + case)

    return {
        "case": case,
        "count": int(n),
        "load_names": list(load_names),
        "funcs": list(funcs),
        "scale_factors": [float(x) for x in sfs],
        "csys": list(csys),
        "angles": [float(x) for x in angs],
    }


def apply_beta_scaling(
    sap: Any,
    *,
    save_as: Path | None,
    case_x: str = "RSX",
    case_y: str = "RSY",
    static_x: str = "LC_EQX",
    static_y: str = "LC_EQY",
    beta_x: float | None = None,
    beta_y: float | None = None,
    gamma_e_irregular: bool = True,
    run_analysis: bool = True,
    max_beta: float = 5.0,
    allow_in_place: bool = False,
) -> dict[str, Any]:
    """Apply validated beta scaling factors to horizontal U1/U2 loads."""
    if _rc(sap.SetPresentUnits(6), "SetPresentUnits") != 0:
        raise SourceError("ETABS_UNITS_KN_M_C_FAILED")

    pre_cap = capture(
        sap,
        (static_x, static_y, case_x, case_y),
        ("Base Reactions", "Story Forces"),
    )
    pre_base = extract_base_shears(
        pre_cap["tables"]["Base Reactions"]["rows"],
        case_x=case_x,
        case_y=case_y,
        static_x=static_x,
        static_y=static_y,
    )
    pre_beta = compute_beta_from_base_shears(
        pre_base,
        gamma_e_irregular=gamma_e_irregular,
    )

    bx = float(beta_x) if beta_x is not None else float(pre_beta["directions"]["X"]["beta"])
    by = float(beta_y) if beta_y is not None else float(pre_beta["directions"]["Y"]["beta"])

    if not (
        math.isfinite(bx)
        and math.isfinite(by)
        and 1.0 <= bx <= max_beta
        and 1.0 <= by <= max_beta
    ):
        raise SourceError("BETA_OUT_OF_SAFE_BOUNDS")

    before_x = read_response_spectrum_loads(sap, case_x)
    before_y = read_response_spectrum_loads(sap, case_y)

    files = _ensure_safe_copy(sap, save_as=save_as, allow_in_place=allow_in_place)

    sap.SetModelIsLocked(False)

    for _axis, case, beta, before in (
        ("X", case_x, bx, before_x),
        ("Y", case_y, by, before_y),
    ):
        if beta > 1.0 + 1e-9:
            new_sfs = [
                sf * beta if ln in ("U1", "U2") else sf
                for ln, sf in zip(before["load_names"], before["scale_factors"])
            ]
            res = sap.LoadCases.ResponseSpectrum.SetLoads(
                case,
                before["count"],
                list(before["load_names"]),
                list(before["funcs"]),
                new_sfs,
                list(before["csys"]),
                list(before["angles"]),
            )
            if _rc(res, "ResponseSpectrum.SetLoads") != 0:
                raise SourceError("ETABS_RESPONSE_SPECTRUM_SET_LOADS_FAILED:" + case)

            actual = read_response_spectrum_loads(sap, case)
            if len(actual["scale_factors"]) != len(new_sfs):
                raise SourceError("RESPONSE_SPECTRUM_SCALE_VERIFY_FAILED:" + case)

            for act, exp in zip(actual["scale_factors"], new_sfs):
                if abs(act - exp) > 1e-6 * max(1.0, abs(exp)):
                    raise SourceError("RESPONSE_SPECTRUM_SCALE_VERIFY_FAILED:" + case)

    save_res = sap.File.Save(files["active_edb"])
    if _rc(save_res, "File.Save") != 0:
        raise SourceError("ETABS_SAVE_FAILED")

    after_x = read_response_spectrum_loads(sap, case_x)
    after_y = read_response_spectrum_loads(sap, case_y)

    post_beta = None
    story_shears_after: list[Any] = []
    status = "SCALING_APPLIED_ANALYSIS_SKIPPED"

    if run_analysis:
        run_res = sap.Analyze.RunAnalysis()
        if _rc(run_res, "Analyze.RunAnalysis") != 0:
            raise SourceError("ETABS_RUN_ANALYSIS_FAILED")

        post_cap = capture(
            sap,
            (static_x, static_y, case_x, case_y),
            ("Base Reactions", "Story Forces"),
        )
        post_base = extract_base_shears(
            post_cap["tables"]["Base Reactions"]["rows"],
            case_x=case_x,
            case_y=case_y,
            static_x=static_x,
            static_y=static_y,
        )
        post_beta = compute_beta_from_base_shears(
            post_base,
            gamma_e_irregular=gamma_e_irregular,
        )
        story_shears_after = extract_story_shears(
            post_cap["tables"]["Story Forces"]["rows"],
            cases=(static_x, static_y, case_x, case_y),
        )
        status = (
            "SCALING_VERIFIED"
            if not post_beta["any_scaling_required"]
            else "POST_SCALING_RESIDUAL_REMAINS"
        )

    return {
        "schema": BETA_SCALING_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "pre_scaling": {
            "base_shears": pre_base,
            "beta_ratios": pre_beta,
        },
        "applied": {
            "X": {
                "case": case_x,
                "beta": bx,
                "scale_factors_before": before_x["scale_factors"],
                "scale_factors_after": after_x["scale_factors"],
            },
            "Y": {
                "case": case_y,
                "beta": by,
                "scale_factors_before": before_y["scale_factors"],
                "scale_factors_after": after_y["scale_factors"],
            },
        },
        "post_scaling": post_beta,
        "story_shears_after": story_shears_after,
        "status": status,
    }


def _cell(row: Mapping[str, Any], *keys: str) -> Any:
    """Return the first present key value from a table row."""
    if not isinstance(row, Mapping):
        return None
    for key in keys:
        if key in row and row[key] is not None:
            return row[key]
    return None


def _unique(values: Sequence[Any]) -> list[str]:
    """Deduplicate and stringify non-empty values."""
    out: list[str] = []
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text and text not in out:
            out.append(text)
    return out


def _unpack_apply_edited(result: Any) -> tuple[int, str, int]:
    """Normalize ApplyEditedTables result into (fatal_errors, log_msg, ret_code)."""
    if isinstance(result, (tuple, list)):
        try:
            if len(result) >= 6:
                num_fatal, _num_err, _num_warn, _num_info, log_msg, ret = result[:6]
                return int(num_fatal), str(log_msg), int(ret)
            if len(result) >= 1:
                ret = result[-1]
                return int(ret), "", int(ret)
        except Exception:
            pass

    ret = _rc(result, "ApplyEditedTables")
    return ret, "", ret


def define_standard_section_cuts(
    sap: Any,
    *,
    save_as: Path | None,
    base_story: str = "+0.00",
    wall_cut_name: str = "Etex-Perde",
    case_x: str = "RSX",
    case_y: str = "RSY",
    static_x: str = "LC_EQX",
    static_y: str = "LC_EQY",
    include_story_cuts: bool = True,
    include_diaphragm_cuts: bool = False,
    run_analysis: bool = True,
    allow_in_place: bool = False,
) -> dict[str, Any]:
    """Define standard group-based section cuts for walls, stories, and diaphragms."""
    if _rc(sap.SetPresentUnits(6), "SetPresentUnits") != 0:
        raise SourceError("ETABS_UNITS_KN_M_C_FAILED")

    topology = capture(
        sap,
        (),
        (
            "Story Definitions",
            "Area Assignments - Pier Labels",
            "Column Object Connectivity",
            "Wall Object Connectivity",
            "Area Assignments - Diaphragms",
        ),
    )

    tables = topology.get("tables") or {}
    story_defs = (tables.get("Story Definitions") or {}).get("rows") or []
    pier_rows = (tables.get("Area Assignments - Pier Labels") or {}).get("rows") or []
    column_rows = (tables.get("Column Object Connectivity") or {}).get("rows") or []
    wall_conn_rows = (tables.get("Wall Object Connectivity") or {}).get("rows") or []
    diaph_rows = (tables.get("Area Assignments - Diaphragms") or {}).get("rows") or []

    physical_stories: list[str] = []
    for row in story_defs:
        story = _cell(row, "Story", "Story Name")
        if story and str(story).strip().lower() != "base":
            text = str(story).strip()
            if text not in physical_stories:
                physical_stories.append(text)

    wall_areas_by_story: dict[str, list[str]] = {}
    column_frames_by_story: dict[str, list[str]] = {}
    diaphragm_pairs: list[tuple[str, str]] = []
    diaphragm_areas_by_pair: dict[tuple[str, str], list[str]] = {}

    for row in pier_rows:
        story = _cell(row, "Story", "Story Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Area")
        if story and uid:
            key = str(story).strip()
            wall_areas_by_story.setdefault(key, []).append(str(uid).strip())

    for row in wall_conn_rows:
        story = _cell(row, "Story", "Story Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Wall")
        if story and uid:
            key = str(story).strip()
            wall_areas_by_story.setdefault(key, []).append(str(uid).strip())

    for row in column_rows:
        story = _cell(row, "Story", "Story Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Column")
        if story and uid:
            key = str(story).strip()
            column_frames_by_story.setdefault(key, []).append(str(uid).strip())

    for row in diaph_rows:
        story = _cell(row, "Story", "Story Name")
        diaph = _cell(row, "Diaphragm", "Diaphragm Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Area")
        if story and diaph and uid:
            story_key = str(story).strip()
            diaph_key = str(diaph).strip()
            pair = (story_key, diaph_key)
            if pair not in diaphragm_pairs:
                diaphragm_pairs.append(pair)
            diaphragm_areas_by_pair.setdefault(pair, []).append(str(uid).strip())

    files = _ensure_safe_copy(sap, save_as=save_as, allow_in_place=allow_in_place)

    sap.SetModelIsLocked(False)

    def _assign_group(gname: str, area_ids: list[str], frame_ids: list[str]) -> None:
        res = sap.GroupDef.SetGroup(gname)
        if _rc(res, "GroupDef.SetGroup") != 0:
            raise SourceError("ETABS_GROUP_DEFINE_FAILED:" + gname)

        for uid in area_ids:
            if uid:
                area_res = sap.AreaObj.SetGroupAssign(uid, gname)
                if _rc(area_res, "AreaObj.SetGroupAssign") != 0:
                    raise SourceError("ETABS_AREA_GROUP_ASSIGN_FAILED:" + uid)
        for uid in frame_ids:
            if uid:
                frame_res = sap.FrameObj.SetGroupAssign(uid, gname)
                if _rc(frame_res, "FrameObj.SetGroupAssign") != 0:
                    raise SourceError("ETABS_FRAME_GROUP_ASSIGN_FAILED:" + uid)

    new_cuts: list[dict[str, str]] = []
    group_assignments: list[dict[str, Any]] = []

    wall_areas_on_base = _unique(wall_areas_by_story.get(base_story, []))
    if wall_areas_on_base:
        new_cuts.append(
            {
                "Name": wall_cut_name,
                "DefinedBy": "Group",
                "Group": wall_cut_name,
                "ResultType": "Analysis",
                "ResultLoc": "Default",
            }
        )
        group_assignments.append(
            {
                "gname": wall_cut_name,
                "area_ids": wall_areas_on_base,
                "frame_ids": [],
            }
        )

    if include_story_cuts:
        for story in physical_stories:
            area_ids = _unique(wall_areas_by_story.get(story, []))
            frame_ids = _unique(column_frames_by_story.get(story, []))
            if not area_ids and not frame_ids:
                continue
            gname = f"SC_STORY_{story}"
            new_cuts.append(
                {
                    "Name": gname,
                    "DefinedBy": "Group",
                    "Group": gname,
                    "ResultType": "Analysis",
                    "ResultLoc": "Default",
                }
            )
            group_assignments.append(
                {"gname": gname, "area_ids": area_ids, "frame_ids": frame_ids}
            )

    if include_diaphragm_cuts:
        for story, diaph in diaphragm_pairs:
            area_ids = _unique(
                diaphragm_areas_by_pair.get((story, diaph), [])
                + wall_areas_by_story.get(story, [])
            )
            gname = f"SC_DIAPH_{story}_{diaph}"
            new_cuts.append(
                {
                    "Name": gname,
                    "DefinedBy": "Group",
                    "Group": gname,
                    "ResultType": "Analysis",
                    "ResultLoc": "Default",
                }
            )
            group_assignments.append(
                {"gname": gname, "area_ids": area_ids, "frame_ids": []}
            )

    for assignment in group_assignments:
        _assign_group(
            assignment["gname"],
            assignment["area_ids"],
            assignment["frame_ids"],
        )

    table_version, fields_keys, _num_records, table_data, ret = (
        sap.DatabaseTables.GetTableForEditingArray(
            "Section Cut Definitions",
            "All",
            0,
            [],
            0,
            [],
        )
    )
    if ret != 0:
        raise SourceError("SECTION_CUT_TABLE_READ_FAILED")

    new_count, merged_data = build_section_cut_table_rows(
        fields_keys,
        table_data,
        new_cuts,
    )

    set_res = sap.DatabaseTables.SetTableForEditingArray(
        "Section Cut Definitions",
        table_version,
        list(fields_keys),
        new_count,
        merged_data,
    )
    if _rc(set_res, "SetTableForEditingArray") != 0:
        raise SourceError("SECTION_CUT_TABLE_WRITE_FAILED")

    apply_res = sap.DatabaseTables.ApplyEditedTables(
        True,
        0,
        0,
        0,
        0,
        "",
    )
    num_fatal, log_msg, apply_ret = _unpack_apply_edited(apply_res)
    if apply_ret != 0 or num_fatal != 0:
        raise SourceError("SECTION_CUT_APPLY_FAILED:" + str(log_msg)[:200])

    save_res = sap.File.Save(files["active_edb"])
    if _rc(save_res, "File.Save") != 0:
        raise SourceError("ETABS_SAVE_FAILED")

    wall_overturning_alpha_s = None
    story_shears: list[Any] = []
    status = "SECTION_CUTS_DEFINED_ANALYSIS_SKIPPED"
    captured_row_count = 0

    if run_analysis:
        run_res = sap.Analyze.RunAnalysis()
        if _rc(run_res, "Analyze.RunAnalysis") != 0:
            raise SourceError("ETABS_RUN_ANALYSIS_FAILED")

        post_cap = capture(
            sap,
            (static_x, static_y, case_x, case_y),
            (
                "Section Cut Forces - Analysis",
                "Story Forces",
                "Base Reactions",
            ),
        )
        post_tables = post_cap.get("tables") or {}
        section_cut_rows = (post_tables.get("Section Cut Forces - Analysis") or {}).get("rows") or []
        story_force_rows = (post_tables.get("Story Forces") or {}).get("rows") or []
        captured_row_count = len(section_cut_rows)
        wall_overturning_alpha_s = compute_wall_overturning_alpha_s(
            section_cut_rows,
            story_force_rows,
            wall_cut_name=wall_cut_name,
            base_story=base_story,
            case_x=case_x,
            case_y=case_y,
        )
        story_shears = extract_story_shears(
            story_force_rows,
            cases=(static_x, static_y, case_x, case_y),
        )
        status = "SECTION_CUTS_CAPTURED"

    return {
        "schema": SECTION_CUTS_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "defined_cuts": new_cuts,
        "section_cut_definition_count": new_count,
        "section_cut_row_count": captured_row_count,
        "wall_overturning_alpha_s": wall_overturning_alpha_s,
        "story_shears": story_shears,
        "status": status,
    }
