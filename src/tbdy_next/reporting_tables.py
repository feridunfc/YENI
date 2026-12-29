"""Read-only report table projections extracted verbatim from ``reporting.py``."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

__all__ = [
    "_column_candidate_schedule",
    "_modal_mass_table",
    "_equivalent_period_table",
    "_raft_punching_tables",
    "_raft_contact_table",
    "_slab_thickness_table",
    "_slab_flexure_table",
    "_slab_serviceability_table",
    "_beam_serviceability_table",
    "_diaphragm_transfer_table",
    "_floor_opening_table",
    "_floor_projection_table",
    "_vertical_support_table",
    "_equivalent_storey_tables",
    "_beam_end_table",
    "_beam_span_tables",
    "_storey_theta_table",
    "_storey_weight_table",
    "_project_seismic_axial_table",
    "_project_member_drift_table",
    "project_storey_drift_table",
    "_drift_reference_table",
]


def _column_candidate_schedule(stages: Mapping[str, Any], evidence: Mapping[str, Any]) -> dict | None:
    """Display recorded candidates and dependent results; never select or assess a cage."""
    r10 = stages.get("r10_live") or {}
    members = r10.get("per_member")
    if members is None:
        members = {r10["member_id"]: r10} if r10.get("member_id") else {}
    dependencies = evidence.get("design_dependencies") or {}
    ledger = dependencies.get("selected_candidates") or {}
    if not ledger and not any(m.get("engineer_column_selection") for m in members.values()):
        return None
    pmm = stages.get("column_pmm") or {}
    pmm_members = {m["member_id"]: m for m in pmm.get("members", ())}
    if not pmm_members and pmm.get("member_id") not in (None, "ALL"):
        pmm_members = {pmm["member_id"]: pmm}
    bindings = {r["member_id"]: r for r in ledger.get("rows", ())}
    local = stages.get("r08_local_slenderness") or {}
    local_members = local.get("per_member")
    if local_members is None:
        local_members = {local["member_id"]: local} if local.get("member_id") else {}
    # Retain expected-but-blocked members, including a missing PMM projection.
    expected_ids = dict.fromkeys([*pmm_members, *bindings, *members])
    rows = []
    for uid in expected_ids:
        member = pmm_members.get(uid) or {}
        section = member.get("section_evidence") or {}
        selection = (members.get(uid) or {}).get("engineer_column_selection") or {}
        identity_matches = selection.get("member_id") == uid
        candidate = (selection.get("selected") or {}) if identity_matches else {}
        tie = candidate.get("selected_transverse") or {}
        binding = bindings.get(uid) or {}
        binding_status = binding.get("status", "SAME_RUN_BINDING_UNAVAILABLE")
        if selection and not identity_matches:
            binding_status = "CANDIDATE_IDENTITY_MISMATCH"
        elif binding_status == "SAME_RUN_CANDIDATE_BOUND" and not candidate:
            binding_status = "RECORDED_CANDIDATE_UNAVAILABLE"
        dependent = local_members.get(uid) or {}
        magnified = dependent.get("magnified_selected_pmm") or {}
        spectral = dependent.get("spectral_envelope_pmm_scenario") or {}
        rows.append({
            "member_id": uid, "story": member.get("story"), "section": member.get("section"),
            "t2_mm": section.get("t2_mm"), "t3_mm": section.get("t3_mm"),
            "cover_to_tie_mm": section.get("cover_to_tie_mm"),
            "recorded_reinforcement_role": section.get("reinforcement_role"),
            "selection_status": selection.get("status", "CANDIDATE_UNAVAILABLE"),
            "binding_status": binding_status, "candidate_sha256": binding.get("candidate_sha256"),
            **{key: candidate.get(key) for key in (
                "label", "bar_count", "diameter_mm", "area_mm2", "rho_percent",
                "num_bars_2_dir", "num_bars_3_dir", "minimum_clear_spacing_mm",
                "pmm_max_utilization", "pmm_satisfied")},
            "minimum_area_mm2": selection.get("tbdy_minimum_longitudinal_area_mm2") if identity_matches else None,
            **{key: tie.get(key) for key in (
                "tie_diameter_mm", "confinement_spacing_mm", "midspan_spacing_mm",
                "legs_v2", "legs_v3", "crossties_parallel_v2", "crossties_parallel_v3",
                "crosstie_max_spacing_a_mm", "crosstie_limit_25_phi_mm", "all_tbdy_checks_met")},
            "transverse_alerts": tie.get("alerts", []),
            "magnified_pmm_status": magnified.get("status"),
            "magnified_pmm_utilization": magnified.get("max_utilization"),
            "magnified_pmm_resolved_rows": magnified.get("resolved_row_count"),
            "magnified_pmm_expected_rows": magnified.get("expected_row_count"),
            "spectral_bound_status": spectral.get("status"),
            "spectral_bound_utilization": spectral.get("max_bounding_utilization"),
        })
    return {
        "schema": "tbdy.next.column-candidate-schedule.v1",
        "expected_column_count": ledger.get("expected_column_count", pmm.get("expected_column_count", len(rows))),
        "bound_column_count": sum(r["binding_status"] == "SAME_RUN_CANDIDATE_BOUND" for r in rows),
        "selection_role": ledger.get("selection_role", "CANDIDATE_APPROVAL_PENDING"),
        "rows": rows, "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY",
    }


def _modal_mass_table(result, source_table):
    """Present the sealed decision alongside the selected ETABS case's native ratios."""
    def percent(value):
        number = Decimal(str(value)) * 100
        places = max(2, -number.normalize().as_tuple().exponent)
        return f"{number:.{places}f}"

    case = result["case"]
    first = {axis: result[f"first_95_mode_{axis.lower()}"] for axis in "XY"}
    significant = {axis: result[f"significant_modes_{axis.lower()}"] for axis in "XY"}
    rows = []
    for row in source_table["rows"]:
        if str(row["Case"]).strip() != case:
            continue
        mode = int(row["Mode"])
        rows.append([str(mode), *(percent(row[k]) for k in ("UX", "UY", "SumUX", "SumUY")),
                     ", ".join(a for a in "XY" if mode in significant[a]) or "—",
                     ", ".join(a for a in "XY" if mode == first[a]) or "—"])
    counts = ", ".join(f"{a} = {first[a] or 'not reached'}" for a in "XY")
    lists = " and ".join(f"{a} [{', '.join(map(str, significant[a])) or 'none'}]" for a in "XY")
    needed = result["governing_mode_count"] or "not reached"
    return {
        "title": "Effective modal mass by mode",
        "headers": ["Mode", "UX (%)", "UY (%)", "SumUX (%)", "SumUY (%)", "Contribution > 3% in", "First ≥ 95% in"],
        "rows": rows,
        "note": (f"Case {case}, {len(rows)} modes. Required mode count = {needed}. "
                 f"First modes reaching 95% are {counts}. Modes contributing more than 3% are {lists}. "
                 "The threshold uses the native SumUX and SumUY columns. "
                 "ETABS rounds the individual and cumulative columns separately. TBDY 4.8.1.2, Eq. (4.30)."),
    }


