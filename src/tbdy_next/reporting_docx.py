"""Pure Word projection of sealed engineer-summary results (S8 v1).

Single-owner discipline: this module performs NO structural calculation. Every
filled value comes verbatim (or via exact unit label m->mm) from the sealed
summary payload; unmapped tokens stay visibly unfilled and are counted in the
fill report. Table matching uses header/row labels rather than fragile table
indices. Requires the optional ``docx-report`` dependency group (python-docx).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from pathlib import Path
import re
from typing import Any

TOKEN_RE = re.compile(r"\[[^\[\]]{1,60}\]")
SCHEMA = "tbdy.next.docx-projection.v1"


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _seq(value: Any) -> list[Any]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return list(value)
    return []


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _fmt(value: Any, digits: int = 3) -> str | None:
    n = _num(value)
    if n is None:
        return None
    return f"{n:.{digits}f}"


def identity_token_map(summary: Mapping[str, Any]) -> dict[str, str]:
    """Map identity tokens from the sealed model identity only."""
    model = str(summary.get("model") or "")
    base = Path(model.replace("\\", "/")).name
    stem = base.split(".")[0] if base else ""
    if not stem:
        return {}
    return {"[PROJE ADI]": stem, "[BLOK ADI]": stem}


def _meta_float(meta: Mapping[str, Any], *keys: str, min_val: float | None = None,
                max_val: float | None = None, strictly_positive: bool = False) -> float | None:
    for key in keys:
        if key not in meta:
            continue
        raw = meta[key]
        if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
            return None
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(val):
            return None
        if strictly_positive and val <= 0:
            return None
        if min_val is not None and val < min_val:
            return None
        if max_val is not None and val > max_val:
            return None
        return val
    return None


def _meta_nonneg_int(meta: Mapping[str, Any], key: str) -> int | None:
    if key not in meta:
        return None
    raw = meta[key]
    if isinstance(raw, bool) or raw is None or isinstance(raw, float):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, str):
        s = raw.strip()
        if not s or not s.isdigit():
            return None
        return int(s)
    return None


def _metadata_token_map(project_metadata: Mapping[str, Any] | None) -> dict[str, str]:
    if not isinstance(project_metadata, Mapping):
        return {}
    out: dict[str, str] = {}
    lat = _meta_float(project_metadata, "latitude", min_val=-90.0, max_val=90.0)
    if lat is not None:
        out["[LAT]"] = f"{lat:.4f}"
    lon = _meta_float(project_metadata, "longitude", min_val=-180.0, max_val=180.0)
    if lon is not None:
        out["[LON]"] = f"{lon:.4f}"
    for key, tok in (
        ("basement_stories", "[X]"),
        ("normal_stories", "[Y]"),
        ("roof_stories", "[Z]"),
    ):
        val = _meta_nonneg_int(project_metadata, key)
        if val is not None:
            out[tok] = str(val)
    bearing = _meta_float(project_metadata, "soil_bearing_t_m2", "soil_bearing", strictly_positive=True)
    if bearing is not None:
        out["[28.0]"] = f"{bearing:.1f}"
    subgrade = _meta_float(project_metadata, "subgrade_modulus_t_m3", "subgrade_modulus", strictly_positive=True)
    if subgrade is not None:
        out["[2000]"] = f"{subgrade:.0f}" if subgrade.is_integer() else f"{subgrade:.1f}"
    return out


def token_map(summary: Mapping[str, Any], *, project_metadata: Mapping[str, Any] | None = None) -> dict[str, str]:
    """Map identity, top-level sealed scalars, and explicit user metadata (no fabrication)."""
    mapping = identity_token_map(summary)
    if mapping:
        run_id = summary.get("run_id")
        if isinstance(run_id, str) and run_id.strip():
            mapping["[PROJE NO]"] = run_id.strip()
        sm = _m(summary.get("seismic_and_modal"))
        for param in _seq(sm.get("seismic_params")):
            if isinstance(param, Mapping) and param.get("key") == "HN":
                hn_txt = _fmt(param.get("value"), 2)
                if hn_txt is not None:
                    mapping["[X.XX]"] = hn_txt
                    break
    mapping.update(_metadata_token_map(project_metadata))
    return mapping


def _set_cell_text(cell: Any, text: str) -> None:
    """Replace cell text preserving the first paragraph's first run formatting."""
    if not cell.paragraphs:
        cell.text = text
        return
    para = cell.paragraphs[0]
    if para.runs:
        for i, run in enumerate(para.runs):
            run.text = text if i == 0 else ""
    else:
        para.text = text
    for extra in cell.paragraphs[1:]:
        for run in extra.runs:
            run.text = ""


def _iter_paragraphs(document: Any):
    yield from document.paragraphs
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def _table_row_labels(table: Any) -> list[str]:
    return [row.cells[0].text.strip() if row.cells else "" for row in table.rows]


def _extract_dynamic_values(summary: Mapping[str, Any]) -> dict[str, str]:
    vals: dict[str, str] = {}
    gb = _m(summary.get("global_behavior"))
    sm = _m(summary.get("seismic_and_modal"))
    # Base shear Vt (kN): bottom/max modal storey shear.
    shears = _seq(_m(gb.get("storey_shears")).get("rows"))
    vx_vals = [n for r in shears if isinstance(r, Mapping) and (n := _num(r.get("v_modal_x_kn"))) is not None]
    vy_vals = [n for r in shears if isinstance(r, Mapping) and (n := _num(r.get("v_modal_y_kn"))) is not None]
    if vx_vals:
        vals["vt_x"] = f"{max(vx_vals):.2f}"
    if vy_vals:
        vals["vt_y"] = f"{max(vy_vals):.2f}"
    # Dominant periods T (s) from period_table rows when populated; fallback to dominant_modal_periods (Mode B).
    pt = _m(_m(gb.get("drifts_periods_diaphragm")).get("period_table"))
    for row in _seq(pt.get("rows")):
        r = _seq(row)
        if len(r) >= 4:
            axis = str(r[0]).strip().upper()
            t_txt = _fmt(r[3], 3)
            if axis in ("X", "Y") and t_txt is not None:
                vals[f"t_{axis.lower()}"] = t_txt
    dom_periods = _m(sm.get("dominant_modal_periods"))
    for axis in ("x", "y"):
        if f"t_{axis}" not in vals:
            entry = _m(dom_periods.get(axis))
            t_txt = _fmt(entry.get("period_s"), 3)
            if t_txt is not None:
                vals[f"t_{axis}"] = t_txt
    # Modal participation ratios (%) and mode count (YM).
    modal_rows = _seq(_m(sm.get("modal")).get("rows"))
    if modal_rows:
        last = _seq(modal_rows[-1])
        if len(last) >= 5:
            if (ux := _fmt(last[3], 2)) is not None:
                vals["sum_ux"] = ux
            if (uy := _fmt(last[4], 2)) is not None:
                vals["sum_uy"] = uy
        if last and str(last[0]).strip():
            vals["modes_used"] = str(last[0]).strip()
    if "modes_used" not in vals:
        note = str(gb.get("modal_note") or "")
        m = re.search(r"Required mode count\s*=\s*(\d+)", note)
        if m:
            vals["modes_used"] = m.group(1)
    return vals


