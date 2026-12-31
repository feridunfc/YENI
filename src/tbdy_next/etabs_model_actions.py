"""Explicit, opt-in ETABS OAPI engineering actions (Section Cuts & TBDY 4.8.3.1 beta scaling).

Unlike read-only capture modules, these actions mutate an ETABS model and
therefore enforce safe-copy-first semantics: the original .EDB is never
overwritten unless ``allow_in_place=True`` (which creates a ``.bak.EDB`` backup
first). All TBDY 4.8.3.1 beta calculations delegate to the single-authority
``eq_4_31_base_scale`` kernel in ``tbdy_next.normative_basis``.
"""

from __future__ import annotations

from hashlib import sha256
import json
import logging
import math
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

_LOGGER = logging.getLogger(__name__)

from .canonical import digest as _canonical_digest
from .engineering.project_basis import verify_project_basis_record
from .etabs_source_gateway_windows import SourceError, capture, model_file, return_code
from .case_roles import REFERENCE_FAMILY_CASE_ROLES
from .normative_basis import eq_4_31_base_scale
from .remediation_planner import (
    ALLOWED_MASS_ALIGNMENT_DIRECTIONS,
    MVP_PHASE1_ACTION_IDS,
    PHASE2_ONLY_ACTION_IDS,
)

BETA_SCALING_RECEIPT_SCHEMA = "tbdy.next.etabs-beta-scaling.v1"
SECTION_CUTS_RECEIPT_SCHEMA = "tbdy.next.etabs-section-cuts.v1"
PREFLIGHT_REMEDIATION_RECEIPT_SCHEMA = "tbdy.next.etabs-preflight-remediation.v1"
MVP_REMEDIATION_RECEIPT_SCHEMA = "tbdy.next.etabs-mvp-remediation.v1"
PHASE2_REMEDIATION_RECEIPT_SCHEMA = "tbdy.next.etabs-phase2-remediation.v1"
BETA_STAMP_SCHEMA = "tbdy.next.etabs-beta-stamp.v1"


def _rc(value: Any, label: str = "ETABS_COM") -> int:
    return int(return_code(value, label))


def _ordered_cases(sap: Any, cases: Sequence[str]) -> tuple[str, ...]:
    wanted = tuple(dict.fromkeys(c for c in cases if c))
    if not wanted:
        return ()
    try:
        raw = sap.Analyze.GetCaseStatus(0, [], [])
        if isinstance(raw, (tuple, list)) and len(raw) >= 2 and isinstance(raw[1], (tuple, list)):
            wanted_set = set(wanted)
            ordered = [str(c) for c in raw[1] if str(c) in wanted_set]
            for c in wanted:
                if c not in ordered:
                    ordered.append(c)
            return tuple(ordered)
    except Exception as exc:
        _LOGGER.warning("GetCaseStatus ordering failed, falling back to input order: %s", exc)
    return wanted


def _capture_tables(sap: Any, cases: Sequence[str], exact: Sequence[str]) -> dict[str, Any]:
    cap = capture(
        sap,
        action="capture",
        cases=_ordered_cases(sap, cases),
        exact=tuple(exact),
    )
    if not isinstance(cap, Mapping):
        return {}
    return dict(cap.get("table_reads") or cap.get("tables") or {})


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
    case_x: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
    case_y: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"],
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
    cases: Sequence[str] = ("LC_EQX", "LC_EQY", REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"], REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"]),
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


def _parse_finite_moment(row: Mapping[str, Any] | None, *fields: str) -> float | None:
    if row is None:
        return None

    for field in fields:
        if field not in row or row[field] is None:
            continue
        try:
            value = float(row[field])
        except (TypeError, ValueError, KeyError):
            continue
        if math.isfinite(value):
            return value

    return None


def compute_wall_overturning_alpha_s(
    section_cut_rows: Sequence[Mapping[str, Any]],
    story_force_rows: Sequence[Mapping[str, Any]],
    *,
    wall_cut_name: str = "Etex-Perde",
    base_story: str = "+0.00",
    case_x: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
    case_y: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"],
) -> dict[str, Any]:
    directions: dict[str, dict[str, Any]] = {}
    captured_directions = 0

    for axis, output_case, sc_fields, sf_field in (
        ("X", case_x, ("MY", "M2"), "MY"),
        ("Y", case_y, ("MX", "M1"), "MX"),
    ):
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
        m_zero = _parse_finite_moment(base_row, *sc_fields)

        if m_zero is None:
            base_row = _select_preferred_row(
                story_force_rows,
                lambda row: row.get("Story") == base_story
                and row.get("Location") == "Bottom"
                and row.get("OutputCase") == output_case,
            )
            m_zero = _parse_finite_moment(base_row, sf_field)

        m_dev = _parse_finite_moment(dev_row, *sc_fields)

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
            "moment_key": sf_field,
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


def compute_pier_overturning_alpha_s(
    pier_force_rows: Sequence[Mapping[str, Any]],
    pier_section_rows: Sequence[Mapping[str, Any]],
    story_force_rows: Sequence[Mapping[str, Any]],
    *,
    story: str = "+4.50",
    allowed_piers: Sequence[str] | None = None,
    case_x: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
    case_y: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"],
) -> dict[str, Any]:
    """TBDY 2018 §4.3.4.5/4.3.4.6 individual-pier centroid overturning ratio alpha_S = sum(|M_pier|) / M_0.

    Projects each pier's local M3 (strong axis) and M2 (weak axis) at Bottom
    using its native ``AxisAngle`` from ``Pier Section Properties`` so no
    artificial global-origin ``F3 * X_offset`` lever arm pollutes M_dev.
    """
    angle_by_pier: dict[tuple[str, str], float] = {}
    for row in pier_section_rows:
        st = _cell(row, "Story", "Story Name")
        pier = _cell(row, "Pier", "PierName")
        ang = _cell(row, "AxisAngle", "Angle")
        if st and pier and ang is not None:
            try:
                angle_by_pier[(str(st).strip(), str(pier).strip())] = float(ang)
            except (TypeError, ValueError):
                pass

    allowed_set = set(allowed_piers) if allowed_piers is not None else None
    directions: dict[str, dict[str, Any]] = {}
    captured = 0

    for axis, case, sf_field in (("X", case_x, "MY"), ("Y", case_y, "MX")):
        sf_row = _select_preferred_row(
            story_force_rows,
            lambda r, s=story, c=case: str(r.get("Story")) == s
            and r.get("Location") == "Bottom"
            and r.get("OutputCase") == c,
        )
        m_zero = _parse_finite_moment(sf_row, sf_field)

        matching_piers = [
            r for r in pier_force_rows
            if str(r.get("Story")) == story
            and r.get("Location") == "Bottom"
            and r.get("OutputCase") == case
            and r.get("StepType") in (None, "", "Max")
            and (allowed_set is None or str(r.get("Pier")) in allowed_set)
        ]

        m_dev = 0.0
        pier_breakdown: list[dict[str, Any]] = []
        for r in matching_piers:
            pname = str(r.get("Pier"))
            m3 = abs(float(r.get("M3") or 0.0))
            m2 = abs(float(r.get("M2") or 0.0))
            ang_deg = angle_by_pier.get((story, pname), 0.0)
            rad = math.radians(ang_deg)
            c, s = abs(math.cos(rad)), abs(math.sin(rad))
            # Local axis 2 (pier length) at AxisAngle from global X:
            # Strong-axis moment M3 resists shear along local-2; weak-axis M2 resists local-3.
            contrib = m3 * c + m2 * s if axis == "X" else m3 * s + m2 * c
            m_dev += contrib
            pier_breakdown.append({
                "pier": pname,
                "axis_angle_deg": ang_deg,
                "m3_knm": m3,
                "m2_knm": m2,
                "projected_m_knm": contrib,
            })

        alpha_s: float | None = None
        classification: str | None = None
        ok = False
        if matching_piers and m_zero is not None and abs(m_zero) > 0.0:
            alpha_s = m_dev / abs(m_zero)
            if alpha_s >= 0.75:
                classification = ">=0.75_WALL_SYSTEM"
            elif alpha_s >= 0.40:
                classification = "0.40_TO_0.75_DUAL_SYSTEM"
            else:
                classification = "<0.40_FRAME_DOMINANT"
            ok = True
            captured += 1

        directions[axis] = {
            "output_case": case,
            "pier_count": len(matching_piers),
            "M_dev_knm": m_dev if matching_piers else None,
            "M_0_knm": abs(m_zero) if m_zero is not None else None,
            "alpha_s": alpha_s,
            "classification": classification,
            "captured": ok,
            "piers": pier_breakdown,
        }

    return {
        "status": "CAPTURED" if captured == 2 else "MISSING_INPUT",
        "method": "TBDY_4_3_4_5_INDIVIDUAL_PIER_CENTROID_SUM",
        "story": story,
        "directions": directions,
    }


def _is_basement_wall_section(section_name: str) -> bool:
    low = section_name.strip().lower()
    return any(tok in low for tok in ("bsmnt", "basement", "bodrum"))


def build_quad_section_cut_rows(
    existing_fields: Sequence[str],
    existing_data: Sequence[Any],
    quad_cuts: Sequence[Mapping[str, Any]],
) -> tuple[int, list[str]]:
    """Merge 4-row-per-cut Quadrilateral Section Cut Definitions into ETABS TableData."""
    if "Name" not in existing_fields:
        raise SourceError("SECTION_CUT_NAME_FIELD_MISSING")

    fields = list(existing_fields)
    width = len(fields)
    name_idx = fields.index("Name")
    replacing = {str(cut["Name"]) for cut in quad_cuts if cut.get("Name") is not None}

    rows: list[list[str]] = []
    for i in range(0, len(existing_data), width):
        chunk = list(existing_data[i : i + width])
        if len(chunk) < width:
            chunk += [""] * (width - len(chunk))
        str_row = ["" if v is None else str(v) for v in chunk]
        if str_row[name_idx] not in replacing:
            rows.append(str_row)

    for cut in quad_cuts:
        name = str(cut["Name"])
        corners = cut["corners"]
        if len(corners) != 4:
            raise SourceError("SECTION_CUT_QUAD_REQUIRES_4_CORNERS:" + name)
        z_cut = float(cut["z_cut"])
        z_bot = float(cut["z_bot"])
        loc_x = float(cut.get("loc_x", 0.0))
        loc_y = float(cut.get("loc_y", 0.0))
        group = str(cut.get("Group", "All"))
        side = str(cut.get("ElementSide", "Top or Right or Positive"))
        result_loc = str(cut.get("ResultLoc", "User Defined"))
        for pt_num, (cx, cy) in enumerate(corners, start=1):
            row_map = {f: "" for f in fields}
            row_map["Name"] = name
            if pt_num == 1:
                header_pairs = [
                    ("DefinedBy", "Quadrilateral"),
                    ("Group", group),
                    ("ResultType", str(cut.get("ResultType", "Analysis"))),
                    ("ResultLoc", result_loc),
                    ("RotAboutZ", "0"),
                    ("RotAboutY", "0"),
                    ("RotAboutX", "0"),
                    ("ElementSide", side),
                    ("NumQuads", "1"),
                ]
                if result_loc == "User Defined":
                    header_pairs.extend([
                        ("LocX", f"{loc_x:.4f}"),
                        ("LocY", f"{loc_y:.4f}"),
                        ("LocZ", f"{z_bot:.4f}"),
                    ])
                for k, v in header_pairs:
                    if k in row_map:
                        row_map[k] = v
            for k, v in (
                ("QuadNum", "1"),
                ("PointNum", str(pt_num)),
                ("QuadX", f"{float(cx):.4f}"),
                ("QuadY", f"{float(cy):.4f}"),
                ("QuadZ", f"{z_cut:.4f}"),
            ):
                if k in row_map:
                    row_map[k] = v
            rows.append([row_map[f] for f in fields])

    flat: list[str] = []
    for row in rows:
        flat.extend(row)
    return len(rows), flat


def verify_section_cut_story_equilibrium(
    section_cut_rows: Sequence[Mapping[str, Any]],
    story_force_rows: Sequence[Mapping[str, Any]],
    *,
    cases: Sequence[str] = (REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"], REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"]),
    rel_tol: float = 0.01,
) -> dict[str, Any]:
    """Cross-check SC_STORY_<story> Section Cut shears/moments against ETABS Story Forces."""
    checks: list[dict[str, Any]] = []
    max_shear_err = 0.0
    any_mismatch = False

    stories = []
    for row in story_force_rows:
        st = row.get("Story")
        if st and str(st) not in stories and row.get("Location") == "Bottom":
            stories.append(str(st))

    for story in stories:
        cut_name = f"SC_STORY_{story}"
        for case in cases:
            sc_row = _select_preferred_row(
                section_cut_rows,
                lambda r, cn=cut_name, c=case: (r.get("SectionCut") or r.get("Name")) == cn
                and r.get("OutputCase") == c,
            )
            sf_row = _select_preferred_row(
                story_force_rows,
                lambda r, s=story, c=case: str(r.get("Story")) == s
                and r.get("Location") == "Bottom"
                and r.get("OutputCase") == c,
            )
            if sc_row is None or sf_row is None:
                continue
            sc_fx = _parse_finite_moment(sc_row, "F1", "FX")
            sc_fy = _parse_finite_moment(sc_row, "F2", "FY")
            sf_vx = _parse_finite_moment(sf_row, "VX")
            sf_vy = _parse_finite_moment(sf_row, "VY")
            if None in (sc_fx, sc_fy, sf_vx, sf_vy):
                continue
            # Compare primary directional shear (larger of |VX|, |VY|)
            if abs(sf_vx) >= abs(sf_vy):
                primary_axis, ref_v, cut_v = "X", abs(sf_vx), abs(sc_fx)
            else:
                primary_axis, ref_v, cut_v = "Y", abs(sf_vy), abs(sc_fy)
            rel_err = abs(cut_v - ref_v) / ref_v if ref_v > 0 else 0.0
            max_shear_err = max(max_shear_err, rel_err)
            matched = rel_err <= rel_tol
            if not matched:
                any_mismatch = True
            checks.append({
                "story": story,
                "section_cut": cut_name,
                "output_case": case,
                "primary_axis": primary_axis,
                "story_force_v_kn": ref_v,
                "section_cut_v_kn": cut_v,
                "relative_error": rel_err,
                "matched": matched,
            })

    if not checks:
        status = "MISSING_INPUT"
    elif any_mismatch:
        status = "SECTION_CUT_EQUILIBRIUM_MISMATCH"
    else:
        status = "EQUILIBRIUM_VERIFIED"

    return {
        "status": status,
        "rel_tol": rel_tol,
        "checked_count": len(checks),
        "max_shear_rel_error": max_shear_err if checks else None,
        "rows": checks,
    }