def _equivalent_period_table(periods, edition=None):
    def seconds(value, places=3):
        if value is None:
            return "—"
        number = Decimal(value)
        precision = max(places, -number.as_tuple().exponent) if places == 3 else places
        return f"{number:.{precision}f}"

    edition = edition or {}
    model_note = edition.get("model_note")
    readback = edition.get("current_native_readback") or {}
    current = {}
    if readback.get("prior_export_sha256") and readback["prior_export_sha256"] == periods["model_export_sha256"]:
        current = {(r["direction"], r["case"], r["pattern"]): r for r in readback["rows"]}
    rows = []
    for row in periods["rows"]:
        native = current.get((row["direction"], row["static_case"], row["pattern"]), {}) if current else row
        rows.append([row["direction"], row["modal_case"] or "—", row["mode"] or "—",
                     seconds(row["modal_s"]), periods["height_m"] or "—", periods["ct"] or "—",
                     seconds(periods["empirical_s"], 6), seconds(periods["cap_s"], 6),
                     seconds(row["comparison_s"], 6), row["static_case"] or "—", row["pattern"] or "—",
                     native.get("period_type") or "—", seconds(native.get("used_s")), native.get("cap_position") or "Unresolved"])
    issues = [f"{r['direction']}: {r['modal_issue']}" for r in periods["rows"] if r.get("modal_issue")]
    first_modes = " ".join(f"{case} mode 1 = {seconds(period)} s."
                           for case, period in (periods.get("first_modes_s") or {}).items())
    return {
        "title": "2.2 · Directional periods for equivalent static loads",
        "headers": ["Direction", "Modal case", "Mode", "Modal T (s)", "HN (m)", "Ct (s/m^0.75)",
                    "TpA (s)", "1.4 TpA (s)", "min(modal T, cap) (s)", "Static case", "Load pattern",
                    "ETABS period setting", "T used for static load (s)", "Used T vs cap"],
        "rows": rows,
        "note": ("User Defined period: use the active model’s first-mode period, regardless of direction. "
                 + (first_modes + " " if first_modes else "") + (model_note + " " if model_note else "")
                 + f"TBDY 4.7.3.2–4.7.3.4. Adopted structural system: {periods['system']}. "
                 "TpA = Ct × HN^0.75. The comparison uses the directional modal T. "
                 "USER gives the period specified in the solved load pattern. The drift check retains the modal periods."
                 + (" " + ". ".join(issues) + "." if issues else "")),
    }


def _raft_punching_tables(r):
    case = f"{r['case']} / {r['step_type']} / {r['step_number']}"
    member = f"{r['label']}/{r['column_id']} · {r['mat']}/{r['area_id']} · {r['node']}"
    soil, gross = r["soil_fz_mx_my"], r["column_f_m"]
    def vector(v):
        return " / ".join(f"{n:+.3f}" for n in v)
    peak = r["governing"]
    rows = [[member, case, f"{p['x_m']:+.3f}", f"{p['y_m']:+.3f}", f"{p['stress_mpa']:+.6f}",
             f"{r['fctd_mpa']:.6f}", f"{100*abs(p['stress_mpa'])/r['fctd_mpa']:.2f}",
             "Exceeds limit" if abs(p['stress_mpa']) > r['fctd_mpa'] else "Within limit"] for p in r["corners"]]
    geometry = [
        ["Member / step", member + " · " + case],
        ["Proposed reinforcement", f"Ø{r['diameter_mm']:g} at {r['spacing_mm']:g} mm each way on both faces, "
         f"{r['steel_grade_mpa']:g} MPa yield, {r['cover_mm']:g} mm clear cover, X outside Y"],
        ["h / dX / dY / mean d (mm)", vector((r["height_mm"],r["dx_mm"],r["dy_mm"],1000*r["depth_m"]))],
        ["Square side / perimeter (m)", vector((r["width_m"],r["perimeter_m"]))],
        ["Enclosed / shear area (m²)", vector((r["inside_area_m2"],r["shear_area_m2"]))],
        ["Jx = Jy (m⁴) / flexural moment fraction", f"{r['j_m4']:.9f} / {r['gamma_f']:.3f}"],
        ["Column Fz / Mx / My at top (kN, kN·m)", vector((gross[2],gross[3],gross[4]))],
        ["Enclosed soil Fz / Mx / My (kN, kN·m)", vector(soil)],
        ["Physical joint Fx / Fy (kN)", vector(r["physical_horizontal_kN"])],
        ["Column Fx / Fy at top (kN)", vector(gross[:2])],
        ["Shear-area centre XYZ (m)", vector(r["perimeter_centre_m"])],
        ["Net downward V / signed Mx / My (kN, kN·m)", vector((r["vnet_kn"],r["mx_knm"],r["my_knm"]))],
        ["Pressure field", f"{len(r['soil_pieces'])} intersected cells out of {r['cell_count']}, {r['sample_count']} measured nodes"],
        ["Governing corner (x, y) m", vector((peak["x_m"],peak["y_m"]))],
        ["Proposed steel per direction / face", f"{r['steel_mm2_per_m']:.1f} mm²/m"],
    ]
    for axis, check in zip(("Mx", "My"), r["transfer_band"]):
        verdict = "within capacity" if check["md_knm"] <= check["mr_knm"] else "exceeds capacity"
        geometry.append([f"{axis} · {check['bars_along']} bars in {r['column_width_mm']:g} mm band",
                         f"{check['md_knm']:.3f} / {check['mr_knm']:.3f} kN·m ({verdict}), "
                         f"required / provided {check['required_mm2']:.1f} / {check['provided_mm2']:.1f} mm²"])
    return {"raft_punching_table": {"title": "8.1 · Raft punching stresses", "headers":
            ["Column / mat / joint", "Combination / step", "x (m)", "y (m)", "Stress (MPa)", "fctd (MPa)", "Use (%)", "Static result"],
            "rows": rows, "note": "Downward shear is positive. The four corner stresses use the moment-sharing method "
            "in TBDY §§7.11.8–9 on one static strength step. The design earthquake combinations remain open."},
            "raft_punching_inputs": {"title": "8.1 · Critical perimeter and proposed steel","headers": ["Quantity","Value"],
            "rows": geometry, "note": "Pressure is interpolated inside the cut from the original static-step nodal field. "
            "The ground spring enters once through that field. The transfer band is checked against both complete "
            "local moments. Mat strip flexure on both faces, bar development and installed reinforcement require separate evidence."}}


def _raft_contact_table(result):
    fz, mx, my = result["pressure_resultant"]
    ref = ", ".join(f"{v:.3f}" for v in result["reference_m"])
    return {
        "title": "9.1 · Raft soil contact pressure",
        "headers": ["Mat / ID", "Combination / step", "Cells / nodes", "Area (m²)", "Min (kPa) / node",
                    "Max (kPa) / node", "Tension / zero nodes", "Fz (kN)", "Mx (kN·m)", "My (kN·m)"],
        "rows": [[f"{result['label']} / {result['area_id']}", f"{result['case']} / {result['step_type']} / {result['step_number']}",
                  f"{result['cell_count']} / {result['node_count']}", f"{result['area_m2']:.3f}",
                  f"{result['qmin_kpa']:.3f} / {result['qmin_node']}", f"{result['qmax_kpa']:.3f} / {result['qmax_node']}",
                  f"{result['tension_nodes']} / {result['zero_nodes']}", f"{fz:+.3f}", f"{mx:+.3f}", f"{my:+.3f}"]],
        "note": (f"Positive pressure is compression. Resultants are upward soil support on the mat in global axes about "
                 f"O = ({ref}) m. {result['spring']}, {result['stiffness_kn_m3']:g} kN/m³. Signed linear spring "
                 "displacements and ground reactions were compared at every node. A tensile spring value requires "
                 "a separate partial-contact solution for tensionless soil. The patch-wide applied load and bearing limit are unverified.")
    }