def _fill_dynamic_table(table: Any, summary: Mapping[str, Any]) -> int:
    vals = _extract_dynamic_values(summary)
    filled = 0
    for row in table.rows[1:]:
        if len(row.cells) < 3:
            continue
        label = row.cells[0].text.strip()
        if "Toplam Deprem Yükü (Vt)" in label:
            if "vt_x" in vals:
                _set_cell_text(row.cells[1], vals["vt_x"]); filled += 1
            if "vt_y" in vals:
                _set_cell_text(row.cells[2], vals["vt_y"]); filled += 1
        elif "Hakim Titreşim Periyodu (T)" in label:
            if "t_x" in vals:
                _set_cell_text(row.cells[1], vals["t_x"]); filled += 1
            if "t_y" in vals:
                _set_cell_text(row.cells[2], vals["t_y"]); filled += 1
        elif "Toplam Mod Katılım Oranı" in label:
            if "sum_ux" in vals:
                _set_cell_text(row.cells[1], vals["sum_ux"]); filled += 1
            if "sum_uy" in vals:
                _set_cell_text(row.cells[2], vals["sum_uy"]); filled += 1
        elif "Kullanılan Mod Sayısı (YM)" in label:
            if "modes_used" in vals:
                _set_cell_text(row.cells[1], vals["modes_used"]); filled += 1
                _set_cell_text(row.cells[2], vals["modes_used"]); filled += 1
    return filled


def _fill_beta_table(table: Any, summary: Mapping[str, Any]) -> int:
    scaling = _m(_m(summary.get("global_behavior")).get("modal_base_shear_scaling"))
    by_axis: dict[str, Mapping[str, Any]] = {}
    for entry in _seq(scaling.get("directions")):
        if isinstance(entry, Mapping):
            ax = str(entry.get("axis") or "").strip().upper()
            if ax in ("X", "Y"):
                by_axis[ax] = entry
    if not by_axis:
        return 0
    filled = 0
    for row in table.rows[1:]:
        if len(row.cells) < 5 or "β = Vt_modal / Vt_EYY" not in row.cells[0].text:
            continue
        rx = _fmt((by_axis.get("X") or {}).get("modal_to_equivalent_ratio"), 4)
        ry = _fmt((by_axis.get("Y") or {}).get("modal_to_equivalent_ratio"), 4)
        if rx is not None:
            _set_cell_text(row.cells[1], rx); filled += 1
        if ry is not None:
            _set_cell_text(row.cells[2], ry); filled += 1
        status = str(scaling.get("status") or "").strip()
        if status and (rx is not None or ry is not None):
            _set_cell_text(row.cells[4], status); filled += 1
    return filled


def _fill_irregularities_table(table: Any, summary: Mapping[str, Any]) -> int:
    irr = _m(summary.get("irregularities"))
    filled = 0
    for row in table.rows[1:]:
        if len(row.cells) < 5:
            continue
        label = row.cells[0].text.strip()
        if label.startswith("A1"):
            a1 = _m(irr.get("a1"))
            mx = _fmt(a1.get("max_eta_bi"), 3)
            obs = a1.get("observed_count")
            tot = a1.get("total_count")
            if mx is not None:
                _set_cell_text(row.cells[2], mx); filled += 1
                if obs is not None and tot is not None:
                    st = f"A1 Var ({obs}/{tot})" if int(obs) > 0 else f"A1 Yok (0/{tot})"
                    _set_cell_text(row.cells[4], st); filled += 1
        elif label.startswith("B1"):
            b1 = _m(irr.get("b1"))
            mn = _fmt(b1.get("eta_ci_min"), 3)
            st = str(b1.get("status") or "").strip()
            if mn is not None:
                _set_cell_text(row.cells[2], mn); filled += 1
            if st:
                _set_cell_text(row.cells[4], st); filled += 1
        elif label.startswith("B2"):
            b2 = _m(irr.get("b2"))
            items = _seq(b2.get("items"))
            etas = [n for it in items if isinstance(it, Mapping) and (n := _num(it.get("eta_ki_candidate"))) is not None]
            if etas:
                _set_cell_text(row.cells[2], f"{max(etas):.3f}"); filled += 1
                exc = b2.get("threshold_exceeded_comparisons")
                ev = b2.get("evaluated_count")
                if exc is not None and ev is not None:
                    st = f"B2 İnceleme ({exc}/{ev} >2.0)" if int(exc) > 0 else f"≤ 2.0 (0/{ev})"
                    _set_cell_text(row.cells[4], st); filled += 1
    return filled


def _fill_drift_table(table: Any, summary: Mapping[str, Any]) -> int:
    dpd = _m(_m(summary.get("global_behavior")).get("drifts_periods_diaphragm"))
    rows = _seq(dpd.get("drift_rows"))
    if not rows:
        return 0
    gov: dict[str, Mapping[str, Any]] = {}
    for entry in rows:
        if not isinstance(entry, Mapping):
            continue
        ax = str(entry.get("direction") or "").strip().upper()
        val = _num(entry.get("effective_drift_ratio"))
        if ax not in ("X", "Y") or val is None:
            continue
        prev = _num(gov[ax].get("effective_drift_ratio")) if ax in gov else None
        if prev is None or val > prev:
            gov[ax] = entry
    if not gov:
        return 0
    filled = 0
    for row in table.rows[1:]:
        if len(row.cells) < 7:
            continue
        ax = row.cells[1].text.strip().upper()
        item = gov.get(ax)
        if not item:
            continue
        story = str(item.get("story") or "").strip()
        if story:
            _set_cell_text(row.cells[0], story); filled += 1
        eff_mm = _fmt(item.get("effective_drift_mm"), 2)
        if eff_mm is not None:
            _set_cell_text(row.cells[2], eff_mm); filled += 1
        else:
            red_mm = _fmt(item.get("delta_mm"), 2)
            if red_mm is not None:
                _set_cell_text(row.cells[2], f"{red_mm} (azaltılmış)"); filled += 1
        h_m = _num(item.get("height_m"))
        if h_m is not None:
            _set_cell_text(row.cells[3], f"{h_m * 1000:.0f}"); filled += 1
        eff = _fmt(item.get("effective_drift_ratio"), 6)
        if eff is not None:
            _set_cell_text(row.cells[4], eff); filled += 1
        r0008 = _num(item.get("ratio_0008"))
        if r0008 is not None:
            st = "≤ 0.008 (Kaynak)" if r0008 <= 1.0 else "> 0.008 (İnceleme)"
            _set_cell_text(row.cells[6], st); filled += 1
    return filled


def _fill_pdelta_table(table: Any, summary: Mapping[str, Any]) -> int:
    theta_block = _m(_m(summary.get("global_behavior")).get("storey_theta"))
    rows = _seq(theta_block.get("rows"))
    if not rows:
        return 0
    gov: dict[str, tuple[float, float | None, str, str]] = {}
    for entry in rows:
        r = _seq(entry)
        if len(r) < 8:
            continue
        story = str(r[0]).strip()
        case_axis = str(r[1])
        ax = case_axis.split("/")[-1].strip().upper() if "/" in case_axis else ""
        theta = _num(r[6])
        limit = _num(r[7])
        if ax not in ("X", "Y") or theta is None:
            continue
        if ax not in gov or theta > gov[ax][0]:
            gov[ax] = (theta, limit, story, str(r[6]).strip())
    if not gov:
        return 0
    filled = 0
    for row in table.rows[1:]:
        if len(row.cells) < 5:
            continue
        ax = row.cells[1].text.strip().upper()
        item = gov.get(ax)
        if not item:
            continue
        theta, limit, story, raw_theta = item
        if story:
            _set_cell_text(row.cells[0], story); filled += 1
        _set_cell_text(row.cells[2], raw_theta); filled += 1
        if limit is not None:
            _set_cell_text(row.cells[3], f"≤ {limit:.4f}")
            st = "≤ Sınır (Kaynak Sayısal)" if theta <= limit else "> Sınır (İnceleme)"
            _set_cell_text(row.cells[4], st); filled += 1
    return filled


