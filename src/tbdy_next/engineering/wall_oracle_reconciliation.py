"""Stdlib-only independent wall shear and axial oracle reconciliation.

Reads tabular Excel (``.xlsx``) exports without third-party dependencies
(``zipfile`` + ``xml.etree.ElementTree``) and reconciles YENI ``wall_sections``
results against independent calculations. Never promotes ``formal_compliance``
or ``engineering_release``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from pathlib import Path
import re
import statistics
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

SCHEMA = "tbdy.next.wall-oracle-reconciliation.v1"
TONF_TO_KN = 9.80665
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_COL_RE = re.compile(r"([A-Za-z]+)")


def _col_letter(cell_ref: str) -> str:
    m = _COL_RE.match(cell_ref or "")
    return m.group(1).upper() if m else ""


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    s = str(value).strip().replace(",", ".")
    if not s or s in ("-", "N/A", "N.A.", "None"):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _norm_key(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().upper()


def _norm_story(value: Any) -> str:
    s = _norm_key(value)
    if s.startswith("+") or s.startswith("-"):
        sign = s[0]
        rest = s[1:]
    else:
        sign = ""
        rest = s
    num = _to_float(rest)
    if num is not None:
        if num == 0.0:
            return "0"
        return f"{sign or '+'}{num:g}"
    return s


def read_xlsx_sheet_rows(path: str | Path, *, sheet_index: int = 0) -> list[dict[str, str]]:
    """Read a worksheet from an ``.xlsx`` archive as a list of ``{col_letter: text}`` dicts."""
    fp = Path(path)
    with zipfile.ZipFile(fp, "r") as zf:
        names = set(zf.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.findall(".//m:t", _NS)))
        sheet_names = sorted(
            n for n in names
            if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        if not sheet_names:
            raise ValueError(f"XLSX_NO_WORKSHEETS:{fp}")
        if sheet_index < 0 or sheet_index >= len(sheet_names):
            raise IndexError(f"XLSX_SHEET_INDEX_OUT_OF_RANGE:{sheet_index}")
        root = ET.fromstring(zf.read(sheet_names[sheet_index]))
    out: list[dict[str, str]] = []
    for row_el in root.findall(".//m:sheetData/m:row", _NS):
        row_map: dict[str, str] = {}
        for c_el in row_el.findall("m:c", _NS):
            col = _col_letter(c_el.attrib.get("r", ""))
            if not col:
                continue
            c_type = c_el.attrib.get("t", "")
            v_el = c_el.find("m:v", _NS)
            if v_el is None:
                is_el = c_el.find("m:is", _NS)
                txt = "".join(t.text or "" for t in is_el.findall(".//m:t", _NS)) if is_el is not None else ""
            elif c_type == "s":
                idx = int(v_el.text or "0")
                txt = shared[idx] if 0 <= idx < len(shared) else ""
            else:
                txt = v_el.text or ""
            row_map[col] = txt
        out.append(row_map)
    return out


def _find_header_index(rows: Sequence[Mapping[str, str]], required_tokens: Sequence[str]) -> int:
    folded_req = [tok.casefold() for tok in required_tokens]
    for idx, row in enumerate(rows[:15]):
        vals = [str(v).strip().casefold() for v in row.values() if str(v).strip()]
        if all(any(tok in v for v in vals) for tok in folded_req):
            return idx
    raise ValueError(f"ORACLE_HEADER_NOT_FOUND:{','.join(required_tokens)}")


def _col_for_header(header: Mapping[str, str], *candidates: str, exact: bool = False) -> str | None:
    folded = [c.casefold() for c in candidates]
    for col, txt in header.items():
        val = str(txt).strip().casefold()
        for cand in folded:
            if (val == cand) if exact else (cand in val):
                return col
    return None


def parse_etex_wall_shear_xlsx(
    path: str | Path,
    *,
    force_to_kn: float = TONF_TO_KN,
) -> list[dict[str, Any]]:
    """Parse external wall shear control workbook rows into normalized kN dicts."""
    raw_rows = read_xlsx_sheet_rows(path, sheet_index=0)
    hdr_idx = _find_header_index(raw_rows, ("kat", "perde", "ve"))
    hdr = raw_rows[hdr_idx]
    c_story = _col_for_header(hdr, "kat", exact=True) or "B"
    c_pier = _col_for_header(hdr, "perde", exact=True) or "C"
    c_vd = _col_for_header(hdr, "vd", exact=True) or "H"
    c_beta = _col_for_header(hdr, "βv", "betav") or "J"
    c_ve = _col_for_header(hdr, "ve", exact=True) or "O"
    c_vr_sec = _col_for_header(hdr, "vr (kesit)") or "P"
    c_vr_rebar = _col_for_header(hdr, "vr (vc + vw)") or "Z"
    c_util = _col_for_header(hdr, "ve/vr (donatı)", "ve/vr (donati)") or "AA"
    out: list[dict[str, Any]] = []
    for row in raw_rows[hdr_idx + 1:]:
        story = str(row.get(c_story) or "").strip()
        pier = str(row.get(c_pier) or "").strip()
        if not story or not pier:
            continue
        ve_raw = _to_float(row.get(c_ve))
        vd_raw = _to_float(row.get(c_vd))
        vr_sec_raw = _to_float(row.get(c_vr_sec))
        vr_rebar_raw = _to_float(row.get(c_vr_rebar))
        if ve_raw is None and vd_raw is None:
            continue
        out.append({
            "story": story,
            "story_key": _norm_story(story),
            "pier": pier,
            "pier_key": _norm_key(pier),
            "vd_kn": vd_raw * force_to_kn if vd_raw is not None else None,
            "beta_v": _to_float(row.get(c_beta)),
            "ve_kn": ve_raw * force_to_kn if ve_raw is not None else None,
            "vr_section_kn": vr_sec_raw * force_to_kn if vr_sec_raw is not None else None,
            "vr_rebar_kn": vr_rebar_raw * force_to_kn if vr_rebar_raw is not None else None,
            "ve_over_vr_rebar": _to_float(row.get(c_util)),
        })
    return out


def parse_etex_wall_axial_xlsx(
    path: str | Path,
    *,
    force_to_kn: float = TONF_TO_KN,
) -> list[dict[str, Any]]:
    """Parse external wall axial capacity workbook rows into normalized kN dicts."""
    raw_rows = read_xlsx_sheet_rows(path, sheet_index=0)
    hdr_idx = _find_header_index(raw_rows, ("kat", "perde", "kapasite"))
    hdr = raw_rows[hdr_idx]
    c_story = _col_for_header(hdr, "kat", exact=True) or "B"
    c_pier = _col_for_header(hdr, "perde", exact=True) or "C"
    c_combo = _col_for_header(hdr, "kombinasyon") or "D"
    c_cap = _col_for_header(hdr, "kapasite", exact=True) or "H"
    c_p = _col_for_header(hdr, "eksenel") or "I"
    c_ratio = _col_for_header(hdr, "oran", exact=True) or "J"
    out: list[dict[str, Any]] = []
    for row in raw_rows[hdr_idx + 1:]:
        story = str(row.get(c_story) or "").strip()
        pier = str(row.get(c_pier) or "").strip()
        if not story or not pier:
            continue
        p_raw = _to_float(row.get(c_p))
        cap_raw = _to_float(row.get(c_cap))
        if p_raw is None and cap_raw is None:
            continue
        out.append({
            "story": story,
            "story_key": _norm_story(story),
            "pier": pier,
            "pier_key": _norm_key(pier),
            "combination": str(row.get(c_combo) or "").strip(),
            "capacity_kn": cap_raw * force_to_kn if cap_raw is not None else None,
            "axial_kn": p_raw * force_to_kn if p_raw is not None else None,
            "ratio": _to_float(row.get(c_ratio)),
        })
    return out


def _collect_yeni_pier_story_envelopes(wall_sections: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    piers = wall_sections.get("piers")
    if not isinstance(piers, Sequence):
        return {}
    envelopes: dict[tuple[str, str], dict[str, Any]] = {}
    for pier_obj in piers:
        if not isinstance(pier_obj, Mapping):
            continue
        pier_name = str(pier_obj.get("pier") or "").strip()
        if not pier_name:
            continue
        pk = _norm_key(pier_name)
        reinf = pier_obj.get("reinforcement") if isinstance(pier_obj.get("reinforcement"), Mapping) else {}
        vr_kn = _to_float(reinf.get("vr_kn"))
        rho_h = _to_float(reinf.get("rho_web_horizontal"))
        for sec in pier_obj.get("seismic_sections", ()) or ():
            if not isinstance(sec, Mapping):
                continue
            story = str(sec.get("story") or "").strip()
            if not story:
                continue
            sk = _norm_story(story)
            bucket = envelopes.setdefault((pk, sk), {
                "pier": pier_name,
                "story": story,
                "max_ve_kn": None,
                "max_ve_beta_1_0_sensitivity_kn": None,
                "max_vd_kn": None,
                "max_ve_over_vr": None,
                "vr_kn": vr_kn,
                "rho_web_horizontal": rho_h,
                "max_axial_ratio": None,
                "max_gravity_compression_kn": None,
                "beta_v_values": set(),
            })
            ve = _to_float(sec.get("ve_upper_kn"))
            if ve is not None and (bucket["max_ve_kn"] is None or ve > bucket["max_ve_kn"]):
                bucket["max_ve_kn"] = ve
            cap_s = sec.get("capacity_shear") if isinstance(sec.get("capacity_shear"), Mapping) else {}
            vd = _to_float(cap_s.get("vd_raw_kn"))
            if vd is not None and (bucket["max_vd_kn"] is None or abs(vd) > bucket["max_vd_kn"]):
                bucket["max_vd_kn"] = abs(vd)
            bv = _to_float(cap_s.get("beta_v"))
            if bv is not None:
                bucket["beta_v_values"].add(bv)
                if math.isclose(bv, 1.5, abs_tol=1e-9):
                    ve_prime = _to_float(cap_s.get("ve_prime"))
                    if ve_prime is None:
                        ve_prime = ve
                    if ve_prime is not None and vd is not None:
                        vd_abs = abs(vd)
                        ve_b10 = max(vd_abs, ve_prime / 1.5)
                        ve_lim = _to_float(cap_s.get("ve_limit"))
                        if ve_lim is not None and vd_abs < ve_lim < ve_b10:
                            ve_b10 = ve_lim
                        if (
                            bucket["max_ve_beta_1_0_sensitivity_kn"] is None
                            or ve_b10 > bucket["max_ve_beta_1_0_sensitivity_kn"]
                        ):
                            bucket["max_ve_beta_1_0_sensitivity_kn"] = ve_b10
            ratio = _to_float(cap_s.get("max_ve_over_vr"))
            if ratio is None:
                ratio = _to_float(sec.get("shear_upper_ratio"))
            if ratio is not None and (bucket["max_ve_over_vr"] is None or ratio > bucket["max_ve_over_vr"]):
                bucket["max_ve_over_vr"] = ratio
            ax_r = _to_float(sec.get("axial_ratio"))
            if ax_r is not None and (bucket["max_axial_ratio"] is None or ax_r > bucket["max_axial_ratio"]):
                bucket["max_axial_ratio"] = ax_r
        for grav in pier_obj.get("gravity_rows", ()) or ():
            if not isinstance(grav, Mapping):
                continue
            story = str(grav.get("story") or "").strip()
            if not story:
                continue
            sk = _norm_story(story)
            bucket = envelopes.setdefault((pk, sk), {
                "pier": pier_name,
                "story": story,
                "max_ve_kn": None,
                "max_ve_beta_1_0_sensitivity_kn": None,
                "max_vd_kn": None,
                "max_ve_over_vr": None,
                "vr_kn": vr_kn,
                "rho_web_horizontal": rho_h,
                "max_axial_ratio": None,
                "max_gravity_compression_kn": None,
                "beta_v_values": set(),
            })
            comp = _to_float(grav.get("compression_kn"))
            if comp is not None and (
                bucket["max_gravity_compression_kn"] is None
                or comp > bucket["max_gravity_compression_kn"]
            ):
                bucket["max_gravity_compression_kn"] = comp
    return envelopes


def _compare_metric(
    yeni_val: float | None,
    oracle_val: float | None,
) -> float | None:
    if yeni_val is None or oracle_val is None or abs(oracle_val) <= 1e-9:
        return None
    return abs(yeni_val - oracle_val) / abs(oracle_val)


def reconcile_wall_sections_with_oracle(
    wall_sections: Mapping[str, Any],
    *,
    shear_oracle_rows: Sequence[Mapping[str, Any]] = (),
    axial_oracle_rows: Sequence[Mapping[str, Any]] = (),
    rel_tol: float = 0.05,
    steel_rel_tol: float = 0.02,
) -> dict[str, Any]:
    """Reconcile YENI ``wall_sections`` envelopes with independent oracle rows."""
    envelopes = _collect_yeni_pier_story_envelopes(wall_sections)
    if not shear_oracle_rows and not axial_oracle_rows:
        return {
            "schema": SCHEMA,
            "status": "SATISFIED_ORACLE_PENDING",
            "rel_tol": rel_tol,
            "yeni_pier_story_count": len(envelopes),
            "shear": {"oracle_row_count": 0, "matched_count": 0, "steel_mismatch_count": 0, "steel_mismatches": [], "beta_v_comparison": []},
            "axial": {"oracle_row_count": 0, "matched_count": 0},
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    shear_ve_diffs: list[float] = []
    shear_vd_diffs: list[float] = []
    shear_vr_diffs: list[float] = []
    shear_discrepancies: list[dict[str, Any]] = []
    steel_mismatches: list[dict[str, Any]] = []
    beta_v_comparison: list[dict[str, Any]] = []
    shear_matched = 0
    for row in shear_oracle_rows:
        key = (row.get("pier_key") or _norm_key(row.get("pier")), row.get("story_key") or _norm_story(row.get("story")))
        env = envelopes.get(key)
        if env is None:
            continue
        shear_matched += 1
        oracle_ve = _to_float(row.get("ve_kn"))
        oracle_vr = _to_float(row.get("vr_rebar_kn"))
        oracle_rho_h = _to_float(row.get("rho_h"))
        d_ve = _compare_metric(env.get("max_ve_kn"), oracle_ve)
        d_vd = _compare_metric(env.get("max_vd_kn"), _to_float(row.get("vd_kn")))
        d_vr = _compare_metric(env.get("vr_kn"), oracle_vr)
        d_rho = _compare_metric(env.get("rho_web_horizontal"), oracle_rho_h)
        if d_ve is not None:
            shear_ve_diffs.append(d_ve)
        if d_vd is not None:
            shear_vd_diffs.append(d_vd)
        if d_vr is not None:
            shear_vr_diffs.append(d_vr)
        if (d_rho is not None and d_rho > steel_rel_tol) or (d_vr is not None and d_vr > rel_tol):
            steel_mismatches.append({
                "code": "ORACLE_STEEL_MISMATCH",
                "pier": env["pier"],
                "story": env["story"],
                "yeni_vr_kn": env.get("vr_kn"),
                "oracle_vr_kn": oracle_vr,
                "rel_diff_vr": d_vr,
                "yeni_rho_h": env.get("rho_web_horizontal"),
                "oracle_rho_h": oracle_rho_h,
                "rel_diff_rho_h": d_rho,
            })
        beta_v_comparison.append({
            "pier": env["pier"],
            "story": env["story"],
            "yeni_ve_beta_1_5_kn": env.get("max_ve_kn"),
            "yeni_ve_beta_1_0_sensitivity_kn": env.get("max_ve_beta_1_0_sensitivity_kn"),
            "oracle_ve_kn": oracle_ve,
            "oracle_beta_v": _to_float(row.get("beta_v")),
            "rel_diff_beta_1_5": d_ve,
            "rel_diff_beta_1_0": _compare_metric(env.get("max_ve_beta_1_0_sensitivity_kn"), oracle_ve),
        })
        if d_ve is not None and d_ve > rel_tol:
            shear_discrepancies.append({
                "pier": env["pier"],
                "story": env["story"],
                "yeni_ve_kn": env.get("max_ve_kn"),
                "oracle_ve_kn": oracle_ve,
                "rel_diff_ve": d_ve,
                "yeni_vd_kn": env.get("max_vd_kn"),
                "oracle_vd_kn": _to_float(row.get("vd_kn")),
                "yeni_beta_v": sorted(env["beta_v_values"]),
                "oracle_beta_v": _to_float(row.get("beta_v")),
            })
    shear_discrepancies.sort(key=lambda x: x["rel_diff_ve"], reverse=True)

    axial_p_diffs: list[float] = []
    axial_discrepancies: list[dict[str, Any]] = []
    axial_matched = 0
    for row in axial_oracle_rows:
        key = (row.get("pier_key") or _norm_key(row.get("pier")), row.get("story_key") or _norm_story(row.get("story")))
        env = envelopes.get(key)
        if env is None:
            continue
        axial_matched += 1
        d_p = _compare_metric(env.get("max_gravity_compression_kn"), _to_float(row.get("axial_kn")))
        if d_p is not None:
            axial_p_diffs.append(d_p)
            if d_p > rel_tol:
                axial_discrepancies.append({
                    "pier": env["pier"],
                    "story": env["story"],
                    "yeni_compression_kn": env.get("max_gravity_compression_kn"),
                    "oracle_axial_kn": _to_float(row.get("axial_kn")),
                    "rel_diff_axial": d_p,
                })
    axial_discrepancies.sort(key=lambda x: x["rel_diff_axial"], reverse=True)

    def _stats(vals: list[float]) -> dict[str, Any]:
        if not vals:
            return {"count": 0, "max_rel_diff": None, "median_rel_diff": None, "within_tol_count": 0}
        return {
            "count": len(vals),
            "max_rel_diff": max(vals),
            "median_rel_diff": statistics.median(vals),
            "within_tol_count": sum(1 for v in vals if v <= rel_tol),
        }

    total_matched = shear_matched + axial_matched
    any_disc = bool(shear_discrepancies or axial_discrepancies)
    if total_matched == 0:
        status = "SATISFIED_ORACLE_PENDING"
    elif steel_mismatches:
        status = "ORACLE_STEEL_MISMATCH"
    elif any_disc:
        status = "ORACLE_DISCREPANCY_DOCUMENTED"
    else:
        status = "SATISFIED_ORACLE_VERIFIED"

    return {
        "schema": SCHEMA,
        "status": status,
        "rel_tol": rel_tol,
        "yeni_pier_story_count": len(envelopes),
        "shear": {
            "oracle_row_count": len(shear_oracle_rows),
            "matched_count": shear_matched,
            "ve_diff_stats": _stats(shear_ve_diffs),
            "vd_diff_stats": _stats(shear_vd_diffs),
            "vr_diff_stats": _stats(shear_vr_diffs),
            "steel_mismatch_count": len(steel_mismatches),
            "steel_mismatches": steel_mismatches[:10],
            "beta_v_comparison": beta_v_comparison[:20],
            "discrepancy_count": len(shear_discrepancies),
            "top_discrepancies": shear_discrepancies[:5],
        },
        "axial": {
            "oracle_row_count": len(axial_oracle_rows),
            "matched_count": axial_matched,
            "gravity_p_diff_stats": _stats(axial_p_diffs),
            "discrepancy_count": len(axial_discrepancies),
            "top_discrepancies": axial_discrepancies[:5],
        },
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