def _slab_thickness_table(result):
    def measure(row, key, digits=3):
        value = row.get(key)
        return "—" if value is None else f"{value:.{digits}f}"

    rows = []
    for row in result["rows"]:
        if row.get("slab_action") == "one_way":
            continuous = f"{measure(row, 'continuous_m')} / {measure(row, 'perimeter_m')} ({row['continuous_supports']}/2 long)"
        else:
            continuous = measure(row, "continuous_m") + " / " + measure(row, "perimeter_m")
        decision = row["status"] + (
            " · " + row["reason"]
            if row.get("reason")
            else (" · One-way (§11.2.2)" if row.get("slab_action") == "one_way" else "")
        )
        rows.append([row["story"], f"{row['label']} / {row['uid']}", ", ".join(" + ".join(ids) for ids in row.get("edge_beam_ids", ())) or "—",
                     measure(row, "axis_long_m") + " / " + measure(row, "axis_short_m"), measure(row, "clear_short_m"),
                     continuous, measure(row, "required_mm"), measure(row, "assigned_mm"), decision])
    counts = result["counts"]
    population = result["expected"] if result["expected"] is not None else "unknown"
    summary = (f"{result['evaluated']} calculated / {population} slab objects. "
               f"{counts.get('Below minimum', 0)} below minimum, {counts.get('Outside scope', 0)} outside this branch, "
               f"{counts.get('Missing input', 0)} with unresolved geometry or loading.")
    return {"title": "8.2 · Slab minimum thickness (TS 500 §§11.2.2 & 11.4.2)", "headers": ["Storey", "Slab / ETABS ID", "Edge beam IDs",
            "Long / short axes (m)", "Short clear span (m)", "Continuous / perimeter (m)", "Required h (mm)",
            "Assigned h (mm)", "Decision"], "rows": rows, "status": summary,
            "note": summary + " " + (result.get("missing_input") or
                "Two-way (1 ≤ m ≤ 2): TS 500 §11.4.2 Eq. 11.1, h = max(80 mm, ℓsn × (1 − αs/4)/(15 + 20/m)). "
                "One-way (m > 2): TS 500 §11.2.2, h = max(80 mm, ℓsn/25) simply supported or max(80 mm, ℓsn/30) "
                "when continuous over 1–2 long supporting beams (ℓsn in mm, normal floor-slab 80 mm floor).")}


def _slab_flexure_table(result):
    def measure(row, key, digits=3):
        value = row.get(key)
        return "—" if value is None else f"{value:.{digits}f}"

    def pair(row, first, second, digits=3):
        return measure(row, first, digits) + " / " + measure(row, second, digits)

    rows = []
    for row in result["rows"]:
        strip = " · ".join(str(v) for v in (row.get("strip_or_cut"), row.get("face")) if v) or "—"
        rows.append([row["story"], f"{row['label']} / {row['uid']}", measure(row, "thickness_mm", 1),
                     row.get("combination_id") or "—", strip,
                     " / ".join(measure(row, k, 2) for k in ("m11_knm_m", "m22_knm_m", "m12_knm_m")),
                     pair(row, "principal_m1_knm_m", "principal_m2_knm_m", 2),
                     measure(row, "principal_angle_deg", 2),
                     pair(row, "as1_required_mm2_m", "as2_required_mm2_m", 1),
                     pair(row, "as1_provided_mm2_m", "as2_provided_mm2_m", 1),
                     pair(row, "mr1_selected_knm_m", "mr2_selected_knm_m", 2),
                     row["status"] + (" · " + row["reason"] if row.get("reason") else "")])
    population = result["expected"] if result["expected"] is not None else "unknown"
    summary = (f"{result['evaluated']} calculated / {population} slab objects. "
               f"{result['counts'].get('Missing input', 0)} await shell M11/M22/M12, design strips and a selected cage.")
    return {"title": "8.3 · Slab strip flexural reinforcement", "headers": ["Storey", "Slab / ETABS ID", "h (mm)",
            "Combination", "Strip · face", "M11 / M22 / M12 (kN·m/m)", "m1 / m2 (kN·m/m)", "θ (°)",
            "As1 / As2 required (mm²/m)", "As1 / As2 provided (mm²/m)", "Mr1 / Mr2 (kN·m/m)", "Decision"],
            "rows": rows, "status": summary,
            "note": summary + " " + (result.get("missing_input") or
                "TS 500 §§7.1, 11.4.2. Principal moments retain M12; the rectangular block uses 0.85 fcd. "
                "The GE-CHK-150 DB212 and BENCH-SLAB-TENSOR-01 examples are separate declared benchmarks, "
                "not project shell results. Fixed X/Y cages in general shells need Wood-Armer or another accepted method.")}


def _slab_serviceability_table(result):
    def measure(row, key, digits=3):
        value = row.get(key)
        return "—" if value is None else f"{value:.{digits}f}"

    rows = []
    for row in result["rows"]:
        rows.append([row["story"], f"{row['label']} / {row['uid']}", measure(row, "assigned_mm", 1),
                     row.get("combination_id") or "—", measure(row, "ln_mm", 1),
                     measure(row, "delta_iq_mm") + " / " + measure(row, "instant_limit_mm"),
                     measure(row, "delta_total_mm") + " / " + measure(row, "total_limit_mm"),
                     measure(row, "crack_width_mm", 4) + " / " + measure(row, "crack_limit_mm", 2),
                     row["deflection_status"], row["crack_status"],
                     row.get("reason") or "—"])
    population = result["expected"] if result["expected"] is not None else "unknown"
    summary = (f"{result['evaluated_deflection']} deflection and {result['evaluated_crack']} crack checks / "
               f"{population} slab objects. {result['counts'].get('Missing input', 0)} await SLS evidence.")
    return {"title": "8.4 · Slab serviceability", "headers": ["Storey", "Slab / ETABS ID", "h (mm)", "Combination",
            "ln (mm)", "δiq / limit (mm)", "δtotal / limit (mm)", "ω / limit (mm)", "Deflection", "Crack", "Open evidence"],
            "rows": rows, "status": summary,
            "note": summary + " " + (result.get("missing_input") or
                "TS 500 §13.3. δt = δig + δiq + λδig against ln/360 and ln/240; ω = 1.3 (At c)^(1/3) σs × 10⁻⁵. "
                "Strength combinations never produce a service result. GE-CHK-152 and BENCH-CRACK-01 are "
                "separate declared benchmarks; λ is not derived from stiffness or creep here.")}


