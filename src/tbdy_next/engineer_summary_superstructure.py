"""Superstructure TBDY 2018 engineering chapters for the compact Engineer Summary Report.

Pure single-authority projection over ``build_complete_report`` payloads:
- Chapter 1: Seismic Design Basis, Materials & Modal Participating Mass
- Chapter 2 additions: Effective Story Drifts, Maximum Period & Diaphragm Transfer (V32)
- Chapter 3: Structural Irregularities (TBDY 2018 Table 3.6 — A1, A2, A3, B1, B2, B3)
- Chapter 4 additions: Column Axial (Ndm <= 0.40 fck Ac) & Capacity Shear / Confinement
- Chapter 5 additions: Beam Rebar Schedule & End Capacity Shear (Ve / Vr)
- Chapter 6 additions: Shear Wall Boundary Zones & Critical Height (TBDY 7.6.5)
- Chapter 7: Beam-Column Joint Shear (TBDY 7.5.2) & Strong-Column Weak-Beam (SCWB — TBDY 7.3.5)

No solver calls, no recalculation of ETABS demands, graceful degradation on partial reports.
"""
from __future__ import annotations

import html
import re
from typing import Any, Mapping, Sequence

from .engineer_summary_formal_report import _lbl, normalize_report_lang


def _m(v: Any) -> Mapping[str, Any]:
    return v if isinstance(v, Mapping) else {}


def _seq(v: Any) -> list[Any]:
    return list(v) if isinstance(v, (list, tuple)) else []


def _text(v: Any) -> str:
    return "" if v is None else str(v)


def _num(v: Any) -> float | None:
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt(v: Any, d: int = 3) -> str:
    n = _num(v)
    return "—" if n is None else f"{n:.{d}f}"


def _esc(v: Any) -> str:
    return html.escape(_text(v), quote=True)