def _resolve_original_edb_path(raw_path: str | Path) -> Path:
    """Resolve an ETABS .$et lock/text file path to its sibling .EDB when present."""
    p = Path(str(raw_path))
    if p.suffix.casefold() == ".$et":
        for ext in (".EDB", ".edb"):
            sibling = p.with_suffix(ext)
            if sibling.is_file():
                return sibling
        return p.with_suffix(".EDB")
    return p


def _same_path_ci(a: Path, b: Path) -> bool:
    try:
        if a.exists() and b.exists() and os.path.samefile(a, b):
            return True
    except OSError:
        pass
    try:
        return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))
    except OSError:
        return os.path.normcase(str(a)) == os.path.normcase(str(b))


def _check_not_symlink_path(path: Path) -> None:
    if path.is_symlink():
        raise SourceError("SAVE_AS_SYMLINK_FORBIDDEN")
    for parent in path.parents:
        if parent.exists() and parent.is_symlink():
            raise SourceError("SAVE_AS_SYMLINK_FORBIDDEN")


def _extract_model_filename_from_sap(sap: Any) -> str:
    """Read active model filename from SapModel, unpacking COM (name, ret) tuples."""
    getter = getattr(sap, "GetModelFilename", None)
    if not callable(getter):
        return ""
    for args in ((True,), ()):
        try:
            raw = getter(*args)
        except TypeError:
            continue
        except Exception:
            return ""
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        if isinstance(raw, (tuple, list)) and len(raw) >= 1 and isinstance(raw[0], str) and raw[0].strip():
            return raw[0].strip()
    return ""


def _verify_active_model_matches(sap: Any, expected: Path, *, strict: bool = False) -> None:
    """Verify ETABS switched its active document to the Save-As copy."""
    raw = _extract_model_filename_from_sap(sap)
    if not raw:
        if strict:
            raise SourceError(f"ETABS_ACTIVE_MODEL_UNVERIFIABLE_AFTER_SAVE:{expected}")
        return
    active = _resolve_original_edb_path(raw)
    if not _same_path_ci(active, expected):
        raise SourceError(f"ETABS_ACTIVE_MODEL_NOT_COPY_AFTER_SAVE:{active}!={expected}")


def _unlock_model(sap: Any) -> None:
    res = sap.SetModelIsLocked(False)
    if _rc(res, "SetModelIsLocked") != 0:
        raise SourceError("ETABS_MODEL_UNLOCK_FAILED")
    if sap.GetModelIsLocked() is True:
        raise SourceError("ETABS_MODEL_STILL_LOCKED_AFTER_UNLOCK")


def _cancel_table_editing_safe(sap: Any) -> None:
    try:
        db = getattr(sap, "DatabaseTables", None)
        cancel = getattr(db, "CancelTableEditing", None)
        if callable(cancel):
            cancel()
    except Exception as exc:
        _LOGGER.warning("CancelTableEditing cleanup failed: %s", exc)


def _restore_original_model(sap: Any, orig_path: Path) -> bool:
    file_api = getattr(sap, "File", None)
    opener = getattr(file_api, "OpenFile", None)
    if not callable(opener):
        raise SourceError(f"ETABS_RESTORE_ORIGINAL_MODEL_API_MISSING:{orig_path}")
    res = opener(str(orig_path))
    if _rc(res, "File.OpenFile") != 0:
        raise SourceError(f"ETABS_RESTORE_ORIGINAL_MODEL_FAILED:{orig_path}")
    _verify_active_model_matches(sap, orig_path, strict=True)
    return True


def _verify_original_sha_unchanged(files: Mapping[str, Any]) -> str:
    before = str(files.get("original_edb_sha256_before") or "")
    orig_raw = str(files.get("original_edb") or "")
    if not before or not orig_raw:
        return ""
    orig = Path(orig_raw)
    if not orig.is_file():
        raise SourceError("ORIGINAL_EDB_MISSING_AFTER_MUTATION")
    after = _file_sha256(orig)
    if after != before:
        raise SourceError("ORIGINAL_EDB_MODIFIED_ABORT")
    return after