def _beam_serviceability_table(result):
    def measure(row, key, digits=3):
        value = row.get(key)
        return "—" if value is None else f"{value:.{digits}f}"

    rows = []
    for row in result["rows"]:
        section = row.get("section_name") or "—"
        dims = measure(row, "width_mm", 0) + " × " + measure(row, "height_mm", 0)
        rows.append([row["story"], f"{row['label']} / {row['uid']}", section, dims,
                     measure(row, "clear_span_mm", 1), row.get("combination_id") or "—",
                     measure(row, "i_eff_mm4", 0),
                     measure(row, "delta_q_mm") + " / " + measure(row, "instant_limit_mm"),
                     measure(row, "delta_total_mm") + " / " + measure(row, "total_limit_mm"),
                     measure(row, "omega_mm", 4) + " / " + measure(row, "crack_limit_mm", 2),
                     row["deflection_status"], row["crack_status"],
                     row.get("reason") or "—"])
    summary = (f"{result['evaluated_deflection']} deflection and {result['evaluated_crack']} crack checks / "
               f"{result['expected']} beams. {result['counts'].get('Missing input', 0)} await SLS evidence.")
    return {"title": "5.5 · Beam serviceability", "headers": ["Storey", "Beam / ETABS ID", "Section", "b × h (mm)",
            "Clear span (mm)", "Combination", "Ieff (mm⁴)", "δQ / limit (mm)", "δtotal / limit (mm)",
            "ω / limit (mm)", "Deflection", "Crack", "Open evidence"],
            "rows": rows, "status": summary,
            "note": summary + " TS 500 §§13.2–13.3. Cracked inertia uses Mcr/Mmax; δt = δG + δQ + λδG with "
                "λ = γt/(1 + 50ρ′). Default beam limits follow TS 500 Table 13.3 (L/360 instant, L/240 total; "
                "explicit GE-CHK-138 benchmark overrides total limit to L/480). Crack width uses the permitted "
                "0.7 fyd approximation when explicitly requested without surplus-area reduction. Strength "
                "combinations never produce a service result."}


def _diaphragm_transfer_table(result):
    def measure(row, key, digits=3):
        value = row.get(key)
        return "—" if value is None else f"{value:.{digits}f}"

    rows = []
    for row in result["rows"]:
        state = " · ".join(str(v) for v in (row.get("direction"), row.get("load_state_id")) if v) or "—"
        rows.append([row["story"], row["diaphragm"], row.get("rigidity") or "—",
                     f"{row['area_count']} / {row['joint_count']}", row.get("interface_id") or "—", state,
                     measure(row, "transfer_demand_kn", 2), measure(row, "two_asa_resistance_kn", 2),
                     measure(row, "friction_asb_resistance_kn", 2), measure(row, "transfer_capacity_kn", 2),
                     measure(row, "utilization", 4),
                     row["status"] + (" · " + row["reason"] if row.get("reason") else "")])
    population = result["expected"] if result["expected"] is not None else "unknown"
    summary = (f"{result['evaluated']} calculated / {population} story-diaphragm pairs. "
               f"{result['counts'].get('Missing input', 0)} await section-cut equilibrium and transfer steel.")
    return {"title": "8.5 · Diaphragm-to-wall force transfer", "headers": ["Storey", "Diaphragm", "Rigidity",
            "Areas / joints", "Interface", "Direction · load state", "ΔV demand (kN)", "2Asa fyd (kN)",
            "μAsb fyd (kN)", "Capacity (kN)", "Utilization", "Decision"], "rows": rows, "status": summary,
            "note": summary + " " + (result.get("missing_input") or
                "TBDY 2018 §7.11.5, Figure 7.15. ΔV = D(Vlower − Vupper) from both sides of the same case; "
                "R = 2Asa fyd + μAsb fyd with the two transfer arms and the distinct connection group counted "
                "separately. Forces already containing D are never amplified again; flexure-consumed interface "
                "bars give Asb = 0. GE-CHK-153 is a declared benchmark, not a source-building result.")}


def _floor_opening_table(result):
    def display(key, places, scale=1):
        if result.get(key) is None:
            return "—"
        return f"{Decimal(result[key]) * scale:.{places}f}"

    def display_value(value, places, scale=1):
        if value is None:
            return "—"
        return f"{Decimal(value) * scale:.{places}f}"

    revision = result.get("model_export_sha256")
    source = result.get("model") or "ETABS"
    if revision:
        source += " · " + revision[:12]

    if result.get("stories"):
        rows = []
        for st in result["stories"]:
            status = st.get("status") or "HOLD"
            if status == "HOLD" and st.get("reason"):
                status = f"HOLD · {st['reason']}"
            rows.append([
                st.get("story") or "—",
                source,
                display_value(st.get("gross_m2"), 3),
                display_value(st.get("opening_m2"), 3),
                display_value(st.get("ratio"), 4, 100),
                "1/3",
                status,
            ])

        stories = result["stories"]
        evaluated = result.get("evaluated_stories", len(stories))
        expected = result.get("expected_stories", len(stories))
        slab_count = sum((st.get("slab_count") or 0) for st in stories)
        opening_count = sum(len(st.get("opening_ids") or ()) for st in stories)
        note = (
            f"{evaluated}/{expected} physical storeys evaluated. "
            f"{slab_count} ETABS slab objects. The reviewed void inventory contains "
            f"{opening_count} polygons. Overlaps count once. "
            "TBDY Table 3.6. The strict comparison uses unrounded areas. "
            "These rows cover the selected floors and the area condition. "
            "A2-II and A2-III require separate checks."
        )
        return {
            "title": "3.3 · A2-I floor opening area",
            "headers": ["Storey", "Plan source", "Gross area (m²)", "Opening union (m²)",
                        "Opening ratio (%)", "Limit", "A2-I result"],
            "rows": rows,
            "note": note,
        }

    scope = result.get("reason") or (
        f"{result['slab_count']} ETABS slab objects. The reviewed void inventory contains "
        f"{len(result['opening_ids'])} polygons. Overlaps count once.")
    return {
        "title": "3.3 · A2-I floor opening area",
        "headers": ["Storey", "Plan source", "Gross area (m²)", "Opening union (m²)",
                    "Opening ratio (%)", "Limit", "A2-I result"],
        "rows": [[result.get("story") or "—", source, display("gross_m2", 3), display("opening_m2", 3),
                  display("ratio", 4, 100), "1/3", result["status"]]],
        "note": scope + " TBDY Table 3.6. The strict comparison uses unrounded areas. "
                "This row covers only the selected floor and the area condition. A2-II and A2-III require separate checks.",
    }