def _append_engine_summary_section(document: Any, summary: Mapping[str, Any]) -> bool:
    pf = _m(summary.get("preflight_model_audit"))
    cols = _m(summary.get("columns"))
    beams = _m(summary.get("beams"))
    walls = _m(summary.get("walls_and_joints"))
    slabs = _m(summary.get("slabs_and_supports"))
    rows: list[tuple[str, str]] = []
    if pf:
        counts = ", ".join(f"{k}: {v}" for k, v in sorted(_m(pf.get("status_counts")).items()))
        rows.append(("Ön Denetim Profili", str(pf.get("profile_id") or "")))
        rows.append(("Ön Denetim Kararı", f"{pf.get('gate_decision')} ({counts})"))
        if pf.get("result_sha256"):
            rows.append(("Ön Denetim SHA-256", str(pf.get("result_sha256"))))
    dyn = _extract_dynamic_values(summary)
    if "t_x" in dyn or "t_y" in dyn:
        rows.append(("Hakim Modal Periyot (Tx / Ty, s)", f"{dyn.get('t_x', '—')} / {dyn.get('t_y', '—')}"))
    dpd_rows = _seq(_m(_m(summary.get("global_behavior")).get("drifts_periods_diaphragm")).get("drift_rows"))
    if dpd_rows:
        dx = [n for r in dpd_rows if isinstance(r, Mapping) and str(r.get("direction") or "").upper() == "X" and (n := _num(r.get("effective_drift_ratio"))) is not None]
        dy = [n for r in dpd_rows if isinstance(r, Mapping) and str(r.get("direction") or "").upper() == "Y" and (n := _num(r.get("effective_drift_ratio"))) is not None]
        if dx or dy:
            rows.append(("Maks. Göreli Kat Ötelemesi (X / Y)", (f"{max(dx):.6f}" if dx else "—") + " / " + (f"{max(dy):.6f}" if dy else "—")))
    theta_rows = _seq(_m(_m(summary.get("global_behavior")).get("storey_theta")).get("rows"))
    if theta_rows:
        tx = [n for r in theta_rows if len(_seq(r)) >= 7 and "/X" in str(_seq(r)[1]).upper() and (n := _num(_seq(r)[6])) is not None]
        ty = [n for r in theta_rows if len(_seq(r)) >= 7 and "/Y" in str(_seq(r)[1]).upper() and (n := _num(_seq(r)[6])) is not None]
        if tx or ty:
            rows.append(("Maks. 2. Mertebe İndeksi θII (X / Y)", (f"{max(tx):.6f}" if tx else "—") + " / " + (f"{max(ty):.6f}" if ty else "—")))
    if cols and cols.get("expected_count"):
        rows.append(("Kolon Durum Dağılımı", str(cols.get("status_counts") or {})))
    col_axial = _m(_m(cols.get("column_engineering")).get("axial"))
    if col_axial and col_axial.get("total") is not None:
        max_pct = col_axial.get("max_use_pct")
        pct_txt = f", maks. oran %{max_pct}" if max_pct is not None else ""
        rows.append(("Kolon Eksenel Özeti", f"{col_axial.get('total')} kolon, {col_axial.get('exceedances', 0)} aşım{pct_txt}"))
    if beams and beams.get("beam_count"):
        b_counts = _m(beams.get("status_counts"))
        b_suffix = f" ({dict(b_counts)})" if b_counts else ""
        rows.append(("Kiriş ULS Özeti", f"{beams.get('qualified_beam_count')}/{beams.get('beam_count')} nitelikli{b_suffix}"))
    sm_params = {}
    for entry in _seq(_m(summary.get("seismic_and_modal")).get("seismic_params")):
        if isinstance(entry, Mapping) and entry.get("key") and entry.get("value") is not None:
            sm_params[str(entry["key"])] = entry["value"]
    wanted_keys = ("BKS", "DTS", "BYS", "Rx", "Dx", "I", "SDS", "SiteClass", "HN")
    parts = [f"{k}={sm_params[k]}" for k in wanted_keys if k in sm_params]
    if parts:
        rows.append(("Sismik Profil Özeti", ", ".join(parts)))
    if walls and walls.get("wall_capacity_shear_status"):
        rows.append(("Perde Özeti", str(walls.get("wall_capacity_shear_status"))))
    if slabs and slabs.get("slab_thickness_status"):
        rows.append(("Döşeme Özeti", str(slabs.get("slab_thickness_status"))))
    phys_count = _m(summary.get("physical_scope")).get("story_count")
    if isinstance(phys_count, int) and not isinstance(phys_count, bool) and phys_count > 0:
        rows.append(("Fiziksel Kat Sayısı", str(phys_count)))
    b2 = _m(_m(summary.get("irregularities")).get("b2"))
    b2_eval = b2.get("evaluated_count")
    if isinstance(b2_eval, int) and not isinstance(b2_eval, bool) and b2_eval > 0:
        b2_exc = b2.get("threshold_exceeded_comparisons")
        exc_txt = f", {b2_exc} aşım (>2.0)" if b2_exc is not None else ""
        rows.append(("B2 Yumuşak Kat Özeti", f"{b2_eval} karşılaştırma{exc_txt}"))
    sp = _m(_m(summary.get("global_behavior")).get("spectral_demand_policy"))
    if sp and sp.get("status") and sp.get("status") != "SPECTRAL_BOUNDS_NOT_EVALUATED":
        col_rev = _m(sp.get("columns_pmm_envelope")).get("bound_review_required", 0)
        beam_rev = _m(sp.get("beams_uls_spectral_bounds")).get("bound_review_required", 0)
        wall_rev = _m(sp.get("walls_pmm_boxes")).get("bound_review_required", 0)
        rows.append((
            "Spektral Eşzamanlılık Politikası (GAP-018)",
            f"{sp['status']} (Kolon {col_rev} · Kiriş {beam_rev} · Perde {wall_rev} "
            "muhafazakâr sınır incelemesi; tek başına fiziksel göçme değildir)",
        ))
    if not rows:
        return False
    prov = _m(summary.get("provenance"))
    rows.append(("Çalışma Kimliği (Run ID)", str(summary.get("run_id") or "")))
    if prov.get("results_sha256"):
        rows.append(("Mühürlü Sonuç SHA-256", str(prov.get("results_sha256"))))
    rows.append(("Mühendislik Sürüm Durumu", str(summary.get("engineering_release") or "NOT_READY")))
    rows.append(("Resmi Uygunluk", str(summary.get("formal_compliance") or "NOT_PROVEN")))

    document.add_heading("TBDY-2018 Ön Denetim Kapısı & Mühürlü Çalışma Özeti", level=2)
    table = document.add_table(rows=1 + len(rows), cols=2)
    table.cell(0, 0).text = "Kalem"
    table.cell(0, 1).text = "Mühürlü Değer"
    for i, (label, val) in enumerate(rows, start=1):
        table.cell(i, 0).text = label
        table.cell(i, 1).text = val
    return True


