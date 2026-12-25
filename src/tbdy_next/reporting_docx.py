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


def token_map(summary: Mapping[str, Any]) -> dict[str, str]:
    """Map identity and top-level sealed scalar tokens (no fabrication)."""
    mapping = identity_token_map(summary)
    if not mapping:
        return {}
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


def render_docx_projection(summary: Mapping[str, Any], template_path: str | Path, out_path: str | Path) -> dict[str, Any]:
    """Fill mapped tokens and summary tables in a copy of the template.

    The template file is never modified. Unmapped tokens (including status
    markers such as '[Henüz Çözüm Yok]' where no sealed source exists) are
    preserved verbatim so missing results remain visible.
    """
    import docx  # optional dependency: docx-report

    mapping = token_map(summary)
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