def _floor_projection_table(result):
    def display(value, places=3, scale=1):
        return "—" if value is None else f"{Decimal(value) * scale:.{places}f}"

    if result.get("stories"):
        rows = []
        for st in result["stories"]:
            st_rows = st.get("rows") or []
            status = st.get("status")
            if st_rows:
                for item in st_rows:
                    corner = item["corner"]
                    decision = {True: "A3 observed", False: "A3 not observed", None: "HOLD"}[item["exceeds_both"]]
                    rows.append([
                        f"{st.get('story') or '—'} · {corner}",
                        f"X {corner} → {item['x_end']} · Y {corner} → {item['y_end']}",
                        display(st.get("lx_m")),
                        display(st.get("ly_m")),
                        display(item.get("ax_m")),
                        display(item.get("ay_m")),
                        display(item.get("ratio_x"), 4, 100),
                        display(item.get("ratio_y"), 4, 100),
                        decision,
                    ])
            elif status == "A3 not observed":
                rows.append([
                    f"{st.get('story') or '—'} · rectangular",
                    "No exterior re-entrant corners",
                    display(st.get("lx_m")),
                    display(st.get("ly_m")),
                    "0.000",
                    "0.000",
                    "0.0000",
                    "0.0000",
                    "A3 not observed",
                ])
            elif status == "HOLD":
                rows.append([
                    f"{st.get('story') or '—'} · unresolved",
                    st.get("reason") or "Outline required",
                    "—",
                    "—",
                    "—",
                    "—",
                    "—",
                    "—",
                    "HOLD",
                ])
            else:
                rows.append([
                    f"{st.get('story') or '—'} · {status or 'unresolved'}",
                    st.get("reason") or "No exterior re-entrant corners",
                    display(st.get("lx_m")),
                    display(st.get("ly_m")),
                    "—",
                    "—",
                    "—",
                    "—",
                    status or "HOLD",
                ])

        stories = result["stories"]
        evaluated = result.get("evaluated_stories", len(stories))
        expected = result.get("expected_stories", len(stories))
        note = [f"{evaluated}/{expected} physical storeys evaluated."]
        measured = result.get("measured_count")
        candidate = result.get("candidate_count")
        if measured is None:
            measured = sum((st.get("measured_count") or 0) for st in stories)
        if candidate is None:
            candidate = sum((st.get("candidate_count") or 0) for st in stories)
        if candidate is not None:
            note.append(f"Measured {measured}/{candidate} exterior re-entrant corners.")
        if result.get("governing_corners"):
            note.append("Largest of the smaller paired ratios at corner " + ", ".join(result["governing_corners"]) + ".")
        if result.get("reason"):
            note.append(result["reason"])
        note.append("TBDY Table 3.6, Figure 3.3. Both unrounded ratios at the same corner must exceed 20%.")
        return {
            "title": "3.3 · A3 plan projections",
            "headers": ["Storey · projection", "Measured ETABS points", "Lx (m)", "Ly (m)", "ax (m)",
                        "ay (m)", "ax/Lx (%)", "ay/Ly (%)", "A3 result"],
            "rows": rows,
            "note": " ".join(note),
        }

    rows = []
    for item in result["rows"]:
        corner = item["corner"]
        decision = {True: "A3 observed", False: "A3 not observed", None: "HOLD"}[item["exceeds_both"]]
        rows.append([corner, f"X {corner} → {item['x_end']} · Y {corner} → {item['y_end']}",
                     display(result["lx_m"]), display(result["ly_m"]), display(item["ax_m"]),
                     display(item["ay_m"]), display(item["ratio_x"], 4, 100),
                     display(item["ratio_y"], 4, 100), decision])
    note = [f"Storey {result.get('story') or '—'} · {result.get('model') or 'ETABS'} · {result['status']}."]
    if result["candidate_count"] is not None:
        (xmin, xmax), (ymin, ymax) = result["bounds_m"]
        note.append(f"ETABS global X {xmin} to {xmax} m and Y {ymin} to {ymax} m. "
                    f"Measured {result['measured_count']}/{result['candidate_count']} exterior re-entrant corners.")
    if result["governing_corners"]:
        note.append("Largest of the smaller paired ratios at corner " + ", ".join(result["governing_corners"]) + ".")
    if result.get("reason"):
        note.append(result["reason"])
    note.append("TBDY Table 3.6, Figure 3.3. Both unrounded ratios at the same corner must exceed 20%.")
    return {"title": "3.3 · A3 plan projections",
            "headers": ["Projection (corner ID)", "Measured ETABS points", "Lx (m)", "Ly (m)", "ax (m)",
                        "ay (m)", "ax/Lx (%)", "ay/Ly (%)", "A3 result"],
            "rows": rows, "note": " ".join(note)}


def _vertical_support_table(result):
    rows = []
    for row in result["witnesses"]:
        length = row["edge_length_m"]
        rows.append([f'{row["label"]} / {row["id"]}', row["story"], row["z_m"],
                     ", ".join(row["joints"]) or "—", f"{length:.3f}" if length is not None else "—",
                     ", ".join(row["receiver_ids"]) or "Unverified", " · ".join(row["connections"]) or "—",
                     row["status"], row["finding"]])
    note = result.get("reason", result["status"])
    if "expected_interfaces" in result:
        note = (f'{result["vertical_members"]} vertical objects, {len(result["base_members"])} start at the model base. '
                f'{result["direct_interfaces"]}/{result["expected_interfaces"]} other interfaces have a direct receiver. '
                'The table shows junction changes, unresolved supports and one continuous control.')
    return {"title": "3.3 · B3 vertical support paths",
            "headers": ["Upper member / ID", "Storey", "Interface Z (m)", "Lower joint IDs", "Lower edge (m)",
                        "Direct receiver", "Other connections", "Geometry", "Local finding"],
            "rows": rows, "note": note + " Building B3 classification: NOT_PROVEN."}