def _populate_tables(document: Any, summary: Mapping[str, Any]) -> tuple[list[str], int]:
    populated: list[str] = []
    total_cells = 0
    for table in document.tables:
        if not table.rows:
            continue
        labels = _table_row_labels(table)
        header = " ".join(c.text.strip() for c in table.rows[0].cells)
        joined_labels = " ".join(labels)
        count = 0
        key = None
        if "Toplam Deprem Yükü (Vt)" in joined_labels:
            key = "dynamic_analysis"
            count = _fill_dynamic_table(table, summary)
        elif "β = Vt_modal / Vt_EYY" in joined_labels:
            key = "base_shear_beta"
            count = _fill_beta_table(table, summary)
        elif "A1 – Burulma" in joined_labels and "B1 – Zayıf Kat" in joined_labels:
            key = "irregularities"
            count = _fill_irregularities_table(table, summary)
        elif "δeff,i (mm)" in header and "δeff,i / hi" in header:
            key = "story_drifts"
            count = _fill_drift_table(table, summary)
        elif "θi = Pi×Δi / Vi×hi" in header:
            key = "second_order_pdelta"
            count = _fill_pdelta_table(table, summary)
        if key and count > 0:
            populated.append(key)
            total_cells += count
    return populated, total_cells


def _append_element_summary_tables(document: Any, summary: Mapping[str, Any]) -> list[str]:
    """Append pure-projection element summary tables from sealed summary data."""
    added: list[str] = []

    col_rows = _seq(_m(summary.get("columns")).get("critical_schedule_rows"))[:15]
    if col_rows:
        document.add_heading("Kritik Kolonlar Özeti (İlk 15)", level=2)
        headers = ["Eleman", "Kat", "Kesit", "Donatı %", "PMM (1.M)", "PMM (2.M)", "Yük / Komb.", "Durum"]
        table = document.add_table(rows=1 + len(col_rows), cols=len(headers))
        for j, h in enumerate(headers):
            table.cell(0, j).text = h
        for i, item in enumerate(col_rows, start=1):
            r = _m(item)
            label = str(r.get("label") or r.get("member_id") or "—")
            if r.get("label") and r.get("member_id") and str(r["label"]) != str(r["member_id"]):
                label = f"{r['label']} ({r['member_id']})"
            vals = [
                label,
                str(r.get("story") or "—"),
                str(r.get("section") or "—"),
                _fmt(r.get("rho_percent"), 2) or "—",
                _fmt(r.get("pmm_max_utilization"), 3) or "—",
                _fmt(r.get("magnified_pmm_utilization"), 3) or "—",
                str(r.get("governing_case") or r.get("governing_combo") or "—"),
                str(r.get("selection_status") or "—"),
            ]
            for j, v in enumerate(vals):
                table.cell(i, j).text = v
        added.append("critical_columns_summary")

    beam_rows = _seq(_m(summary.get("beams")).get("top_governing_beams"))[:15]
    if beam_rows:
        document.add_heading("Kritik Kirişler Özeti (İlk 15)", level=2)
        headers = ["Eleman", "Kat", "Kesit", "Oran", "Yük / Komb.", "Burulma", "Durum"]
        table = document.add_table(rows=1 + len(beam_rows), cols=len(headers))
        for j, h in enumerate(headers):
            table.cell(0, j).text = h
        for i, item in enumerate(beam_rows, start=1):
            r = _m(item)
            label = str(r.get("label") or r.get("member_id") or "—")
            if r.get("label") and r.get("member_id") and str(r["label"]) != str(r["member_id"]):
                label = f"{r['label']} ({r['member_id']})"
            vals = [
                label,
                str(r.get("story") or "—"),
                str(r.get("section_name") or "—"),
                _fmt(r.get("governing_ratio"), 3) or "—",
                str(r.get("governing_case") or r.get("governing_combo") or "—"),
                str(r.get("torsion_classification") or "—"),
                str(r.get("uls_status") or "—"),
            ]
            for j, v in enumerate(vals):
                table.cell(i, j).text = v
        added.append("governing_beams_summary")

    wj = _m(summary.get("walls_and_joints"))
    ws = _m(wj.get("wall_sections_summary"))
    js = _m(summary.get("joints_and_scwb"))
    j_shear = _m(js.get("joint_shear"))
    scwb = _m(js.get("scwb"))
    wj_rows: list[tuple[str, str]] = []
    if wj.get("wall_capacity_shear_status"):
        wj_rows.append(("Perde Kesme Kapasite Durumu", str(wj["wall_capacity_shear_status"])))
    if ws.get("physical_walls"):
        wj_rows.append(("Fiziksel Perde Sayısı", str(ws["physical_walls"])))
    if ws.get("evaluated_axial"):
        wj_rows.append((
            "Perde Eksenel (Değerlendirilen / Aşım)",
            f"{ws['evaluated_axial']} / {ws.get('axial_limit_exceedances', 0)}",
        ))
    if ws.get("evaluated_capacity_shear"):
        wj_rows.append((
            "Perde Kapasite Kesme (Sağlanan / Değerlendirilen)",
            f"{ws.get('satisfied_capacity_shear', 0)} / {ws['evaluated_capacity_shear']}",
        ))
    if ws.get("multi_panel_walls"):
        wj_rows.append((
            "Çok Panelli Bodrum Perdesi (Planlı / Toplam)",
            f"{ws.get('multi_panel_scheduled', 0)} / {ws['multi_panel_walls']}",
        ))
    if j_shear.get("total"):
        max_pct = _fmt(j_shear.get("max_pct"), 2)
        pct_txt = f", maks. %{max_pct}" if max_pct is not None else ""
        wj_rows.append((
            "Birleşim Kesmesi (Adet / Aşım)",
            f"{j_shear['total']} / {j_shear.get('exceedances', 0)}{pct_txt}",
        ))
    if scwb.get("total"):
        min_r = _fmt(scwb.get("min_ratio_non_exempt"), 3)
        r_txt = f", min oran {min_r}" if min_r is not None else ""
        wj_rows.append((
            "Güçlü Kolon (Sağlanan / Toplam)",
            f"{scwb.get('satisfied_count', 0)} / {scwb['total']}{r_txt}",
        ))
    if wj.get("c29_joint_detail_status"):
        wj_rows.append(("Birleşim 3B Detay Durumu", str(wj["c29_joint_detail_status"])))
    end_anch = _m(_m(summary.get("beams")).get("end_anchorage_counts"))
    if end_anch:
        total_ends = sum(int(v) for v in end_anch.values() if isinstance(v, (int, float)))
        special_ends = int(_m(summary.get("beams")).get("special_anchorage_required_ends") or 0)
        wj_rows.append(("Özel Mesnet Ankrajı / Donatı Detayı Gereken Uç", f"{special_ends} / {total_ends}"))
    fc_cont = _m(_m(summary.get("slabs_and_supports")).get("foundation_continuation"))
    if (fc_cont.get("evaluated_columns") or 0) > 0:
        wj_rows.append((
            "Temel Sürekliliği (TBDY 7.3.4.1)",
            f"{fc_cont.get('sufficient_columns', 0)} / {fc_cont['evaluated_columns']} kolon "
            f"({fc_cont.get('failed_columns', 0)} aşım, {fc_cont.get('total_interfaces', 0)} arayüz)",
        ))
    if wj_rows:
        document.add_heading("Perde ve Birleşim Özeti", level=2)
        table = document.add_table(rows=1 + len(wj_rows), cols=2)
        table.cell(0, 0).text = "Kalem"
        table.cell(0, 1).text = "Mühürlü Değer"
        for i, (k, v) in enumerate(wj_rows, start=1):
            table.cell(i, 0).text = k
            table.cell(i, 1).text = v
        added.append("walls_and_joints_summary")

    ss = _m(summary.get("slabs_and_supports"))
    sf = _m(ss.get("slab_flexure"))
    ssls = _m(ss.get("slab_serviceability"))
    bsls = _m(_m(summary.get("beams")).get("serviceability"))
    if (
        (sf.get("evaluated") or 0) > 0
        or (ssls.get("evaluated_deflection") or 0) > 0
        or (bsls.get("evaluated_deflection") or 0) > 0
    ):
        sls_rows: list[tuple[str, str]] = []
        if (sf.get("evaluated") or 0) > 0:
            sls_rows.append((
                "V27 Döşeme Eğilme",
                f"{sf.get('evaluated', 0)} / {sf.get('expected', 0)} "
                f"({sf.get('satisfied_count', 0)} OK, {sf.get('exceedance_count', 0)} aşım)",
            ))
        if (ssls.get("evaluated_deflection") or 0) > 0:
            sls_rows.append((
                "V28 Döşeme Sehim",
                f"{ssls.get('deflection_within_limit', 0)} sınır içi, "
                f"{ssls.get('deflection_exceedances', 0)} aşım / {ssls.get('evaluated_deflection', 0)}",
            ))
        if (ssls.get("evaluated_crack") or 0) > 0:
            sls_rows.append((
                "V31 Döşeme Çatlak",
                f"{ssls.get('crack_within_limit', 0)} sınır içi, "
                f"{ssls.get('crack_exceedances', 0)} aşım / {ssls.get('evaluated_crack', 0)}",
            ))
        if (ssls.get("excluded_wall_with_slab_section_count") or 0) > 0:
            sls_rows.append((
                "Ayrılan Slab-Kesitli Perde",
                str(ssls["excluded_wall_with_slab_section_count"]),
            ))
        if "fe_singularity_suspected_exceedances" in ssls or "ts500_min_rho_violated_exceedances" in ssls:
            sls_rows.append((
                "Döşeme SLS Triyaj (Fail-Closed)",
                f"{ssls.get('fe_singularity_suspected_exceedances', 0)} FE tekillik · "
                f"{ssls.get('ts500_min_rho_violated_exceedances', 0)} TS 500 ρ_min<0.002",
            ))
        if (bsls.get("evaluated_deflection") or 0) > 0:
            sls_rows.append((
                "V29 Kiriş Sehim",
                f"{bsls.get('deflection_within_limit', 0)} sınır içi, "
                f"{bsls.get('deflection_exceedances', 0)} aşım / {bsls.get('evaluated_deflection', 0)}",
            ))
        if (bsls.get("evaluated_crack") or 0) > 0:
            sls_rows.append((
                "V30 Kiriş Çatlak",
                f"{bsls.get('crack_within_limit', 0)} sınır içi, "
                f"{bsls.get('crack_exceedances', 0)} aşım / {bsls.get('evaluated_crack', 0)}",
            ))
        document.add_heading("Döşeme ve Kiriş Kullanılabilirlik (V27–V31 · SLS) Özeti", level=2)
        table = document.add_table(rows=1 + len(sls_rows), cols=2)
        table.cell(0, 0).text = "Kalem"
        table.cell(0, 1).text = "Mühürlü Değer"
        for i, (k, v) in enumerate(sls_rows, start=1):
            table.cell(i, 0).text = k
            table.cell(i, 1).text = v
        added.append("slabs_and_sls_summary")

    mf = _m(ss.get("mat_foundation"))
    mf_cp = _m(mf.get("contact_pressure"))
    if (_num(mf.get("total_mat_panels")) or 0) > 0 and (_num(mf_cp.get("evaluated_panel_count")) or 0) > 0:
        mf_pu = _m(mf.get("punching"))
        mf_xc = _m(mf_cp.get("elastic_displacement_crosscheck"))
        qmin_txt = _fmt(mf_cp.get("service_qmin_kpa"), 2) or "—"
        qmax_txt = _fmt(mf_cp.get("service_qmax_kpa"), 2) or "—"
        bearing_lim = _num(mf_cp.get("bearing_limit_kpa"))
        bearing_util = _num(mf_cp.get("bearing_utilization"))
        bearing_txt = (
            f"{_fmt(bearing_lim, 2)} kPa (oran {_fmt(bearing_util, 3)}, {mf_cp.get('bearing_status')})"
            if bearing_lim is not None
            else str(mf_cp.get("bearing_status") or "HOLD_BEARING_LIMIT_NOT_DECLARED")
        )
        pu_case = str(mf_pu.get("case") or "").strip()
        pu_case_txt = f" · yük: {pu_case or '—'}"
        serv_case = str(mf_cp.get("service_case") or "").strip()
        ult_case = str(mf_cp.get("ultimate_case") or "").strip()
        if serv_case and ult_case and serv_case != ult_case:
            mat_case_txt = f"{serv_case} / {ult_case}"
        else:
            mat_case_txt = serv_case or ult_case or "—"
        mat_rows: list[tuple[str, str]] = [
            ("Değerlendirilen Radye Panelleri", f"{int(mf_cp.get('evaluated_panel_count', 0))} / {int(mf.get('total_mat_panels', 0))} (eğimli: {int(mf.get('sloped_mat_panels', 0))}, bekleyen: {int(mf_cp.get('held_panel_count', 0))})"),
            ("Yük Durumu (V34 Kullanım / Taşıma)", mat_case_txt),
            ("İşletme Zemin Gerilmesi (V34)", f"min {qmin_txt} kPa · maks {qmax_txt} kPa (çekme düğümü: {int(mf_cp.get('service_tension_node_count', 0))})"),
            ("Taşıma Gücü Sınırı", bearing_txt),
            ("Yay / Tepki Doğrulama (-K·Uz vs FZ/A)", f"{mf_xc.get('status') or '—'} ({int(mf_xc.get('within_tolerance_count', 0))}/{int(mf_xc.get('checked_nodes', 0))})"),
            ("Kolon-Radye Zımbalama (V35/V36)", f"{int(mf_pu.get('evaluated_count', 0))} / {int(mf_pu.get('total_interfaces', 0))} (aşım: {int(mf_pu.get('exceedance_count', 0))}, bekleyen: {int(mf_pu.get('held_count', 0))}){pu_case_txt}"),
        ]
        pu_holds = _m(mf_pu.get("hold_reason_counts"))
        if pu_holds:
            mat_rows.append((
                "Zımbalama Dışarıda Kalan / Bekleyen Kolon Gerekçeleri",
                " · ".join(f"{k}: {v}" for k, v in sorted(pu_holds.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))),
            ))
        elif int(mf_pu.get("held_count") or 0) > 0:
            mat_rows.append((
                "Zımbalama Dışarıda Kalan / Bekleyen Kolon Gerekçeleri",
                f"UNSPECIFIED_HOLD_REASON: {int(mf_pu.get('held_count') or 0)}",
            ))
        document.add_heading("Radye Temel Zemin Basıncı ve Zımbalama (V34–V36)", level=2)
        table = document.add_table(rows=1 + len(mat_rows), cols=2)
        table.cell(0, 0).text = "Kalem"
        table.cell(0, 1).text = "Mühürlü Değer"
        for i, (k, v) in enumerate(mat_rows, start=1):
            table.cell(i, 0).text = k
            table.cell(i, 1).text = v
        added.append("mat_foundation_summary")

    if any(
        summary.get(k)
        for k in ("preflight_model_audit", "physical_scope", "columns", "beams", "walls_and_joints", "slabs_and_supports")
    ):
        from .engineering.release_gate import evaluate_release_gate
        gate = evaluate_release_gate(summary)
        document.add_heading("Resmi Yayın Kapısı Özeti (G1–G7)", level=2)
        gates = list(gate.get("gates") or [])
        table = document.add_table(rows=2 + len(gates), cols=3)
        table.cell(0, 0).text = "Kapı"
        table.cell(0, 1).text = "Durum"
        table.cell(0, 2).text = "Gerekçe / Özet"
        for i, g in enumerate(gates, start=1):
            table.cell(i, 0).text = str(g.get("id") or "")
            table.cell(i, 1).text = str(g.get("status") or "")
            reasons = g.get("reasons") or []
            table.cell(i, 2).text = "; ".join(str(r) for r in reasons) if reasons else "—"
        last = 1 + len(gates)
        table.cell(last, 0).text = "Genel Karar"
        table.cell(last, 1).text = str(gate.get("decision") or "NOT_READY")
        res_sha = str(gate.get("result_sha256") or "")[:16]
        table.cell(last, 2).text = (
            f"formal_compliance={gate.get('formal_compliance')}, "
            f"engineering_release={gate.get('engineering_release')}, "
            f"result_sha256={res_sha}..."
        )
        added.append("release_gate_summary")

    return added


