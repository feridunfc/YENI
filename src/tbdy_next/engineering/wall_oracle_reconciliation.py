"""Stdlib-only independent wall shear and axial oracle reconciliation.

Reads tabular Excel (``.xlsx``) exports without third-party dependencies
(``zipfile`` + ``xml.etree.ElementTree``) and reconciles YENI ``wall_sections``
results against independent calculations. Never promotes ``formal_compliance``
or ``engineering_release``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

SCHEMA = "tbdy.next.wall-oracle-reconciliation.v1"
SAME_BASIS_SCHEMA = "tbdy.next.wall-same-basis-oracle.v1"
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


def _extract_shear_sheet_basis(rows: Sequence[Mapping[str, str]], hdr_idx: int) -> dict[str, Any]:
    """Read optional sheet-level void/coupling and beta_v basis flags above the header row."""
    coupled: bool | None = None
    d_cap_factor: float | None = None
    sheet_beta_v: float | None = None
    pre_rows = rows[:hdr_idx]
    for r_i, row in enumerate(pre_rows):
        for col, txt in row.items():
            val = str(txt or "").strip().casefold()
            if not val:
                continue
            if coupled is None and ("boşluksuz" in val or "bosluksuz" in val):
                coupled = False
                d_cap_factor = 1.2
            elif coupled is None and ("boşluklu" in val or "bosluklu" in val):
                coupled = True
                d_cap_factor = 1.4
            if sheet_beta_v is None and ("tamamı perdelerde" in val or "tamami perdelerde" in val or "βv" in val):
                if r_i + 1 < len(pre_rows):
                    ans = str(pre_rows[r_i + 1].get(col) or "").strip().casefold()
                    if ans == "evet":
                        sheet_beta_v = 1.0
                    elif ans in ("hayır", "hayir"):
                        sheet_beta_v = 1.5
    return {
        "coupled": coupled,
        "d_cap_factor": d_cap_factor,
        "sheet_beta_v": sheet_beta_v,
    }


def parse_etex_wall_shear_xlsx(
    path: str | Path,
    *,
    force_to_kn: float = TONF_TO_KN,
) -> list[dict[str, Any]]:
    """Parse external wall shear control workbook rows into normalized kN dicts."""
    raw_rows = read_xlsx_sheet_rows(path, sheet_index=0)
    hdr_idx = _find_header_index(raw_rows, ("kat", "perde", "ve"))
    sheet_basis = _extract_shear_sheet_basis(raw_rows, hdr_idx)
    hdr = raw_rows[hdr_idx]
    c_story = _col_for_header(hdr, "kat", exact=True) or "B"
    c_pier = _col_for_header(hdr, "perde", exact=True) or "C"
    c_vd = _col_for_header(hdr, "vd", exact=True) or "H"
    c_beta = _col_for_header(hdr, "βv", "betav") or "J"
    c_ve = _col_for_header(hdr, "ve", exact=True) or "O"
    c_vr_sec = _col_for_header(hdr, "vr (kesit)") or "P"
    c_vr_rebar = _col_for_header(hdr, "vr (vc + vw)") or "Z"
    c_util = _col_for_header(hdr, "ve/vr (donatı)", "ve/vr (donati)") or "AA"
    c_mp_md = _col_for_header(hdr, "mp/md", "mp / md")
    c_hw_lw = _col_for_header(hdr, "hw/lw", "hw / lw")
    c_hw = _col_for_header(hdr, "yükseklik", "yukseklik", "hw")
    c_bw = _col_for_header(hdr, "kalınlık", "kalinlik", "bw")
    c_lw = _col_for_header(hdr, "boy", "lw")
    c_legs = _col_for_header(hdr, "kol", exact=True)
    c_dia = _col_for_header(hdr, "çap", "cap", exact=True)
    c_spc = _col_for_header(hdr, "aralık", "aralik", exact=True)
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
        beta_v = _to_float(row.get(c_beta))
        if beta_v is None:
            beta_v = sheet_basis["sheet_beta_v"]
        bw_m = _to_float(row.get(c_bw)) if c_bw else None
        lw_m = _to_float(row.get(c_lw)) if c_lw else None
        hw_m = _to_float(row.get(c_hw)) if c_hw else None
        legs = _to_float(row.get(c_legs)) if c_legs else None
        dia_mm = _to_float(row.get(c_dia)) if c_dia else None
        spc_raw = _to_float(row.get(c_spc)) if c_spc else None
        rho_h: float | None = None
        rebar_spec: str | None = None
        if (
            legs is not None and legs > 0
            and dia_mm is not None and dia_mm > 0
            and spc_raw is not None and spc_raw > 0
            and bw_m is not None and bw_m > 0
        ):
            spc_mm = spc_raw * 10.0 if spc_raw <= 50.0 else spc_raw
            bw_mm = bw_m * 1000.0 if bw_m < 10.0 else bw_m
            rho_h = (legs * math.pi * (dia_mm ** 2) / 4.0) / (bw_mm * spc_mm)
            rebar_spec = f"{int(round(legs))}xD{int(round(dia_mm))}/{int(round(spc_mm))}"
        out.append({
            "story": story,
            "story_key": _norm_story(story),
            "pier": pier,
            "pier_key": _norm_key(pier),
            "vd_kn": vd_raw * force_to_kn if vd_raw is not None else None,
            "beta_v": beta_v,
            "ve_kn": ve_raw * force_to_kn if ve_raw is not None else None,
            "vr_section_kn": vr_sec_raw * force_to_kn if vr_sec_raw is not None else None,
            "vr_rebar_kn": vr_rebar_raw * force_to_kn if vr_rebar_raw is not None else None,
            "ve_over_vr_rebar": _to_float(row.get(c_util)),
            "mp_over_md": _to_float(row.get(c_mp_md)) if c_mp_md else None,
            "hw_over_lw": _to_float(row.get(c_hw_lw)) if c_hw_lw else None,
            "bw_m": bw_m,
            "lw_m": lw_m,
            "hw_m": hw_m,
            "coupled": sheet_basis["coupled"],
            "d_cap_factor": sheet_basis["d_cap_factor"],
            "rho_h": rho_h,
            "rebar_spec": rebar_spec,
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
        pier_d_values: dict[str, float] = {}
        for sh_row in pier_obj.get("seismic_shear", ()) or ():
            if isinstance(sh_row, Mapping):
                sk_sh = _norm_story(sh_row.get("story"))
                d_sh = _to_float(sh_row.get("d"))
                if d_sh is not None and d_sh > 0:
                    pier_d_values[sk_sh] = d_sh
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
                "moment_ratios": [],
                "max_moment_ratio": None,
                "hw_over_lw": None,
                "ve_limit_kn": None,
                "governing_branches": set(),
                "d_overstrength": pier_d_values.get(sk),
            })
            ve = _to_float(sec.get("ve_upper_kn"))
            if ve is not None and (bucket["max_ve_kn"] is None or ve > bucket["max_ve_kn"]):
                bucket["max_ve_kn"] = ve
            cap_s = sec.get("capacity_shear") if isinstance(sec.get("capacity_shear"), Mapping) else {}
            vd = _to_float(cap_s.get("vd_raw_kn"))
            if vd is not None and (bucket["max_vd_kn"] is None or abs(vd) > bucket["max_vd_kn"]):
                bucket["max_vd_kn"] = abs(vd)
            mr = _to_float(cap_s.get("moment_ratio"))
            if mr is None:
                mp_v = _to_float(cap_s.get("mp_t"))
                md_v = _to_float(cap_s.get("md_t"))
                if mp_v is not None and md_v is not None and mp_v > 0 and md_v > 0:
                    mr = mp_v / md_v
            if mr is not None and mr > 0:
                bucket["moment_ratios"].append(mr)
                if bucket["max_moment_ratio"] is None or mr > bucket["max_moment_ratio"]:
                    bucket["max_moment_ratio"] = mr
            hw_lw = _to_float(cap_s.get("hw_over_lw"))
            if hw_lw is not None and hw_lw > 0 and bucket["hw_over_lw"] is None:
                bucket["hw_over_lw"] = hw_lw
            ve_lim_v = _to_float(cap_s.get("ve_limit"))
            if ve_lim_v is not None and (bucket["ve_limit_kn"] is None or ve_lim_v > bucket["ve_limit_kn"]):
                bucket["ve_limit_kn"] = ve_lim_v
            gb = str(cap_s.get("governing_branch") or "").strip()
            if gb:
                bucket["governing_branches"].add(gb)
            d_cap_ov = _to_float(cap_s.get("d_overstrength"))
            if d_cap_ov is not None and d_cap_ov > 0:
                bucket["d_overstrength"] = d_cap_ov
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
                "moment_ratios": [],
                "max_moment_ratio": None,
                "hw_over_lw": None,
                "ve_limit_kn": None,
                "governing_branches": set(),
                "d_overstrength": pier_d_values.get(sk),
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


def _digest_oracle_payload(record: Mapping[str, Any]) -> str:
    canonical = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _compute_same_basis_ve_kn(
    *,
    vd_kn: float | None,
    beta_v: float | None,
    mp_over_md: float | None,
    hw_over_lw: float | None,
    d_cap_factor: float | None,
    d_overstrength: float | None,
) -> tuple[float | None, str | None]:
    """Compute TBDY 2018 §7.6.6.3 design shear on an explicitly specified basis."""
    if vd_kn is None or vd_kn < 0:
        return None, None
    if hw_over_lw is not None and hw_over_lw <= 2.0:
        return vd_kn, "SQUAT_WALL_VE_EQUALS_VD"
    if beta_v is None or mp_over_md is None or mp_over_md <= 0:
        return None, None
    ve_eq = max(vd_kn, beta_v * mp_over_md * vd_kn)
    if d_cap_factor is not None and d_overstrength is not None and d_cap_factor > 0 and d_overstrength > 0:
        ve_cap = d_cap_factor * d_overstrength * vd_kn
        if ve_cap < ve_eq:
            return max(vd_kn, ve_cap), "ALTERNATIVE_D_LIMIT"
    return ve_eq, "PRIMARY_EQ_7_16"


def _diff_stats(vals: list[float], rel_tol: float) -> dict[str, Any]:
    if not vals:
        return {"count": 0, "max_rel_diff": None, "median_rel_diff": None, "within_tol_count": 0}
    return {
        "count": len(vals),
        "max_rel_diff": max(vals),
        "median_rel_diff": statistics.median(vals),
        "within_tol_count": sum(1 for v in vals if v <= rel_tol),
    }


def reconcile_wall_same_basis_oracle(
    wall_sections: Mapping[str, Any],
    *,
    shear_oracle_rows: Sequence[Mapping[str, Any]] = (),
    axial_oracle_rows: Sequence[Mapping[str, Any]] = (),
    d_overstrength: float | None = None,
    coupled: bool | None = None,
    rel_tol: float = 0.05,
    steel_rel_tol: float = 0.02,
    basis_rel_tol: float = 0.02,
) -> dict[str, Any]:
    """Compare wall shear/axial results on an explicit ``(rho_h, beta_v, Mp/Md, 1.2D/1.4D)`` basis.

    Never equalizes steel or basis parameters to force ``ORACLE_VERIFIED``: any mismatch
    in ``rho_h``/``Vr``, ``beta_v``, ``Mp/Md``, ``1.2D/1.4D`` cap factor, or ``D`` emits
    ``ORACLE_INPUT_MISMATCH``. Never promotes ``formal_compliance`` or ``engineering_release``.
    """
    envelopes = _collect_yeni_pier_story_envelopes(wall_sections)
    yeni_d_cap = (1.4 if coupled else 1.2) if coupled is not None else None
    if not shear_oracle_rows and not axial_oracle_rows:
        record: dict[str, Any] = {
            "schema": SAME_BASIS_SCHEMA,
            "status": "SATISFIED_ORACLE_PENDING",
            "rel_tol": rel_tol,
            "steel_rel_tol": steel_rel_tol,
            "basis_rel_tol": basis_rel_tol,
            "yeni_pier_story_count": len(envelopes),
            "basis_parity": {
                "input_mismatch_count": 0,
                "reason_counts": {},
                "steel_equalization_applied": False,
            },
            "shear": {
                "oracle_row_count": 0,
                "matched_count": 0,
                "ve_diff_stats": _diff_stats([], rel_tol),
                "same_basis_ve_diff_stats": _diff_stats([], rel_tol),
                "vd_diff_stats": _diff_stats([], rel_tol),
                "vr_diff_stats": _diff_stats([], rel_tol),
                "steel_mismatch_count": 0,
                "input_mismatch_count": 0,
                "discrepancy_count": 0,
                "steel_mismatches": [],
                "input_mismatches": [],
                "beta_v_comparison": [],
                "top_discrepancies": [],
            },
            "axial": {
                "oracle_row_count": 0,
                "matched_count": 0,
                "gravity_p_diff_stats": _diff_stats([], rel_tol),
                "discrepancy_count": 0,
                "top_discrepancies": [],
            },
            "silent_pass_forbidden": True,
            "steel_equalization_applied": False,
            "gap_015_status": "PARTIAL",
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }
        return {**record, "result_sha256": _digest_oracle_payload(record)}

    shear_ve_diffs: list[float] = []
    same_basis_ve_diffs: list[float] = []
    shear_vd_diffs: list[float] = []
    shear_vr_diffs: list[float] = []
    shear_discrepancies: list[dict[str, Any]] = []
    steel_mismatches: list[dict[str, Any]] = []
    input_mismatches: list[dict[str, Any]] = []
    reason_counts: dict[str, int] = {}
    beta_v_comparison: list[dict[str, Any]] = []
    shear_matched = 0

    for row in shear_oracle_rows:
        key = (
            row.get("pier_key") or _norm_key(row.get("pier")),
            row.get("story_key") or _norm_story(row.get("story")),
        )
        env = envelopes.get(key)
        if env is None:
            continue
        shear_matched += 1
        oracle_ve = _to_float(row.get("ve_kn"))
        oracle_vd = _to_float(row.get("vd_kn"))
        oracle_vr = _to_float(row.get("vr_rebar_kn"))
        oracle_rho_h = _to_float(row.get("rho_h"))
        oracle_beta_v = _to_float(row.get("beta_v"))
        oracle_mp_md = _to_float(row.get("mp_over_md"))
        oracle_hw_lw = _to_float(row.get("hw_over_lw"))
        oracle_d_cap = _to_float(row.get("d_cap_factor"))
        if oracle_d_cap is None:
            if row.get("coupled") is True:
                oracle_d_cap = 1.4
            elif row.get("coupled") is False:
                oracle_d_cap = 1.2
        oracle_d_ov = _to_float(row.get("d_overstrength"))
        yeni_beta_vals = sorted(env["beta_v_values"])
        yeni_mp_md = env.get("max_moment_ratio")
        yeni_hw_lw = env.get("hw_over_lw")
        yeni_d_eff = d_overstrength if d_overstrength is not None else env.get("d_overstrength")

        d_ve = _compare_metric(env.get("max_ve_kn"), oracle_ve)
        d_vd = _compare_metric(env.get("max_vd_kn"), oracle_vd)
        d_vr = _compare_metric(env.get("vr_kn"), oracle_vr)
        d_rho = _compare_metric(env.get("rho_web_horizontal"), oracle_rho_h)
        if d_ve is not None:
            shear_ve_diffs.append(d_ve)
        if d_vd is not None:
            shear_vd_diffs.append(d_vd)
        if d_vr is not None:
            shear_vr_diffs.append(d_vr)

        row_reasons: list[str] = []
        if (d_rho is not None and d_rho > steel_rel_tol) or (d_vr is not None and d_vr > rel_tol):
            row_reasons.append("STEEL_RHO_H_OR_VR_MISMATCH")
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
                "oracle_rebar_spec": row.get("rebar_spec"),
            })
        if (
            yeni_beta_vals
            and oracle_beta_v is not None
            and all(not math.isclose(bv, oracle_beta_v, abs_tol=1e-6) for bv in yeni_beta_vals)
        ):
            row_reasons.append("BETA_V_MISMATCH")
        if (
            yeni_mp_md is not None and yeni_mp_md > 0
            and oracle_mp_md is not None and oracle_mp_md > 0
        ):
            d_mp_md = _compare_metric(yeni_mp_md, oracle_mp_md)
            if d_mp_md is not None and d_mp_md > basis_rel_tol:
                row_reasons.append("MP_OVER_MD_MISMATCH")
        if (
            yeni_d_cap is not None
            and oracle_d_cap is not None
            and not math.isclose(yeni_d_cap, oracle_d_cap, abs_tol=1e-6)
        ):
            row_reasons.append("D_CAP_FACTOR_MISMATCH")
        if (
            oracle_d_ov is not None
            and yeni_d_eff is not None
            and abs(yeni_d_eff - oracle_d_ov) > 1e-6
        ):
            row_reasons.append("D_OVERSTRENGTH_MISMATCH")

        if row_reasons:
            for code in row_reasons:
                reason_counts[code] = reason_counts.get(code, 0) + 1
            input_mismatches.append({
                "code": "ORACLE_INPUT_MISMATCH",
                "pier": env["pier"],
                "story": env["story"],
                "reasons": row_reasons,
                "yeni_beta_v": yeni_beta_vals,
                "oracle_beta_v": oracle_beta_v,
                "yeni_mp_over_md": yeni_mp_md,
                "oracle_mp_over_md": oracle_mp_md,
                "yeni_d_cap_factor": yeni_d_cap,
                "oracle_d_cap_factor": oracle_d_cap,
                "yeni_rho_h": env.get("rho_web_horizontal"),
                "oracle_rho_h": oracle_rho_h,
                "yeni_vr_kn": env.get("vr_kn"),
                "oracle_vr_kn": oracle_vr,
            })

        # Diagnostic same-basis Ve telemetry ONLY; never clears ORACLE_INPUT_MISMATCH.
        sb_vd = oracle_vd if oracle_vd is not None else env.get("max_vd_kn")
        sb_beta = oracle_beta_v if oracle_beta_v is not None else (yeni_beta_vals[0] if yeni_beta_vals else None)
        sb_mp_md = oracle_mp_md if oracle_mp_md is not None else yeni_mp_md
        sb_hw_lw = oracle_hw_lw if oracle_hw_lw is not None else yeni_hw_lw
        sb_d_cap = oracle_d_cap if oracle_d_cap is not None else yeni_d_cap
        sb_d_ov = oracle_d_ov if oracle_d_ov is not None else yeni_d_eff
        ve_sb, sb_branch = _compute_same_basis_ve_kn(
            vd_kn=sb_vd,
            beta_v=sb_beta,
            mp_over_md=sb_mp_md,
            hw_over_lw=sb_hw_lw,
            d_cap_factor=sb_d_cap,
            d_overstrength=sb_d_ov,
        )
        d_ve_sb = _compare_metric(ve_sb, oracle_ve)
        if d_ve_sb is not None:
            same_basis_ve_diffs.append(d_ve_sb)

        beta_v_comparison.append({
            "pier": env["pier"],
            "story": env["story"],
            "yeni_ve_beta_1_5_kn": env.get("max_ve_kn"),
            "yeni_ve_beta_1_0_sensitivity_kn": env.get("max_ve_beta_1_0_sensitivity_kn"),
            "same_basis_ve_kn": ve_sb,
            "same_basis_branch": sb_branch,
            "oracle_ve_kn": oracle_ve,
            "oracle_beta_v": oracle_beta_v,
            "rel_diff_beta_1_5": d_ve,
            "rel_diff_beta_1_0": _compare_metric(env.get("max_ve_beta_1_0_sensitivity_kn"), oracle_ve),
            "rel_diff_same_basis": d_ve_sb,
        })
        if d_ve is not None and d_ve > rel_tol:
            shear_discrepancies.append({
                "pier": env["pier"],
                "story": env["story"],
                "yeni_ve_kn": env.get("max_ve_kn"),
                "oracle_ve_kn": oracle_ve,
                "rel_diff_ve": d_ve,
                "same_basis_ve_kn": ve_sb,
                "rel_diff_same_basis": d_ve_sb,
                "yeni_vd_kn": env.get("max_vd_kn"),
                "oracle_vd_kn": oracle_vd,
                "yeni_beta_v": yeni_beta_vals,
                "oracle_beta_v": oracle_beta_v,
            })
    shear_discrepancies.sort(key=lambda x: x["rel_diff_ve"], reverse=True)

    axial_p_diffs: list[float] = []
    axial_discrepancies: list[dict[str, Any]] = []
    axial_matched = 0
    for row in axial_oracle_rows:
        key = (
            row.get("pier_key") or _norm_key(row.get("pier")),
            row.get("story_key") or _norm_story(row.get("story")),
        )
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

    total_matched = shear_matched + axial_matched
    any_disc = bool(shear_discrepancies or axial_discrepancies)
    if total_matched == 0:
        status = "SATISFIED_ORACLE_PENDING"
    elif input_mismatches or steel_mismatches:
        status = "ORACLE_INPUT_MISMATCH"
    elif any_disc:
        status = "ORACLE_DISCREPANCY_DOCUMENTED"
    else:
        status = "ORACLE_VERIFIED"

    record = {
        "schema": SAME_BASIS_SCHEMA,
        "status": status,
        "rel_tol": rel_tol,
        "steel_rel_tol": steel_rel_tol,
        "basis_rel_tol": basis_rel_tol,
        "yeni_pier_story_count": len(envelopes),
        "basis_parity": {
            "input_mismatch_count": len(input_mismatches),
            "reason_counts": dict(sorted(reason_counts.items())),
            "steel_equalization_applied": False,
        },
        "shear": {
            "oracle_row_count": len(shear_oracle_rows),
            "matched_count": shear_matched,
            "ve_diff_stats": _diff_stats(shear_ve_diffs, rel_tol),
            "same_basis_ve_diff_stats": _diff_stats(same_basis_ve_diffs, rel_tol),
            "vd_diff_stats": _diff_stats(shear_vd_diffs, rel_tol),
            "vr_diff_stats": _diff_stats(shear_vr_diffs, rel_tol),
            "steel_mismatch_count": len(steel_mismatches),
            "input_mismatch_count": len(input_mismatches),
            "discrepancy_count": len(shear_discrepancies),
            "steel_mismatches": steel_mismatches[:10],
            "input_mismatches": input_mismatches[:10],
            "beta_v_comparison": beta_v_comparison[:20],
            "top_discrepancies": shear_discrepancies[:5],
        },
        "axial": {
            "oracle_row_count": len(axial_oracle_rows),
            "matched_count": axial_matched,
            "gravity_p_diff_stats": _diff_stats(axial_p_diffs, rel_tol),
            "discrepancy_count": len(axial_discrepancies),
            "top_discrepancies": axial_discrepancies[:5],
        },
        "silent_pass_forbidden": True,
        "steel_equalization_applied": False,
        "gap_015_status": "PARTIAL",
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**record, "result_sha256": _digest_oracle_payload(record)}