def _equivalent_storey_tables(result):
    def fmt(value, places=4):
        return "—" if value is None else f"{Decimal(value):.{places}f}"

    rows, totals, settings = [], [], []
    mass_rows, mass_settings = [], []
    native = result.get("method") == "NATIVE_EQUIVALENT_STATIC_TABLES"
    for d in result["directions"]:
        case = f'{d["axis"]} · {d["case"]}'
        compared = 0
        agreements = 0
        for r in d["rows"]:
            compared += r.get("etabs_fi_kn") is not None
            agreements += r.get("agrees_at_printed_precision") is True
            share = r.get("wihi_share")
            rows.append([case, r.get("story"), fmt(r.get("weight_kn") or r.get("wi_kn")),
                         fmt(r.get("height_above_base_m"), 2),
                         "—" if share is None else fmt(100 * Decimal(share)),
                         fmt(r.get("distributed_kn")), fmt(r.get("roof_extra_kn")),
                         fmt(r.get("fi_kn")), fmt(r.get("etabs_fi_kn")), fmt(r.get("difference_kn")),
                         fmt(r.get("fi_at_etabs_base_kn"))])
        totals.append([case, fmt(d.get("equivalent_base_shear_kn")), fmt(d.get("sum_fi_kn")), fmt(d.get("reaction_kn")),
                       fmt(d.get("sum_etabs_fi_kn")), fmt(d.get("etabs_balance_kn")), fmt(d.get("base_difference_kn")),
                       f'{compared}/{len(d["rows"])}',
                       "—" if native else f'{agreements}/{len(d["rows"])}'])
        m = d.get("mass_reconstruction")
        if m:
            mass_settings.append(f'{case} uses {fmt(m["active_mass_t"])} t above the base. '
                                 f'With g = {m["g_m_s2"]} m/s² this gives {fmt(m["active_weight_kn"])} kN '
                                 f'and VtE = {fmt(m["equivalent_base_shear_kn"], 6)} kN.')
            for r in d["rows"]:
                mass_rows.append([case, r["story"], fmt(r["horizontal_mass_t"]), str(m["physical_count"]),
                                  fmt(r["mass_physical_count_fi_kn"]), str(m["declared_count"]),
                                  fmt(r["mass_declared_count_fi_kn"]), fmt(r["etabs_fi_kn"]), fmt(r["mass_difference_kn"], 6)])
        if d.get("period_s") is not None or d.get("top") is not None:
            empty = ", ".join(d.get("empty_above") or ())
            settings.append(f'{case} uses {fmt(d.get("period_s"), 3)} s. The pattern ends at {d.get("top")}.'
                            + (f' The verified empty levels above the physical roof are {empty}.' if empty else ""))
    origin_parts = []
    if result.get("base_z_m") is not None:
        origin_parts.append(f'Physical base elevation {result["base_z_m"]} m')
    if result.get("roof") is not None:
        origin_parts.append(f'physical roof {result["roof"]}')
    if result.get("weight_kn") is not None:
        origin_parts.append(f'ΣWi = {fmt(result["weight_kn"])} kN')
    origin = ((", ".join(origin_parts) + ". ") if origin_parts else "") + " ".join(dict.fromkeys(settings))
    issue = result.get("source_issue")
    solved = result.get("solved_at") or "see solver log"
    generation = result.get("generation") or {}
    edb = str(generation.get("edb_sha256") or "")[:12] or "unrecorded"
    if native:
        note = (f'{result["method"]}. {origin} Storey shears and Fi are taken from the captured '
                'same-generation Base Reactions and Story Forces. Eq. 4.19 Fi reconstruction is not claimed. '
                f'Solution {solved}, EDB {edb}.')
    else:
        note = (f'{result["method"]}. {origin} The roof addition uses the physical storey count. '
                'Fi at the ETABS total uses the same WiHi shares and roof rule with the opposing signed base reaction. '
                'ETABS Fi is the upper minus lower signed Bottom-cut shear, using a free surface above the roof. '
                f'Solution {solved}, EDB {edb}.')
    if issue:
        note += " " + issue + "."
    storeys = {"title": "2.3 · Equivalent lateral load by storey", "note": note,
               "headers": ["Direction · case", "Storey", "Wi (kN)", "Hi (m)", "WiHi share (%)",
                           "Distributed (kN)", "Roof extra (kN)", "Fi (kN)", "ETABS Fi (kN)",
                           "Fi − ETABS (kN)", "Fi at ETABS total (kN)"], "rows": rows}
    balance = {"title": "2.3 · Base reaction and storey totals",
               "note": "All forces are in kN. R is the signed global FX or FY support reaction. "
                       "Compared counts measured storey loads. Agreement uses the precision of the contributing cuts.",
               "headers": ["Direction · case", "Eq. 4.19 VtE", "ΣFi", "ETABS R", "ΣETABS Fi", "ΣETABS Fi + R",
                           "ΣFi + R", "Compared", "Agree"], "rows": totals}
    tables = {"equivalent_storey_force_table": storeys, "equivalent_storey_force_totals": balance}
    if mass_rows:
        tables["equivalent_storey_mass_comparison"] = {
            "title": "2.3 · Reconstructing the ETABS forces from horizontal mass",
            "note": "Mass Summary by Story supplies UX or UY. " + " ".join(mass_settings)
                    + " Both trials place the roof addition on the highest physical floor. "
                      "The declared-count trial includes verified empty levels up to the pattern top. "
                      "The internal ETABS roof-count rule is inferred from the observed loads.",
            "headers": ["Direction · case", "Storey", "UX / UY (t)", "Physical N", "Fi physical N (kN)",
                        "Declared N", "Fi declared N (kN)", "ETABS Fi (kN)", "Declared − ETABS (kN)"], "rows": mass_rows}
    return tables


def _beam_end_table(beam_r10, span_point):
    beams = (beam_r10 or {}).get("beams") or []
    if not any("capacity_shear" in end for b in beams for end in (b.get("ends") or {}).values()):
        return {}
    reference_id = (span_point or {}).get("member_id")
    beam = next((b for b in beams if b["member_id"] == reference_id), None)
    if beam is None:
        beam = min(beams, key=lambda b: (-(b.get("clear_span_mm") or 0), b["member_id"]))

    def number(value, *, signed=False):
        if value is None:
            return "—"
        return f"{value:+.6f}" if signed else f"{value:.6f}"

    def ordinate(value):
        if not value:
            return "—"
        return f"{number(value['v2_kn'], signed=True)} · {value['case']} / {value['step']} {value['number']:g}"

    rows = []
    for end in ("I", "J"):
        face = ((beam.get("ends") or {}).get(end) or {}).get("capacity_shear") or {}
        cut = face.get("cut")
        mechanism = face.get("mechanism") or {}
        sways = face.get("mechanisms") or []
        other = next((s for s in sways if s != mechanism), mechanism if len(sways) == 2 else {})
        opposite = (f"{number(other['mp_i_knm'], signed=True)} / {number(other['mp_j_knm'], signed=True)}"
                    f" · {ordinate(other['gravity'])} → {number(other['signed_ve_kn'], signed=True)}" if other else "—")
        control = face.get("d_control")
        d_note = "—"
        if control:
            d_note = f"{ordinate(control)} · D={control['factor']:g}"
        elif face.get("d_basis"):
            d_note = (f"No reduction · {face['controls_observed']}/{face['control_required']} end controls"
                      f" · {face['control_definitions']} definitions matched")
        rows.append([
            f"{beam.get('label', '—')} / {beam['member_id']} / {beam.get('story', '—')}",
            f"{end} / {beam.get('point_' + end.lower(), '—')}",
            f"{cut[1]} / {cut[0]:.6f} / {cut[2]:.6f}" if cut else "—",
            f"{face.get('observed', 0)} / {face['expected']}" if 'expected' in face else "—",
            ordinate(mechanism.get("gravity")),
            f"{number(mechanism.get('mp_i_knm'), signed=True)} / {number(mechanism.get('mp_j_knm'), signed=True)}",
            number(beam["clear_span_mm"] / 1000) if beam.get("clear_span_mm") else "—",
            number(mechanism.get("delta_v2_kn"), signed=True), number(mechanism.get("signed_ve_kn"), signed=True), opposite,
            ordinate(face.get("raw_floor")), d_note, face.get("branch", "—"), number(face.get("ve_kn")),
            number(face.get("vr_kn")), f"{100*face['utilization']:.3f}" if face.get("utilization") is not None else "—",
            face.get("status", "END_SHEAR_UNAVAILABLE"),
        ])
    return {"beam_end_shear_table": {
        "title": "5.4 · Beam end capacity shear",
        "headers": ["Beam / ID / storey", "End / joint", "Element / ObjSta / ElmSta (m)", "Rows / expected",
                    "Signed Vdy (kN) · case / step", "Mpi / Mpj (kN·m)", "Clear span (m)", "ΔV2 (kN)",
                    "Mechanism Ve (kN)", "Other sway · Mpi / Mpj (kN·m) · Vdy → Ve (kN)",
                    "Raw seismic V2 (kN) · case / step", "D control (kN)",
                    "Governing branch", "Selected Ve (kN)", "Confinement Vr (kN)", "Ve/Vr (%)", "Decision"],
        "rows": rows,
        "note": ("Both physical faces of the reference beam. Native signed V2 uses (Mpi − Mpj) / clear span. "
                 "Each end envelopes both sway mechanisms and its assigned gravity rows. "
                 "The raw seismic floor applies after any verified D limit. Vr uses the selected confinement ties with Vc = 0."),
    }}