def _table(headers: Sequence[Any], rows: Sequence[Sequence[Any]], empty: str = "Veri yok.") -> str:
    hs = _seq(headers)
    rs = _seq(rows)
    if not rs:
        return f'<p class="muted">{_esc(empty)}</p>'
    out = ['<table class="grid"><thead><tr>']
    for h in hs:
        out.append(f"<th>{_esc(h)}</th>")
    out.append("</tr></thead><tbody>")
    for row in rs:
        cells = row if isinstance(row, (list, tuple)) else [row]
        out.append("<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in cells) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _kv(pairs: Sequence[tuple[Any, Any]]) -> str:
    rows = [[k, "—" if v is None or v == "" else v] for k, v in _seq(pairs)]
    if not rows:
        return '<p class="muted">Parametre yok.</p>'
    body = "".join(f"<tr><th>{_esc(k)}</th><td>{_esc(v)}</td></tr>" for k, v in rows)
    return f'<table class="grid kv"><tbody>{body}</tbody></table>'


def _section(title: str, body: Sequence[str] | str) -> str:
    inner = "".join(body) if isinstance(body, (list, tuple)) else str(body)
    return f"<section><h2>{_esc(title)}</h2>{inner}</section>"


def _get(d: Any, *keys: str, default: Any = None) -> Any:
    cur = d
    for k in keys:
        if not isinstance(cur, Mapping):
            return default
        cur = cur.get(k)
        if cur is None:
            return default
    return cur


# ---------------- Chapter 1: Seismic Design Basis, Materials & Modal ----------------

_SEISMIC_LABEL_EN: dict[str, str] = {
    "DD": "Earthquake Ground Motion Level (DD)",
    "SiteClass": "Local Soil Class",
    "Ss": "Short-Period Spectral Acceleration (Ss)",
    "S1": "1.0 s Period Spectral Acceleration (S1)",
    "Fs": "Site Factor (Fs)",
    "F1": "Site Factor (F1)",
    "SDS": "Design Spectral Acceleration (SDS)",
    "SD1": "Design Spectral Acceleration (SD1)",
    "TL": "Long-Period Transition (TL, s)",
    "BKS": "Building Importance Class (BKS)",
    "I": "Building Importance Factor (I)",
    "DTS": "Earthquake Design Class (DTS)",
    "HN": "Total Building Height (HN, m)",
    "BYS": "Building Height Class (BYS)",
    "Rx": "Structural System Behavior Factor (Rx)",
    "Ry": "Structural System Behavior Factor (Ry)",
    "Dx": "Overstrength Factor (Dx)",
    "Dy": "Overstrength Factor (Dy)",
    "DampRatio": "Damping Ratio",
    "n": "Live-Load Mass Participation Factor (n)",
}

_TABLE42_FAMILY_EN: dict[str, str] = {
    "Kiriş (Eğilme — I2/I3)": "Beam (Flexure — I2/I3)",
    "Kolon (Eğilme — I2/I3)": "Column (Flexure — I2/I3)",
    "Perde (Düzlem İçi — f11/f22/f12)": "Shear Wall (In-Plane — f11/f22/f12)",
    "Perde / Döşeme (Düzlem Dışı — m11/m22/m12)": "Shear Wall / Slab (Out-of-Plane — m11/m22/m12)",
}

_SEISMIC_KEYS = (
    ("DD", "Deprem Yer Hareketi Düzeyi (DD)"),
    ("SiteClass", "Yerel Zemin Sınıfı"),
    ("Ss", "Kısa Periyot Harita Spektral İvme (Ss)"),
    ("S1", "1.0 s Periyot Harita Spektral İvme (S1)"),
    ("Fs", "Zemin Etki Katsayısı (Fs)"),
    ("F1", "Zemin Etki Katsayısı (F1)"),
    ("SDS", "Tasarım Spektral İvme Katsayısı (SDS)"),
    ("SD1", "Tasarım Spektral İvme Katsayısı (SD1)"),
    ("TL", "Uzun Periyot Geçişi (TL, s)"),
    ("BKS", "Bina Kullanım Sınıfı (BKS)"),
    ("I", "Bina Önem Katsayısı (I)"),
    ("DTS", "Deprem Tasarım Sınıfı (DTS)"),
    ("HN", "Toplam Bina Yüksekliği (HN, m)"),
    ("BYS", "Bina Yükseklik Sınıfı (BYS)"),
    ("Rx", "Taşıyıcı Sistem Davranış Katsayısı (Rx)"),
    ("Ry", "Taşıyıcı Sistem Davranış Katsayısı (Ry)"),
    ("Dx", "Dayanım Fazlalığı Katsayısı (Dx)"),
    ("Dy", "Dayanım Fazlalığı Katsayısı (Dy)"),
    ("DampRatio", "Sönüm Oranı"),
)


def build_seismic_and_modal(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    fields = _m(_m(r.get("seismic_project_profile")).get("fields"))
    seismic_params: list[dict[str, Any]] = []
    for key, label in _SEISMIC_KEYS:
        f = _m(fields.get(key))
        val = f.get("value") if f else None
        if val is not None:
            seismic_params.append({
                "key": key,
                "label": label,
                "value": val,
                "origin": _text(f.get("origin")),
                "basis": _text(f.get("basis")),
            })
    if not any(item.get("key") == "n" for item in seismic_params):
        pb = _m(r.get("project_basis"))
        pb_pp = _m(pb.get("project_parameters")) or pb
        pf = _m(r.get("preflight_model_audit"))
        if not pf:
            pf = _m(_m(r.get("analysis_setup_reconciliation")).get("preflight_model_audit"))
        ms_details: Mapping[str, Any] = {}
        for chk in _seq(pf.get("checks")):
            cm = _m(chk)
            if _text(cm.get("id") or cm.get("check_id")) == "mass_source_and_weight":
                ms_details = _m(cm.get("details"))
                break
        n_val = _num(pb_pp.get("n_live"))
        if n_val is not None:
            occ = _text(pb_pp.get("occupancy_class")).strip()
            seismic_params.append({
                "key": "n",
                "label": "Hareketli Yük Katılım Katsayısı (n)",
                "value": n_val,
                "origin": _text(pb.get("basis_status")) or "ENGINEER_VERIFIED_INPUT",
                "basis": f"TBDY Tablo 4.3 ({occ})" if occ else "TBDY Tablo 4.3",
            })
        else:
            ms_n = _num(ms_details.get("live_factor"))
            if ms_n is not None:
                occ = _text(ms_details.get("occupancy_class")).strip()
                seismic_params.append({
                    "key": "n",
                    "label": "Hareketli Yük Katılım Katsayısı (n)",
                    "value": ms_n,
                    "origin": "MODEL_MASS_SOURCE",
                    "basis": f"TBDY Tablo 4.3 ({occ})" if occ else "ETABS Mass Source",
                })

    materials: list[dict[str, Any]] = []
    for row in _seq(r.get("material_member_groups")):
        row = _m(row)
        materials.append({
            "material_name": _text(row.get("material_name")),
            "member_type": _text(row.get("member_type")),
            "member_count": row.get("member_count", 0),
            "classification": _text(row.get("material_classification")),
        })

    modal_raw = _m(r.get("modal_mass_table"))
    headers = _seq(modal_raw.get("headers"))
    all_rows = _seq(modal_raw.get("rows"))

    def _highlight(row: Any) -> bool:
        rs = _seq(row)
        if len(rs) <= 6:
            return False
        s = _text(rs[6]).strip()
        return bool(s) and s != "—"

    picked: list[Any] = []
    seen: set[int] = set()
    for i, row in enumerate(all_rows):
        if i < 10:
            picked.append(row)
            seen.add(i)
    for i, row in enumerate(all_rows):
        if i in seen or len(picked) >= 16:
            continue
        if _highlight(row):
            picked.append(row)
            seen.add(i)

    return {
        "seismic_params": seismic_params,
        "materials": materials,
        "modal": {
            "headers": headers,
            "rows": picked[:16],
            "note": _text(modal_raw.get("note")),
            "total_modes": len(all_rows),
        },
        "table42_modifiers": build_table42_modifiers(r),
    }


def build_table42_modifiers(report: Mapping[str, Any]) -> dict[str, Any]:
    e2k = _m(_get(report, "building_design", "beam_independent_design", "e2k_modifiers_and_releases"))
    sections = _m(e2k.get("sections"))
    preflight = _m(report.get("preflight_model_audit"))
    if not preflight:
        preflight = _m(_m(report.get("analysis_setup_reconciliation")).get("preflight_model_audit"))
    stiff_details: dict[str, Any] = {}
    for check in _seq(preflight.get("checks")):
        row = _m(check)
        if _text(row.get("id") or row.get("check_id")) == "cracked_section_modifiers":
            stiff_details = dict(_m(row.get("details")))
            break
    mixed_cb_names = {
        _text(s).strip()
        for s in (
            *_seq(stiff_details.get("mixed_coupling_beam_sections")),
            *_seq(stiff_details.get("coupling_beam_sections_missing_0_15")),
        )
        if _text(s).strip()
    }
    beam_sections: list[dict[str, Any]] = []
    for name, vals in sorted(sections.items()):
        v = _m(vals)
        i2 = _num(v.get("I2MOD"))
        i3 = _num(v.get("I3MOD"))
        jm = _num(v.get("JMOD"))
        is_mixed_cb = str(name) in mixed_cb_names
        target = 0.15 if is_mixed_cb else 0.35
        ok = (
            i2 is not None
            and i3 is not None
            and abs(i2 - target) < 1e-3
            and abs(i3 - target) < 1e-3
        )
        beam_sections.append({
            "section": str(name),
            "i2mod": i2,
            "i3mod": i3,
            "jmod": jm,
            "tbdy_target": target,
            "compliant": ok,
            "mixed_coupling_beam": is_mixed_cb,
        })
    total = len(beam_sections)
    compliant = sum(1 for b in beam_sections if b["compliant"])
    beam_obs = f"{compliant}/{total} kesit 0.35" if beam_sections else "—"
    audit = _m(_m(report.get("analysis_setup_reconciliation")).get("cracked_section_stiffness_audit"))
    columns_ok = stiff_details.get("all_columns_match_0_70")
    if columns_ok is None:
        columns_ok = audit.get("all_columns_match_0_70")
    walls_ok = stiff_details.get("all_area_properties_match_table_4_2")
    walls_audited = stiff_details.get("wall_slab_modifiers_audited") is True
    area_n = stiff_details.get("area_properties_checked")
    column_obs = (
        "0.70 verified from sealed Table 4.2 audit"
        if columns_ok is True
        else "ETABS .e2k doğrulaması bekliyor"
    )
    wall_obs = (
        f"0.50 verified from sealed area-property audit ({area_n} properties)"
        if walls_ok is True and walls_audited
        else "ETABS .e2k doğrulaması bekliyor"
    )
    slab_obs = (
        f"0.25 verified from sealed area-property audit ({area_n} properties)"
        if walls_ok is True and walls_audited
        else "ETABS .e2k doğrulaması bekliyor"
    )
    ref = [
        {"family": "Kiriş (Eğilme — I2/I3)", "target": "0.35", "observed": beam_obs},
        {"family": "Kolon (Eğilme — I2/I3)", "target": "0.70", "observed": column_obs},
        {"family": "Perde (Düzlem İçi — f11/f22/f12)", "target": "0.50", "observed": wall_obs},
        {"family": "Perde / Döşeme (Düzlem Dışı — m11/m22/m12)", "target": "0.25", "observed": slab_obs},
    ]
    r03 = _m(report.get("analysis_setup"))
    r03_rec = _m(report.get("analysis_setup_reconciliation"))
    r03_status = _text(r03.get("status"))
    r03_mod_status = _text(_m(r03_rec.get("effective_stiffness")).get("status") or _m(r03_rec.get("stiffness_modifiers")).get("status"))
    return {
        "beam_sections": beam_sections,
        "tbdy_table42_reference": ref,
        "r03_gate_status": r03_status,
        "r03_modifier_status": r03_mod_status,
    }


def _translate_table42_obs(obs: str, *, lang: str) -> str:
    if lang == "tr":
        return obs
    en_obs = (
        obs.replace("ETABS .e2k doğrulaması bekliyor", "Pending ETABS .e2k verification")
        .replace("kesit 0.35", "sections at 0.35")
    )
    if lang == "bilingual":
        return f"{obs} / {en_obs}" if en_obs != obs else obs
    return en_obs


def render_table42_modifiers_html(data: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    lang = normalize_report_lang(lang)
    d = _m(data)
    bs = _seq(d.get("beam_sections"))
    if not bs:
        return []
    out: list[str] = [
        f'<h3>{_esc(_lbl(lang, "1.4 · Cracked Section Stiffness Modifiers (TBDY 2018 Table 4.2)", "1.4 · Etkin Kesit Rijitlik Çarpanları (TBDY 2018 Tablo 4.2)"))}</h3>'
    ]
    ref = _seq(d.get("tbdy_table42_reference"))
    if ref:
        rows = [
            [
                _lbl(lang, _TABLE42_FAMILY_EN.get(_text(_m(r).get("family")), _text(_m(r).get("family"))), _text(_m(r).get("family"))),
                _text(_m(r).get("target")),
                _translate_table42_obs(_text(_m(r).get("observed")), lang=lang),
            ]
            for r in ref
        ]
        out.append(_table(
            [_lbl(lang, "Element Group", "Eleman Grubu"), _lbl(lang, "TBDY 4.2 Target", "TBDY 4.2 Hedef"), _lbl(lang, "Model Observation", "Model Gözlemi")],
            rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
    b_rows = [[
        _text(_m(b).get("section")),
        _fmt(_m(b).get("i2mod"), 2),
        _fmt(_m(b).get("i3mod"), 2),
        _fmt(_m(b).get("jmod"), 2),
        _fmt(_m(b).get("tbdy_target"), 2),
        _lbl(lang, "Compliant", "Uygun") if _m(b).get("compliant") else _lbl(lang, "Non-Compliant", "Uygun Değil"),
    ] for b in bs]
    out.append(_table(
        [_lbl(lang, "Beam Section", "Kiriş Kesiti"), "I2MOD", "I3MOD", "JMOD", _lbl(lang, "TBDY Target", "TBDY Hedef"), _lbl(lang, "Status", "Durum")],
        b_rows,
        _lbl(lang, "No data.", "Veri yok."),
    ))
    r03_st = _text(d.get("r03_gate_status"))
    r03_mod = _text(d.get("r03_modifier_status"))
    if r03_st or r03_mod:
        extra_tr = f" (R03 kapı: {r03_st}" + (f", rijitlik kontrolü: {r03_mod}" if r03_mod else "") + ")"
        extra_en = f" (R03 gate: {r03_st}" + (f", stiffness check: {r03_mod}" if r03_mod else "") + ")"
        note_tr = (
            f"Analiz öncesi rijitlik PASS sonucu Tablo 4.2 profilinin tanımlı olduğunu gösterir. "
            f"Yukarıdaki mühürlü denetim satırları bu koşuda kayıtlı olan obje/özellik kanıtlarıdır. "
            f".e2k doğrulaması bekleyen aileler HOLD olarak kalır. "
            f"Genel rijitlik uygunluğu mühendislik serbest bırakma PASS'i değildir. "
            f"Bina geneli obje-bazlı rijitlik çarpanı doğrulaması R03 analiz temelinde ayrı denetlenir{extra_tr}."
        )
        note_en = (
            f"Pre-flight stiffness PASS means the Table 4.2 profile is configured. "
            f"Sealed audit rows above are the object/property evidence already recorded for this run. "
            f"Families that still say .e2k verification is pending remain HOLD. "
            f"Overall stiffness compliance is not an engineering release PASS. "
            f"Building-wide object-level stiffness modifier verification is audited separately on the R03 analysis basis{extra_en}."
        )
        scope_lbl = _lbl(lang, "Scope Note:", "Kapsam Notu:")
        out.append(f'<p class="muted"><strong>{_esc(scope_lbl)}</strong> {_esc(_lbl(lang, note_en, note_tr))}</p>')
    return out


def render_seismic_and_modal_html(sec: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    sec = _m(sec)
    params = _seq(sec.get("seismic_params"))
    materials = _seq(sec.get("materials"))
    modal = _m(sec.get("modal"))
    t42 = _m(sec.get("table42_modifiers"))
    if not params and not materials and not _seq(modal.get("rows")) and not _seq(t42.get("beam_sections")):
        return ""

    body: list[str] = []
    if params:
        body.append(
            f'<h3>{_esc(_lbl(lang, "1.1 · Seismic Design Parameters (TBDY 2018 Ch. 2–4)", "1.1 · Depremsellik ve Taşıyıcı Sistem Parametreleri (TBDY 2018 Bölüm 2–4)"))}</h3>'
        )
        p_rows = [
            [
                p.get("key"),
                _lbl(lang, _SEISMIC_LABEL_EN.get(_text(p.get("key")), _text(p.get("label"))), _text(p.get("label"))),
                p.get("value"),
                p.get("origin") or "—",
            ]
            for p in params
        ]
        body.append(_table(
            [_lbl(lang, "Code", "Kod"), _lbl(lang, "Parameter", "Parametre"), _lbl(lang, "Value", "Değer"), _lbl(lang, "Origin", "Kaynak")],
            p_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
    if materials:
        body.append(
            f'<h3>{_esc(_lbl(lang, "1.2 · Materials and Member Groups", "1.2 · Kullanılan Malzemeler ve Eleman Grupları"))}</h3>'
        )
        m_rows = [[m.get("material_name"), m.get("member_type"), m.get("member_count"), m.get("classification")] for m in materials]
        body.append(_table(
            [_lbl(lang, "Material", "Malzeme"), _lbl(lang, "Member Type", "Eleman Tipi"), _lbl(lang, "Count", "Adet"), _lbl(lang, "Classification", "Sınıflandırma")],
            m_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
    m_rows = _seq(modal.get("rows"))
    if m_rows:
        total_m = modal.get("total_modes", len(m_rows))
        body.append(
            f'<h3>{_esc(_lbl(lang, f"1.3 · Modal Analysis & Mass Participation (First modes + ≥95% threshold · Total {total_m} modes)", f"1.3 · Modal Analiz ve Kütle Katılım Oranları (İlk modlar + ≥%95 eşiği · Toplam {total_m} mod)"))}</h3>'
        )
        body.append(_table(_seq(modal.get("headers")), m_rows, _lbl(lang, "No data.", "Veri yok.")))
        if modal.get("note"):
            body.append(f'<p class="muted">{_esc(modal.get("note"))}</p>')
    body.extend(render_table42_modifiers_html(t42, lang=lang))
    sec_title = _lbl(
        lang,
        "1. Seismic Design Basis, Materials & Modal Analysis",
        "1. Depremsellik, Malzeme ve Modal Analiz",
    )
    return _section(sec_title, body)


# ---------------- Chapter 2 Additions: Drifts, Max Period & Diaphragm Transfer (V32) ----------------

def build_drifts_periods_diaphragm(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    fields = _m(_m(r.get("seismic_project_profile")).get("fields"))
    tsc_params = _m(r.get("tsc_spectrum_parameters"))
    tsc_r = _num(tsc_params.get("R"))
    tsc_i = _num(tsc_params.get("I"))
    rx = _num(_m(fields.get("Rx")).get("value"))
    if rx is None:
        rx = tsc_r
    ry = _num(_m(fields.get("Ry")).get("value"))
    if ry is None:
        ry = tsc_r
    imp = _num(_m(fields.get("I")).get("value"))
    if imp is None:
        imp = tsc_i

    drift_rows: list[dict[str, Any]] = []
    for item in _seq(_m(r.get("story_drift")).get("items")):
        item = _m(item)
        direction = _text(item.get("direction")).strip().upper()
        r_val = ry if direction == "Y" else rx
        ratio = _num(item.get("etabs_story_drift_ratio"))
        if ratio is None:
            ratio = _num(item.get("drift_ratio"))
        delta_mm = _num(item.get("etabs_derived_delta_mm"))
        height_m = _num(item.get("height_m"))
        r_over_i = (r_val / imp) if (r_val is not None and imp is not None and imp > 0) else None
        eff = (ratio * r_over_i) if (ratio is not None and r_over_i is not None) else None
        drift_rows.append({
            "story": _text(item.get("story")),
            "case": _text(item.get("case")),
            "direction": direction,
            "height_m": height_m,
            "delta_mm": delta_mm,
            "drift_ratio": ratio,
            "r_over_i": r_over_i,
            "effective_drift_ratio": eff,
            "ratio_0008": (eff / 0.008) if eff is not None else None,
            "ratio_0016": (eff / 0.016) if eff is not None else None,
            "primary_direction": bool(item.get("primary_direction")),
        })

    period_raw = _m(r.get("equivalent_period_table"))
    period_rows = _seq(period_raw.get("rows"))
    hn_field = _m(_get(r, "seismic_project_profile", "fields", "HN"))
    hn_val = _num(hn_field.get("value"))
    hn_origin = _text(hn_field.get("origin"))
    hn_basis = _text(hn_field.get("basis"))
    period_ref: dict[str, Any] = {}
    if period_rows and hn_val and hn_val > 0:
        first_row = _seq(period_rows[0])
        ct_val = _num(first_row[5] if len(first_row) > 5 else None)
        tpa_cell = _text(first_row[6] if len(first_row) > 6 else "")
        used_vals = [v for v in (_num(_seq(pr)[12] if len(_seq(pr)) > 12 else None) for pr in period_rows) if v is not None]
        t_used = max(used_vals) if used_vals else None
        if ct_val and ct_val > 0 and tpa_cell in ("", "—", "-"):
            tpa = ct_val * (hn_val ** 0.75)
            cap = 1.4 * tpa
            period_ref = {
                "hn_m": hn_val,
                "hn_origin": hn_origin,
                "hn_basis": hn_basis,
                "ct": ct_val,
                "tpa_s": tpa,
                "cap_1_4_tpa_s": cap,
                "t_used_s": t_used,
                "used_over_cap": (t_used / cap) if (t_used is not None and cap > 0) else None,
            }
    diap_raw = _m(r.get("diaphragm_transfer_table"))
    pb_raw = _m(r.get("project_basis"))
    pb_pp = _m(pb_raw.get("project_parameters"))
    lam_verified = _num(pb_raw.get("lambda_drift")) or _num(pb_pp.get("lambda_drift"))
    drift_cls_verified = _text(pb_raw.get("drift_limit_class") or pb_pp.get("drift_limit_class")).strip()
    out: dict[str, Any] = {
        "Rx": rx,
        "Ry": ry,
        "I": imp,
        "drift_rows": drift_rows,
        "period_table": {
            "headers": _seq(period_raw.get("headers")),
            "rows": period_rows,
            "note": _text(period_raw.get("note")),
            "reference_preview": period_ref,
        },
        "diaphragm_table": {
            "headers": _seq(diap_raw.get("headers")),
            "rows": _seq(diap_raw.get("rows")),
            "status": _text(diap_raw.get("status")),
            "note": _text(diap_raw.get("note")),
        },
    }
    if lam_verified is not None:
        out["lambda_drift_verified"] = lam_verified
    if drift_cls_verified:
        out["drift_limit_class_verified"] = drift_cls_verified
    return out


def render_drifts_periods_diaphragm_html(data: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    lang = normalize_report_lang(lang)
    data = _m(data)
    out: list[str] = []

    drift_rows = _seq(data.get("drift_rows"))
    if drift_rows:
        out.append(
            f'<h3>{_esc(_lbl(lang, "2.3 · Interstorey Drifts (TBDY 4.9.1 — Raw Δ/h & Effective (R/I)·Δ/h)", "2.3 · Göreli Kat Ötelemeleri (TBDY 4.9.1 — Ham Δ/h ve Etkin (R/I)·Δ/h)"))}</h3>'
        )
        rows = [[
            d.get("story"),
            f"{d.get('case')} / {d.get('direction')}",
            _lbl(lang, "primary", "ana") if d.get("primary_direction") else _lbl(lang, "cross", "çapraz"),
            _fmt(d.get("height_m"), 2),
            _fmt(d.get("delta_mm"), 3),
            _fmt(d.get("drift_ratio"), 6),
            _fmt(d.get("effective_drift_ratio"), 5),
            _fmt(d.get("ratio_0008"), 3),
            _fmt(d.get("ratio_0016"), 3),
        ] for d in drift_rows]
        out.append(_table(
            [
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Load / Dir", "Yük / Yön"),
                _lbl(lang, "Direction role", "Yön Rolü"),
                "h (m)",
                "Δ_max (mm)",
                "ETABS Δ/h",
                "(R/I)·Δ/h",
                _lbl(lang, "Ratio / 0.008", "Oran / 0.008"),
                _lbl(lang, "Ratio / 0.016", "Oran / 0.016"),
            ],
            rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
        shown = len(drift_rows)
        primary_n = sum(1 for d in drift_rows if d.get("primary_direction"))
        source_exc = [
            d for d in drift_rows
            if d.get("primary_direction") and _num(d.get("ratio_0008")) is not None and _num(d.get("ratio_0008")) > 1.0
        ]
        out.append(
            f'<p class="muted">{_esc(_lbl(lang, f"Drift coverage: {shown} source story-case-direction rows shown ({primary_n} primary). Source-scenario pre-check observations with (R/I)·Δ/h / 0.008 > 1: {len(source_exc)}. TBDY 4.9 compliance remains NOT_PROVEN; this table is not a proven code violation.", f"Öteleme kapsamı: {shown} kaynak kat-yük-yön satırı gösteriliyor ({primary_n} ana yön). Kaynak senaryo ön kontrolünde (R/I)·Δ/h / 0.008 > 1 gözlemi: {len(source_exc)}. TBDY 4.9 uygunluğu NOT_PROVEN kalır; bu tablo kanıtlanmış yönetmelik ihlali değildir."))}</p>'
        )
        verified_note_tr = ""
        verified_note_en = ""
        if data.get("lambda_drift_verified") is not None:
            cls_txt = _text(data.get("drift_limit_class_verified"))
            verified_note_tr = (
                f" Mühendis onaylı girdi: λ={_fmt(data.get('lambda_drift_verified'), 3)}"
                + (f", sınır sınıfı={cls_txt}" if cls_txt else "")
                + "."
            )
            verified_note_en = (
                f" Engineer-verified input: λ={_fmt(data.get('lambda_drift_verified'), 3)}"
                + (f", limit class={cls_txt}" if cls_txt else "")
                + "."
            )
        note_23_tr = (
            f"Not: (R/I)·Δ/h değerleri λ(DD-3/DD-2) katsayısı öncesi üst sınır referansıdır "
            f"(Rx={_fmt(data.get('Rx'), 1)}, Ry={_fmt(data.get('Ry'), 1)}, I={_fmt(data.get('I'), 1)})."
            f"{verified_note_tr}"
        )
        note_23_en = (
            f"Note: (R/I)·Δ/h values are pre-λ(DD-3/DD-2) upper-bound references "
            f"(Rx={_fmt(data.get('Rx'), 1)}, Ry={_fmt(data.get('Ry'), 1)}, I={_fmt(data.get('I'), 1)})."
            f"{verified_note_en}"
        )
        out.append(f'<p class="muted">{_esc(_lbl(lang, note_23_en, note_23_tr))}</p>')

    period = _m(data.get("period_table"))
    if _seq(period.get("rows")):
        out.append(
            f'<h3>{_esc(_lbl(lang, "2.4 · Maximum Period Check (TBDY 4.7.3 — T1 vs 1.4 TpA)", "2.4 · Maksimum Periyot Kontrolü (TBDY 4.7.3 — T1 vs 1.4 TpA)"))}</h3>'
        )
        out.append(_table(_seq(period.get("headers")), _seq(period.get("rows")), _lbl(lang, "No data.", "Veri yok.")))
        pref = _m(period.get("reference_preview"))
        if pref.get("cap_1_4_tpa_s"):
            ratio_tr = f", T_kullanılan / 1.4TpA = {_fmt(pref.get('used_over_cap'), 3)}" if pref.get("used_over_cap") is not None else ""
            ratio_en = f", T_used / 1.4TpA = {_fmt(pref.get('used_over_cap'), 3)}" if pref.get("used_over_cap") is not None else ""
            p_lbl = _lbl(lang, "Unresolved Reason & Reference Check (TBDY 4.7.3.4):", "Unresolved Nedeni & Referans Hesap (TBDY 4.7.3.4):")
            p_tr = (
                f'Motor, HN = {_fmt(pref.get("hn_m"), 2)} m değeri "{pref.get("hn_origin")}" '
                f'(rijit bodrum üstü / temel tabanı onayı bekleniyor) olduğu için resmi sınırı Unresolved bırakır. '
                f'Referans girdiyle (Ct = {_fmt(pref.get("ct"), 2)}, HN = {_fmt(pref.get("hn_m"), 2)} m): '
                f'TpA = {_fmt(pref.get("tpa_s"), 3)} s, 1.4·TpA = {_fmt(pref.get("cap_1_4_tpa_s"), 3)} s'
                f'{ratio_tr}. Kesin kapanış için onaylı bina taban yüksekliği (HN) PROJECT_INPUT olarak bağlanmalıdır.'
            )
            p_en = (
                f'The engine leaves the formal limit Unresolved because HN = {_fmt(pref.get("hn_m"), 2)} m has origin "{pref.get("hn_origin")}" '
                f'(awaiting rigid-basement / foundation base confirmation). '
                f'With reference input (Ct = {_fmt(pref.get("ct"), 2)}, HN = {_fmt(pref.get("hn_m"), 2)} m): '
                f'TpA = {_fmt(pref.get("tpa_s"), 3)} s, 1.4·TpA = {_fmt(pref.get("cap_1_4_tpa_s"), 3)} s'
                f'{ratio_en}. Verified building base height (HN) must be bound as PROJECT_INPUT for final closure.'
            )
            out.append(f'<p class="muted"><strong>{_esc(p_lbl)}</strong> {_esc(_lbl(lang, p_en, p_tr))}</p>')

    diap = _m(data.get("diaphragm_table"))
    if _seq(diap.get("rows")):
        out.append(
            f'<h3>{_esc(_lbl(lang, "2.5 · Diaphragm In-Plane Force Transfer (V32 — TBDY 7.11.5)", "2.5 · Diyafram Düzlem-İçi Kuvvet Aktarımı (V32 — TBDY 7.11.5)"))}</h3>'
        )
        out.append(_table(_seq(diap.get("headers")), _seq(diap.get("rows")), _lbl(lang, "No data.", "Veri yok.")))
        diap_note_tr = (
            "Not: Diyafram kapasite sütunu modele özgü onaylı kolektör demiri girilmediği sürece "
            "nominal döşeme/aktarım tahmini (2Φ16 + ρ_min · 6 m) kullanır; bu satırdaki aşımlar kesin as-built yetersizlik değil, "
            "kolektör donatısı boyutlandırma gereksinimini gösterir."
        )
        diap_note_en = (
            "Note: Unless model-specific approved collector reinforcement is provided, the diaphragm capacity column "
            "uses a nominal slab/transfer estimate (2Φ16 + ρ_min · 6 m); exceedances indicate collector-bar sizing requirements "
            "rather than definitive as-built inadequacy."
        )
        out.append(f'<p class="muted">{_esc(_lbl(lang, diap_note_en, diap_note_tr))}</p>')
        if diap.get("note"):
            out.append(f'<p class="muted">{_esc(diap.get("note"))}</p>')
    return out


# ---------------- Chapter 3: Structural Irregularities (A1..B3) ----------------

def build_irregularities(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    checks = _seq(r.get("checks"))

    a1_items: list[dict[str, Any]] = []
    for c in checks:
        c = _m(c)
        cid = _text(c.get("check_id"))
        if cid in ("a1_torsion_x", "a1_torsion_y") or "A1" in _text(c.get("category")):
            for it in _seq(c.get("items")):
                it = _m(it)
                a1_items.append({
                    "story": _text(it.get("story")),
                    "direction": _text(it.get("direction")),
                    "source_case": _text(it.get("source_case")),
                    "eta_bi": _num(it.get("eta_bi")),
                    "limit": _num(it.get("limit")) or 1.2,
                    "status": _text(it.get("status")),
                })
    etas = [x["eta_bi"] for x in a1_items if x["eta_bi"] is not None]
    a1_obs = sum(1 for x in a1_items if "OBSERVED" in x["status"].upper() and "NOT_OBSERVED" not in x["status"].upper())
    a1 = {
        "items": a1_items,
        "max_eta_bi": max(etas) if etas else None,
        "observed_count": a1_obs,
        "total_count": len(a1_items),
    }

    a2_raw = _m(r.get("floor_opening_table"))
    a2_rows = _seq(a2_raw.get("rows"))
    a2 = {"headers": _seq(a2_raw.get("headers")), "rows": a2_rows, "note": _text(a2_raw.get("note"))}

    a3_raw = _m(r.get("floor_projection_table"))
    a3_all = _seq(a3_raw.get("rows"))
    non_hold, hold = [], []
    a3_counts: dict[str, int] = {}
    for row in a3_all:
        rs = _seq(row)
        last = _text(rs[-1] if rs else "").strip() or "—"
        a3_counts[last] = a3_counts.get(last, 0) + 1
        (hold if last.upper() == "HOLD" else non_hold).append(rs)
    a3 = {
        "headers": _seq(a3_raw.get("headers")),
        "rows": (non_hold + hold)[:10],
        "total_rows": len(a3_all),
        "status_counts": a3_counts,
    }

    b1_raw = _m(_m(r.get("vs06_b1_result")).get("b1_numerical"))
    b1_eta = _num(b1_raw.get("eta_ci_min"))
    b1 = {
        "eta_ci_min": b1_eta,
        "active_physical_stories": b1_raw.get("active_physical_stories"),
        "computed_pairs": b1_raw.get("computed_story_direction_pairs"),
        "expected_pairs": b1_raw.get("expected_story_direction_pairs"),
        "status": ("DÜZENSİZLİK YOK (≥0.80)" if b1_eta is not None and b1_eta >= 0.80 else ("B1 GÖZLENİYOR (<0.80)" if b1_eta is not None else "—")),
    }

    b2_raw = _m(r.get("soft_story_b2"))
    b2_items = _seq(b2_raw.get("items")) or _seq(b2_raw.get("story_results"))
    b2 = {
        "status": _text(b2_raw.get("status")),
        "evaluated_count": b2_raw.get("evaluated_count"),
        "expected_count": b2_raw.get("expected_count"),
        "threshold_exceeded_comparisons": b2_raw.get("threshold_exceeded_comparisons"),
        "items": b2_items[:10],
    }

    b3_raw = _m(r.get("vertical_support_table"))
    b3_rows = _seq(b3_raw.get("rows"))
    b3 = {"headers": _seq(b3_raw.get("headers")), "rows": b3_rows, "note": _text(b3_raw.get("note"))}

    pb = _m(r.get("project_basis"))
    pb_pp = _m(pb.get("project_parameters")) or pb
    a2_a3_reviewed = pb_pp.get("a2_a3_reviewed") is True

    a1_st = f"A1 GÖZLENİYOR ({a1_obs}/{len(a1_items)} kat·yön > 1.20)" if a1_obs else ("DÜZENSİZLİK YOK" if a1_items else "—")
    if a2_a3_reviewed:
        a2_st = "A2 GÖZLENİYOR (mühendis onaylı)" if pb_pp.get("a2_present") is True else "DÜZENSİZLİK YOK (mühendis onaylı)"
        a3_st = "A3 GÖZLENİYOR (mühendis onaylı)" if pb_pp.get("a3_present") is True else "DÜZENSİZLİK YOK (mühendis onaylı)"
    else:
        a2_st = ", ".join(sorted({str(_seq(row)[-1]) for row in a2_rows if _seq(row)})) if a2_rows else "—"
        a3_st = ", ".join(f"{k}: {v}" for k, v in sorted(a3_counts.items())) if a3_counts else "—"
    b2_exc = b2.get("threshold_exceeded_comparisons")
    b2_st = (
        f"B2 GÖZLENİYOR ({b2_exc} aşım)"
        if isinstance(b2_exc, int) and b2_exc > 0
        else (f"Aşım Yok ({b2.get('evaluated_count')}/{b2.get('expected_count')})" if b2.get("evaluated_count") else (b2["status"] or "—"))
    )
    b3_st = f"{len(b3_rows)} geçiş/süreksizlik satırı" if b3_rows else "—"

    summary_rows = [
        ["A1", "Burulma Düzensizliği (η_bi ≤ 1.20)", f"Maks η_bi = {_fmt(a1['max_eta_bi'], 3)}", a1_st],
        ["A2", "Döşeme Süreksizlikleri (Boşluk ≤ 1/3)", f"{len(a2_rows)} kat incelendi", a2_st],
        ["A3", "Planda Çıkıntılar (a/L ≤ %20)", f"{len(a3_all)} çıkıntı", a3_st],
        ["B1", "Zayıf Kat — Dayanım Düzensizliği (η_ci ≥ 0.80)", f"Min η_ci = {_fmt(b1_eta, 3)}", b1["status"]],
        ["B2", "Yumuşak Kat — Rijitlik Düzensizliği (η_ki ≤ 2.00)", f"{b2.get('evaluated_count') or 0}/{b2.get('expected_count') or 0} kat·yön", b2_st],
        ["B3", "Düşey Taşıyıcı Eleman Süreksizliği", f"{len(b3_rows)} eleman", b3_st],
    ]

    return {
        "a1": a1,
        "a2": a2,
        "a3": a3,
        "b1": b1,
        "b2": b2,
        "b3": b3,
        "a2_a3_reviewed": a2_a3_reviewed,
        "summary_rows": summary_rows,
    }


_IRREG_EN_PHRASES: tuple[tuple[str, str], ...] = (
    ("DÜZENSİZLİK YOK (≥0.80)", "NO IRREGULARITY (≥0.80)"),
    ("DÜZENSİZLİK YOK", "NO IRREGULARITY"),
    ("B1 GÖZLENİYOR", "B1 OBSERVED"),
    ("A1 GÖZLENİYOR", "A1 OBSERVED"),
    ("A2 GÖZLENİYOR", "A2 OBSERVED"),
    ("A3 GÖZLENİYOR", "A3 OBSERVED"),
    ("(mühendis onaylı)", "(engineer-reviewed)"),
    ("B2 GÖZLENİYOR", "B2 OBSERVED"),
    ("B2 AŞIM", "B2 EXCEEDED"),
    ("Aşım Yok", "No Exceedance"),
    ("Burulma Düzensizliği", "Torsional Irregularity"),
    ("Döşeme Süreksizlikleri (Boşluk ≤ 1/3)", "Slab Discontinuities (Opening ≤ 1/3)"),
    ("Planda Çıkıntılar (a/L ≤ %20)", "Plan Projections (a/L ≤ 20%)"),
    ("Zayıf Kat — Dayanım Düzensizliği", "Weak Storey — Strength Irregularity"),
    ("Yumuşak Kat — Rijitlik Düzensizliği", "Soft Storey — Stiffness Irregularity"),
    ("Düşey Taşıyıcı Eleman Süreksizliği", "Vertical Structural Element Discontinuity"),
    ("Yumuşak Kat", "Soft Storey"),
    ("Zayıf Kat", "Weak Storey"),
    ("kat·yön > 1.20", "storey·dir > 1.20"),
    ("kat·yön", "storey·dir"),
    ("kat incelendi", "storeys evaluated"),
    ("çıkıntı", "projections"),
    ("geçiş/süreksizlik satırı", "transition/discontinuity rows"),
    ("eleman", "elements"),
    ("aşım", "exceedances"),
    ("Maks η_bi", "Max η_bi"),
    ("Min η_ci", "Min η_ci"),
)


def _translate_irreg_text(value: Any, *, lang: str) -> str:
    txt = _text(value)
    if not txt or lang == "tr":
        return txt
    en_txt = txt
    for tr_phrase, en_phrase in _IRREG_EN_PHRASES:
        if tr_phrase in en_txt:
            en_txt = en_txt.replace(tr_phrase, en_phrase)
    if lang == "bilingual":
        return f"{txt} / {en_txt}" if en_txt != txt else txt
    return en_txt


def render_irregularities_html(sec: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    sec = _m(sec)
    a1 = _m(sec.get("a1"))
    a2 = _m(sec.get("a2"))
    a3 = _m(sec.get("a3"))
    b1 = _m(sec.get("b1"))
    b2 = _m(sec.get("b2"))
    b3 = _m(sec.get("b3"))
    if not _seq(a1.get("items")) and not _seq(a2.get("rows")) and not _seq(a3.get("rows")) and b1.get("eta_ci_min") is None and not _seq(b3.get("rows")) and not sec.get("a2_a3_reviewed"):
        return ""

    summary_rows = [
        [_translate_irreg_text(cell, lang=lang) for cell in _seq(row)]
        for row in _seq(sec.get("summary_rows"))
    ]
    parts: list[str] = [
        f'<h3>{_esc(_lbl(lang, "3.1 · Irregularities Summary Table", "3.1 · Düzensizlikler Özet Tablosu"))}</h3>',
        _table(
            [
                _lbl(lang, "Code", "Kod"),
                _lbl(lang, "Irregularity Type", "Düzensizlik Türü"),
                _lbl(lang, "Governing Value", "Yönetici Değer"),
                _lbl(lang, "Status", "Durum"),
            ],
            summary_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ),
    ]

    if _seq(a1.get("items")):
        parts.append(f'<h3>{_esc(_lbl(lang, "3.2 · A1 — Torsional Irregularity (η_bi = Δ_max / Δ_avg)", "3.2 · A1 — Burulma Düzensizliği (η_bi = Δ_max / Δ_ort)"))}</h3>')
        a1_rows = [[
            it.get("story"), it.get("direction"), it.get("source_case"),
            _fmt(it.get("eta_bi"), 3), _fmt(it.get("limit"), 2), _translate_irreg_text(it.get("status"), lang=lang),
        ] for it in _seq(a1.get("items"))]
        parts.append(_table(
            [
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Direction", "Yön"),
                _lbl(lang, "Case", "Durum"),
                "η_bi",
                _lbl(lang, "Limit", "Sınır"),
                _lbl(lang, "Result", "Sonuç"),
            ],
            a1_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))

    if _seq(a2.get("rows")):
        parts.append(f'<h3>{_esc(_lbl(lang, "3.3 · A2 — Slab Discontinuities (A2-I)", "3.3 · A2 — Döşeme Süreksizlikleri (A2-I)"))}</h3>')
        parts.append(_table(_seq(a2.get("headers")), _seq(a2.get("rows")), _lbl(lang, "No data.", "Veri yok.")))

    if _seq(a3.get("rows")):
        total_a3 = a3.get("total_rows", 0)
        parts.append(
            f'<h3>{_esc(_lbl(lang, f"3.4 · A3 — Plan Projections (Top 10 / {total_a3} rows)", f"3.4 · A3 — Planda Çıkıntılar (Öncelikli 10 / {total_a3} satır)"))}</h3>'
        )
        parts.append(_table(_seq(a3.get("headers")), _seq(a3.get("rows")), _lbl(lang, "No data.", "Veri yok.")))

    if b1.get("eta_ci_min") is not None or b2.get("evaluated_count") is not None:
        parts.append(f'<h3>{_esc(_lbl(lang, "3.5 · B1 (Weak Storey) & B2 (Soft Storey) Summary", "3.5 · B1 (Zayıf Kat) ve B2 (Yumuşak Kat) Özeti"))}</h3>')
        b1_st_disp = _translate_irreg_text(b1.get("status"), lang=lang)
        b2_st_disp = _translate_irreg_text(b2.get("status"), lang=lang)
        pair_unit = _lbl(lang, "storey·dir", "kat·yön")
        parts.append(_kv([
            (
                _lbl(lang, "B1 Min η_ci (Limit ≥ 0.80)", "B1 Min η_ci (Sınır ≥ 0.80)"),
                f"{_fmt(b1.get('eta_ci_min'), 3)} · {b1_st_disp} ({b1.get('computed_pairs')}/{b1.get('expected_pairs')} {pair_unit})",
            ),
            (
                _lbl(lang, "B2 Soft Storey (Limit η_ki ≤ 2.00)", "B2 Yumuşak Kat (Sınır η_ki ≤ 2.00)"),
                _lbl(
                    lang,
                    f"Evaluated: {b2.get('evaluated_count')}/{b2.get('expected_count')} · Exceedances: {b2.get('threshold_exceeded_comparisons')} · {b2_st_disp}",
                    f"Değerlendirilen: {b2.get('evaluated_count')}/{b2.get('expected_count')} · Aşım: {b2.get('threshold_exceeded_comparisons')} · {b2_st_disp}",
                ),
            ),
        ]))

    if _seq(b3.get("rows")):
        parts.append(f'<h3>{_esc(_lbl(lang, "3.6 · B3 — Vertical Structural Element Discontinuity", "3.6 · B3 — Düşey Taşıyıcı Süreksizliği"))}</h3>')
        parts.append(_table(_seq(b3.get("headers")), _seq(b3.get("rows")), _lbl(lang, "No data.", "Veri yok.")))

    sec_title = _lbl(
        lang,
        "3. Structural Irregularities (TBDY 2018 Table 3.6 — A1..B3)",
        "3. Bina Düzensizlikleri (TBDY 2018 Tablo 3.6 — A1..B3)",
    )
    return _section(sec_title, parts)


_NON_SEISMIC_COMBO_RE = re.compile(
    r"(?:1\.4\s*G|1\.6\s*Q|GRAV|TEMP|THERM|DEAD|LIVE|SELF)", re.IGNORECASE
)
_SEISMIC_COMBO_RE = re.compile(
    r"(?:SPEC|RSX|RSY|SEIS|EQX|EQY|\bEX\b|\bEY\b)", re.IGNORECASE
)


def _classify_combination_roles(report: Mapping[str, Any]) -> tuple[set[str], set[str]]:
    """Collect authoritative seismic and non-seismic combination names generically."""
    seismic_set: set[str] = set()
    non_seismic_set: set[str] = set()
    r = _m(report)

    def _absorb_plan(plan: Mapping[str, Any]) -> None:
        if not plan:
            return
        groups = _m(_m(plan.get("design_assignment")).get("groups")) or _m(plan.get("design_groups"))
        for gname in ("ductile", "capacity", "seismic", "earthquake"):
            for item in _seq(groups.get(gname)):
                s = _text(item).strip()
                if s:
                    seismic_set.add(s)
        for gname in ("gravity", "service"):
            for item in _seq(groups.get(gname)):
                s = _text(item).strip()
                if s:
                    non_seismic_set.add(s)
        for c in _seq(plan.get("combinations")):
            cm = _m(c)
            cname = _text(cm.get("name")).strip()
            if not cname:
                continue
            sem = _text(cm.get("force_semantics")).strip().upper()
            role = _text(cm.get("role") or cm.get("family")).strip().lower()
            if sem == "SCALAR_COMPONENT_ENVELOPE" or role in ("ductile", "capacity", "seismic", "earthquake"):
                seismic_set.add(cname)
            elif role in ("gravity", "service"):
                non_seismic_set.add(cname)

    _absorb_plan(_m(_m(r.get("column_axial")).get("combination_plan")))
    aset = _m(r.get("analysis_setup"))
    _absorb_plan(_m(aset.get("combination_plan")))
    _absorb_plan(aset)
    for cname, role in _m(aset.get("combination_roles")).items():
        cs = _text(cname).strip()
        rl = _text(role).strip().lower()
        if not cs:
            continue
        if any(tok in rl for tok in ("seis", "ductile", "capacity", "earthq", "spec")):
            seismic_set.add(cs)
        elif any(tok in rl for tok in ("grav", "serv", "temp", "dead", "live")):
            non_seismic_set.add(cs)

    for j in _seq(_get(r, "r10_live", "scwb_joints")):
        jm = _m(j)
        for s in _seq(_m(jm.get("low_axial_exception")).get("seismic_combinations")):
            st = _text(s).strip()
            if st:
                seismic_set.add(st)
        for c in _seq(_m(jm.get("seismic_axial_interval_check")).get("cases")):
            st = _text(_m(c).get("combination")).strip()
            if st:
                seismic_set.add(st)

    pf = _m(r.get("preflight_model_audit")) or _m(_m(r.get("analysis_setup_reconciliation")).get("preflight_model_audit"))
    for chk in _seq(pf.get("checks")):
        cm = _m(chk)
        if _text(cm.get("id") or cm.get("check_id")) in ("combination_book", "combination_coefficients"):
            det = _m(cm.get("details"))
            for row in _seq(det.get("flattened_seismic_combos")):
                st = _text(_m(row).get("combination")).strip()
                if st:
                    seismic_set.add(st)
            for ts in _seq(det.get("two_stage_coefficient_audits")):
                for row in _seq(_m(ts).get("flattened_seismic_combos")):
                    st = _text(_m(row).get("combination")).strip()
                    if st:
                        seismic_set.add(st)

    non_seismic_set -= seismic_set
    return seismic_set, non_seismic_set


def _combo_seismic_role(name: str, seismic_set: set[str], non_seismic_set: set[str]) -> str:
    cname = _text(name).strip()
    if not cname or cname == "—":
        return "UNKNOWN"
    if cname in seismic_set:
        return "SEISMIC"
    if cname in non_seismic_set:
        return "NON_SEISMIC"
    if seismic_set:
        return "NON_SEISMIC"
    if _SEISMIC_COMBO_RE.search(cname):
        return "SEISMIC"
    if _NON_SEISMIC_COMBO_RE.search(cname):
        return "NON_SEISMIC"
    return "UNKNOWN"


# ---------------- Chapter 4 Additions: Column Axial & Capacity Shear / Confinement ----------------

def build_column_engineering(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    seismic_set, non_seismic_set = _classify_combination_roles(r)
    axial_tbl = _m(r.get("project_seismic_axial_table"))
    axial_rows = _seq(axial_tbl.get("rows"))
    axial_exceed = 0
    axial_max: float | None = None
    axial_ranked: list[tuple[float, list[Any]]] = []
    for row in axial_rows:
        rs = _seq(row)
        use = _num(rs[13] if len(rs) > 13 else None)
        if use is not None:
            if use > 100.0:
                axial_exceed += 1
            if axial_max is None or use > axial_max:
                axial_max = use
        axial_ranked.append((use if use is not None else -1e18, rs))
    axial_ranked.sort(key=lambda x: x[0], reverse=True)
    axial_idx = (0, 1, 2, 5, 11, 12, 13, 16)
    axial_top = [[rs[i] if i < len(rs) else "" for i in axial_idx] for _, rs in axial_ranked[:15]]

    per_member = _m(_get(r, "r10_live", "per_member"))
    shear_evaluated = 0
    shear_exceed = 0
    shear_max: float | None = None
    shear_basis_selected = 0
    shear_basis_template = 0
    shear_exceed_ids: list[str] = []
    shear_members: list[dict[str, Any]] = []
    gov_combos: set[str] = set()
    shear_seismic_gov = 0
    shear_non_seismic_gov = 0
    spectral_shear_eval = 0
    spectral_shear_exc = 0
    d_limited_cnt = 0
    for mid, pm in per_member.items():
        if not isinstance(pm, Mapping):
            continue
        conf = _m(pm.get("confinement_regions"))
        cts = _m(pm.get("column_transverse_and_shear"))
        eng_cap = _m(cts.get("engineer_capacity_shear_ve"))
        eng_axes = _m(eng_cap.get("axes"))
        if eng_axes:
            axes = eng_axes
            shear_basis_selected += 1
        else:
            eng_cap = _m(cts.get("capacity_shear_ve"))
            axes = _m(eng_cap.get("axes"))
            if axes:
                shear_basis_template += 1
        spec_sh = _m(
            eng_cap.get("assigned_spectral")
            or eng_cap.get("spectral_shear")
            or cts.get("spectral_shear")
            or cts.get("engineer_spectral_shear")
        )
        spec_d_limited = False
        spec_best_u: float | None = None
        spec_best_vd: float | None = None
        spec_best_ve: float | None = None
        spec_best_vr: float | None = None
        spec_best_combo = ""
        if spec_sh:
            spectral_shear_eval += 1
            for ax in _m(spec_sh.get("axes")).values():
                for c_row in _seq(_m(ax).get("cases")):
                    c_row = _m(c_row)
                    cap_ctrl = _m(c_row.get("cap_control"))
                    vr_used = _num(c_row.get("vr_used_kn")) or _num(c_row.get("vr_ts500_min_kn"))
                    if cap_ctrl.get("status") == "SAME_SOURCE_MODEL_CONTROL" and _num(cap_ctrl.get("bounded_ve_kn")) is not None:
                        ve_eff = _num(cap_ctrl.get("bounded_ve_kn"))
                        spec_d_limited = True
                    else:
                        ve_eff = _num(c_row.get("ve_upper_kn"))
                    u_sp = (ve_eff / vr_used) if (ve_eff is not None and vr_used is not None and vr_used > 0) else _num(c_row.get("utilization_ts500"))
                    if u_sp is not None and (spec_best_u is None or u_sp > spec_best_u):
                        spec_best_u = u_sp
                        spec_best_vd = _num(c_row.get("vd_floor_kn"))
                        spec_best_ve = ve_eff
                        spec_best_vr = vr_used
                        spec_best_combo = _text(c_row.get("combination"))
            if spec_d_limited or spec_sh.get("d_reduction_applied") is True:
                d_limited_cnt += 1
                spec_d_limited = True
            if spec_best_u is not None and spec_best_u > 1.0:
                spectral_shear_exc += 1
        best_u: float | None = None
        best_vd: float | None = None
        best_ve: float | None = None
        best_vr: float | None = None
        best_combo = ""
        gravity_only_static = eng_cap.get("gravity_only_static_combos") is True
        if gravity_only_static and spec_best_u is not None:
            best_u = spec_best_u
            best_vd = spec_best_vd
            best_ve = spec_best_ve
            best_vr = spec_best_vr
            best_combo = spec_best_combo
        for ad in axes.values():
            if not isinstance(ad, Mapping):
                continue
            case_list = _seq(ad.get("cases")) or [ad]
            for c_row in case_list:
                c_row = _m(c_row)
                if gravity_only_static:
                    vd_val = _num(c_row.get("vd_floor_kn"))
                    vr_val = _num(c_row.get("vr_ts500_min_kn"))
                    u = (vd_val / vr_val) if (vd_val is not None and vr_val is not None and vr_val > 0) else None
                    ve_disp = vd_val
                else:
                    u = _num(c_row.get("utilization_ts500"))
                    ve_disp = _num(c_row.get("ve_scwb_scenario_kn")) or _num(c_row.get("ve_unreduced_kn"))
                if u is None:
                    continue
                if best_u is None or u > best_u:
                    best_u = u
                    best_vd = _num(c_row.get("vd_floor_kn"))
                    best_ve = ve_disp
                    best_vr = _num(c_row.get("vr_ts500_min_kn"))
                    best_combo = _text(c_row.get("combination"))
        combo_role = _combo_seismic_role(best_combo, seismic_set, non_seismic_set)
        if best_combo:
            gov_combos.add(best_combo)
        if best_u is not None:
            shear_evaluated += 1
            if combo_role == "SEISMIC":
                shear_seismic_gov += 1
            elif combo_role == "NON_SEISMIC":
                shear_non_seismic_gov += 1
            if best_u > 1.0:
                shear_exceed += 1
                shear_exceed_ids.append(str(mid))
            if shear_max is None or best_u > shear_max:
                shear_max = best_u
        shear_members.append({
            "member_id": str(mid),
            "longitudinal": _text(conf.get("longitudinal")),
            "end_ties": _text(conf.get("end_ties")),
            "middle_ties": _text(conf.get("middle_ties")),
            "lateral_leg_spacing_mm": _num(conf.get("lateral_leg_spacing_mm")),
            "lateral_leg_limit_mm": _num(conf.get("lateral_leg_limit_mm")),
            "vd_floor_kn": best_vd,
            "ve_kn": best_ve,
            "vr_kn": best_vr,
            "combination": best_combo,
            "combination_role": combo_role,
            "spectral_d_limited": spec_d_limited,
            "max_ve_vr": best_u,
        })
    shear_members.sort(
        key=lambda m: (1 if m["max_ve_vr"] is not None else 0, m["max_ve_vr"] if m["max_ve_vr"] is not None else -1e18),
        reverse=True,
    )
    shear_basis = "ENGINEER_SELECTED_CAGE" if shear_basis_selected > 0 else ("SCENARIO_TEMPLATE_CAGE" if shear_basis_template > 0 else "")
    shear_non_seismic_only = shear_evaluated > 0 and shear_seismic_gov == 0 and shear_non_seismic_gov > 0

    return {
        "axial": {
            "total": len(axial_rows),
            "exceedances": axial_exceed,
            "max_use_pct": axial_max,
            "top_rows": axial_top,
        },
        "shear_confinement": {
            "evaluated_count": shear_evaluated,
            "exceedances": shear_exceed,
            "exceedance_member_ids": shear_exceed_ids,
            "basis": shear_basis,
            "max_ve_vr_ratio": shear_max,
            "governing_combos": sorted(gov_combos),
            "seismic_governing_count": shear_seismic_gov,
            "non_seismic_governing_count": shear_non_seismic_gov,
            "non_seismic_governing_only": shear_non_seismic_only,
            "spectral_shear_evaluated": spectral_shear_eval,
            "spectral_shear_exceedances": spectral_shear_exc,
            "spectral_shear_d_limited_count": d_limited_cnt,
            "top_members": shear_members[:15],
        },
    }


def render_column_engineering_html(data: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    lang = normalize_report_lang(lang)
    data = _m(data)
    ax = _m(data.get("axial"))
    sh = _m(data.get("shear_confinement"))
    out: list[str] = []

    if _seq(ax.get("top_rows")):
        out.append(
            f'<h3>{_esc(_lbl(lang, "4.1 · Column Axial Load Check (TBDY 7.3.1.2 — Ndm ≤ 0.40 Ac fck · Top 15 Critical)", "4.1 · Kolon Eksenel Yük Kontrolü (TBDY 7.3.1.2 — Ndm ≤ 0.40 Ac fck · En Kritik 15)"))}</h3>'
        )
        out.append(_kv([
            (
                _lbl(lang, "Evaluated Columns", "Değerlendirilen Kolon"),
                _lbl(
                    lang,
                    f"{ax.get('total', 0)} · Exceedances (>100%): {ax.get('exceedances', 0)}",
                    f"{ax.get('total', 0)} · Aşım (>100%): {ax.get('exceedances', 0)}",
                ),
            ),
            (_lbl(lang, "Max Axial Ratio (%)", "Maksimum Eksenel Oran (%)"), _fmt(ax.get("max_use_pct"), 2)),
        ]))
        out.append(_table(
            [
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Column ID", "Kolon ID"),
                _lbl(lang, "Section", "Kesit"),
                _lbl(lang, "Combination", "Kombinasyon"),
                "Ndm (kN)",
                "0.40 Ac fck (kN)",
                _lbl(lang, "Ratio (%)", "Oran (%)"),
                _lbl(lang, "Decision", "Karar"),
            ],
            _seq(ax.get("top_rows")),
            _lbl(lang, "No data.", "Veri yok."),
        ))

    if _seq(sh.get("top_members")) and sh.get("evaluated_count"):
        basis_txt = sh.get("basis") or "—"
        out.append(
            f'<h3>{_esc(_lbl(lang, "4.2 · Column Shear Safety & Confinement Zone (Ve ≤ Vr — Top 15 Critical)", "4.2 · Kolon Kesme Güvenliği ve Sarılma Bölgesi (Ve ≤ Vr — En Kritik 15)"))}</h3>'
        )
        out.append(_kv([
            (
                _lbl(lang, "Evaluated Columns", "Değerlendirilen Kolon"),
                _lbl(
                    lang,
                    f"{sh.get('evaluated_count', 0)} · Exceedances (>1.0): {sh.get('exceedances', 0)}",
                    f"{sh.get('evaluated_count', 0)} · Aşım (>1.0): {sh.get('exceedances', 0)}",
                ),
            ),
            (_lbl(lang, "Shear Cage Basis", "Kesme Kafes Dayanağı"), basis_txt),
            (_lbl(lang, "Max Ve / Vr (TS 500)", "Maksimum Ve / Vr (TS 500)"), _fmt(sh.get("max_ve_vr_ratio"), 3)),
        ]))
        if sh.get("non_seismic_governing_only") is True:
            combos_txt = ", ".join(_seq(sh.get("governing_combos"))) or "static"
            spec_n = int(sh.get("spectral_shear_evaluated") or 0)
            dlim_n = int(sh.get("spectral_shear_d_limited_count") or 0)
            ns_en = (
                f"NON_SEISMIC_STATIC_SHEAR_BASIS: Governing Ve/Vr rows reflect non-seismic static combinations only "
                f"({combos_txt}) without signed seismic demand; seismic spectral/D-limited shear evaluated on {spec_n} columns "
                f"(D-limited={dlim_n})."
            )
            ns_tr = (
                f"NON_SEISMIC_STATIC_SHEAR_BASIS: Yönetici Ve/Vr satırları yalnızca deprem dışı statik kombinasyonlara dayanır "
                f"({combos_txt}); D-sınırlı spektral deprem kesmesi {spec_n} kolonda ayrıca izlenmektedir (D-sınırlı={dlim_n})."
            )
            out.append(f'<div class="banner"><strong>{_esc(_lbl(lang, ns_en, ns_tr))}</strong></div>')
        elif int(sh.get("non_seismic_governing_count") or 0) > 0:
            ns_cnt = int(sh.get("non_seismic_governing_count") or 0)
            s_cnt = int(sh.get("seismic_governing_count") or 0)
            dlim_n = int(sh.get("spectral_shear_d_limited_count") or 0)
            mix_en = f"Note: Governing Ve/Vr combo roles: {s_cnt} seismic, {ns_cnt} non-seismic static (D-limited spectral shear controls={dlim_n})."
            mix_tr = f"Not: Yönetici Ve/Vr kombinasyon rolleri: {s_cnt} depremli, {ns_cnt} deprem dışı statik (D-sınırlı spektral kesme={dlim_n})."
            out.append(f'<p class="muted">{_esc(_lbl(lang, mix_en, mix_tr))}</p>')
        s_rows = [[
            m.get("member_id"),
            m.get("longitudinal") or "—",
            m.get("end_ties") or "—",
            m.get("middle_ties") or "—",
            f"{_fmt(m.get('lateral_leg_spacing_mm'), 0)} / {_fmt(m.get('lateral_leg_limit_mm'), 0)}",
            _fmt(m.get("ve_kn"), 1) or "—",
            _fmt(m.get("vr_kn"), 1) or "—",
            _fmt(m.get("max_ve_vr"), 3),
            (
                f"{m.get('combination') or '—'} [{m.get('combination_role')}]"
                if m.get("combination") and m.get("combination_role") in ("SEISMIC", "NON_SEISMIC")
                else (m.get("combination") or "—")
            ),
        ] for m in _seq(sh.get("top_members"))]
        out.append(_table(
            [
                _lbl(lang, "Column ID", "Kolon ID"),
                _lbl(lang, "Longitudinal", "Boyuna"),
                _lbl(lang, "End Ties", "Sarılma Etriye"),
                _lbl(lang, "Middle Ties", "Orta Etriye"),
                "a / a_lim (mm)",
                "Ve (kN)",
                "Vr (kN)",
                _lbl(lang, "Max Ve/Vr", "Maks Ve/Vr"),
                _lbl(lang, "Governing Case", "Yönetici Durum"),
            ],
            s_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
    return out


# ---------------- Chapter 5 Additions: Beam Rebar Schedule & Capacity Shear ----------------

def build_beam_engineering(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    beams = _seq(_get(r, "beam_r10", "beams"))
    rows: list[dict[str, Any]] = []
    shear_exceed = 0
    max_util: float | None = None
    for b in beams:
        if not isinstance(b, Mapping):
            continue
        ends = _m(b.get("ends"))
        i_sel = _m(_m(ends.get("I")).get("engineer_selection"))
        j_sel = _m(_m(ends.get("J")).get("engineer_selection"))
        ve = _num(_get(b, "engineer_shear_ve", "scenario_ve_kn"))
        stirrup = _text(_get(b, "engineer_stirrups", "confinement", "label"))
        util = _num(_get(b, "engineer_stirrups", "confinement", "utilization_conservative"))
        if util is None:
            util = _num(_get(b, "engineer_stirrups", "confinement", "utilization"))
        if util is not None:
            if util > 1.0:
                shear_exceed += 1
            if max_util is None or util > max_util:
                max_util = util
        rows.append({
            "member_id": _text(b.get("member_id")),
            "label": _text(b.get("label")),
            "story": _text(b.get("story")),
            "section_name": _text(b.get("section_name")),
            "I_top": _text(i_sel.get("top_label") or i_sel.get("top")),
            "I_bot": _text(i_sel.get("bottom_label") or i_sel.get("bot")),
            "J_top": _text(j_sel.get("top_label") or j_sel.get("top")),
            "J_bot": _text(j_sel.get("bottom_label") or j_sel.get("bot")),
            "ve_kn": ve,
            "stirrup": stirrup,
            "shear_util": util,
        })
    rows.sort(
        key=lambda x: (2, x["shear_util"]) if x["shear_util"] is not None else ((1, x["ve_kn"]) if x["ve_kn"] is not None else (0, -1e18)),
        reverse=True,
    )
    end_tbl = _m(r.get("beam_end_shear_table"))
    return {
        "rebar_and_shear": {
            "total_beams": len(rows),
            "max_shear_util": max_util,
            "shear_exceedances": shear_exceed,
            "rows": rows[:20],
        },
        "end_shear_table": {
            "headers": _seq(end_tbl.get("headers")),
            "rows": _seq(end_tbl.get("rows"))[:10],
            "note": _text(end_tbl.get("note")),
        },
    }


def render_beam_engineering_html(data: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    lang = normalize_report_lang(lang)
    data = _m(data)
    rs = _m(data.get("rebar_and_shear"))
    et = _m(data.get("end_shear_table"))
    out: list[str] = []

    if _seq(rs.get("rows")):
        out.append(
            f'<h3>{_esc(_lbl(lang, "5.1 · Beam Selected Reinforcement & Shear Safety (Ve ≤ Vr — Top 20 Critical)", "5.1 · Kiriş Seçilen Donatılar ve Kesme Güvenliği (Ve ≤ Vr — En Kritik 20)"))}</h3>'
        )
        out.append(_kv([
            (
                _lbl(lang, "Selected Beams", "Seçilen Kiriş Sayısı"),
                _lbl(
                    lang,
                    f"{rs.get('total_beams', 0)} · Shear Exceedances (>1.0): {rs.get('shear_exceedances', 0)}",
                    f"{rs.get('total_beams', 0)} · Kesme Aşımı (>1.0): {rs.get('shear_exceedances', 0)}",
                ),
            ),
            (_lbl(lang, "Max Shear Ratio (Ve/Vr)", "Maksimum Kesme Oranı (Ve/Vr)"), _fmt(rs.get("max_shear_util"), 3)),
        ]))
        b_rows = [[
            f"{b.get('label')} / {b.get('member_id')}",
            b.get("story"),
            b.get("section_name"),
            f"{b.get('I_top') or '—'} / {b.get('I_bot') or '—'}",
            f"{b.get('J_top') or '—'} / {b.get('J_bot') or '—'}",
            b.get("stirrup") or "—",
            _fmt(b.get("ve_kn"), 1),
            _fmt(b.get("shear_util"), 3),
        ] for b in _seq(rs.get("rows"))]
        out.append(_table(
            [
                _lbl(lang, "Beam / ID", "Kiriş / ID"),
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Section", "Kesit"),
                _lbl(lang, "Left (Top / Bot)", "Sol (Üst / Alt)"),
                _lbl(lang, "Right (Top / Bot)", "Sağ (Üst / Alt)"),
                _lbl(lang, "Confinement Stirrups", "Sarılma Etriye"),
                "Ve (kN)",
                "Ve/Vr",
            ],
            b_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
    if _seq(et.get("rows")):
        out.append(
            f'<h3>{_esc(_lbl(lang, "5.2 · Beam End Capacity Shear Detail Check (TBDY 7.4.5)", "5.2 · Kiriş Uç Kapasite Kesmesi Detay Kontrolü (TBDY 7.4.5)"))}</h3>'
        )
        out.append(_table(_seq(et.get("headers")), _seq(et.get("rows")), _lbl(lang, "No data.", "Veri yok.")))
    return out


# ---------------- Chapter 6 Additions: Shear Wall Boundary Zones (TBDY 7.6.5) ----------------

def build_wall_boundaries_summary(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    piers = _seq(_get(r, "building_design", "wall_boundaries", "piers"))
    rows: list[dict[str, Any]] = []
    for p in piers:
        if not isinstance(p, Mapping):
            continue
        hb = _m(p.get("height_branches"))
        branch = _m(hb.get("LOWEST_MODELLED_WALL_BASE"))
        if not branch and hb:
            branch = next((_m(v) for v in hb.values() if isinstance(v, Mapping)), {})
        acd = _m(p.get("adopted_constant_detail"))
        rows.append({
            "pier": _text(p.get("pier") or p.get("pier_id") or p.get("name")),
            "lw_mm": _num(p.get("length_mm") or p.get("lw_mm")),
            "bw_mm": _num(p.get("thickness_mm") or p.get("bw_mm")),
            "hw_over_lw": _num(branch.get("hw_over_lw")),
            "minimum_hcr_mm": _num(branch.get("minimum_hcr_mm")),
            "ends_required": branch.get("ends_required"),
            "end_width_mm": _num(acd.get("end_width_mm")),
            "bars_per_end": acd.get("bars_per_end"),
            "diameter_mm": _num(acd.get("diameter_mm")),
            "provided_as_per_end_mm2": _num(acd.get("provided_as_per_end_mm2")),
            "minimum_as_per_end_mm2": _num(acd.get("minimum_as_per_end_mm2")),
            "pitch_limit_mm": _num(acd.get("pitch_limit_mm")),
            "foundation_tie_continuation_min_mm": _num(p.get("foundation_tie_continuation_min_mm")),
        })
    return {"piers": rows, "count": len(rows)}


def render_wall_boundaries_html(data: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    lang = normalize_report_lang(lang)
    data = _m(data)
    piers = _seq(data.get("piers"))
    if not piers:
        return []
    rows = [[
        p.get("pier"),
        f"{_fmt(p.get('lw_mm'), 0)} × {_fmt(p.get('bw_mm'), 0)}" if p.get("lw_mm") else "—",
        _fmt(p.get("hw_over_lw"), 2),
        _fmt(p.get("minimum_hcr_mm"), 0),
        _lbl(lang, "Yes", "Evet") if p.get("ends_required") else _lbl(lang, "No", "Hayır"),
        _fmt(p.get("end_width_mm"), 0),
        f"{p.get('bars_per_end')}Φ{_fmt(p.get('diameter_mm'), 0)}" if p.get("bars_per_end") else "—",
        f"{_fmt(p.get('provided_as_per_end_mm2'), 0)} / {_fmt(p.get('minimum_as_per_end_mm2'), 0)}",
        _fmt(p.get("pitch_limit_mm"), 0),
        _fmt(p.get('foundation_tie_continuation_min_mm'), 0),
    ] for p in piers]
    heading = _lbl(
        lang,
        "6.2 · Wall Boundary Zone & Critical Height (TBDY 7.6.5)",
        "6.2 · Perde Başlık Bölgesi ve Kritik Yükseklik (TBDY 7.6.5)",
    )
    return [
        f"<h3>{_esc(heading)}</h3>",
        _table(
            [
                _lbl(lang, "Pier", "Perde"),
                "lw × bw (mm)",
                "Hw/lw",
                "H_cr (mm)",
                _lbl(lang, "Boundary Req.", "Başlık Gerekli"),
                "u_b (mm)",
                _lbl(lang, "Boundary Rebar", "Başlık Donatı"),
                "As / As_min (mm²)",
                "s_max (mm)",
                _lbl(lang, "Foundation Cont. (mm)", "Temel Devamı (mm)"),
            ],
            rows,
            _lbl(lang, "No data.", "Veri yok."),
        ),
    ]


def build_wall_overturning_alpha_s(report: Mapping[str, Any]) -> dict[str, Any]:
    batch = _m(_get(report, "building_design", "wall_sections", "batch"))
    rows = _seq(batch.get("rows"))
    base_reactions = _seq(_m(batch.get("modal_base")).get("base_reactions"))
    eq_forces = _m(report.get("equivalent_storey_forces"))
    eq_dirs = _seq(eq_forces.get("directions"))
    v08_dirs = _seq(_m(report.get("modal_base_shear_scaling")).get("directions"))

    super_rows = [_m(row) for row in rows if str(_m(row).get("pier") or "").startswith("P")]

    def _base_moment(axis: str) -> float | None:
        for br in base_reactions:
            b = _m(br)
            if _text(b.get("direction")) == axis:
                return _num(b.get("native_moment_knm"))
        return None

    # Discover elevation-ordered stories dynamically (no hardcoded model story names).
    story_elev: dict[str, float] = {}
    for d in eq_dirs:
        for row in _seq(_m(d).get("rows")):
            rr = _m(row)
            sname = _text(rr.get("story"))
            h = _num(rr.get("height_above_base_m"))
            if sname and h is not None and sname not in story_elev:
                story_elev[sname] = h
    ordered_levels = [name for name, _ in sorted(story_elev.items(), key=lambda kv: kv[1])]
    if ordered_levels:
        base_level = ordered_levels[0]
        upper_level = ordered_levels[1] if len(ordered_levels) > 1 else None
    else:
        seen_levels = sorted({_text(r.get("story")) for r in super_rows if _text(r.get("story"))})
        base_level = seen_levels[0] if seen_levels else ""
        upper_level = seen_levels[1] if len(seen_levels) > 1 else None

    z_cut: float | None = story_elev.get(base_level)
    if z_cut is None:
        z_cut = 5.15

    def _ratio(axis: str) -> float:
        for v in v08_dirs:
            vv = _m(v)
            if _text(vv.get("axis")) == axis:
                r = _num(vv.get("modal_to_equivalent_ratio"))
                if r is not None:
                    return r
        return 1.0

    def _upper_m0(axis: str) -> float | None:
        total = 0.0
        found = False
        for d in eq_dirs:
            dd = _m(d)
            if _text(dd.get("axis")) != axis:
                continue
            for row in _seq(dd.get("rows")):
                rr = _m(row)
                h = _num(rr.get("height_above_base_m"))
                if h is None or h <= z_cut:
                    continue
                fi = _num(rr.get("fi_kn")) or 0.0
                total += abs(fi) * max(0.0, h - z_cut)
                found = True
        return (total * _ratio(axis)) if found else None

    table_rows: list[list[Any]] = []
    bases: list[str] = []
    target_levels = [lvl for lvl in (upper_level, base_level) if lvl]
    for level in target_levels:
        lr = [r for r in super_rows if _text(r.get("story")) == level]
        if not lr:
            continue
        m_dev_x = sum(_num(_get(r, "overturning", "X", "magnitude_knm")) or 0.0 for r in lr)
        m_dev_y = sum(_num(_get(r, "overturning", "Y", "magnitude_knm")) or 0.0 for r in lr)
        pier_names = sorted({str(r.get("pier")) for r in lr})

        if level == base_level:
            m0_x = _base_moment("X")
            m0_y = _base_moment("Y")
            basis = f"{level}: Modal Taban Reaksiyonu (M_0)"
        else:
            m0_x = _upper_m0("X")
            m0_y = _upper_m0("Y")
            basis = f"{level}: Üstyapı Tabanı Modal Ölçekli M_0"
        if basis not in bases:
            bases.append(basis)

        alpha_x = (m_dev_x / m0_x) if (m0_x is not None and m0_x > 0) else None
        alpha_y = (m_dev_y / m0_y) if (m0_y is not None and m0_y > 0) else None

        vals = [a for a in (alpha_x, alpha_y) if a is not None]
        if vals:
            amin = min(vals)
            if amin >= 0.75:
                cls = "≥0.75 Perdeli"
            elif amin >= 0.40:
                cls = "0.40–0.75 Karma"
            else:
                cls = "<0.40 Çerçeve Baskın (TBDY 4.3.4.5)"
        else:
            cls = "—"

        table_rows.append([
            level,
            ", ".join(pier_names),
            _fmt(m_dev_x, 1),
            _fmt(m0_x, 1),
            _fmt(alpha_x * 100.0 if alpha_x is not None else None, 1),
            _fmt(m_dev_y, 1),
            _fmt(m0_y, 1),
            _fmt(alpha_y * 100.0 if alpha_y is not None else None, 1),
            cls,
        ])

    return {"rows": table_rows, "bases": bases}


_ALPHA_S_EN_PHRASES: tuple[tuple[str, str], ...] = (
    ("≥0.75 Perdeli", "≥0.75 Wall System"),
    ("0.40–0.75 Karma", "0.40–0.75 Dual System"),
    ("<0.40 Çerçeve Baskın (TBDY 4.3.4.5)", "<0.40 Frame-Dominant (TBDY 4.3.4.5)"),
    ("Modal Taban Reaksiyonu (M_0)", "Modal Base Reaction (M_0)"),
    ("Üstyapı Tabanı Modal Ölçekli M_0", "Upper-Structure Base Modal-Scaled M_0"),
)


def _translate_alpha_s_text(value: Any, *, lang: str) -> str:
    txt = _text(value)
    if not txt or lang == "tr":
        return txt
    en_txt = txt
    for tr_phrase, en_phrase in _ALPHA_S_EN_PHRASES:
        if tr_phrase in en_txt:
            en_txt = en_txt.replace(tr_phrase, en_phrase)
    if lang == "bilingual":
        return f"{txt} / {en_txt}" if en_txt != txt else txt
    return en_txt


def render_wall_overturning_alpha_s_html(data: Mapping[str, Any], *, lang: str = "en") -> list[str]:
    lang = normalize_report_lang(lang)
    d = _m(data)
    table_rows = _seq(d.get("rows"))
    if not table_rows:
        return []
    headers = [
        _lbl(lang, "Level", "Seviye"),
        _lbl(lang, "Walls", "Perdeler"),
        "ΣM_dev,X (kNm)", "M_0,X (kNm)", "α_S,X (%)",
        "ΣM_dev,Y (kNm)", "M_0,Y (kNm)", "α_S,Y (%)",
        _lbl(lang, "System Class", "Sistem Sınıfı"),
    ]
    disp_rows = [
        [
            *_seq(row)[:-1],
            _translate_alpha_s_text(_seq(row)[-1], lang=lang),
        ] if len(_seq(row)) >= 1 else []
        for row in table_rows
    ]
    alpha_heading = _lbl(
        lang,
        "6.3 · Wall Overturning Moment Ratio (α_S = ΣM_dev / M_0 — TBDY 4.3.4.5)",
        "6.3 · Perde Devrilme Momenti Oranı (α_S = ΣM_dev / M_0 — TBDY 4.3.4.5)",
    )
    out = [
        f"<h3>{_esc(alpha_heading)}</h3>",
        _table(headers, disp_rows, _lbl(lang, "No data.", "Veri yok.")),
    ]
    bases = _seq(d.get("bases"))
    if bases:
        basis_txt = "; ".join(_translate_alpha_s_text(b, lang=lang) for b in bases)
        out.append(f'<p class="muted">{_esc(_lbl(lang, "M_0 basis: ", "M_0 dayanağı: ") + basis_txt)}</p>')
    return out


# ---------------- Chapter 7: Beam-Column Joint Shear (TBDY 7.5.2) & SCWB (TBDY 7.3.5) ----------------

def build_joints_and_scwb(report: Mapping[str, Any]) -> dict[str, Any]:
    r = _m(report)
    jt = _m(r.get("joint_shear_table"))
    jrows = _seq(jt.get("rows"))
    jheaders = [_text(h).strip().lower() for h in _seq(jt.get("headers"))]
    pct_idx: int | None = None
    dec_idx: int | None = None
    if jheaders:
        for idx, h in enumerate(jheaders):
            if pct_idx is None and ("ve / vmax" in h or "ve/vmax" in h):
                pct_idx = idx
            if dec_idx is None and "decision" in h:
                dec_idx = idx
    else:
        pct_idx = 11
        dec_idx = 12
    j_exceed = 0
    j_max: float | None = None
    j_cats = {"proven_vkol": 0, "screening_vkol_zero": 0, "wall_coupled_hold": 0, "unverified_face_offsets": 0, "other": 0}
    ranked: list[tuple[float, list[Any]]] = []
    for row in jrows:
        rs = _seq(row)
        pct = _num(rs[pct_idx] if (pct_idx is not None and len(rs) > pct_idx) else None)
        dec = _text(rs[dec_idx] if (dec_idx is not None and len(rs) > dec_idx) else "").lower()
        if "face offsets unverified" in dec:
            j_cats["unverified_face_offsets"] += 1
        elif "wall panel at joint" in dec:
            j_cats["wall_coupled_hold"] += 1
        elif "proven geometry & vkol" in dec or ("vkol open" not in dec and "c29 bar-clash" in dec):
            j_cats["proven_vkol"] += 1
        elif "vkol open" in dec:
            j_cats["screening_vkol_zero"] += 1
        else:
            j_cats["other"] += 1
        if pct is not None:
            if pct > 100.0:
                j_exceed += 1
            if j_max is None or pct > j_max:
                j_max = pct
        ranked.append((pct if pct is not None else -1e18, rs))
    ranked.sort(key=lambda x: x[0], reverse=True)
    if jheaders:
        def _hdr_idx(needle: str, fallback: int) -> int:
            for i, h in enumerate(jheaders):
                if needle in h:
                    return i
            return fallback
        j_idx = (
            _hdr_idx("storey", 0),
            _hdr_idx("column", 1),
            _hdr_idx("joint", 2),
            _hdr_idx("enclosure", 4),
            _hdr_idx("bj", 5),
            _hdr_idx("governing ve", 9),
            _hdr_idx("vmax (kn)", 10),
            pct_idx if pct_idx is not None else 11,
            dec_idx if dec_idx is not None else 12,
        )
    else:
        j_idx = (0, 1, 2, 4, 5, 9, 10, 11, 12)
    j_top = [[rs[i] if i < len(rs) else "" for i in j_idx] for _, rs in ranked[:20]]

    seismic_set, non_seismic_set = _classify_combination_roles(r)
    scwb_joints = _seq(_get(r, "r10_live", "scwb_joints"))
    raw_scwb_count = len(scwb_joints)
    seen_scwb_keys: set[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = set()
    recs: list[dict[str, Any]] = []
    exempt_count = 0
    satisfied_count = 0
    below_count = 0
    boundary_count = 0
    exclusive_counts = {
        "EXEMPT": 0,
        "CONDITIONAL_SATISFIED": 0,
        "BELOW_1_0": 0,
        "BOUNDARY_REVIEW": 0,
        "BLOCKED_DEPENDENCY": 0,
        "UNCLASSIFIED": 0,
    }
    exempt_and_satisfied = 0
    min_ratio: float | None = None
    scwb_gov_combos: set[str] = set()
    scwb_seismic_gov = 0
    scwb_non_seismic_gov = 0
    single_col_joint_cnt = 0
    sai_eval = 0
    sai_suff = 0
    sai_inc = 0
    sai_min_ratio: float | None = None
    sai_combos: set[str] = set()
    for j in scwb_joints:
        if not isinstance(j, Mapping):
            continue
        jid_txt = _text(j.get("joint_id"))
        dir_txt = _text(j.get("direction"))
        col_tuple = tuple(sorted(str(x) for x in _seq(j.get("column_ids"))))
        beam_tuple = tuple(sorted(str(x) for x in _seq(j.get("beam_ids"))))
        dedup_key = (jid_txt, dir_txt, col_tuple, beam_tuple)
        if dedup_key in seen_scwb_keys:
            continue
        seen_scwb_keys.add(dedup_key)
        sel = _m(j.get("engineer_selected_scwb"))
        has_sel = bool(sel)
        src = sel if has_sel else j

        # Pick the exact governing case so (sum_mrc, sum_mrb, norm_ratio, satisfied) come from ONE consistent case+sign!
        gov_case: Mapping[str, Any] = {}
        cases = _seq(src.get("cases"))
        if cases:
            best_c = None
            best_r = None
            for c in cases:
                cm = _m(c)
                cr = _num(cm.get("normalized_reference_ratio"))
                if cr is not None and (best_r is None or cr < best_r):
                    best_r = cr
                    best_c = cm
            if best_c is not None:
                gov_case = best_c

        ratio = _num(gov_case.get("normalized_reference_ratio"))
        if ratio is None:
            ratio = _num(src.get("sampled_minimum_normalized_ratio"))
        if ratio is None:
            ratio = _num(j.get("sampled_minimum_normalized_ratio"))
        sum_mrc = _num(gov_case.get("sum_mrc_reference_knm"))
        if sum_mrc is None:
            sum_mrc = _num(src.get("sampled_minimum_column_sum_knm"))
        sum_mrb = _num(gov_case.get("sum_mrb_reference_knm"))
        if sum_mrb is None:
            sum_mrb = _num(src.get("sampled_minimum_beam_sum_knm"))

        ex_raw = j.get("low_axial_exception")
        top_single_exempt = j.get("tbdy_7_3_5_3_b_exempt") is True
        exempt = top_single_exempt or (bool(ex_raw.get("exempt")) if isinstance(ex_raw, Mapping) else bool(ex_raw))
        ex_status = _text(ex_raw.get("status")).strip() if isinstance(ex_raw, Mapping) else ""
        if top_single_exempt or ex_status == "NOT_A_TWO_COLUMN_JOINT" or len(col_tuple) < 2:
            single_col_joint_cnt += 1

        sai = _m(j.get("seismic_axial_interval_check"))
        if sai:
            sai_eval += 1
            if sai.get("sufficient") is True or _text(sai.get("status")).strip() == "SCWB_EQ_7_3_INTERVAL_SUFFICIENT":
                sai_suff += 1
            else:
                sai_inc += 1
            sai_r = _num(sai.get("minimum_ratio_lower"))
            if sai_r is not None and (sai_min_ratio is None or sai_r < sai_min_ratio):
                sai_min_ratio = sai_r
            sai_c = _text(sai.get("governing_combination")).strip()
            if sai_c:
                sai_combos.add(sai_c)

        # Do NOT fall back to template scenario_reference_satisfied=False when engineer_selected_scwb has None (boundary review)!
        if has_sel:
            sat = gov_case.get("reference_satisfied") if gov_case else sel.get("reference_satisfied")
            case_st = _text(gov_case.get("status"))
        else:
            sat = j.get("scenario_reference_satisfied")
            case_st = _text(j.get("status"))

        if exempt:
            exempt_count += 1
        if sat is True:
            satisfied_count += 1
        elif sat is None and (not exempt) and ("BOUNDARY" in case_st.upper() or (ratio is not None and ratio >= 1.0)):
            boundary_count += 1
        if (not exempt) and ratio is not None and ratio < 1.0:
            below_count += 1
        if (not exempt) and ratio is not None and (min_ratio is None or ratio < min_ratio):
            min_ratio = ratio
        if exempt:
            exclusive = "EXEMPT"
            if sat is True:
                exempt_and_satisfied += 1
        elif sat is True:
            exclusive = "CONDITIONAL_SATISFIED"
        elif ratio is not None and ratio < 1.0:
            exclusive = "BELOW_1_0"
        elif sat is None and ("BOUNDARY" in case_st.upper() or (ratio is not None and ratio >= 1.0)):
            exclusive = "BOUNDARY_REVIEW"
        elif "BLOCKED" in case_st.upper() or "BLOCKED" in _text(j.get("status")).upper():
            exclusive = "BLOCKED_DEPENDENCY"
        else:
            exclusive = "UNCLASSIFIED"
        exclusive_counts[exclusive] = exclusive_counts.get(exclusive, 0) + 1

        gov_label = ""
        gov_combo_name = ""
        if gov_case:
            gov_combo_name = _text(gov_case.get("output_case")).strip()
            sgn = gov_case.get("rotation_sign")
            sgn_txt = f" ({'+' if sgn == 1 else '-'})" if sgn in (1, -1) else ""
            gov_label = f"{gov_combo_name}{sgn_txt}"
        if gov_combo_name:
            scwb_gov_combos.add(gov_combo_name)
            role = _combo_seismic_role(gov_combo_name, seismic_set, non_seismic_set)
            if role == "SEISMIC":
                scwb_seismic_gov += 1
            elif role == "NON_SEISMIC":
                scwb_non_seismic_gov += 1

        recs.append({
            "joint_id": _text(j.get("joint_id")),
            "column_ids": ", ".join(str(x) for x in _seq(j.get("column_ids"))),
            "beam_ids": ", ".join(str(x) for x in _seq(j.get("beam_ids"))),
            "direction": _text(j.get("direction")),
            "governing_case": gov_label or "—",
            "sum_mrc": sum_mrc,
            "sum_mrb": sum_mrb,
            "norm_ratio": ratio,
            "exempt": exempt,
            "satisfied": sat,
            "exclusive_disposition": exclusive,
            "case_status": case_st,
            "status": _text(j.get("status")),
        })
    recs.sort(key=lambda x: (1 if x["exempt"] else 0, 1 if x["norm_ratio"] is None else 0, x["norm_ratio"] if x["norm_ratio"] is not None else 1e18))
    scwb_non_seismic_only = len(scwb_gov_combos) > 0 and scwb_seismic_gov == 0 and scwb_non_seismic_gov > 0
    scwb_basis_status = (
        "HOLD_NON_SEISMIC_SCWB_BASIS"
        if scwb_non_seismic_only
        else ("PARTIAL_SINGLE_COLUMN_JOINTS" if single_col_joint_cnt > 0 else "OK")
    )

    return {
        "joint_shear": {
            "total": len(jrows),
            "exceedances": j_exceed,
            "max_pct": j_max,
            "category_counts": j_cats,
            "status": _text(jt.get("status")),
            "note": _text(jt.get("note")),
            "slab_steel_participation_included": False,
            "qualification_status": "HOLD_SLAB_STEEL_EXCLUDED_CONDITIONAL",
            "rebar_basis": "ENGINEER_SELECTED_CANDIDATE_CAGE",
            "top_rows": j_top,
        },
        "scwb": {
            "total": len(recs),
            "raw_entry_count": raw_scwb_count,
            "exempt_count": exempt_count,
            "satisfied_count": satisfied_count,
            "below_1_0_count": below_count,
            "boundary_review_count": boundary_count,
            "exclusive_disposition_counts": exclusive_counts,
            "exempt_and_satisfied_count": exempt_and_satisfied,
            "min_ratio_non_exempt": min_ratio,
            "governing_combos": sorted(scwb_gov_combos),
            "seismic_governing_count": scwb_seismic_gov,
            "non_seismic_governing_count": scwb_non_seismic_gov,
            "non_seismic_governing_only": scwb_non_seismic_only,
            "single_column_joint_count": single_col_joint_cnt,
            "scwb_basis_status": scwb_basis_status,
            "seismic_axial_interval_summary": {
                "evaluated_count": sai_eval,
                "sufficient_count": sai_suff,
                "inconclusive_count": sai_inc,
                "min_ratio_lower": sai_min_ratio,
                "governing_combos": sorted(sai_combos),
            },
            "slab_steel_participation_included": False,
            "qualification_status": "HOLD_SLAB_STEEL_EXCLUDED_CONDITIONAL",
            "rebar_basis": "ENGINEER_SELECTED_CANDIDATE_CAGE",
            "bottom_rows": recs[:20],
        },
    }


def render_joints_and_scwb_html(sec: Mapping[str, Any], *, lang: str = "en") -> str:
    lang = normalize_report_lang(lang)
    sec = _m(sec)
    js = _m(sec.get("joint_shear"))
    sc = _m(sec.get("scwb"))
    if not _seq(js.get("top_rows")) and not _seq(sc.get("bottom_rows")):
        return ""

    parts: list[str] = []
    if _seq(js.get("top_rows")):
        cats = _m(js.get("category_counts"))
        parts.append(
            f'<h3>{_esc(_lbl(lang, "7.1 · Beam-Column Joint Shear Safety (TBDY 7.5.2 — Ve ≤ Vmax · Top 20 Critical)", "7.1 · Kolon-Kiriş Birleşim Bölgesi Kesme Güvenliği (TBDY 7.5.2 — Ve ≤ Vmax · En Kritik 20)"))}</h3>'
        )
        parts.append(_kv([
            (
                _lbl(lang, "Total Joint·Axis", "Toplam Birleşim·Eksen"),
                _lbl(
                    lang,
                    f"{js.get('total', 0)} · Exceedances (>100%): {js.get('exceedances', 0)}",
                    f"{js.get('total', 0)} · Aşım (>100%): {js.get('exceedances', 0)}",
                ),
            ),
            (
                _lbl(lang, "Scope Partition (Reconciled)", "Kapsam Dağılımı (Tam Uzlaşma)"),
                _lbl(
                    lang,
                    f"Full Vkol proven: {cats.get('proven_vkol', 0)} · Vkol=0 screening (conservative): {cats.get('screening_vkol_zero', 0)} · Wall-coupled HOLD: {cats.get('wall_coupled_hold', 0)} · Unverified face offsets: {cats.get('unverified_face_offsets', 0)}",
                    f"Tam Vkol kanıtlı: {cats.get('proven_vkol', 0)} · Vkol=0 tarama (muhafazakâr): {cats.get('screening_vkol_zero', 0)} · Perde bağlı HOLD: {cats.get('wall_coupled_hold', 0)} · Yüz ofseti belirsiz: {cats.get('unverified_face_offsets', 0)}",
                ),
            ),
            (_lbl(lang, "Max Ve / Vmax (%)", "Maksimum Ve / Vmax (%)"), _fmt(js.get("max_pct"), 2)),
        ]))
        parts.append(_table(
            [
                _lbl(lang, "Storey", "Kat"),
                _lbl(lang, "Column / End", "Kolon / Uç"),
                _lbl(lang, "Joint·Axis", "Düğüm·Eksen"),
                _lbl(lang, "Enclosure (γj)", "Kuşatma (γj)"),
                "bj × h (mm)",
                "Ve (kN)",
                "Vmax (kN)",
                "Ve/Vmax (%)",
                _lbl(lang, "Decision", "Karar"),
            ],
            _seq(js.get("top_rows")),
            _lbl(lang, "No data.", "Veri yok."),
        ))
        js_note_tr = (
            "Not: Birleşim kesmesi Ve hesabı seçilen/aday kiriş donatı kafesine dayanır; "
            "efektif tabla döşeme üst donatısı dahil değildir (slab_steel_participation_included=false). "
            "formal_compliance=NOT_PROVEN."
        )
        js_note_en = (
            "Note: Joint shear Ve uses the selected/candidate beam reinforcement cage; "
            "effective slab top steel participation is excluded (slab_steel_participation_included=false). "
            "formal_compliance=NOT_PROVEN."
        )
        parts.append(f'<p class="muted">{_esc(_lbl(lang, js_note_en, js_note_tr))}</p>')

    if _seq(sc.get("bottom_rows")):
        raw_n = sc.get("raw_entry_count") or sc.get("total", 0)
        dedup_tr = f" (ham kolon-ucu satırı: {raw_n}, mükerrer temizlendi)" if raw_n != sc.get("total", 0) else ""
        dedup_en = f" (raw column-end rows: {raw_n}, deduplicated)" if raw_n != sc.get("total", 0) else ""
        parts.append(
            f'<h3>{_esc(_lbl(lang, "7.2 · Strong-Column Weak-Beam Check (SCWB — TBDY 7.3.5 — ΣMr_col ≥ 1.2 ΣMr_beam · Top 20 Critical)", "7.2 · Güçlü Kolon–Zayıf Kiriş Kontrolü (SCWB — TBDY 7.3.5 — ΣMr_kol ≥ 1.2 ΣMr_kir · En Kritik 20)"))}</h3>'
        )
        if sc.get("non_seismic_governing_only") is True:
            gov_c_txt = ", ".join(_seq(sc.get("governing_combos"))) or "static"
            ns_scwb_en = (
                f"HOLD_NON_SEISMIC_SCWB_BASIS: SCWB governing static combinations contain NO seismic combinations "
                f"(observed only: {gov_c_txt}). Seismic SCWB requires signed or interval seismic axial-moment verification."
            )
            ns_scwb_tr = (
                f"HOLD_NON_SEISMIC_SCWB_BASIS: SCWB yönetici statik kombinasyonları DEPREM kombinasyonu içermemektedir "
                f"(yalnızca gözlenen: {gov_c_txt}). Depremli SCWB için işaretli veya aralıklı deprem doğrulaması gerekir."
            )
            parts.append(f'<div class="banner"><strong>{_esc(_lbl(lang, ns_scwb_en, ns_scwb_tr))}</strong></div>')
        sai_sum = _m(sc.get("seismic_axial_interval_summary"))
        sai_eval_n = int(sai_sum.get("evaluated_count") or 0)
        single_col_n = int(sc.get("single_column_joint_count") or 0)
        slab_excl = sc.get("slab_steel_participation_included") is False
        sat_label_tr = (
            "koşullu sağlayan (HOLD — döşeme donatısı hariç)"
            if slab_excl
            else "sağlayan"
        )
        sat_label_en = (
            "conditionally satisfied (HOLD — slab steel excluded)"
            if slab_excl
            else "satisfied"
        )
        excl = _m(sc.get("exclusive_disposition_counts"))
        excl_sum = sum(int(excl.get(k) or 0) for k in excl)
        excl_summary = " · ".join(
            f"{key}={excl.get(key, 0)}"
            for key in (
                "EXEMPT",
                "CONDITIONAL_SATISFIED",
                "BELOW_1_0",
                "BOUNDARY_REVIEW",
                "BLOCKED_DEPENDENCY",
                "UNCLASSIFIED",
            )
        )
        overlap_en = (
            f"{sc.get('exempt_count', 0)} exemptions; {sc.get('exempt_and_satisfied_count', 0)} of those also have reference_satisfied=true. "
            f"The older overlapping count {sc.get('satisfied_count', 0)} {sat_label_en} is not a partition of {sc.get('total', 0)}."
        )
        overlap_tr = (
            f"{sc.get('exempt_count', 0)} muafiyet; bunların {sc.get('exempt_and_satisfied_count', 0)} adedinde reference_satisfied=true. "
            f"Önceki örtüşen sayı ({sc.get('satisfied_count', 0)} {sat_label_tr}), {sc.get('total', 0)} kontrolün ayrık bölüşümü değildir."
        )
        parts.append(_kv([
            (
                _lbl(lang, "Unique joint-direction checks", "Tekil düğüm-yön kontrolleri"),
                _lbl(lang, f"{sc.get('total', 0)}{dedup_en}", f"{sc.get('total', 0)}{dedup_tr}"),
            ),
            (_lbl(lang, "Raw column-end rows", "Ham kolon-ucu satırları"), sc.get("raw_entry_count") or sc.get("total", 0)),
            (
                _lbl(lang, "Mutually exclusive disposition", "Karşılıklı dışlayıcı karar dağılımı"),
                f"{excl_summary} · {_lbl(lang, 'sum', 'toplam')}={excl_sum}",
            ),
            (
                _lbl(lang, "Exemption overlap with ratio-satisfied rows", "Muafiyet ve oran sağlayan satır kesişimi"),
                _lbl(lang, overlap_en, overlap_tr),
            ),
            (_lbl(lang, "Minimum ratio among non-exempt checks", "Muaf olmayan kontrollerde minimum oran"), _fmt(sc.get("min_ratio_non_exempt"), 3)),
            *(
                [(
                    _lbl(lang, "Top-story / single-column joints (NOT_A_TWO_COLUMN_JOINT)", "Üst kat / tek kolonlu düğümler (NOT_A_TWO_COLUMN_JOINT)"),
                    _lbl(lang, f"{single_col_n} joint-dir rows (TBDY §7.3.5.3(b) roof/single-column applicability)", f"{single_col_n} düğüm-yön satırı (TBDY §7.3.5.3(b) çatı/tek kolon uygulanabilirliği)"),
                )]
                if single_col_n > 0
                else []
            ),
            *(
                [(
                    _lbl(lang, "Seismic axial interval check (TBDY 7.3.5.3)", "Depremli eksenel aralık kontrolü (TBDY 7.3.5.3)"),
                    _lbl(
                        lang,
                        f"{int(sai_sum.get('sufficient_count') or 0)}/{sai_eval_n} SCWB_EQ_7_3_INTERVAL_SUFFICIENT · "
                        f"{int(sai_sum.get('inconclusive_count') or 0)} inconclusive · "
                        f"min ratio={_fmt(sai_sum.get('min_ratio_lower'), 3)} "
                        f"({', '.join(_seq(sai_sum.get('governing_combos'))) or '—'})",
                        f"{int(sai_sum.get('sufficient_count') or 0)}/{sai_eval_n} SCWB_EQ_7_3_INTERVAL_SUFFICIENT · "
                        f"{int(sai_sum.get('inconclusive_count') or 0)} belirsiz · "
                        f"min oran={_fmt(sai_sum.get('min_ratio_lower'), 3)} "
                        f"({', '.join(_seq(sai_sum.get('governing_combos'))) or '—'})",
                    ),
                )]
                if sai_eval_n > 0
                else []
            ),
        ]))
        s_rows = []
        for r in _seq(sc.get("bottom_rows")):
            sat = r.get("satisfied")
            if sat is True:
                st_label = "OK" if r.get("exempt") or not slab_excl else _lbl(lang, "CONDITIONAL (HOLD)", "KOŞULLU (HOLD)")
            elif sat is False:
                st_label = "FAIL"
            elif "BOUNDARY" in _text(r.get("case_status")).upper():
                st_label = _lbl(lang, "BOUNDARY", "SINIR (BOUNDARY)")
            else:
                st_label = "—"
            s_rows.append([
                r.get("joint_id"),
                r.get("column_ids"),
                r.get("beam_ids"),
                r.get("direction"),
                r.get("governing_case") or "—",
                _fmt(r.get("sum_mrc"), 1),
                _fmt(r.get("sum_mrb"), 1),
                _fmt(r.get("norm_ratio"), 3),
                _lbl(lang, "Exempt (7.3.5.3)", "Muaf (7.3.5.3)") if r.get("exempt") else _lbl(lang, "Active", "Aktif"),
                st_label,
            ])
        parts.append(_table(
            [
                _lbl(lang, "Joint", "Düğüm"),
                _lbl(lang, "Columns", "Kolonlar"),
                _lbl(lang, "Beams", "Kirişler"),
                _lbl(lang, "Dir", "Yön"),
                _lbl(lang, "Governing Case", "Yönetici Durum"),
                "ΣMr_col (kNm)",
                "ΣMr_beam (kNm)",
                "ΣMrc / 1.2ΣMrb",
                _lbl(lang, "Exemption", "Muafiyet"),
                _lbl(lang, "Status", "Durum"),
            ],
            s_rows,
            _lbl(lang, "No data.", "Veri yok."),
        ))
        scwb_note_tr = (
            "Not: SCWB hesabı TBDY 2018 §7.3.5 gereği kolon ve kirişlerde tasarım Mr (fcd, fyd) ve aday/seçilmiş kafes kullanır; "
            "efektif tabla döşeme üst donatısı dahil değildir (slab_steel_participation_included=false). formal_compliance=NOT_PROVEN."
        )
        scwb_note_en = (
            "Note: SCWB uses design Mr (fcd, fyd) and candidate/selected cages for columns and beams per TBDY 2018 §7.3.5; "
            "effective slab top steel participation is excluded (slab_steel_participation_included=false). formal_compliance=NOT_PROVEN."
        )
        parts.append(f'<p class="muted">{_esc(_lbl(lang, scwb_note_en, scwb_note_tr))}</p>')
    sec7_title = _lbl(
        lang,
        "7. Beam-Column Joint Shear (TBDY 7.5.2) & Strong-Column Weak-Beam (SCWB)",
        "7. Kolon-Kiriş Birleşim Kesme Güvenliği (TBDY 7.5.2) ve Güçlü Kolon–Zayıf Kiriş (SCWB)",
    )
    return _section(sec7_title, parts)