def _append_formal_report_sections(document: Any, summary: Mapping[str, Any]) -> list[str]:
    """Append pure-projection formal report tables from sealed formal_report_sections."""
    formal = _m(summary.get("formal_report_sections"))
    if not formal:
        return []
    added: list[str] = []

    def _txt(val: Any, default: str = "—") -> str:
        if val is None or isinstance(val, bool):
            return default
        s = str(val).strip()
        return s if s else default

    def _kv_table(heading: str, rows: list[tuple[str, str]]) -> None:
        document.add_heading(heading, level=2)
        table = document.add_table(rows=1 + len(rows), cols=2)
        table.cell(0, 0).text = "Kalem"
        table.cell(0, 1).text = "Mühürlü Değer"
        for i, (k, v) in enumerate(rows, start=1):
            table.cell(i, 0).text = k
            table.cell(i, 1).text = v

    def _fmt_prec(val: Any, exact: Any, digits: int = 3, unit: str = "") -> str:
        n = _num(val) if _num(val) is not None else _num(exact)
        ex = _num(exact) if _num(exact) is not None else n
        if n is None:
            return "—"
        r_str = f"{n:.{digits}f}"
        if ex is not None and abs(ex - float(r_str)) > 1e-7:
            ex_str = f"{ex:.6f}".rstrip("0").rstrip(".")
            return f"{r_str}{unit} (hesap: {ex_str}{unit})"
        return f"{r_str}{unit}"

    # 1. Cover & Spectrum
    cov = _m(formal.get("cover_and_spectrum"))
    if cov:
        prec = _m(cov.get("precision_disclosure"))
        sae2 = _num(cov.get("sae_dd2"))
        sae3 = _num(cov.get("sae_dd3"))
        dd3_val = f"{_fmt(cov.get('dd3_lambda'), 4) or '—'} ({_txt(cov.get('dd3_lambda_status'))})"
        if cov.get("drift_limit_class"):
            dd3_val += f" · sınıf={_txt(cov.get('drift_limit_class'))}"
        if sae2 is not None and sae2 > 0 and sae3 is not None:
            dd3_val += f" · λ = Sae(DD-3)/Sae(DD-2) = {_fmt(sae3, 4)} / {_fmt(sae2, 4)} = {_fmt(sae3 / sae2, 4)}"
        cov_rows: list[tuple[str, str]] = [
            ("Yönetmelik Temeli", _txt(cov.get("code_basis"))),
            (
                "Deprem Düzeyi / Performans Hedefi",
                f"{_txt(cov.get('earthquake_level'), 'HOLD_DD_UNDECLARED')} · {_txt(cov.get('performance_target'))}",
            ),
            (
                "Zemin Sınıfı / Ss / S1",
                f"{_txt(cov.get('site_class'))} · Ss={_fmt(cov.get('ss'), 3) or '—'} · S1={_fmt(cov.get('s1'), 3) or '—'}",
            ),
            (
                "Zemin Katsayıları ve Tasarım Spektrumu (Fs / F1 / SDS / SD1)",
                f"Fs={_fmt(cov.get('fs'), 3) or '—'} · F1={_fmt(cov.get('f1'), 3) or '—'} · "
                f"SDS={_fmt_prec(cov.get('sds'), prec.get('sds_exact') if prec else cov.get('sds'), 3)} · "
                f"SD1={_fmt_prec(cov.get('sd1'), prec.get('sd1_exact') if prec else cov.get('sd1'), 3)}",
            ),
            (
                "Köşe Periyotları TA / TB / TL (s)",
                f"TA={_fmt_prec(cov.get('ta_s'), prec.get('ta_exact_s') if prec else cov.get('ta_s'), 3, ' s')} · "
                f"TB={_fmt_prec(cov.get('tb_s'), prec.get('tb_exact_s') if prec else cov.get('tb_s'), 3, ' s')} · "
                f"TL={_fmt(cov.get('tl_s'), 2) or '—'} s",
            ),
            (
                "BKS / I / DTS / BYS / HN",
                f"BKS={_txt(cov.get('bks'))} · I={_fmt(cov.get('importance_i'), 2) or '—'} · "
                f"DTS={_txt(cov.get('dts'))} · BYS={_txt(cov.get('bys'))} · "
                f"HN={_fmt(cov.get('hn_m'), 2) or '—'} m",
            ),
            ("DD-3 λ Öteleme Katsayısı", dd3_val),
            (
                "Hareketli Yük Katılımı (n / Kullanım)",
                (
                    f"n={_fmt(cov.get('n_live'), 2) or '—'} "
                    f"({_txt(cov.get('occupancy_class'))} · {_txt(cov.get('n_live_status'), 'HOLD_N_LIVE_UNDECLARED')})"
                    if cov.get("occupancy_class")
                    else f"n={_fmt(cov.get('n_live'), 2) or '—'} ({_txt(cov.get('n_live_status'), 'HOLD_N_LIVE_UNDECLARED')})"
                ),
            ),
        ]
        if cov.get("etabs_version"):
            cov_rows.append(("ETABS Sürümü", _txt(cov.get("etabs_version"))))
        if cov.get("project_basis_verified_by"):
            cov_rows.append(("Proje Temeli Doğrulayan", _txt(cov.get("project_basis_verified_by"))))
        cov_rows.append(("Mühendislik Sürüm Durumu", _txt(cov.get("engineering_release"), "NOT_READY")))
        cov_rows.append(("Resmi Uygunluk", _txt(cov.get("formal_compliance"), "NOT_PROVEN")))
        _kv_table("Kapak — Yapısal Tasarım Temeli ve Tasarım Spektrumu (TBDY 2018)", cov_rows)
        added.append("formal_cover_and_spectrum")

    # 1b. Model Load Cases & Two-Stage Role Map
    rmap = _m(formal.get("model_load_role_map"))
    if rmap:
        cf = _m(rmap.get("combination_families"))
        a1_txt = ", ".join(str(x) for x in _seq(rmap.get("a1_torsion_cases"))) or "—"
        if rmap.get("a1_non_seismic_case_flagged") is True:
            a1_txt += " · UYARI: NON_SEISMIC_CASE_FLAGGED"
        role_rows: list[tuple[str, str]] = [
            ("Ön-Denetim Profil Kimliği", _txt(rmap.get("profile_id"))),
            ("Analiz Aşama Modu", _txt(rmap.get("analysis_stage_mode"), "UNDECLARED")),
            ("Kütle Kaynağı / Hareketli Çarpan", ", ".join(str(x) for x in _seq(rmap.get("mass_source_names"))) or "—"),
            ("Modal Analiz Durumları", ", ".join(str(x) for x in _seq(rmap.get("modal_cases"))) or "—"),
            ("Tepki Spektrumu Durumları", ", ".join(str(x) for x in _seq(rmap.get("spectrum_cases"))) or "—"),
            ("Eşdeğer Statik Durumlar", ", ".join(str(x) for x in _seq(rmap.get("equivalent_static_cases"))) or "—"),
            ("Kombinasyon Aileleri / 100-30", _txt(cf.get("summary"))),
            ("A1 Burulma Kaynak Durumları", a1_txt),
        ]
        _kv_table("1.1.1 · Model Yük Durumları ve İki Aşamalı Rol Haritası", role_rows)
        added.append("formal_model_load_roles")

    # 2. Entered vs Selected R
    rcmp = _m(formal.get("r_selection_comparison"))
    if rcmp:
        r_rows: list[tuple[str, str]] = [
            (
                "Girilen Rx / Ry",
                f"Rx={_fmt(rcmp.get('entered_rx'), 2) or '—'} · Ry={_fmt(rcmp.get('entered_ry'), 2) or '—'}",
            ),
            (
                "Girilen Dx / Dy",
                f"Dx={_fmt(rcmp.get('entered_dx'), 2) or '—'} · Dy={_fmt(rcmp.get('entered_dy'), 2) or '—'}",
            ),
            (
                "B1 Zayıf Kat (ηci,min)",
                f"{_fmt(rcmp.get('b1_eta_ci_min'), 3) or '—'} ({_txt(rcmp.get('b1_status'))})",
            ),
        ]
        if rcmp.get("b1_reduced_rx") is not None or rcmp.get("b1_reduced_ry") is not None:
            r_rows.append((
                "B1 Azaltılmış R Referansı (Rx' / Ry')",
                f"Rx'={_fmt(rcmp.get('b1_reduced_rx'), 3) or '—'} · Ry'={_fmt(rcmp.get('b1_reduced_ry'), 3) or '—'}",
            ))
        r_rows.append((
            "αS Perde Devrilme Oranı",
            f"{_txt(rcmp.get('alpha_s_classification'))} "
            f"(min={_fmt(rcmp.get('alpha_s_min_pct'), 1) or '—'}%, "
            f"max={_fmt(rcmp.get('alpha_s_max_pct'), 1) or '—'}%)",
        ))
        r_rows.append(("Seçilen R Kararı", _txt(rcmp.get("selected_r_status"))))
        _kv_table("Girilen R / Seçilen R Karşılaştırması", r_rows)
        added.append("formal_r_selection")

    # 3. TS 500 Materials
    mats = _m(formal.get("material_properties_ts500"))
    concretes = [_m(c) for c in _seq(mats.get("concrete_grades"))]
    non_concretes = [_m(s) for s in _seq(mats.get("non_concrete_materials"))]
    rebar = _m(mats.get("rebar_reference"))
    if concretes or non_concretes or rebar:
        document.add_heading("TS 500 Tasarım Malzeme Özellikleri", level=2)
        if concretes:
            headers = ["Malzeme", "Üye Grupları", "fck (MPa)", "fcd (MPa)", "fctd (MPa)", "k1", "Ec (MPa)", "TBDY C25"]
            table = document.add_table(rows=1 + len(concretes), cols=len(headers))
            for j, h in enumerate(headers):
                table.cell(0, j).text = h
            for i, c in enumerate(concretes, start=1):
                c25_raw = c.get("tbdy_c25_compliant")
                c25_txt = "Uygun" if c25_raw is True else ("Uygun Değil" if c25_raw is False else "—")
                vals = [
                    _txt(c.get("material_name")),
                    _txt(c.get("member_groups")),
                    _fmt(c.get("fck_mpa"), 1) or "—",
                    _fmt(c.get("fcd_mpa"), 2) or "—",
                    _fmt(c.get("fctd_mpa"), 3) or "—",
                    _fmt(c.get("k1"), 3) or "—",
                    _fmt(c.get("ec_mpa"), 0) or "—",
                    c25_txt,
                ]
                for j, v in enumerate(vals):
                    table.cell(i, j).text = v
        if non_concretes:
            nc_headers = ["Malzeme", "Eleman Tipi", "Adet", "Tablo 4.2 Çarpanı", "Betonarme Kapsamı"]
            nc_table = document.add_table(rows=1 + len(non_concretes), cols=len(nc_headers))
            for j, h in enumerate(nc_headers):
                nc_table.cell(0, j).text = h
            for i, s in enumerate(non_concretes, start=1):
                vals = [
                    _txt(s.get("material_name")),
                    _txt(s.get("member_type")),
                    _txt(s.get("member_count"), "0"),
                    _fmt(s.get("table42_modifier"), 2) or "—",
                    _txt(s.get("rc_design_scope")),
                ]
                for j, v in enumerate(vals):
                    nc_table.cell(i, j).text = v
        if rebar:
            document.add_paragraph(
                f"Donatı çeliği referansı: γs={_fmt(rebar.get('gamma_s'), 2) or '—'}, "
                f"Es={_fmt(rebar.get('es_mpa'), 0) or '—'} MPa — {_txt(rebar.get('basis'))}"
            )
        added.append("formal_materials_ts500")

    # 4. Full 9-row TBDY Table 4.2 Matrix
    t42 = [_m(r) for r in _seq(formal.get("table42_full_matrix"))]
    if t42:
        document.add_heading("TBDY 2018 Tablo 4.2 Etkin Rijitlik Matrisi", level=2)
        headers = ["Eleman Ailesi", "Eksenel/Eğilme Hedef", "Kesme Hedef", "Gözlenen", "Durum"]
        table = document.add_table(rows=1 + len(t42), cols=len(headers))
        for j, h in enumerate(headers):
            table.cell(0, j).text = h
        for i, r in enumerate(t42, start=1):
            vals = [
                _txt(r.get("family_tr") or r.get("family_en")),
                _txt(r.get("axial_or_bending_target")),
                _txt(r.get("shear_target")),
                _txt(r.get("observed")),
                _txt(r.get("status")),
            ]
            for j, v in enumerate(vals):
                table.cell(i, j).text = v
        added.append("formal_table42_matrix")

    # 5. Executive Controls (C01..C12) + γE Reconciliation
    exec_gates = [_m(r) for r in _seq(formal.get("executive_control_gates"))]
    ge = _m(formal.get("gamma_e_reconciliation"))
    if exec_gates or ge:
        document.add_heading("Özet Kontrol Tablosu (C01–C12) ve γE Mutabakatı", level=2)
        if exec_gates:
            headers = ["Kod", "Kontrol", "Madde", "Değerlendirilen / Beklenen", "Aşım", "Bekleyen", "Durum"]
            table = document.add_table(rows=1 + len(exec_gates), cols=len(headers))
            for j, h in enumerate(headers):
                table.cell(0, j).text = h
            for i, r in enumerate(exec_gates, start=1):
                vals = [
                    _txt(r.get("code")),
                    _txt(r.get("control_tr") or r.get("control_en")),
                    _txt(r.get("clause")),
                    f"{_txt(r.get('evaluated'), '0')} / {_txt(r.get('expected'), '0')}",
                    _txt(r.get("exceedances"), "0"),
                    _txt(r.get("held"), "0"),
                    _txt(r.get("status")),
                ]
                for j, v in enumerate(vals):
                    table.cell(i, j).text = v
        if ge:
            flags = _m(ge.get("flags"))
            active_flags = ", ".join(k for k in ("A1", "A2", "A3", "B1", "B2", "B3") if flags.get(k)) or "Yok"
            theta_sep = ge.get("theta_ii_vs_q_sway_separate")
            theta_txt = "Ayrı (θII vs Q bağımsız)" if theta_sep is True else _txt(theta_sep)
            ge_rows: list[tuple[str, str]] = [
                (
                    "γE (Gerekli / Gözlenen)",
                    f"Gerekli={_fmt(ge.get('required_gamma_e'), 2) or '—'} · "
                    f"Gözlenen={_fmt(ge.get('observed_gamma_e'), 2) or '—'} ({_txt(ge.get('status'))})",
                ),
                (
                    "Taban Kesme Ölçeği βx / βy",
                    f"βx={_fmt(ge.get('beta_x'), 3) or '—'} · βy={_fmt(ge.get('beta_y'), 3) or '—'}",
                ),
                (
                    "Düzensizlik Bayrakları (A1..B3)",
                    active_flags + (" (A2 girdisi HOLD)" if ge.get("a2_input_held") else ""),
                ),
                ("θII / Q Ötelenme Ayrımı", theta_txt),
            ]
            tbi = _m(ge.get("theta_basement_inclusion"))
            if tbi:
                tbi_stories = ", ".join(str(x) for x in _seq(tbi.get("theta_stories"))) or "—"
                tbi_decl = tbi.get("has_rigid_basement_declared")
                tbi_decl_txt = "Var" if tbi_decl is True else ("Yok" if tbi_decl is False else "Beyan Edilmedi")
                ge_rows.append((
                    "θII Bodrum Kapsam Beyanı",
                    f"{_txt(tbi.get('status'))} · Rijit bodrum={tbi_decl_txt} · Katlar={tbi_stories}",
                ))
            if ge.get("basis") or ge.get("reason"):
                ge_rows.append(("γE Gerekçe / Dayanak", f"{_txt(ge.get('basis'))} — {_txt(ge.get('reason'))}"))
            ge_table = document.add_table(rows=1 + len(ge_rows), cols=2)
            ge_table.cell(0, 0).text = "Kalem"
            ge_table.cell(0, 1).text = "Mühürlü Değer"
            for i, (k, v) in enumerate(ge_rows, start=1):
                ge_table.cell(i, 0).text = k
                ge_table.cell(i, 1).text = v
        added.append("formal_executive_controls")

    # 6. 3-Tier HOLD Triage
    triage = _m(formal.get("hold_triage"))
    if triage:
        counts = _m(triage.get("counts"))
        tiers = [
            ("Kademe 1 — UI Proje Temeli", _seq(triage.get("tier1_engineer_inputs"))),
            ("Kademe 2 — ETABS / Model", _seq(triage.get("tier2_etabs_or_model"))),
            ("Kademe 3 — Normatif / Fiziksel Sınır", _seq(triage.get("tier3_normative_scope"))),
        ]
        document.add_heading("HOLD Ayrıştırması (3 Kademe)", level=2)
        document.add_paragraph(
            f"Kademe 1: {_txt(counts.get('tier1_engineer_inputs'), str(len(tiers[0][1])))} · "
            f"Kademe 2: {_txt(counts.get('tier2_etabs_or_model'), str(len(tiers[1][1])))} · "
            f"Kademe 3: {_txt(counts.get('tier3_normative_scope'), str(len(tiers[2][1])))}"
        )
        triage_rows: list[tuple[str, str, str, str]] = []
        for tier_label, items in tiers:
            for raw in items:
                it = _m(raw)
                detail = _txt(it.get("detail"), "")
                action = _txt(it.get("action_tr") or it.get("action_en"), "")
                combined = f"{detail} — Eylem: {action}" if (detail and action) else (detail or action or "—")
                triage_rows.append((
                    tier_label,
                    _txt(it.get("code")),
                    _txt(it.get("title_tr") or it.get("title_en")),
                    combined,
                ))
        headers = ["Kademe", "Kod", "Başlık", "Detay / Eylem"]
        if triage_rows:
            table = document.add_table(rows=1 + len(triage_rows), cols=len(headers))
            for j, h in enumerate(headers):
                table.cell(0, j).text = h
            for i, vals in enumerate(triage_rows, start=1):
                for j, v in enumerate(vals):
                    table.cell(i, j).text = v
        else:
            table = document.add_table(rows=2, cols=len(headers))
            for j, h in enumerate(headers):
                table.cell(0, j).text = h
            table.cell(1, 0).text = "—"
            table.cell(1, 1).text = "—"
            table.cell(1, 2).text = "Açık HOLD kalemi bulunmuyor."
            table.cell(1, 3).text = "—"
        added.append("formal_hold_triage")

    return added