def _beam_span_tables(point):
    if not point:
        return {}
    required = point["required_mm2"]
    bars = " + ".join(f"{b['count']}Ø{b['diameter_mm']:g}" for b in point["bars"])
    table = {
        "title": "5.2 · Beam span flexural reinforcement",
        "headers": ["Beam / ID / storey", "Combination / step", "Element / ObjSta / ElmSta (m)",
                    "M3 (kN·m)", "Tension face", "d (mm)", "Required As from M3 (mm²)",
                    "Selected bars", "Provided As (mm²)", "Decision"],
        "rows": [[f"{point['label']} / {point['member_id']} / {point['story']}",
                  f"{point['case']} / {point['step']} {point['step_number']:g}",
                  f"{point['element']} / {point['obj_sta_m']:.6f} / {point['elm_sta_m']:.6f}",
                  f"{point['md_knm']:+.6f}", point["tension_face"], f"{point['d_mm']:.3f}",
                  f"{required:.3f}" if required is not None else "No rectangular solution",
                  bars, f"{point['provided_mm2']:.3f}", point["decision"]]],
        "note": ("Longest recorded clear span among ordinary beams, with ties resolved by ETABS ID. "
                 "The output cut nearest midspan governs this comparison across its assigned moments and both tension faces. "
                 "Scope is rectangular flexure at this station. Formal compliance NOT_PROVEN."),
    }
    inputs = {
        "title": "5.2 · Span section and sources", "headers": ["Input", "Value"],
        "rows": [
            ["Section / b × h (mm)", f"{point['section']} / {point['width_mm']:g} × {point['height_mm']:g}"],
            ["Clear span (m) / midspan from I (m)", f"{point['clear_span_mm']/1000:.3f} / {point['midpoint_m']:.3f}"],
            ["Concrete / fck / fcd (MPa)", f"{point['concrete']} / {point['fck_mpa']:g} / {point['fcd_mpa']:.6f}"],
            ["Longitudinal fyk / fyd (MPa)", f"{point['fyk_mpa']:g} / {point['fyd_mpa']:.6f}"],
            ["Cage selection target for this face (mm²)", f"{point['cage_target_mm2']:.3f}" if point["cage_target_mm2"] is not None else "Unavailable"],
            ["Assigned combinations", ", ".join(point["assigned_cases"])],
            ["Source rows at this section / expected", f"{point['evaluated']} / {point['expected']}"],
            ["Governing source semantics", point["case_semantics"]], ["Span cage SHA-256", point["cage_sha256"]],
        ],
        "note": "Required As uses the signed M3 and the centroid of the selected tension bars. "
                "The selection target records the area used to choose the cage.",
    }
    return {"beam_span_flexure_table": table, "beam_span_flexure_inputs": inputs}


def _storey_theta_table(r08, factors):
    parameters = r08.get("project_design_parameters", {})
    cfg = r08.get("configuration") or {
        "weight_combo": r08.get("weight_source_basis", "MASS_SOURCE"),
        "R": parameters.get("R_X", "—"),
        "D": parameters.get("D_X", "—"),
        "Ch": "0.5",
    }
    directions = r08["direction_results"]
    rows = []
    for cut in r08["results"]:
        axis = cut["direction"]
        direction = directions[axis]
        theta = Decimal(cut["theta_ii_candidate"])
        governs = theta == Decimal(direction["theta_max_candidate"])
        decision = "—"
        beta = "—"
        if governs:
            decision = "Within limit" if direction["within_reference_limit_candidate"] else "Above limit"
            beta = f'{Decimal(factors[axis]):.6f}'
        rows.append([cut["story"], f'{cut["case"]} / {axis}', f'{Decimal(cut["etabs_avg_drift_m_candidate"]) * 1000:.3f}',
                     f'{Decimal(cut["cumulative_seismic_weight_kn_candidate"]):.4f}',
                     f'{Decimal(cut["reduced_story_shear_kn_candidate"]):.4f}',
                     f'{Decimal(cut["story_height_m"]):.3f}', f'{theta:.8f}',
                     f'{Decimal(direction["theta_limit_reference"]):.8f}', beta, decision])
    settings = ", ".join(f'{a} {parameters.get("R_" + a, cfg["R"])}/{parameters.get("D_" + a, cfg["D"])}'
                         for a in directions)
    excluded = ", ".join(item["story"] for item in r08.get("excluded_stories", []))
    return {
        "title": "3.2 · Storey second-order indicator",
        "headers": ["Storey", "Case / axis", "Mean Δ (mm)", "ΣW (kN)", "Bottom V (kN)", "h (m)", "θII",
                    "θ limit", "Directional βII", "Observed direction maximum"],
        "rows": rows,
        "note": (f'TBDY §4.9.2, Eqs. 4.35–4.37. {r08["evaluated_story_direction_count"]}/'
                 f'{r08["expected_story_direction_count"]} storey-direction cuts. Spectrum case Max. '
                 f'{cfg["weight_combo"]} bottom P supplies the cumulative weight at each cut. '
                 f'Adopted R/D {settings}. Ch = {cfg["Ch"]}. '
                 'βII is shown at each directional maximum. No factor was applied to design forces. '
                 'The ETABS mean drift, seismic weight, spectrum scale, analysis generation and design base '
                 'require confirmation for code acceptance. NOT_PROVEN.'
                 + (f' Verified empty levels excluded from coverage: {excluded}.' if excluded else '')),
    }


def _storey_weight_table(r08):
    # Both horizontal directions share the same sealed gravity result.
    levels = [r for r in r08["results"] if r["direction"] == "X"]
    rows = [[r["story"], r["weight_combo"], format(Decimal(r["individual_seismic_weight_kn_candidate"]), ".4f"),
             format(Decimal(r["cumulative_seismic_weight_kn_candidate"]), ".4f")] for r in levels]
    terms = ", ".join(f'{name} × {factor}' for name, factor in r08["weight_components"].items())
    note = (f'Base Reactions FZ = {r08["weight_base_reaction_kn"]} kN. Load case factors: {terms}. '
            'Individual weights are differences of successive Story Forces bottom cuts.')
    comparison = r08.get("weight_component_reactions")
    if comparison and (comparison["base"]["components_kn"] or any(r["components_kn"] for r in comparison["storeys"])):
        names = list(comparison["factors"])
        checks = [*comparison["storeys"], comparison["base"]]
        return {"title": "Storey weights and base reaction · component comparison",
                "headers": ["Storey / base", *(f'{n} (kN) × {comparison["factors"][n]}' for n in names),
                            "Factored sum (kN)", "ETABS WGHT (kN)", "Sum − WGHT (kN)", "Rounding bound (kN)", "Comparison"],
                "rows": [[r["location"], *(r["components_kn"].get(n, "—") for n in names),
                          *(r[k] if r[k] is not None else "—" for k in ("sum_kn", "wght_kn", "difference_kn", "rounding_bound_kn")),
                          r["status"]] for r in checks],
                "note": note + ' Component columns show unscaled forces. The bound allows half a printed unit for each contributing term.'}
    return {"title": "Storey weights from the ETABS gravity combination",
            "headers": ["Storey", "Combination", "Individual weight (kN)", "Cumulative bottom-cut P (kN)"],
            "rows": rows, "note": note + ' This record has no separate component reactions.'}