def _ensure_safe_copy(
    sap: Any,
    *,
    save_as: Path | None,
    allow_in_place: bool,
    overwrite_copy: bool = False,
    strict_active_verify: bool = False,
) -> dict[str, str]:
    """Create a safe working copy of the active model before mutation."""
    raw_active = Path(model_file(sap))
    orig = _resolve_original_edb_path(raw_active)
    orig_sha_before = _file_sha256(orig) if orig.is_file() else ""

    if save_as is not None:
        save_path = Path(save_as)
        _check_not_symlink_path(save_path)
        if (_same_path_ci(save_path, orig) or _same_path_ci(save_path, raw_active)) and not allow_in_place:
            raise SourceError("SAVE_AS_MUST_DIFFER_FROM_ORIGINAL_EDB")
        if save_path.exists() and not overwrite_copy:
            raise SourceError("SAVE_AS_TARGET_ALREADY_EXISTS")
        save_path.parent.mkdir(parents=True, exist_ok=True)
        res = sap.File.Save(str(save_path))
        if _rc(res, "File.Save") != 0:
            raise SourceError("ETABS_SAVE_COPY_FAILED")
        _verify_active_model_matches(sap, save_path, strict=strict_active_verify)
        return {
            "original_edb": str(orig),
            "active_edb": str(save_path),
            "backup_edb": "",
            "original_edb_sha256_before": orig_sha_before,
        }

    if not allow_in_place:
        raise SourceError("SAVE_AS_REQUIRED_FOR_MODEL_MUTATION")

    backup = orig.with_name(orig.stem + ".bak.EDB")
    shutil.copy2(orig, backup)
    return {
        "original_edb": str(orig),
        "active_edb": str(orig),
        "backup_edb": str(backup),
        "original_edb_sha256_before": orig_sha_before,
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
    case_x: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
    case_y: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"],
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

    pre_tables = _capture_tables(
        sap,
        (static_x, static_y, case_x, case_y),
        ("Base Reactions", "Story Forces"),
    )
    pre_base = extract_base_shears(
        (pre_tables.get("Base Reactions") or {}).get("rows") or [],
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

    _unlock_model(sap)

    for _axis, case, beta, before in (
        ("X", case_x, bx, before_x),
        ("Y", case_y, by, before_y),
    ):
        if beta > 1.0 + 1e-9:
            new_sfs = [
                (math.ceil(sf * beta * 1000.0) / 1000.0) if ln in ("U1", "U2") else sf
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

        in_place_res = sap.File.Save(files["active_edb"])
        if _rc(in_place_res, "File.Save.InPlace") != 0:
            raise SourceError("ETABS_SAVE_FAILED")

        post_tables = _capture_tables(
            sap,
            (static_x, static_y, case_x, case_y),
            ("Base Reactions", "Story Forces"),
        )
        post_base = extract_base_shears(
            (post_tables.get("Base Reactions") or {}).get("rows") or [],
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
            (post_tables.get("Story Forces") or {}).get("rows") or [],
            cases=(static_x, static_y, case_x, case_y),
        )
        status = (
            "SCALING_VERIFIED"
            if not post_beta["any_scaling_required"]
            else "POST_SCALING_RESIDUAL_REMAINS"
        )

    orig_sha_after = "" if allow_in_place else _verify_original_sha_unchanged(files)

    return {
        "schema": BETA_SCALING_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "original_edb_sha256_before": files.get("original_edb_sha256_before", ""),
        "original_edb_sha256_after": orig_sha_after,
        "analysis_results_cleared_by_unlock": True,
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
    """Normalize ApplyEditedTables result into (fatal_plus_errors, log_msg, ret_code)."""
    if isinstance(result, (tuple, list)):
        try:
            if len(result) >= 6:
                num_fatal, num_err, _num_warn, _num_info, log_msg, ret = result[:6]
                return int(num_fatal) + int(num_err), str(log_msg), int(ret)
            if len(result) >= 1:
                ret = result[-1]
                return int(ret), "", int(ret)
        except (TypeError, ValueError, IndexError) as exc:
            _LOGGER.warning("ApplyEditedTables tuple unpack failed, falling back to return_code: %s", exc)

    ret = _rc(result, "ApplyEditedTables")
    return ret, "", ret


def define_standard_section_cuts(
    sap: Any,
    *,
    save_as: Path | None,
    base_story: str = "+0.00",
    superstructure_base_story: str | None = None,
    wall_cut_name: str = "Etex-Perde",
    foundation_wall_cut_name: str = "Etex-Perde-Temel",
    case_x: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
    case_y: str = REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"],
    static_x: str = "LC_EQX",
    static_y: str = "LC_EQY",
    include_story_cuts: bool = True,
    include_diaphragm_cuts: bool = False,
    cut_offset_m: float = 0.05,
    run_analysis: bool = True,
    allow_in_place: bool = False,
) -> dict[str, Any]:
    """Define standard Quadrilateral Section Cuts with common (0,0,z_bot) moment origin.

    Separates superstructure shear walls (excluding basement perimeter walls such as
    ``BsmntWall_*``) from perimeter basement walls, defines horizontal Quadrilateral
    cuts at ``z_bot + cut_offset_m`` so auto-meshed shell nodes are never missed,
    and cross-checks ``SC_STORY_*`` shears against ETABS ``Story Forces``.
    """
    if _rc(sap.SetPresentUnits(6), "SetPresentUnits") != 0:
        raise SourceError("ETABS_UNITS_KN_M_C_FAILED")

    tables = _capture_tables(
        sap,
        (),
        (
            "Story Definitions",
            "Area Assignments - Pier Labels",
            "Area Assignments - Section Properties",
            "Column Object Connectivity",
            "Wall Object Connectivity",
            "Point Object Connectivity",
            "Area Assignments - Diaphragms",
        ),
    )
    story_defs = (tables.get("Story Definitions") or {}).get("rows") or []
    pier_rows = (tables.get("Area Assignments - Pier Labels") or {}).get("rows") or []
    area_sec_rows = (tables.get("Area Assignments - Section Properties") or {}).get("rows") or []
    column_rows = (tables.get("Column Object Connectivity") or {}).get("rows") or []
    wall_conn_rows = (tables.get("Wall Object Connectivity") or {}).get("rows") or []
    point_rows = (tables.get("Point Object Connectivity") or {}).get("rows") or []
    diaph_rows = (tables.get("Area Assignments - Diaphragms") or {}).get("rows") or []

    sec_by_uid: dict[str, str] = {}
    for row in area_sec_rows:
        uid = _cell(row, "UniqueName", "Unique Name", "Area")
        sec = _cell(row, "SectProp", "Section", "SectionProperty")
        if uid is not None and sec is not None:
            sec_by_uid[str(uid).strip()] = str(sec).strip()

    point_z: dict[str, float] = {}
    xs: list[float] = []
    ys: list[float] = []
    for row in point_rows:
        uid = _cell(row, "UniqueName", "Unique Name")
        x_raw, y_raw, z_raw = _cell(row, "X"), _cell(row, "Y"), _cell(row, "Z")
        try:
            if x_raw is not None:
                xs.append(float(x_raw))
            if y_raw is not None:
                ys.append(float(y_raw))
            if uid is not None and z_raw is not None:
                point_z[str(uid).strip()] = float(z_raw)
        except (TypeError, ValueError):
            pass

    if xs and ys:
        x1, x2 = min(xs) - 2.0, max(xs) + 2.0
        y1, y2 = min(ys) - 2.0, max(ys) + 2.0
    else:
        x1, x2, y1, y2 = -500.0, 500.0, -500.0, 500.0
    corners = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]

    physical_stories: list[str] = []
    story_height: dict[str, float] = {}
    for row in story_defs:
        story = _cell(row, "Story", "Story Name")
        if story and str(story).strip().lower() != "base":
            text = str(story).strip()
            if text not in physical_stories:
                physical_stories.append(text)
            h_raw = _cell(row, "Height")
            if h_raw is not None:
                try:
                    story_height[text] = float(h_raw)
                except (TypeError, ValueError):
                    pass

    wall_areas_by_story: dict[str, list[str]] = {}
    super_wall_areas_by_story: dict[str, list[str]] = {}
    basement_wall_count_by_story: dict[str, int] = {}
    story_z_mins: dict[str, list[float]] = {}
    diaphragm_pairs: list[tuple[str, str]] = []
    diaphragm_areas_by_pair: dict[tuple[str, str], list[str]] = {}

    for row in pier_rows:
        story = _cell(row, "Story", "Story Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Area")
        if story and uid:
            sk, uk = str(story).strip(), str(uid).strip()
            wall_areas_by_story.setdefault(sk, []).append(uk)
            if not _is_basement_wall_section(sec_by_uid.get(uk, "")):
                super_wall_areas_by_story.setdefault(sk, []).append(uk)

    for row in wall_conn_rows:
        story = _cell(row, "Story", "Story Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Wall")
        if story and uid:
            sk, uk = str(story).strip(), str(uid).strip()
            wall_areas_by_story.setdefault(sk, []).append(uk)
            if _is_basement_wall_section(sec_by_uid.get(uk, "")):
                basement_wall_count_by_story[sk] = basement_wall_count_by_story.get(sk, 0) + 1
            else:
                super_wall_areas_by_story.setdefault(sk, []).append(uk)
            pts = [str(_cell(row, f"UniquePt{i}")).strip() for i in (1, 2, 3, 4) if _cell(row, f"UniquePt{i}") is not None]
            zs = [point_z[p] for p in pts if p in point_z]
            if zs:
                story_z_mins.setdefault(sk, []).append(min(zs))

    for row in column_rows:
        story = _cell(row, "Story", "Story Name")
        if story:
            sk = str(story).strip()
            pts = [str(p).strip() for p in (_cell(row, "UniquePtI"), _cell(row, "UniquePtJ")) if p is not None]
            zs = [point_z[p] for p in pts if p in point_z]
            if zs:
                story_z_mins.setdefault(sk, []).append(min(zs))

    for row in diaph_rows:
        story = _cell(row, "Story", "Story Name")
        diaph = _cell(row, "Diaphragm", "Diaphragm Name")
        uid = _cell(row, "UniqueName", "Unique Name", "Area")
        if story and diaph and uid:
            sk, dk = str(story).strip(), str(diaph).strip()
            if sk.lower() == "base" or dk.lower() == "none":
                continue
            pair = (sk, dk)
            if pair not in diaphragm_pairs:
                diaphragm_pairs.append(pair)
            diaphragm_areas_by_pair.setdefault(pair, []).append(str(uid).strip())

    # Determine exact z_bot per story (from connectivity min Z, falling back to cumulative story heights)
    story_z_bot: dict[str, float] = {}
    for st in physical_stories:
        if story_z_mins.get(st):
            story_z_bot[st] = min(story_z_mins[st])
    if len(story_z_bot) < len(physical_stories):
        z_cursor = 0.0
        for st in reversed(physical_stories):
            story_z_bot.setdefault(st, z_cursor)
            z_cursor += story_height.get(st, 3.0)

    # Sort stories bottom-to-top by z_bot
    stories_asc = sorted(physical_stories, key=lambda s: story_z_bot.get(s, 0.0))
    has_basement = basement_wall_count_by_story.get(base_story, 0) > 0
    if superstructure_base_story is None:
        if has_basement and base_story in stories_asc:
            idx = stories_asc.index(base_story)
            superstructure_base_story = stories_asc[idx + 1] if idx + 1 < len(stories_asc) else base_story
        else:
            superstructure_base_story = base_story

    files = _ensure_safe_copy(sap, save_as=save_as, allow_in_place=allow_in_place)
    _unlock_model(sap)

    def _assign_group(gname: str, area_ids: list[str]) -> None:
        res = sap.GroupDef.SetGroup(gname)
        if _rc(res, "GroupDef.SetGroup") != 0:
            raise SourceError("ETABS_GROUP_DEFINE_FAILED:" + gname)
        for uid in area_ids:
            if uid:
                area_res = sap.AreaObj.SetGroupAssign(uid, gname)
                if _rc(area_res, "AreaObj.SetGroupAssign") != 0:
                    raise SourceError("ETABS_AREA_GROUP_ASSIGN_FAILED:" + uid)

    quad_cuts: list[dict[str, Any]] = []
    cut_metadata: list[dict[str, Any]] = []

    # 1. Superstructure wall overturning cut (Etex-Perde, excluding basement walls)
    super_walls = _unique(super_wall_areas_by_story.get(superstructure_base_story, []))
    if super_walls:
        z_bot = story_z_bot.get(superstructure_base_story, 0.0)
        _assign_group(wall_cut_name, super_walls)
        quad_cuts.append({
            "Name": wall_cut_name,
            "Group": wall_cut_name,
            "ResultLoc": "Default",
            "z_bot": z_bot,
            "z_cut": z_bot + cut_offset_m,
            "corners": corners,
        })
        cut_metadata.append({
            "name": wall_cut_name,
            "role": "SUPERSTRUCTURE_WALL_OVERTURNING",
            "story": superstructure_base_story,
            "z_bot_m": z_bot,
            "z_cut_m": z_bot + cut_offset_m,
            "group": wall_cut_name,
            "wall_count": len(super_walls),
            "excludes_basement_walls": True,
        })

    # 2. Foundation-level non-basement wall overturning cut (when basement exists)
    if has_basement and superstructure_base_story != base_story:
        base_super_walls = _unique(super_wall_areas_by_story.get(base_story, []))
        if base_super_walls:
            z_bot_b = story_z_bot.get(base_story, 0.0)
            _assign_group(foundation_wall_cut_name, base_super_walls)
            quad_cuts.append({
                "Name": foundation_wall_cut_name,
                "Group": foundation_wall_cut_name,
                "ResultLoc": "Default",
                "z_bot": z_bot_b,
                "z_cut": z_bot_b + cut_offset_m,
                "corners": corners,
            })
            cut_metadata.append({
                "name": foundation_wall_cut_name,
                "role": "FOUNDATION_LEVEL_CORE_WALL_OVERTURNING",
                "story": base_story,
                "z_bot_m": z_bot_b,
                "z_cut_m": z_bot_b + cut_offset_m,
                "group": foundation_wall_cut_name,
                "wall_count": len(base_super_walls),
                "excludes_basement_walls": True,
            })

    # 3. Full storey shear/moment cuts (Quadrilateral with Group="All" at z_bot + cut_offset_m)
    if include_story_cuts:
        for story in stories_asc:
            z_bot = story_z_bot.get(story, 0.0)
            cname = f"SC_STORY_{story}"
            quad_cuts.append({
                "Name": cname,
                "Group": "All",
                "z_bot": z_bot,
                "z_cut": z_bot + cut_offset_m,
                "corners": corners,
            })
            cut_metadata.append({
                "name": cname,
                "role": "STOREY_TOTAL_SHEAR_AND_OVERTURNING",
                "story": story,
                "z_bot_m": z_bot,
                "z_cut_m": z_bot + cut_offset_m,
                "group": "All",
            })

    # 4. Optional diaphragm-wall interface cuts
    if include_diaphragm_cuts:
        for story, diaph in diaphragm_pairs:
            area_ids = _unique(
                diaphragm_areas_by_pair.get((story, diaph), [])
                + wall_areas_by_story.get(story, [])
            )
            if not area_ids:
                continue
            z_bot = story_z_bot.get(story, 0.0)
            cname = f"SC_DIAPH_{story}_{diaph}"
            _assign_group(cname, area_ids)
            quad_cuts.append({
                "Name": cname,
                "Group": cname,
                "z_bot": z_bot,
                "z_cut": z_bot + cut_offset_m,
                "corners": corners,
            })
            cut_metadata.append({
                "name": cname,
                "role": "DIAPHRAGM_WALL_INTERFACE",
                "story": story,
                "diaphragm": diaph,
                "z_bot_m": z_bot,
                "z_cut_m": z_bot + cut_offset_m,
                "group": cname,
                "area_count": len(area_ids),
            })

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

    fields_list = list(fields_keys)
    if "QuadX" in fields_list and "PointNum" in fields_list:
        new_count, merged_data = build_quad_section_cut_rows(fields_list, table_data, quad_cuts)
    else:
        fallback_cuts = [
            {"Name": c["Name"], "DefinedBy": "Group", "Group": c["Group"], "ResultType": "Analysis", "ResultLoc": "Default"}
            for c in quad_cuts
        ]
        new_count, merged_data = build_section_cut_table_rows(fields_list, table_data, fallback_cuts)

    try:
        set_res = sap.DatabaseTables.SetTableForEditingArray(
            "Section Cut Definitions",
            table_version,
            fields_list,
            new_count,
            merged_data,
        )
        if _rc(set_res, "SetTableForEditingArray") != 0:
            raise SourceError("SECTION_CUT_TABLE_WRITE_FAILED")

        apply_res = sap.DatabaseTables.ApplyEditedTables(True, 0, 0, 0, 0, "")
        num_err_total, log_msg, apply_ret = _unpack_apply_edited(apply_res)
        if apply_ret != 0 or num_err_total != 0:
            raise SourceError("SECTION_CUT_APPLY_FAILED:" + str(log_msg)[:200])
    except Exception:
        _cancel_table_editing_safe(sap)
        raise

    save_res = sap.File.Save(files["active_edb"])
    if _rc(save_res, "File.Save") != 0:
        raise SourceError("ETABS_SAVE_FAILED")

    wall_overturning_alpha_s = None
    wall_overturning_alpha_s_foundation = None
    story_equilibrium_check = None
    story_shears: list[Any] = []
    status = "SECTION_CUTS_DEFINED_ANALYSIS_SKIPPED"
    captured_row_count = 0

    if run_analysis:
        run_res = sap.Analyze.RunAnalysis()
        if _rc(run_res, "Analyze.RunAnalysis") != 0:
            raise SourceError("ETABS_RUN_ANALYSIS_FAILED")

        in_place_res = sap.File.Save(files["active_edb"])
        if _rc(in_place_res, "File.Save.InPlace") != 0:
            raise SourceError("ETABS_SAVE_FAILED")

        post_tables = _capture_tables(
            sap,
            (static_x, static_y, case_x, case_y),
            (
                "Section Cut Forces - Analysis",
                "Story Forces",
                "Base Reactions",
                "Pier Forces",
                "Pier Section Properties",
            ),
        )
        section_cut_rows = (post_tables.get("Section Cut Forces - Analysis") or {}).get("rows") or []
        story_force_rows = (post_tables.get("Story Forces") or {}).get("rows") or []
        pier_force_rows = (post_tables.get("Pier Forces") or {}).get("rows") or []
        pier_sec_rows = (post_tables.get("Pier Section Properties") or {}).get("rows") or []
        captured_row_count = len(section_cut_rows)
        super_pier_names = sorted({
            str(_cell(r, "PierName", "Pier")).strip()
            for r in pier_rows
            if _cell(r, "PierName", "Pier")
            and str(_cell(r, "UniqueName", "Unique Name", "Area") or "").strip() in set(super_walls)
        }) or None
        wall_overturning_alpha_s = compute_pier_overturning_alpha_s(
            pier_force_rows,
            pier_sec_rows,
            story_force_rows,
            story=superstructure_base_story,
            allowed_piers=super_pier_names,
            case_x=case_x,
            case_y=case_y,
        )
        if wall_overturning_alpha_s["status"] != "CAPTURED":
            wall_overturning_alpha_s = compute_wall_overturning_alpha_s(
                section_cut_rows,
                story_force_rows,
                wall_cut_name=wall_cut_name,
                base_story=superstructure_base_story,
                case_x=case_x,
                case_y=case_y,
            )
        if has_basement and superstructure_base_story != base_story:
            wall_overturning_alpha_s_foundation = compute_pier_overturning_alpha_s(
                pier_force_rows,
                pier_sec_rows,
                story_force_rows,
                story=base_story,
                allowed_piers=super_pier_names,
                case_x=case_x,
                case_y=case_y,
            )
            if wall_overturning_alpha_s_foundation["status"] != "CAPTURED":
                wall_overturning_alpha_s_foundation = compute_wall_overturning_alpha_s(
                    section_cut_rows,
                    story_force_rows,
                    wall_cut_name=foundation_wall_cut_name,
                    base_story=base_story,
                    case_x=case_x,
                    case_y=case_y,
                )
        story_equilibrium_check = verify_section_cut_story_equilibrium(
            section_cut_rows,
            story_force_rows,
            cases=(case_x, case_y),
        )
        story_shears = extract_story_shears(
            story_force_rows,
            cases=(static_x, static_y, case_x, case_y),
        )
        status = "SECTION_CUTS_CAPTURED"

    orig_sha_after = "" if allow_in_place else _verify_original_sha_unchanged(files)

    return {
        "schema": SECTION_CUTS_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": files,
        "original_edb_sha256_before": files.get("original_edb_sha256_before", ""),
        "original_edb_sha256_after": orig_sha_after,
        "analysis_results_cleared_by_unlock": True,
        "has_basement": has_basement,
        "base_story": base_story,
        "superstructure_base_story": superstructure_base_story,
        "defined_cuts": cut_metadata,
        "section_cut_definition_rows": new_count,
        "section_cut_row_count": captured_row_count,
        "wall_overturning_alpha_s": wall_overturning_alpha_s,
        "wall_overturning_alpha_s_foundation": wall_overturning_alpha_s_foundation,
        "story_equilibrium_check": story_equilibrium_check,
        "story_shears": story_shears,
        "status": status,
    }


def _file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _summarize_audit(audit: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(audit, Mapping):
        return None
    return {
        "profile_id": audit.get("profile_id"),
        "scope": audit.get("scope"),
        "gate_decision": audit.get("gate_decision"),
        "status_counts": dict(audit.get("status_counts") or {}),
        "eligible_for_calculation": bool(audit.get("eligible_for_calculation")),
        "result_sha256": audit.get("result_sha256"),
        "checks": [
            {
                "id": c.get("id"),
                "status": c.get("status"),
                "reasons": list(c.get("reasons") or ()),
            }
            for c in (audit.get("checks") or ())
            if isinstance(c, Mapping)
        ],
    }


def _unpack_area_modifiers(raw: Any, name: str) -> list[float]:
    if not isinstance(raw, (tuple, list)) or len(raw) != 2:
        raise SourceError(f"PROP_AREA_GET_MODIFIERS_ABI_UNKNOWN:{name}")
    mods, ret = raw
    if _rc(ret, "PropArea.GetModifiers") != 0:
        raise SourceError(f"PROP_AREA_GET_MODIFIERS_FAILED:{name}")
    if not isinstance(mods, (tuple, list)) or len(mods) < 6:
        raise SourceError(f"PROP_AREA_GET_MODIFIERS_INVALID:{name}")
    return [float(x) for x in mods]


def _unpack_rs_eccentricity(raw: Any, case_name: str) -> float:
    if not isinstance(raw, (tuple, list)) or len(raw) != 2:
        raise SourceError(f"RS_GET_ECCENTRICITY_ABI_UNKNOWN:{case_name}")
    val, ret = raw
    if _rc(ret, "ResponseSpectrum.GetEccentricity") != 0:
        raise SourceError(f"RS_GET_ECCENTRICITY_FAILED:{case_name}")
    ecc = float(val)
    if not math.isfinite(ecc):
        raise SourceError(f"RS_GET_ECCENTRICITY_INVALID:{case_name}")
    return ecc


def remediate_preflight_on_copy(
    sap: Any,
    *,
    save_as: Path,
    profile: str = "auto",
    scope: str = "upper",
    modal_case: str | None = None,
    run_analysis: bool = True,
    process_id: int | None = None,
) -> dict[str, Any]:
    """Remediate G1 area modifiers and RS accidental eccentricity on a safe copy.

    Never modifies the original .EDB file in place: enforces ``save_as`` distinct
    from the active model and verifies the original file SHA-256 is unchanged.
    """
    if save_as is None:
        raise SourceError("SAVE_AS_REQUIRED_FOR_MODEL_MUTATION")
    save_path = Path(save_as)
    orig_path = _resolve_original_edb_path(model_file(sap))
    if _same_path_ci(save_path, orig_path):
        raise SourceError("SAVE_AS_MUST_DIFFER_FROM_ORIGINAL_EDB")
    orig_sha_before = _file_sha256(orig_path)

    from .model_profile import ModelProfileError, resolve_model_profile
    from .preflight_capture import capture_preflight_on_sap, detect_live_model_profile

    is_auto = isinstance(profile, str) and profile.strip().casefold() == "auto"
    if is_auto:
        det = detect_live_model_profile(sap)
        if det["status"] != "MATCHED" or not det.get("profile_id"):
            raise ModelProfileError(f"MODEL_PROFILE_AUTO_DETECT_{det['status']}")
        prof = resolve_model_profile(det["profile_id"])
    else:
        prof = resolve_model_profile(profile)

    before_cap = capture_preflight_on_sap(
        sap,
        prof=prof,
        scope=scope,
        include_response_tables=False,
        process_id=process_id,
        modal_case=modal_case,
    )
    before_audit = before_cap["preflight_audit"]

    area_targets: list[tuple[str, dict[str, float]]] = []
    eccen_cases: list[str] = []
    for chk in before_audit.get("checks") or ():
        if not isinstance(chk, Mapping):
            continue
        cid = chk.get("id")
        details = chk.get("details") if isinstance(chk.get("details"), Mapping) else {}
        if cid == "cracked_section_modifiers":
            for item in details.get("mismatched_area_properties") or ():
                if not isinstance(item, Mapping):
                    continue
                nm = item.get("name")
                exp = item.get("expected")
                if isinstance(nm, str) and nm.strip() and isinstance(exp, Mapping):
                    area_targets.append((nm, {k: float(exp[k]) for k in ("f11", "f22", "f12", "m11", "m22", "m12")}))
        elif cid == "spectrum_axis_and_scaling":
            for cname in details.get("eccentricity_below_5_pct") or ():
                if isinstance(cname, str) and cname.strip() and cname not in eccen_cases:
                    eccen_cases.append(cname)

    files = _ensure_safe_copy(sap, save_as=save_path, allow_in_place=False)

    _unlock_model(sap)

    area_changes: list[dict[str, Any]] = []
    mod_keys = ("f11", "f22", "f12", "m11", "m22", "m12")
    for prop_name, expected in area_targets:
        mods_before = _unpack_area_modifiers(sap.PropArea.GetModifiers(prop_name), prop_name)
        new_mods = [expected[k] for k in mod_keys] + list(mods_before[6:])
        res = sap.PropArea.SetModifiers(prop_name, new_mods)
        if _rc(res, "PropArea.SetModifiers") != 0:
            raise SourceError(f"PROP_AREA_SET_MODIFIERS_FAILED:{prop_name}")
        mods_after = _unpack_area_modifiers(sap.PropArea.GetModifiers(prop_name), prop_name)
        for idx, k in enumerate(mod_keys):
            if abs(mods_after[idx] - expected[k]) > 1e-6:
                raise SourceError(f"PROP_AREA_MODIFIERS_VERIFY_FAILED:{prop_name}:{k}")
        area_changes.append({
            "name": prop_name,
            "before": mods_before,
            "after": mods_after,
            "expected": expected,
        })

    eccen_changes: list[dict[str, Any]] = []
    target_ecc = 0.05
    for case_name in eccen_cases:
        ecc_before = _unpack_rs_eccentricity(
            sap.LoadCases.ResponseSpectrum.GetEccentricity(case_name),
            case_name,
        )
        res = sap.LoadCases.ResponseSpectrum.SetEccentricity(case_name, target_ecc)
        if _rc(res, "ResponseSpectrum.SetEccentricity") != 0:
            raise SourceError(f"RS_SET_ECCENTRICITY_FAILED:{case_name}")
        ecc_after = _unpack_rs_eccentricity(
            sap.LoadCases.ResponseSpectrum.GetEccentricity(case_name),
            case_name,
        )
        if abs(ecc_after - target_ecc) > 1e-6:
            raise SourceError(f"RS_ECCENTRICITY_VERIFY_FAILED:{case_name}")
        eccen_changes.append({
            "case": case_name,
            "before": ecc_before,
            "after": ecc_after,
            "target": target_ecc,
        })

    save_res = sap.File.Save(files["active_edb"])
    if _rc(save_res, "File.Save") != 0:
        raise SourceError("ETABS_SAVE_FAILED")

    after_audit = None
    status = "REMEDIATION_APPLIED_ANALYSIS_SKIPPED"
    if run_analysis:
        run_res = sap.Analyze.RunAnalysis()
        if _rc(run_res, "Analyze.RunAnalysis") != 0:
            raise SourceError("ETABS_RUN_ANALYSIS_FAILED")

        in_place_res = sap.File.Save(files["active_edb"])
        if _rc(in_place_res, "File.Save.InPlace") != 0:
            raise SourceError("ETABS_SAVE_FAILED")

        after_cap = capture_preflight_on_sap(
            sap,
            prof=prof,
            scope=scope,
            include_response_tables=False,
            process_id=process_id,
            modal_case=modal_case,
        )
        after_audit = after_cap["preflight_audit"]
        status = (
            "REMEDIATION_VERIFIED_QUALIFIED"
            if after_audit.get("gate_decision") == "QUALIFIED_FOR_CALCULATION"
            else "REMEDIATION_APPLIED_AUDIT_NOT_QUALIFIED"
        )

    orig_sha_after = _file_sha256(orig_path)
    if orig_sha_after != orig_sha_before:
        raise SourceError("ORIGINAL_EDB_MODIFIED_ABORT")

    return {
        "schema": PREFLIGHT_REMEDIATION_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "profile_id": prof["id"],
        "scope": scope,
        "files": files,
        "original_edb_sha256_before": orig_sha_before,
        "original_edb_sha256_after": orig_sha_after,
        "area_modifier_changes": area_changes,
        "spectrum_eccentricity_changes": eccen_changes,
        "before_audit": _summarize_audit(before_audit),
        "after_audit": _summarize_audit(after_audit),
        "status": status,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


def remediate_preflight_on_copy_by_pid(
    process_id: int | None,
    *,
    save_as: Path,
    profile: str = "auto",
    scope: str = "upper",
    modal_case: str | None = None,
    run_analysis: bool = True,
) -> dict[str, Any]:
    """Attach to a running ETABS instance and apply G1 preflight fixes on a safe copy."""
    from .live_etabs import _with_etabs

    return _with_etabs(
        process_id,
        lambda sap: remediate_preflight_on_copy(
            sap,
            save_as=save_as,
            profile=profile,
            scope=scope,
            modal_case=modal_case,
            run_analysis=run_analysis,
            process_id=process_id,
        ),
    )


def _unpack_frame_modifiers(raw: Any, name: str) -> list[float]:
    if not isinstance(raw, (tuple, list)) or len(raw) != 2:
        raise SourceError(f"PROP_FRAME_GET_MODIFIERS_ABI_UNKNOWN:{name}")
    mods, ret = raw
    if _rc(ret, "PropFrame.GetModifiers") != 0:
        raise SourceError(f"PROP_FRAME_GET_MODIFIERS_FAILED:{name}")
    if not isinstance(mods, (tuple, list)) or len(mods) < 8:
        raise SourceError(f"PROP_FRAME_GET_MODIFIERS_INVALID:{name}")
    return [float(x) for x in mods[:8]]


def execute_mvp_remediation_on_copy(
    sap: Any,
    *,
    save_as: Path,
    selected_actions: Sequence[str],
    action_targets: Mapping[str, Any] | None = None,
    clear_override_unique_names: Sequence[str] | None = None,
    run_analysis: bool = False,
    restore_original_open: bool = True,
    plan_sha256: str | None = None,
) -> dict[str, Any]:
    """Execute Phase R1 deterministic MVP remediation strictly on a Save-As copy.

    Invariants enforced fail-closed:
    - No ``allow_in_place`` mode exists. Target path must be distinct, non-symlink,
      and must not already exist.
    - Original .EDB SHA-256 is verified identical before and after mutation.
    - Only Phase 1 MVP actions are permitted; Phase 2 actions are rejected.
    - Area property modification is blocked on any section with active assignment
      overrides unless ``clear_area_assignment_overrides`` is explicitly selected.
    - All mutations execute in a single unlock/save batch, preserving Mass/Weight
      modifier indices.
    - By default (``restore_original_open=True``), ETABS reopens the original .EDB
      in a ``finally`` guard so subsequent live reads never silently read the copy.
    """
    if save_as is None:
        raise SourceError("SAVE_AS_REQUIRED_FOR_MODEL_MUTATION")
    save_path = Path(save_as)
    if save_path.suffix.casefold() != ".edb":
        raise SourceError("SAVE_AS_MUST_BE_EDB_FILE")

    actions_list = list(dict.fromkeys(str(a).strip() for a in selected_actions if str(a).strip()))
    if not actions_list:
        raise SourceError("NO_MVP_ACTIONS_SELECTED")
    for act in actions_list:
        if act in PHASE2_ONLY_ACTION_IDS:
            raise SourceError(f"PHASE2_ACTION_NOT_ENABLED_IN_MVP:{act}")
        if act not in MVP_PHASE1_ACTION_IDS:
            raise SourceError(f"UNKNOWN_REMEDIATION_ACTION:{act}")

    targets_map = dict(action_targets) if isinstance(action_targets, Mapping) else {}
    area_targets = list(targets_map.get("table_4_2_area_modifiers") or ())
    frame_targets = list(targets_map.get("table_4_2_frame_modifiers") or ())
    eccen_targets = list(targets_map.get("spectrum_eccentricity_005") or ())
    override_uids = list(dict.fromkeys(
        str(u).strip()
        for u in (
            clear_override_unique_names
            if clear_override_unique_names is not None
            else [
                (t.get("unique_name") if isinstance(t, Mapping) else t)
                for t in (targets_map.get("clear_area_assignment_overrides") or ())
            ]
        )
        if str(u or "").strip()
    ))

    # Override guard: refuse to mutate PropArea on sections with active element overrides
    # unless clear_area_assignment_overrides is explicitly opted in.
    if "table_4_2_area_modifiers" in actions_list and "clear_area_assignment_overrides" not in actions_list:
        for item in area_targets:
            if isinstance(item, Mapping) and item.get("has_conflicting_assignment_override") is True:
                raise SourceError(
                    f"AREA_MODIFIER_BLOCKED_BY_ASSIGNMENT_OVERRIDE:{item.get('name', 'UNKNOWN')}"
                )

    if _rc(sap.SetPresentUnits(6), "SetPresentUnits") != 0:
        raise SourceError("ETABS_UNITS_KN_M_C_FAILED")

    files = _ensure_safe_copy(sap, save_as=save_path, allow_in_place=False, overwrite_copy=False, strict_active_verify=True)
    orig_path = Path(files["original_edb"])
    original_restored = False
    area_changes: list[dict[str, Any]] = []
    frame_changes: list[dict[str, Any]] = []
    override_clears: list[dict[str, Any]] = []
    eccen_changes: list[dict[str, Any]] = []
    section_cuts_summary: dict[str, Any] | None = None
    analysis_status = "SKIPPED"

    try:
        _unlock_model(sap)

        # 1. Explicit opt-in AreaObj.DeleteModifiers
        if "clear_area_assignment_overrides" in actions_list:
            for uid in override_uids:
                res = sap.AreaObj.DeleteModifiers(uid)
                if _rc(res, "AreaObj.DeleteModifiers") != 0:
                    raise SourceError(f"AREA_OBJ_DELETE_MODIFIERS_FAILED:{uid}")
                override_clears.append({"unique_name": uid, "cleared": True})

        # 2. PropArea.SetModifiers (10-element; preserves [6..9] shear/mass/weight)
        if "table_4_2_area_modifiers" in actions_list:
            mod_keys = ("f11", "f22", "f12", "m11", "m22", "m12")
            for item in area_targets:
                if not isinstance(item, Mapping):
                    continue
                prop_name = str(item.get("name") or "").strip()
                expected = item.get("expected") if isinstance(item.get("expected"), Mapping) else {}
                if not prop_name or not all(k in expected for k in mod_keys):
                    raise SourceError(f"INVALID_AREA_MODIFIER_TARGET:{prop_name}")
                mods_before = _unpack_area_modifiers(sap.PropArea.GetModifiers(prop_name), prop_name)
                new_mods = [float(expected[k]) for k in mod_keys] + list(mods_before[6:])
                res = sap.PropArea.SetModifiers(prop_name, new_mods)
                if _rc(res, "PropArea.SetModifiers") != 0:
                    raise SourceError(f"PROP_AREA_SET_MODIFIERS_FAILED:{prop_name}")
                mods_after = _unpack_area_modifiers(sap.PropArea.GetModifiers(prop_name), prop_name)
                for idx, k in enumerate(mod_keys):
                    if abs(mods_after[idx] - float(expected[k])) > 1e-6:
                        raise SourceError(f"PROP_AREA_MODIFIERS_VERIFY_FAILED:{prop_name}:{k}")
                for idx in range(6, min(len(mods_before), len(mods_after))):
                    if abs(mods_after[idx] - mods_before[idx]) > 1e-6:
                        raise SourceError(f"PROP_AREA_MASS_WEIGHT_MODIFIED_ABORT:{prop_name}:{idx}")
                area_changes.append({
                    "name": prop_name,
                    "before": mods_before,
                    "after": mods_after,
                    "expected": {k: float(expected[k]) for k in mod_keys},
                })

        # 3. PropFrame.SetModifiers (8-element [A, As2, As3, J, I22, I33, M, W]; preserves [0,1,2,3,6,7])
        if "table_4_2_frame_modifiers" in actions_list:
            for item in frame_targets:
                if not isinstance(item, Mapping):
                    continue
                prop_name = str(item.get("name") or "").strip()
                expected = item.get("expected") if isinstance(item.get("expected"), Mapping) else {}
                if not prop_name or ("I22" not in expected and "I33" not in expected):
                    raise SourceError(f"INVALID_FRAME_MODIFIER_TARGET:{prop_name}")
                exp_i22 = float(expected.get("I22", expected.get("I33")))
                exp_i33 = float(expected.get("I33", expected.get("I22")))
                mods_before = _unpack_frame_modifiers(sap.PropFrame.GetModifiers(prop_name), prop_name)
                new_mods = list(mods_before)
                new_mods[4] = exp_i22
                new_mods[5] = exp_i33
                res = sap.PropFrame.SetModifiers(prop_name, new_mods)
                if _rc(res, "PropFrame.SetModifiers") != 0:
                    raise SourceError(f"PROP_FRAME_SET_MODIFIERS_FAILED:{prop_name}")
                mods_after = _unpack_frame_modifiers(sap.PropFrame.GetModifiers(prop_name), prop_name)
                if abs(mods_after[4] - exp_i22) > 1e-6 or abs(mods_after[5] - exp_i33) > 1e-6:
                    raise SourceError(f"PROP_FRAME_MODIFIERS_VERIFY_FAILED:{prop_name}")
                for idx in (0, 1, 2, 3, 6, 7):
                    if abs(mods_after[idx] - mods_before[idx]) > 1e-6:
                        raise SourceError(f"PROP_FRAME_MASS_WEIGHT_MODIFIED_ABORT:{prop_name}:{idx}")
                frame_changes.append({
                    "name": prop_name,
                    "before": mods_before,
                    "after": mods_after,
                    "expected": {"I22": exp_i22, "I33": exp_i33},
                })

        # 4. ResponseSpectrum.SetEccentricity(case, 0.05)
        if "spectrum_eccentricity_005" in actions_list:
            target_ecc = 0.05
            for item in eccen_targets:
                cname = str(item.get("case") if isinstance(item, Mapping) else item).strip()
                if not cname:
                    continue
                ecc_before = _unpack_rs_eccentricity(
                    sap.LoadCases.ResponseSpectrum.GetEccentricity(cname),
                    cname,
                )
                res = sap.LoadCases.ResponseSpectrum.SetEccentricity(cname, target_ecc)
                if _rc(res, "ResponseSpectrum.SetEccentricity") != 0:
                    raise SourceError(f"RS_SET_ECCENTRICITY_FAILED:{cname}")
                ecc_after = _unpack_rs_eccentricity(
                    sap.LoadCases.ResponseSpectrum.GetEccentricity(cname),
                    cname,
                )
                if abs(ecc_after - target_ecc) > 1e-6:
                    raise SourceError(f"RS_ECCENTRICITY_VERIFY_FAILED:{cname}")
                eccen_changes.append({
                    "case": cname,
                    "before": ecc_before,
                    "after": ecc_after,
                    "target": target_ecc,
                })

        # 5. Optional Standard Section Cuts (merge preserving existing rows)
        if "standard_section_cuts" in actions_list:
            sc_targets = targets_map.get("standard_section_cuts")
            quad_cuts = list(sc_targets) if isinstance(sc_targets, Sequence) and not isinstance(sc_targets, (str, bytes)) else []
            if quad_cuts:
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
                if _rc(ret, "GetTableForEditingArray") != 0:
                    raise SourceError("SECTION_CUT_TABLE_READ_FAILED")
                fields_list = list(fields_keys)
                existing_names = set()
                if "Name" in fields_list and len(fields_list) > 0:
                    n_idx = fields_list.index("Name")
                    for pos in range(0, len(table_data), len(fields_list)):
                        nm = str(table_data[pos + n_idx]).strip()
                        if nm:
                            existing_names.add(nm)
                if "QuadX" in fields_list and "PointNum" in fields_list:
                    new_count, merged_data = build_quad_section_cut_rows(fields_list, table_data, quad_cuts)
                else:
                    fallback_cuts = [
                        {
                            "Name": c["Name"],
                            "DefinedBy": "Group",
                            "Group": c.get("Group", "All"),
                            "ResultType": "Analysis",
                            "ResultLoc": "Default",
                        }
                        for c in quad_cuts
                    ]
                    new_count, merged_data = build_section_cut_table_rows(fields_list, table_data, fallback_cuts)
                # Ensure every previously existing section cut name survived the merge
                if existing_names and "Name" in fields_list:
                    n_idx = fields_list.index("Name")
                    merged_names = {
                        str(merged_data[pos + n_idx]).strip()
                        for pos in range(0, len(merged_data), len(fields_list))
                    }
                    dropped = sorted(existing_names - merged_names)
                    if dropped:
                        raise SourceError(f"SECTION_CUT_MERGE_DROPPED_EXISTING:{','.join(dropped[:5])}")
                try:
                    set_res = sap.DatabaseTables.SetTableForEditingArray(
                        "Section Cut Definitions",
                        table_version,
                        fields_list,
                        new_count,
                        merged_data,
                    )
                    if _rc(set_res, "SetTableForEditingArray") != 0:
                        raise SourceError("SECTION_CUT_TABLE_WRITE_FAILED")
                    apply_res = sap.DatabaseTables.ApplyEditedTables(True, 0, 0, 0, 0, "")
                    num_err_total, log_msg, apply_ret = _unpack_apply_edited(apply_res)
                    if apply_ret != 0 or num_err_total != 0:
                        raise SourceError("SECTION_CUT_APPLY_FAILED:" + str(log_msg)[:200])
                except Exception:
                    _cancel_table_editing_safe(sap)
                    raise
                section_cuts_summary = {
                    "merged_cut_count": len(quad_cuts),
                    "total_rows": new_count,
                    "preserved_existing_names": sorted(existing_names),
                }
            else:
                section_cuts_summary = {"merged_cut_count": 0, "note": "NO_SECTION_CUT_TARGETS_PROVIDED"}

        save_res = sap.File.Save(files["active_edb"])
        if _rc(save_res, "File.Save") != 0:
            raise SourceError("ETABS_SAVE_FAILED")
        _verify_active_model_matches(sap, save_path, strict=True)

        if run_analysis:
            run_res = sap.Analyze.RunAnalysis()
            run_rc = _rc(run_res, "Analyze.RunAnalysis")
            if sap.GetModelIsLocked() is not True:
                raise SourceError(f"ETABS_RUN_ANALYSIS_FAILED:rc={run_rc}:model_unlocked")
            if run_rc != 0:
                cs_chk = _verify_finished_case_statuses(sap)
                if cs_chk.get("not_finished_cases") or cs_chk.get("finished_count", 0) <= 0:
                    raise SourceError(f"ETABS_RUN_ANALYSIS_FAILED:rc={run_rc}")
            # Verify active document is the Save-As copy before in-place Save("") which preserves locked analysis state.
            _verify_active_model_matches(sap, save_path, strict=True)
            save_post = sap.File.Save("")
            if _rc(save_post, "File.Save.PostAnalysis") != 0:
                raise SourceError("ETABS_SAVE_FAILED")
            if sap.GetModelIsLocked() is not True:
                raise SourceError("ETABS_MODEL_UNLOCKED_BY_POST_ANALYSIS_SAVE")
            analysis_status = (
                "COMPLETED_AND_LOCKED"
                if run_rc == 0
                else f"COMPLETED_AND_LOCKED_WITH_COM_RC_{run_rc}"
            )
    finally:
        if restore_original_open:
            original_restored = _restore_original_model(sap, orig_path)

    orig_sha_after = _verify_original_sha_unchanged(files)
    copy_sha = _file_sha256(save_path) if save_path.is_file() else ""

    receipt: dict[str, Any] = {
        "schema": MVP_REMEDIATION_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "plan_sha256": plan_sha256,
        "selected_actions": actions_list,
        "files": files,
        "original_edb_sha256_before": files.get("original_edb_sha256_before", ""),
        "original_edb_sha256_after": orig_sha_after,
        "copy_edb_sha256": copy_sha,
        "analysis_results_cleared_by_unlock": True,
        "analysis_status": analysis_status,
        "original_model_restored": original_restored,
        "changes": {
            "area_modifier_changes": area_changes,
            "frame_modifier_changes": frame_changes,
            "area_override_clears": override_clears,
            "spectrum_eccentricity_changes": eccen_changes,
            "section_cuts": section_cuts_summary,
        },
        "status": (
            "MVP_REMEDIATION_APPLIED_AND_ANALYZED"
            if analysis_status == "COMPLETED_AND_LOCKED"
            else "MVP_REMEDIATION_APPLIED_ON_COPY_ANALYSIS_SKIPPED"
        ),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**receipt, "result_sha256": _canonical_digest(receipt)}


def execute_mvp_remediation_on_copy_by_pid(
    process_id: int | None,
    *,
    save_as: Path,
    selected_actions: Sequence[str],
    action_targets: Mapping[str, Any] | None = None,
    clear_override_unique_names: Sequence[str] | None = None,
    run_analysis: bool = False,
    restore_original_open: bool = True,
    plan_sha256: str | None = None,
) -> dict[str, Any]:
    """Attach to a running ETABS instance on COM STA and run MVP remediation on a safe copy."""
    from .live_etabs import _with_etabs

    return _with_etabs(
        process_id,
        lambda sap: execute_mvp_remediation_on_copy(
            sap,
            save_as=save_as,
            selected_actions=selected_actions,
            action_targets=action_targets,
            clear_override_unique_names=clear_override_unique_names,
            run_analysis=run_analysis,
            restore_original_open=restore_original_open,
            plan_sha256=plan_sha256,
        ),
    )


def build_mass_source_table_rows(
    fields: Sequence[str],
    existing_data: Sequence[Any],
    *,
    mass_source_name: str,
    pattern_multipliers: Mapping[str, float],
    remove_patterns: Sequence[str] = (),
) -> tuple[int, list[str]]:
    """Read-merge-upsert 'Mass Source Definition' rows for one mass source.

    Invariants (verified on live ETABS v23.3.2 14-column schema):
    - Preserves all other mass sources (e.g. MASS_ALT on two-stage models) untouched.
    - Preserves all existing non-updated patterns inside ``mass_source_name``
      (e.g. LC_SDL=1, LC_WDL=1) unless explicitly set to <=0 or listed in ``remove_patterns``.
    - Keeps ``Name = target`` on continuation rows and preserves ``GUID`` / header flags on row 0.
    """
    f_list = [str(f) for f in fields]
    if not f_list or "Name" not in f_list or "LoadPattern" not in f_list or "Multiplier" not in f_list:
        raise SourceError("MASS_SOURCE_TABLE_SCHEMA_MISSING_REQUIRED_COLUMNS")
    if not mass_source_name or not str(mass_source_name).strip():
        raise SourceError("MASS_SOURCE_NAME_REQUIRED")
    if not pattern_multipliers:
        raise SourceError("MASS_SOURCE_PATTERNS_EMPTY")

    ncols = len(f_list)
    if len(existing_data) % ncols != 0:
        raise SourceError("MASS_SOURCE_TABLE_DATA_UNALIGNED")

    name_idx = f_list.index("Name")
    lp_idx = f_list.index("LoadPattern")
    mult_idx = f_list.index("Multiplier")
    guid_idx = f_list.index("GUID") if "GUID" in f_list else None
    target = str(mass_source_name).strip()

    grouped_rows: list[tuple[str, list[str]]] = []
    current_ms = ""
    for pos in range(0, len(existing_data), ncols):
        row = ["" if x is None else str(x) for x in existing_data[pos:pos + ncols]]
        raw_name = row[name_idx].strip()
        if raw_name:
            current_ms = raw_name
        grouped_rows.append((current_ms, row))

    existing_other_names = {ms for ms, _ in grouped_rows if ms and ms != target}
    target_rows = [row for ms, row in grouped_rows if ms == target]
    if not target_rows:
        raise SourceError(f"MASS_SOURCE_NAME_NOT_FOUND:{target}")
    target_template = target_rows[0]

    # Start from ALL existing patterns of target mass source so unmentioned dead/super-dead patterns are never wiped!
    merged_pats: dict[str, float] = {}
    existing_target_pats: set[str] = set()
    for r in target_rows:
        lp = r[lp_idx].strip()
        if lp:
            existing_target_pats.add(lp)
            try:
                mv = float(r[mult_idx]) if r[mult_idx].strip() else 0.0
            except ValueError:
                mv = 0.0
            if mv > 0.0:
                merged_pats[lp] = mv

    explicit_remove = {str(p).strip() for p in remove_patterns if str(p).strip()}
    for k, v in pattern_multipliers.items():
        pk = str(k).strip()
        if not pk:
            continue
        fv = float(v)
        if fv <= 0.0:
            merged_pats.pop(pk, None)
            explicit_remove.add(pk)
        else:
            merged_pats[pk] = fv
    for pk in explicit_remove:
        merged_pats.pop(pk, None)

    if not merged_pats:
        raise SourceError("MASS_SOURCE_PATTERNS_EMPTY")

    # Verify no previously existing target pattern was silently dropped without explicit removal
    dropped_target_pats = sorted((existing_target_pats - explicit_remove) - set(merged_pats.keys()))
    if dropped_target_pats:
        raise SourceError(f"MASS_SOURCE_MERGE_DROPPED_PATTERNS:{','.join(dropped_target_pats[:5])}")

    kept_rows = [row for ms, row in grouped_rows if ms != target]
    new_target_rows: list[list[str]] = []
    for idx, (pname, mult) in enumerate(sorted(merged_pats.items())):
        if idx == 0:
            r = list(target_template)
            r[name_idx] = target
        else:
            r = ["" for _ in f_list]
            r[name_idx] = target
            if guid_idx is not None:
                r[guid_idx] = ""
        r[lp_idx] = pname
        r[mult_idx] = f"{mult:.6g}"
        new_target_rows.append(r)

    final_rows = kept_rows + new_target_rows
    surviving_others = {r[name_idx].strip() for r in final_rows if r[name_idx].strip() and r[name_idx].strip() != target}
    dropped = sorted(existing_other_names - surviving_others)
    if dropped:
        raise SourceError(f"MASS_SOURCE_MERGE_DROPPED_EXISTING:{','.join(dropped[:5])}")

    flat: list[str] = []
    for row in final_rows:
        flat.extend(row)
    return len(final_rows), flat


_AUTO_SEISMIC_TSC2018_REQUIRED_COLS = frozenset({
    "Name",
    "XDir",
    "YDir",
    "EccRatio",
    "TopStory",
    "BotStory",
    "PeriodType",
    "Ss",
    "S1",
    "TL",
    "SiteClass",
    "R",
    "D",
    "I",
})


def build_auto_seismic_tsc2018_rows(
    fields: Sequence[str],
    existing_data: Sequence[Any],
    *,
    specs: Sequence[Mapping[str, Any]],
) -> tuple[int, list[str]]:
    """Read-merge-upsert 'Load Pattern Definitions - Auto Seismic - TSC 2018' rows.

    Fail-closed on missing canonical ETABS v23.3.2 columns so unknown CSI schema
    changes never silently write blank cells.
    """
    f_list = [str(f) for f in fields]
    if not f_list or "Name" not in f_list:
        raise SourceError("AUTO_SEISMIC_TSC2018_SCHEMA_MISSING_NAME")
    missing_cols = sorted(_AUTO_SEISMIC_TSC2018_REQUIRED_COLS - set(f_list))
    if missing_cols:
        raise SourceError(f"AUTO_SEISMIC_TSC2018_SCHEMA_MISSING_COLUMNS:{','.join(missing_cols)}")
    if not specs:
        raise SourceError("AUTO_SEISMIC_SPECS_EMPTY")
    ncols = len(f_list)
    if len(existing_data) % ncols != 0:
        raise SourceError("AUTO_SEISMIC_TABLE_DATA_UNALIGNED")

    name_idx = f_list.index("Name")
    existing_rows: list[list[str]] = []
    existing_names: set[str] = set()
    for pos in range(0, len(existing_data), ncols):
        row = ["" if x is None else str(x) for x in existing_data[pos:pos + ncols]]
        nm = row[name_idx].strip()
        if nm:
            existing_names.add(nm)
        existing_rows.append(row)

    target_names = {str(sp.get("Name") or sp.get("name") or "").strip() for sp in specs}
    if "" in target_names:
        raise SourceError("AUTO_SEISMIC_SPEC_NAME_REQUIRED")

    kept_rows = [r for r in existing_rows if r[name_idx].strip() not in target_names]
    upserted: list[list[str]] = []
    for sp in specs:
        nm = str(sp.get("Name") or sp.get("name")).strip()
        axis = str(sp.get("axis") or ("X" if str(sp.get("XDir", "")).lower() == "yes" else "Y")).strip().upper()
        if axis not in ("X", "Y"):
            raise SourceError(f"AUTO_SEISMIC_INVALID_AXIS:{nm}:{axis}")
        vals: dict[str, str] = {
            "Name": nm,
            "IsAuto": "No",
            "XDir": "Yes" if axis == "X" else "No",
            "XDirPlusE": "No",
            "XDirMinusE": "No",
            "YDir": "Yes" if axis == "Y" else "No",
            "YDirPlusE": "No",
            "YDirMinusE": "No",
            "EccRatio": f"{float(sp.get('ecc_ratio', 0.05)):.4g}",
            "TopStory": str(sp["top_story"]).strip(),
            "BotStory": str(sp["bot_story"]).strip(),
            "OverStory": "",
            "OverDiaph": "",
            "OverEcc": "",
            "PeriodType": str(sp.get("period_type") or "Program Calc"),
            "CtAndX": "",
            "UserT": f"{float(sp['user_t']):.4g}" if sp.get("user_t") is not None else "",
            "Ss": f"{float(sp['ss']):.4g}",
            "S1": f"{float(sp['s1']):.4g}",
            "TL": f"{float(sp['tl_s']):.4g}",
            "SiteClass": str(sp["site_class"]).strip().upper(),
            "R": f"{float(sp['r']):.4g}",
            "D": f"{float(sp['d']):.4g}",
            "I": f"{float(sp['i_factor']):.4g}",
        }
        upserted.append([vals.get(col, "") for col in f_list])

    final_rows = kept_rows + upserted
    surviving_non_targets = {
        r[name_idx].strip() for r in final_rows if r[name_idx].strip() and r[name_idx].strip() not in target_names
    }
    dropped = sorted((existing_names - target_names) - surviving_non_targets)
    if dropped:
        raise SourceError(f"AUTO_SEISMIC_MERGE_DROPPED_EXISTING:{','.join(dropped[:5])}")

    flat: list[str] = []
    for row in final_rows:
        flat.extend(row)
    return len(final_rows), flat


def beta_stamp_path(model_path: Path) -> Path:
    """Return sidecar single-application beta stamp path for a Save-As copy."""
    return Path(model_path).with_suffix(".tbdy-beta-stamp.json")


def verify_beta_not_already_applied(
    model_paths: Sequence[Path],
    case_pairs: Sequence[tuple[str, str]],
) -> None:
    """Fail closed if any target spectrum/static pair is already stamped as beta-scaled."""
    requested = {(str(sc).strip(), str(eq).strip()) for sc, eq in case_pairs}
    for mp in model_paths:
        sp = beta_stamp_path(mp)
        if not sp.is_file():
            continue
        try:
            doc = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SourceError(f"BETA_STAMP_CORRUPT_ABORT:{sp}") from exc
        if doc.get("schema") != BETA_STAMP_SCHEMA:
            raise SourceError(f"BETA_STAMP_SCHEMA_INVALID:{sp}")
        stamped = {
            (str(item.get("spectrum_case") or "").strip(), str(item.get("static_case") or "").strip())
            for item in (doc.get("applied_pairs") or ())
            if isinstance(item, Mapping)
        }
        overlap = sorted(requested & stamped)
        if overlap:
            raise SourceError(
                "BETA_ALREADY_APPLIED_ON_COPY_ABORT:"
                + ",".join(f"{a}/{b}" for a, b in overlap)
            )


def _verify_finished_case_statuses(
    sap: Any,
    *,
    required_cases: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Fail-closed inspection of Analyze.GetCaseStatus scoped to required/runnable cases."""
    analyze = getattr(sap, "Analyze", None)
    getter = getattr(analyze, "GetCaseStatus", None)
    if not callable(getter):
        raise SourceError("ETABS_GET_CASE_STATUS_API_MISSING")
    raw = None
    for args in ((0, [], []), ()):
        try:
            cand = getter(*args)
            if isinstance(cand, (tuple, list)) and len(cand) >= 4:
                raw = cand
                break
        except TypeError:
            continue
    if raw is None:
        raise SourceError("ETABS_GET_CASE_STATUS_ABI_UNKNOWN")
    num, names, statuses, ret = raw[:4]
    if not isinstance(names, (tuple, list)) or not isinstance(statuses, (tuple, list)):
        raise SourceError("ETABS_GET_CASE_STATUS_ABI_UNKNOWN")
    if _rc(ret, "Analyze.GetCaseStatus") != 0:
        raise SourceError("ETABS_GET_CASE_STATUS_FAILED")
    status_by_case = {str(n): int(s) for n, s in zip(names, statuses)}

    req_list = [str(c).strip() for c in (required_cases or ()) if str(c).strip()]
    if req_list:
        missing_req = [c for c in req_list if c not in status_by_case]
        not_finished = [c for c in req_list if c in status_by_case and status_by_case[c] != 4]
        return {
            "checked": True,
            "scope": "REQUIRED_CASES",
            "count": int(num),
            "required_count": len(req_list),
            "finished_count": sum(1 for c in req_list if status_by_case.get(c) == 4),
            "missing_required_cases": missing_req,
            "not_finished_cases": not_finished + missing_req,
        }

    # Without explicit required_cases, check runnable cases via GetRunCaseFlag if available;
    # otherwise check all returned cases so dormant unselected cases don't falsely block when GetRunCaseFlag exists.
    runnable: list[str] | None = None
    run_flag_getter = getattr(analyze, "GetRunCaseFlag", None)
    if callable(run_flag_getter):
        for args in ((0, [], []), ()):
            try:
                rf = run_flag_getter(*args)
                if isinstance(rf, (tuple, list)) and len(rf) >= 4 and isinstance(rf[1], (tuple, list)) and isinstance(rf[2], (tuple, list)):
                    if _rc(rf[3], "Analyze.GetRunCaseFlag") == 0:
                        runnable = [str(n) for n, flg in zip(rf[1], rf[2]) if bool(flg)]
                        break
            except Exception:
                continue
    target_cases = runnable if runnable is not None else list(status_by_case.keys())
    finished = [c for c in target_cases if status_by_case.get(c) == 4]
    not_finished = [c for c in target_cases if status_by_case.get(c) != 4]
    return {
        "checked": True,
        "scope": "RUNNABLE_CASES" if runnable is not None else "ALL_CASES",
        "count": int(num),
        "finished_count": len(finished),
        "not_finished_cases": not_finished,
    }


def execute_phase2_remediation_on_copy(
    sap: Any,
    *,
    save_as: Path,
    selected_actions: Sequence[str],
    project_basis: Mapping[str, Any],
    action_configs: Mapping[str, Any] | None = None,
    preflight_gate_statuses: Mapping[str, str] | None = None,
    run_analysis: bool = True,
    restore_original_open: bool = True,
    plan_sha256: str | None = None,
) -> dict[str, Any]:
    """Execute Phase R2 engineer-confirmed remediation actions strictly on a Save-As copy.

    Invariants enforced fail-closed:
    - Requires a SHA-256-verified engineer ``project_basis`` record.
    - No ``allow_in_place`` mode exists; exclusive new .EDB copy only.
    - ``equivalent_static_auto_seismic_v08`` strictly requires ``run_analysis=True``
      so static EQ cases are never half-added without atomic solve + V08 binding.
    - ``beta_scaling_single_application`` enforces sidecar stamp idempotency
      (prevents double-beta scaling even before/without re-analysis).
    - ``modal_max_modes_increase`` and ``missing_combination_families`` fail closed
      if the corresponding preflight gate is already ``PASS``.
    - Original .EDB SHA-256 is verified unchanged and reopened in ``finally`` by default.
    """
    if save_as is None:
        raise SourceError("SAVE_AS_REQUIRED_FOR_MODEL_MUTATION")
    save_path = Path(save_as)
    if save_path.suffix.casefold() != ".edb":
        raise SourceError("SAVE_AS_MUST_BE_EDB_FILE")

    try:
        verified_basis = verify_project_basis_record(project_basis)
    except (ValueError, TypeError) as exc:
        raise SourceError(f"PHASE2_REQUIRES_ENGINEER_VERIFIED_PROJECT_BASIS:{exc}") from exc
    pp = verified_basis["project_parameters"]

    actions_list = list(dict.fromkeys(str(a).strip() for a in selected_actions if str(a).strip()))
    if not actions_list:
        raise SourceError("NO_PHASE2_ACTIONS_SELECTED")
    for act in actions_list:
        if act not in PHASE2_ONLY_ACTION_IDS:
            raise SourceError(f"INVALID_PHASE2_REMEDIATION_ACTION:{act}")

    cfg = dict(action_configs) if isinstance(action_configs, Mapping) else {}
    gate_statuses = {
        str(k): str(v).strip().upper()
        for k, v in (preflight_gate_statuses or {}).items()
    }

    # Pre-flight fail-closed checks BEFORE unlocking or creating any copy
    if "equivalent_static_auto_seismic_v08" in actions_list:
        if not run_analysis:
            raise SourceError("AUTO_SEISMIC_REQUIRES_ATOMIC_ANALYSIS_AND_V08")
        for req_k in ("DD", "Ss", "S1", "SDS", "SD1", "TL", "site_class", "R_X", "R_Y", "D_X", "D_Y", "I"):
            if pp.get(req_k) in (None, ""):
                raise SourceError(f"AUTO_SEISMIC_MISSING_BASIS_FIELD:{req_k}")
        eq_cfg = cfg.get("equivalent_static_auto_seismic_v08") or {}
        if not isinstance(eq_cfg, Mapping) or not eq_cfg.get("specs"):
            raise SourceError("AUTO_SEISMIC_SPECS_REQUIRED")

    if "wght_mass_source_alignment" in actions_list:
        w_cfg = cfg.get("wght_mass_source_alignment") or {}
        if not isinstance(w_cfg, Mapping):
            raise SourceError("WGHT_MASS_CONFIG_REQUIRED")
        direction = str(w_cfg.get("direction") or "").strip()
        if direction not in ALLOWED_MASS_ALIGNMENT_DIRECTIONS:
            raise SourceError(f"INVALID_MASS_ALIGNMENT_DIRECTION:{direction}")
        if not isinstance(w_cfg.get("pattern_multipliers"), Mapping) or not w_cfg["pattern_multipliers"]:
            raise SourceError("WGHT_MASS_PATTERN_MULTIPLIERS_REQUIRED")
        # Enforce live-pattern multiplier consistency with engineer-verified project_basis n_live
        lpr_map = pp.get("load_pattern_roles") if isinstance(pp.get("load_pattern_roles"), Mapping) else {}
        basis_n_live = float(pp["n_live"])
        for pname, pspec in lpr_map.items():
            if isinstance(pspec, Mapping) and str(pspec.get("role") or "").strip().lower() == "live":
                if pname in w_cfg["pattern_multipliers"]:
                    given_m = float(w_cfg["pattern_multipliers"][pname])
                    if not math.isclose(given_m, basis_n_live, abs_tol=1e-6):
                        raise SourceError(
                            f"WGHT_MASS_LIVE_MULTIPLIER_BASIS_MISMATCH:{pname}:{given_m}!={basis_n_live}"
                        )

    if "modal_max_modes_increase" in actions_list:
        if gate_statuses.get("modal_mass_participation") == "PASS":
            raise SourceError("MODAL_ALREADY_PASS_DO_NOT_MUTATE")
        m_cfg = cfg.get("modal_max_modes_increase") or {}
        if not isinstance(m_cfg, Mapping) or not m_cfg.get("cases"):
            raise SourceError("MODAL_CASES_CONFIG_REQUIRED")

    if "missing_combination_families" in actions_list:
        if gate_statuses.get("combination_book") == "PASS":
            raise SourceError("COMBO_BOOK_ALREADY_PASS_DO_NOT_MUTATE")
        c_cfg = cfg.get("missing_combination_families") or {}
        if not isinstance(c_cfg, Mapping) or not c_cfg.get("combinations"):
            raise SourceError("MISSING_COMBOS_CONFIG_REQUIRED")

    if _rc(sap.SetPresentUnits(6), "SetPresentUnits") != 0:
        raise SourceError("ETABS_UNITS_KN_M_C_FAILED")

    raw_orig = _resolve_original_edb_path(model_file(sap))
    beta_pairs_cfg: list[dict[str, Any]] = []
    if "beta_scaling_single_application" in actions_list:
        b_cfg = cfg.get("beta_scaling_single_application") or {}
        if not isinstance(b_cfg, Mapping) or not b_cfg.get("pairs"):
            raise SourceError("BETA_SCALING_PAIRS_REQUIRED")
        beta_pairs_cfg = [dict(p) for p in b_cfg["pairs"] if isinstance(p, Mapping)]
        if not beta_pairs_cfg:
            raise SourceError("BETA_SCALING_PAIRS_REQUIRED")
        pair_keys = [
            (str(p.get("spectrum_case") or "").strip(), str(p.get("static_case") or "").strip())
            for p in beta_pairs_cfg
        ]
        verify_beta_not_already_applied((raw_orig, save_path), pair_keys)

    files = _ensure_safe_copy(sap, save_as=save_path, allow_in_place=False, overwrite_copy=False, strict_active_verify=True)
    orig_path = Path(files["original_edb"])
    original_restored = False
    changes: dict[str, Any] = {}
    analysis_status = "SKIPPED"
    case_status_summary: dict[str, Any] | None = None
    v08_post_results: list[dict[str, Any]] = []
    beta_stamp_written: str | None = None
    required_analysis_cases: list[str] = list(
        dict.fromkeys(str(c).strip() for c in (cfg.get("required_cases") or ()) if str(c).strip())
    )

    try:
        # Read pre-scaling spectrum loads BEFORE unlock if beta scaling selected
        pre_rs_loads: dict[str, dict[str, Any]] = {}
        if "beta_scaling_single_application" in actions_list:
            for p in beta_pairs_cfg:
                sc = str(p["spectrum_case"]).strip()
                pre_rs_loads[sc] = read_response_spectrum_loads(sap, sc)

        _unlock_model(sap)

        # 1. WGHT <-> Mass Source Alignment
        if "wght_mass_source_alignment" in actions_list:
            w_cfg = cfg["wght_mass_source_alignment"]
            direction = str(w_cfg["direction"]).strip()
            pat_mults = {str(k).strip(): float(v) for k, v in w_cfg["pattern_multipliers"].items() if str(k).strip()}
            combo_name = str(w_cfg.get("weight_combo_name") or "WGHT").strip()
            ms_name = str(w_cfg.get("mass_source_name") or "MsSrc1").strip()
            w_result: dict[str, Any] = {
                "direction": direction,
                "weight_combo_name": combo_name,
                "mass_source_name": ms_name,
                "pattern_multipliers": pat_mults,
            }
            if direction in ("align_mass_source_to_basis", "align_both_to_basis"):
                t_ver, f_keys, _nrec, t_data, ret = sap.DatabaseTables.GetTableForEditingArray(
                    "Mass Source Definition", "All", 0, [], 0, []
                )
                if _rc(ret, "GetTableForEditingArray:MassSource") != 0:
                    raise SourceError("MASS_SOURCE_TABLE_READ_FAILED")
                new_cnt, merged_ms = build_mass_source_table_rows(
                    list(f_keys),
                    list(t_data),
                    mass_source_name=ms_name,
                    pattern_multipliers=pat_mults,
                    remove_patterns=list(w_cfg.get("remove_patterns") or ()),
                )
                try:
                    if _rc(
                        sap.DatabaseTables.SetTableForEditingArray(
                            "Mass Source Definition", t_ver, list(f_keys), new_cnt, merged_ms
                        ),
                        "SetTableForEditingArray:MassSource",
                    ) != 0:
                        raise SourceError("MASS_SOURCE_TABLE_WRITE_FAILED")
                    apply_res = sap.DatabaseTables.ApplyEditedTables(True, 0, 0, 0, 0, "")
                    num_err, log_msg, apply_ret = _unpack_apply_edited(apply_res)
                    if apply_ret != 0 or num_err != 0:
                        raise SourceError("MASS_SOURCE_APPLY_FAILED:" + str(log_msg)[:200])
                except Exception:
                    _cancel_table_editing_safe(sap)
                    raise
                w_result["mass_source_updated_rows"] = new_cnt

            if direction in ("align_wght_to_basis", "align_both_to_basis"):
                for pat, sf in sorted(pat_mults.items()):
                    if sf > 0.0:
                        if _rc(sap.RespCombo.SetCaseList(combo_name, 0, pat, sf), "RespCombo.SetCaseList") != 0:
                            raise SourceError(f"WGHT_COMBO_SET_CASE_FAILED:{combo_name}:{pat}")
                    else:
                        del_fn = getattr(sap.RespCombo, "DeleteCaseList", None)
                        if callable(del_fn):
                            del_fn(combo_name, 0, pat)
                # Read-back verification when GetCaseList returns tuple
                getter = getattr(sap.RespCombo, "GetCaseList", None)
                if callable(getter):
                    raw_cl = getter(combo_name, 0, [], [], [])
                    if isinstance(raw_cl, (tuple, list)) and len(raw_cl) >= 5:
                        _cnt, _types, cnames, sfs, ret = raw_cl[:5]
                        if _rc(ret, "RespCombo.GetCaseList") != 0:
                            raise SourceError(f"WGHT_COMBO_VERIFY_READ_FAILED:{combo_name}")
                        observed_map = {str(n): float(s) for n, s in zip(cnames, sfs)}
                        for pat, sf in pat_mults.items():
                            if sf > 0.0 and abs(observed_map.get(pat, -1.0) - sf) > 1e-6:
                                raise SourceError(f"WGHT_COMBO_VERIFY_MISMATCH:{combo_name}:{pat}")
                            if sf <= 0.0 and pat in observed_map:
                                raise SourceError(f"WGHT_COMBO_ZERO_PATTERN_STILL_PRESENT:{combo_name}:{pat}")
                        if w_cfg.get("strict_exact_patterns") is True:
                            expected_nonzero = {p for p, sf in pat_mults.items() if sf > 0.0}
                            extra = sorted(set(observed_map.keys()) - expected_nonzero)
                            if extra:
                                raise SourceError(f"WGHT_COMBO_EXTRA_UNEXPECTED_PATTERNS:{combo_name}:{','.join(extra[:5])}")
                        w_result["wght_verified_cases"] = observed_map
            changes["wght_mass_source_alignment"] = w_result

        # 2. Equivalent Static Auto Seismic - TSC 2018 (with atomic analysis + V08)
        eq_v08_pairs: list[tuple[str, str, str]] = []
        if "equivalent_static_auto_seismic_v08" in actions_list:
            eq_cfg = cfg["equivalent_static_auto_seismic_v08"]
            raw_specs = [dict(sp) for sp in eq_cfg["specs"] if isinstance(sp, Mapping)]
            enriched_specs: list[dict[str, Any]] = []
            for sp in raw_specs:
                nm = str(sp.get("name") or sp.get("Name") or "").strip()
                axis = str(sp.get("axis") or "").strip().upper()
                if not nm or axis not in ("X", "Y"):
                    raise SourceError(f"AUTO_SEISMIC_SPEC_INVALID:{nm}:{axis}")
                if not str(sp.get("top_story") or "").strip() or not str(sp.get("bot_story") or "").strip():
                    raise SourceError(f"AUTO_SEISMIC_STORY_SPLIT_REQUIRED:{nm}")
                # Add Quake load pattern (eLoadPatternType.Quake = 5)
                add_res = sap.LoadPatterns.Add(nm, 5, 0.0, True)
                if _rc(add_res, "LoadPatterns.Add") != 0 and not eq_cfg.get("allow_existing_pattern", False):
                    raise SourceError(f"AUTO_SEISMIC_LOAD_PATTERN_ADD_FAILED:{nm}")
                enriched_specs.append({
                    "Name": nm,
                    "axis": axis,
                    "top_story": str(sp["top_story"]).strip(),
                    "bot_story": str(sp["bot_story"]).strip(),
                    "ecc_ratio": float(sp.get("ecc_ratio", 0.05)),
                    "period_type": str(sp.get("period_type") or "Program Calc"),
                    "user_t": sp.get("user_t"),
                    "ss": float(pp["Ss"]),
                    "s1": float(pp["S1"]),
                    "tl_s": float(pp["TL"]),
                    "site_class": str(pp["site_class"]),
                    "r": float(pp["R_X"] if axis == "X" else pp["R_Y"]),
                    "d": float(pp["D_X"] if axis == "X" else pp["D_Y"]),
                    "i_factor": float(pp["I"]),
                })
                spec_case = str(sp.get("spectrum_case") or "").strip()
                if spec_case:
                    eq_v08_pairs.append((axis, spec_case, nm))
                    for rc_name in (nm, spec_case):
                        if rc_name not in required_analysis_cases:
                            required_analysis_cases.append(rc_name)

            t_ver, f_keys, _nrec, t_data, ret = sap.DatabaseTables.GetTableForEditingArray(
                "Load Pattern Definitions - Auto Seismic - TSC 2018", "All", 0, [], 0, []
            )
            if _rc(ret, "GetTableForEditingArray:AutoSeismicTSC2018") != 0:
                raise SourceError("AUTO_SEISMIC_TABLE_READ_FAILED")
            new_cnt, merged_eq = build_auto_seismic_tsc2018_rows(
                list(f_keys),
                list(t_data),
                specs=enriched_specs,
            )
            try:
                if _rc(
                    sap.DatabaseTables.SetTableForEditingArray(
                        "Load Pattern Definitions - Auto Seismic - TSC 2018",
                        t_ver,
                        list(f_keys),
                        new_cnt,
                        merged_eq,
                    ),
                    "SetTableForEditingArray:AutoSeismicTSC2018",
                ) != 0:
                    raise SourceError("AUTO_SEISMIC_TABLE_WRITE_FAILED")
                apply_res = sap.DatabaseTables.ApplyEditedTables(True, 0, 0, 0, 0, "")
                num_err, log_msg, apply_ret = _unpack_apply_edited(apply_res)
                if apply_ret != 0 or num_err != 0:
                    raise SourceError("AUTO_SEISMIC_APPLY_FAILED:" + str(log_msg)[:200])
            except Exception:
                _cancel_table_editing_safe(sap)
                raise
            changes["equivalent_static_auto_seismic_v08"] = {
                "specs_applied": [s["Name"] for s in enriched_specs],
                "table_rows_after": new_cnt,
                "v08_pairs": [{"axis": a, "spectrum_case": sc, "static_case": eq} for a, sc, eq in eq_v08_pairs],
            }

        # 3. Single-Application Beta Scaling (with sidecar anti-double-beta stamp)
        applied_beta_records: list[dict[str, Any]] = []
        if "beta_scaling_single_application" in actions_list:
            b_cfg = cfg["beta_scaling_single_application"]
            max_beta = float(b_cfg.get("max_beta", 5.0))
            for p in beta_pairs_cfg:
                sc = str(p["spectrum_case"]).strip()
                eq = str(p["static_case"]).strip()
                axis = str(p.get("axis") or "X").strip().upper()
                beta = float(p["beta"])
                if not math.isfinite(beta) or not (1.0 <= beta <= max_beta):
                    raise SourceError(f"BETA_OUT_OF_SAFE_BOUNDS:{sc}:{beta}")
                before = pre_rs_loads[sc]
                if beta > 1.0 + 1e-9:
                    new_sfs = [
                        (math.ceil(sf * beta * 1000.0) / 1000.0) if ln in ("U1", "U2") else sf
                        for ln, sf in zip(before["load_names"], before["scale_factors"])
                    ]
                    res = sap.LoadCases.ResponseSpectrum.SetLoads(
                        sc,
                        before["count"],
                        list(before["load_names"]),
                        list(before["funcs"]),
                        new_sfs,
                        list(before["csys"]),
                        list(before["angles"]),
                    )
                    if _rc(res, "ResponseSpectrum.SetLoads") != 0:
                        raise SourceError(f"ETABS_RESPONSE_SPECTRUM_SET_LOADS_FAILED:{sc}")
                    actual = read_response_spectrum_loads(sap, sc)
                    if len(actual["scale_factors"]) != len(new_sfs) or any(
                        abs(act - exp) > 1e-6 * max(1.0, abs(exp))
                        for act, exp in zip(actual["scale_factors"], new_sfs)
                    ):
                        raise SourceError(f"RESPONSE_SPECTRUM_SCALE_VERIFY_FAILED:{sc}")
                else:
                    actual = before
                applied_beta_records.append({
                    "axis": axis,
                    "spectrum_case": sc,
                    "static_case": eq,
                    "beta": beta,
                    "scale_factors_before": before["scale_factors"],
                    "scale_factors_after": actual["scale_factors"],
                })
            changes["beta_scaling_single_application"] = {"applied_pairs": applied_beta_records}

        # 4. Conditional Modal MaxModes Increase (blocked if already PASS)
        if "modal_max_modes_increase" in actions_list:
            m_cfg = cfg["modal_max_modes_increase"]
            modal_updates: list[dict[str, Any]] = []
            for item in m_cfg["cases"]:
                cname = str(item["case"]).strip()
                mtype = str(item.get("modal_type") or "eigen").strip().lower()
                max_modes = int(item["max_modes"])
                min_modes = int(item.get("min_modes", 1))
                if not (1 <= min_modes <= max_modes <= 500):
                    raise SourceError(f"INVALID_MODAL_MODE_BOUNDS:{cname}:{min_modes}:{max_modes}")
                api = sap.LoadCases.ModalRitz if mtype == "ritz" else sap.LoadCases.ModalEigen
                if _rc(api.SetNumberModes(cname, max_modes, min_modes), "Modal.SetNumberModes") != 0:
                    raise SourceError(f"MODAL_SET_NUMBER_MODES_FAILED:{cname}")
                modal_updates.append({"case": cname, "modal_type": mtype, "max_modes": max_modes, "min_modes": min_modes})
            changes["modal_max_modes_increase"] = {"updated_cases": modal_updates}

        # 5. Conditional Missing Combination Families (blocked if combo book already PASS)
        if "missing_combination_families" in actions_list:
            c_cfg = cfg["missing_combination_families"]
            added_combos: list[dict[str, Any]] = []
            for item in c_cfg["combinations"]:
                cname = str(item["name"]).strip()
                citems = list(item.get("items") or ())
                if not cname or not citems:
                    raise SourceError(f"INVALID_COMBO_SPEC:{cname}")
                if _rc(sap.RespCombo.Add(cname, 0), "RespCombo.Add") != 0:
                    raise SourceError(f"RESP_COMBO_ADD_FAILED:{cname}")
                for entry in citems:
                    ctype = int(entry.get("type", 0))
                    ref = str(entry["case_or_combo"]).strip()
                    sf = float(entry["sf"])
                    if _rc(sap.RespCombo.SetCaseList(cname, ctype, ref, sf), "RespCombo.SetCaseList") != 0:
                        raise SourceError(f"RESP_COMBO_SET_CASE_FAILED:{cname}:{ref}")
                added_combos.append({"name": cname, "item_count": len(citems)})
            changes["missing_combination_families"] = {"added_combinations": added_combos}

        save_res = sap.File.Save(files["active_edb"])
        if _rc(save_res, "File.Save") != 0:
            raise SourceError("ETABS_SAVE_FAILED")
        _verify_active_model_matches(sap, save_path, strict=True)

        if run_analysis:
            run_res = sap.Analyze.RunAnalysis()
            run_rc = _rc(run_res, "Analyze.RunAnalysis")
            if sap.GetModelIsLocked() is not True:
                raise SourceError(f"ETABS_RUN_ANALYSIS_FAILED:rc={run_rc}:model_unlocked")
            case_status_summary = _verify_finished_case_statuses(
                sap,
                required_cases=required_analysis_cases or None,
            )
            case_status_summary["run_analysis_rc"] = run_rc
            if case_status_summary.get("not_finished_cases"):
                raise SourceError(
                    "ETABS_ANALYSIS_INCOMPLETE_CASES:"
                    + ",".join(case_status_summary["not_finished_cases"][:8])
                )
            if run_rc != 0 and case_status_summary.get("finished_count", 0) <= 0:
                raise SourceError(f"ETABS_RUN_ANALYSIS_FAILED:rc={run_rc}")
            # Verify active document is the Save-As copy before in-place Save("") which preserves locked analysis state
            # (ETABS File.Save(non_empty_path) treats it as Save-As and strips the locked/analyzed flag!).
            _verify_active_model_matches(sap, save_path, strict=True)
            save_post = sap.File.Save("")
            if _rc(save_post, "File.Save.PostAnalysis") != 0:
                raise SourceError("ETABS_SAVE_FAILED")
            if sap.GetModelIsLocked() is not True:
                raise SourceError("ETABS_MODEL_UNLOCKED_BY_POST_ANALYSIS_SAVE")
            analysis_status = (
                "COMPLETED_AND_LOCKED"
                if run_rc == 0
                else f"COMPLETED_AND_LOCKED_WITH_COM_RC_{run_rc}"
            )

            # Atomic V08 extraction for newly added Auto Seismic cases
            if eq_v08_pairs:
                all_cases = tuple(dict.fromkeys(c for _ax, sc, eq in eq_v08_pairs for c in (sc, eq)))
                post_tables = _capture_tables(sap, all_cases, ("Base Reactions",))
                br_rows = (post_tables.get("Base Reactions") or {}).get("rows") or []
                gamma_irreg = bool((cfg.get("equivalent_static_auto_seismic_v08") or {}).get("gamma_e_irregular", True))
                for axis, sc, eq in eq_v08_pairs:
                    field = "FX" if axis == "X" else "FY"
                    modal_row = _select_case_row(br_rows, sc)
                    static_row = _select_case_row(br_rows, eq)
                    modal_kn = _parse_positive_finite(modal_row[field] if modal_row else None, sc)
                    eq_kn = _parse_positive_finite(static_row[field] if static_row else None, eq)
                    calc = _compute_beta_direction(
                        {
                            "modal_case": sc,
                            "static_case": eq,
                            "modal_kn": modal_kn,
                            "equivalent_kn": eq_kn,
                        },
                        gamma_e_irregular=gamma_irreg,
                    )
                    v08_post_results.append({
                        "axis": axis,
                        "spectrum_case": sc,
                        "static_case": eq,
                        "modal_kn": modal_kn,
                        "equivalent_kn": eq_kn,
                        "beta": float(calc["beta"]),
                        "scaling_required": bool(calc["scaling_required"]),
                    })
    finally:
        if restore_original_open:
            original_restored = _restore_original_model(sap, orig_path)

    orig_sha_after = _verify_original_sha_unchanged(files)
    copy_sha = _file_sha256(save_path) if save_path.is_file() else ""

    if applied_beta_records:
        stamp_doc = {
            "schema": BETA_STAMP_SCHEMA,
            "stamped_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "copy_edb": str(save_path),
            "copy_edb_sha256": copy_sha,
            "applied_pairs": applied_beta_records,
        }
        stamp_doc["result_sha256"] = _canonical_digest(stamp_doc)
        sp = beta_stamp_path(save_path)
        sp.write_text(json.dumps(stamp_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        beta_stamp_written = str(sp)

    receipt: dict[str, Any] = {
        "schema": PHASE2_REMEDIATION_RECEIPT_SCHEMA,
        "captured_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "plan_sha256": plan_sha256,
        "project_basis_sha256": verified_basis["result_sha256"],
        "verified_by": verified_basis["verified_by"],
        "selected_actions": actions_list,
        "files": files,
        "original_edb_sha256_before": files.get("original_edb_sha256_before", ""),
        "original_edb_sha256_after": orig_sha_after,
        "copy_edb_sha256": copy_sha,
        "analysis_results_cleared_by_unlock": True,
        "analysis_status": analysis_status,
        "case_status_summary": case_status_summary,
        "original_model_restored": original_restored,
        "changes": changes,
        "v08_post_analysis": v08_post_results,
        "beta_stamp_file": beta_stamp_written,
        "status": (
            "PHASE2_REMEDIATION_APPLIED_AND_ANALYZED"
            if analysis_status.startswith("COMPLETED_AND_LOCKED")
            else "PHASE2_REMEDIATION_APPLIED_ANALYSIS_REQUIRED"
        ),
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**receipt, "result_sha256": _canonical_digest(receipt)}


def execute_phase2_remediation_on_copy_by_pid(
    process_id: int | None,
    *,
    save_as: Path,
    selected_actions: Sequence[str],
    project_basis: Mapping[str, Any],
    action_configs: Mapping[str, Any] | None = None,
    preflight_gate_statuses: Mapping[str, str] | None = None,
    run_analysis: bool = True,
    restore_original_open: bool = True,
    plan_sha256: str | None = None,
) -> dict[str, Any]:
    """Attach to ETABS on COM STA and run Phase R2 engineer-confirmed remediation on a copy."""
    from .live_etabs import _with_etabs

    return _with_etabs(
        process_id,
        lambda sap: execute_phase2_remediation_on_copy(
            sap,
            save_as=save_as,
            selected_actions=selected_actions,
            project_basis=project_basis,
            action_configs=action_configs,
            preflight_gate_statuses=preflight_gate_statuses,
            run_analysis=run_analysis,
            restore_original_open=restore_original_open,
            plan_sha256=plan_sha256,
        ),
    )