def render_docx_projection(
    summary: Mapping[str, Any],
    template_path: str | Path,
    out_path: str | Path,
    *,
    project_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Fill mapped tokens and summary tables in a copy of the template.

    The template file is never modified. Unmapped tokens (including status
    markers such as '[Henüz Çözüm Yok]' where no sealed source exists) are
    preserved verbatim so missing results remain visible.
    """
    import docx  # optional dependency: docx-report

    mapping = token_map(summary, project_metadata=project_metadata)
    document = docx.Document(str(template_path))
    tables_populated, table_cells_filled = _populate_tables(document, summary)

    filled: dict[str, str] = {}
    unfilled: dict[str, int] = {}
    for para in _iter_paragraphs(document):
        text = para.text
        tokens = TOKEN_RE.findall(text)
        if not tokens:
            continue
        new = text
        for tok in tokens:
            if tok in mapping:
                new = new.replace(tok, mapping[tok])
                filled[tok] = mapping[tok]
            else:
                unfilled[tok] = unfilled.get(tok, 0) + 1
        if new != text:
            if para.runs:
                for i, run in enumerate(para.runs):
                    run.text = new if i == 0 else ""
            else:
                para.text = new

    if _append_engine_summary_section(document, summary):
        tables_populated.append("preflight_and_sealed_summary")
    tables_populated.extend(_append_element_summary_tables(document, summary))
    tables_populated.extend(_append_formal_report_sections(document, summary))

    document.save(str(out_path))
    return {
        "schema": SCHEMA,
        "run_id": summary.get("run_id"),
        "results_sha256": _m(summary.get("provenance")).get("results_sha256"),
        "template": str(template_path),
        "output": str(out_path),
        "filled": filled,
        "unfilled": unfilled,
        "tables_populated": tables_populated,
        "table_cells_filled": table_cells_filled,
        "remaining_unfilled_count": sum(unfilled.values()),
        "engineering_release": summary.get("engineering_release", "NOT_READY"),
    }