def _project_seismic_axial_table(seismic):
    def fixed(value, places):
        return "—" if value is None else f"{value:.{places}f}"

    decisions = {"WITHIN_LIMIT": "Within limit", "OUTSIDE_LIMIT": "Exceeds limit", "INCOMPLETE": "Incomplete"}
    rows = []
    for c in sorted(seismic["columns"], key=lambda row: row.get("ratio", -1), reverse=True):
        ratio = c.get("ratio")
        rows.append([c["story"], c["member_id"], c["section"], fixed(c["area_mm2"], 0), fixed(c["fck_mpa"], 2),
                     c.get("combination", "—"), fixed(c.get("object_station_m"), 3), c.get("element", "—"),
                     fixed(c.get("element_station_m"), 3),
                     f'{c["step"] or "Single Value"} / {c["step_number"]:g}' if "step" in c else "—",
                     fixed(c.get("p_kn"), 3), fixed(c.get("ndm_kn"), 3), fixed(c.get("limit_kn"), 3),
                     fixed(100 * ratio if ratio is not None else None, 2),
                     f'{c["complete_cases"]}/{c["expected_cases"]}', f'{c["returned_rows"]}/{c["expected_rows"] or "?"}',
                     decisions[c["status"]], ", ".join(c["unresolved_cases"]) or "—"])
    return {
        "title": "TBDY 7.3.1.2 · Column compression under assigned earthquake combinations",
        "note": ("Signed ETABS P is negative in compression. The largest observed Ndm = max(0, −P) is compared with "
                 "0.40 Ac fck. Coverage counts configured cuts and required steps. Assigned seismic combinations: "
                 + ", ".join(seismic["assigned_cases"]) + ". Excluded: " + (", ".join(seismic["excluded_cases"]) or "none") + "."),
        "headers": ["Storey", "Column ID", "Section", "Ac (mm²)", "fck (MPa)", "Seismic combination", "ObjSta (m)",
                    "Element ID", "ElmSta (m)", "Step / no.", "P (kN)", "Ndm (kN)", "0.40 Ac fck (kN)", "Use (%)",
                    "Cases", "Native rows", "Decision", "Unresolved cases"],
        "rows": rows,
    }


def _project_member_drift_table(member):
    def shown(value):
        return "—" if value is None else str(value)

    expected = len(member["expected_modes"]) or None
    return {
        "title": "Selected project member · effective drift",
        "note": (f'{member["reason"]} Recorded R / I = {shown(member["R"])} / {shown(member["I"])}. '
                 f'Joint Displacements capture {member["capture_sha256"]}.'),
        "headers": ["Storey / column ID", "Lower → upper joint", "Case / observed step", "Requested direction / eccentricity",
                    "h (m)", "Independent Max lower / upper (mm)", "Paired modes / expected", "Reduced Δ (mm)",
                    "Effective δ (mm)", "λ", "λδ/h", "Limit", "Decision"],
        "rows": [[f'{member["story"]} / {member["column"]}', f'{member["lower_point"]} → {member["upper_point"]}',
                  f'{member["case"]} / {shown(member["observed_step"])}', f'{member["direction"]} / {member["eccentricity"]}',
                  member["height_m"], f'{shown(member["lower_max_mm"])} / {shown(member["upper_max_mm"])}',
                  f'{len(member["paired_modes"])} / {shown(expected)}',
                  *(shown(member[k]) for k in ("reduced_mm", "effective_mm", "lambda", "ratio", "limit")), member["status"]]],
    }


def project_storey_drift_table(scenario):
    site = scenario["site_spectra"]
    inputs = scenario["scenario_input"]

    def fixed(value, places):
        return "—" if value is None else format(Decimal(str(value)), f".{places}f")

    periods = ", ".join(f'{axis} {values["period_s"]} s (λ {fixed(values["lambda"], 6)})'
                        for axis, values in site["directions"].items())
    decisions = {"CONDITIONAL_WITHIN_LIMIT": "Within limit", "CONDITIONAL_EXCEEDS_LIMIT": "Exceeds limit"}
    return {
        "title": "Effective storey drift · ETABS governing points",
        "note": (f'TBDY 2018 §4.9.1. DD-2 SDS / SD1 {site["dd2_sds"]} / {site["dd2_sd1"]}. DD-3 Ss / S1 '
                 f'{site["dd3_ss"]} / {site["dd3_s1"]}, soil {site["site_class"]}. '
                 f'DD-3 SDS / SD1 {site["dd3_sds"]} / {site["dd3_sd1"]}. '
                 f'Rx / Ry / I {inputs["rx"]} / {inputs["ry"]} / {inputs["i"]}. {periods}. '
                 f'System {inputs["material"]}, infill {inputs["wall_type"]}. '
                 'Each RS case reports its maximum relative storey response. Individual eccentricity signs are unavailable.'
                 + (' Flexible connection capacity requires test evidence.' if scenario["flexible_capacity_warning"] else '')),
        "headers": ["Storey", "Case / axis", "ETABS point label", "h (m)", "Reduced Δ (mm)",
                    "Effective δ (mm)", "λ", "λδ/h", "Limit", "Demand / limit (%)", "Result"],
        "rows": [[r["story"], f'{r["case"]} / {r["direction"]}', r.get("governing_joint_label") or "—",
                  fixed(r["story_height_m"], 2), fixed(r["source_delta_mm"], 4), fixed(r["effective_delta_mm"], 4),
                  fixed(site["directions"][r["direction"]]["lambda"], 6), fixed(r["lambda_effective_ratio"], 6),
                  r["limit"], fixed(100 * Decimal(r["utilization_ratio"]), 2) if r["utilization_ratio"] else "—",
                  decisions.get(r["conditional_numeric_condition"], "No storey value")]
                 for r in scenario["rows"]],
    }


def _drift_reference_table(comparison):
    headers = ["Report / page", "Storey / member", "Axis / eccentricity", "h (m)", "Reduced Δ (mm)",
               "R / I / λ", "Effective δ (mm) · YENI / PDF", "λδ/h · YENI / PDF", "Ratio difference",
               "Limit", "Within limit", "Source comparison"]
    labels = {"AGREES_AT_PRINTED_PRECISION": "Agrees", "DISAGREES": "Difference",
              "MISSING_SOURCE_ROW": "Missing source row"}
    rows = []
    for row in comparison["rows"]:
        cells = [f'{row["report"]} p{row["page"]}', row["story"] + " / " + row.get("member", "—"),
                 row["direction"] + " " + row["eccentricity"]]
        if "ratio" in row:
            cells.extend([row["height_m"], row["reduced_mm"],
                          " / ".join(row[k] for k in ("R", "I", "lambda_factor")),
                          f'{Decimal(row["effective_mm"]):.4f} / {row["pdf_effective_mm"]}',
                          f'{Decimal(row["ratio"]):.8f} / {row["pdf_ratio"]}',
                          f'{Decimal(row["difference"]):+.8f}', row["limit"],
                          "Yes" if row["within_limit"] else "No"])
        else:
            cells.extend(["—"] * 8)
        rows.append(cells + [labels[row["status"]]])
    return {"headers": headers, "rows": rows, "title": "Published effective drift · TBDY 4.9.1",
            "note": (f'{comparison["compared"]}/{comparison["expected"]} reference rows calculated. '
                     f'{comparison["agreed"]} agree at printed precision with the published R, I, λ and height. '
                     'Each row uses the project and eccentricity of the cited report.')}
