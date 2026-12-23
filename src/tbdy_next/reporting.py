"""Project finalized pipeline results into JSON and printable reports.

Older captures retain their original source-replay validation. New reports
verify their archived source and receipt chain without evaluating checks.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from html import escape
import json
from math import fsum
import ntpath
from pathlib import Path
import re
from typing import Any, Mapping

from .check_labels import display_check, display_check_group
from .archive_blobs import archive_bytes
from .history import _MAX_SOURCE_BYTES, _RUN, _read_modal_run, _read_receipt
from .member_groups import geometry_groups, material_member_groups
from .raft_punching_report import (CSS as raft_css, printable_raft_columns, printable_support_summary,
                                   project_raft_columns, project_support_decisions)
from .quick_checks import check_registry, evaluate_geometry_capture
from .wall_design_report import wall_design_calculations
from .column_magnification_report import column_magnification_tables


class ReportUnavailable(ValueError):
    """No verified five-check result exists for this run."""


def _column_cage_svg(cage, layout=None):
    """Draw the stored proposed bar coordinates; no structural calculation."""
    w,h = cage["t3_mm"],cage["t2_mm"]  # CSI native T3 is along local 2.
    content = ('<figure><svg xmlns="http://www.w3.org/2000/svg" role="img" width="200" height="200" ' +
        f'viewBox="{-w/2-60} {-h/2-60} {w+120} {h+120}" aria-label="' + escape(cage["label"],quote=True) +
        ' proposed section"><rect ' + f'x="{-w/2}" y="{-h/2}" width="{w}" height="{h}" ' +
        'fill="#edf1f6" stroke="#64748b" stroke-width="3"/>')
    if layout:
        for leg in layout["legs"]:
            a,b = leg["endpoints_mm"]
            content += (f'<line x1="{a[0]}" y1="{-a[1]}" x2="{b[0]}" y2="{-b[1]}" '+
                f'stroke="#34786b" stroke-width="{leg["diameter_mm"]}" '+
                ('stroke-dasharray="12 6" ' if leg["kind"]=="CROSSTIE" else '')+'/>')
    for bar in cage["bars"]:
        content += f'<circle cx="{bar["x2_mm"]}" cy="{-bar["x3_mm"]}" r="{bar["diameter_mm"]/2}" fill="#214e78"/>'
    caption = ' · Diagram of tie and crosstie centerlines. Hook and vertical layouts await verification.' if layout else ''
    return content+'</svg><figcaption>'+escape(cage["label"])+caption+' · Local 2 points right and local 3 points up</figcaption></figure>'


def build_column_bank_html(report: Mapping[str, Any]) -> str:
    """The existing report layer also presents an explicitly selected column archive."""
    members = []
    for row in report["members"]:
        ctx, geom = row.get("context", {}), row.get("station_geometry", {})
        frame, section, material = ctx.get("frame", {}), ctx.get("geometry") or {}, ctx.get("material") or {}
        members.append({"member": row["frame_name"], "story": frame.get("story_label"),
            "section": frame.get("section_assigned"), "rows": row["force_rows"],
            "elements": row["analysis_elements"], "b2": section.get("T2_cm"), "b3": section.get("T3_cm"),
            "fc": material.get("fc_MPa"), "fy": material.get("fy_MPa"),
            "length": geom.get("object_i_j_length_m"), "j_offset": geom.get("offset_j_m"),
            "face_span": geom.get("observed_output_face_span_m"), "j_is_joint": geom.get("last_station_is_joint_j"),
            "status": row["force_status"], "reason": row["reason_codes"]})
    replay = report["static_replay"]
    content = '<h1>Column force bank and static combination verification</h1><p>' + _val(report["run_id"]) + '</p>'
    content += ('<p><strong>' + _val(report["observed_column_count"]) + '/' + _val(report["selected_column_count"]) +
        ' selected columns · ' + _val(report["force_row_count"]) + ' force rows · ' +
        _val(report["recorded_output_count"]) + ' recorded cases and combinations</strong></p>')
    content += ('<p>This archive has its own model and analysis identity. Linking it to a separate YENI run requires verification. ' +
        'Native P, V2, V3, T, M2 and M3 signs and analysis element, station and step identifiers are preserved. ' +
        'Components from a response spectrum or envelope row require verification before use as a concurrent design vector. ' +
        'Engineering compliance is <strong>NOT_PROVEN / NOT_READY</strong>.</p>')
    content += '<h2>Columns and source sections</h2>' + _table((
        ("member", "Column"), ("story", "Story"), ("section", "Source section"), ("b2", "b2 (cm)"),
        ("b3", "b3 (cm)"), ("fc", "Fc (MPa)"), ("fy", "Fy (MPa)"), ("rows", "Row"),
        ("elements", "Analysis elements"), ("length", "I–J boyu (m)"), ("j_offset", "J offset (m)"),
        ("face_span", "Output-face spacing (m)"), ("j_is_joint", "Final output at node J"),
        ("status", "Source"), ("reason", "Open issue")), members)
    content += ('<p>TS500 clear and effective lengths require separate verification from output-face spacing. ' +
        'Verification of the actual or selected design cage requires independent evidence beyond the model reinforcement settings.</p>')
    content += '<h2>Case and combination coverage</h2>' + _table((
        ("name", "Source name"), ("kind", "Type"), ("case_type", "Native case type"), ("operator", "Native operation"),
        ("row_count", "Row"), ("members_with_rows", "Columns with data"), ("expected_members", "Expected"),
        ("step_types", "Step types"), ("step_numbers", "Step or mode number"), ("missing_members", "Eksikler")), report["case_coverage"])
    content += ('<h2>Static Linear Add recalculation</h2><p>' + _val(replay["matched_rows"]) +
        ' rows / ' + _val(replay["scalar_comparisons"]) + ' scalar comparisons. Maximum absolute difference ' +
        _number_html(replay["maximum_absolute_difference"], 6) + '. Numerical tolerance ' +
        _number_html(replay["absolute_tolerance_native"], 6) + ' + ' +
        _number_html(replay["relative_tolerance"], 6) +
        ' × max(|calculated|, |source|) in the corresponding native kN or kN·m unit.</p>')
    content += _table((("combination", "Combination"), ("status", "Source expression"),
        ("expected_rows", "Expected rows"), ("matched_rows", "Matched"), ("mismatched_rows", "Different"),
        ("unresolved_rows", "Unresolved"), ("maximum_absolute_difference", "Maximum |Δ|"),
        ("reason", "Coverage or issue")), replay["combinations"])
    chain = report.get("demand_chain")
    if chain:
        design = chain["design_summary"]
        content += ('<h2>CE-02 · Column force trace</h2><p>' + _val(chain["combination_count"]) +
            ' combinations and ' + _val(chain["static_candidate_count"]) + ' verified static source candidates. ' +
            'N = −P with compression positive. Local V2 and V3 signs are preserved. T, M2 and M3 are multiplied by 100 to convert to kN·cm. ' +
            'Tension is retained and the source signs at end J are preserved. The analysis order and design selection are ' +
            'NOT_PROVEN. The moments shown are the source values before magnification.</p>')
        content += _table((("combination", "Combination"), ("classification", "Source class"),
            ("case_names", "Source cases"), ("static_candidate_count", "Static candidate"),
            ("reason", "Open issue")), chain["combinations"])
        content += ('<h3>ETABS governing combination references</h3><p>' + _val(design["row_count"]) +
            ' design summary rows, ' + _val(design["reference_count"]) + ' PMM/VMaj/VMin references, ' +
            _val(design["known_combination_references"]) + ' links to defined combinations and ' +
            _val(design["unique_static_links"]) + ' links to unique static sources. ' +
            _val(design["ambiguous_design_station_rows"]) + ' duplicate station records and ' +
            _val(design["references_without_exact_station"]) + ' references lacking an exact station match ' +
            'are counted separately. These groups may overlap.</p>')
        content += ('<p>Matching uses the exact summary station. The PMMRatio field contains ' +
            _val(design["null_pmm_ratio_rows"]) + ' blank cells, which are treated as unknown. ' +
            'The mapping from VMaj/VMin to V2/V3 awaits verification. The ETABS design summary provides references. Full coverage of the selected design combinations ' +
            'and independent capacity verification require separate evidence.</p>')
        if design.get("reason"):
            content += '<p>Summary source ' + _val(design["reason"]) + '</p>'
        content += _table((("member_id", "Column"), ("static_candidate_count", "Static candidate"),
            ("design_rows", "Design row"), ("unique_static_links", "Unique static link"),
            ("pmm_combinations", "PMM references"), ("major_shear_combinations", "Major-axis shear"),
            ("minor_shear_combinations", "Minor-axis shear")), chain["members"])
        content += ('<p>The full JSON export includes each candidate’s seven-field native key, source row, ' +
            'combination factors, six force components and design summary links. ' +
            'The view is derived on read from the raw SQLite force bank.</p>')
        content += '<p>Demand view SHA-256 ' + _val(chain["result_sha256"]) + '</p>'
    prechecks = report.get("column_prechecks")
    if prechecks:
        critical, bounds = prechecks["critical_selection"], prechecks["reinforcement_bounds"]
        content += ('<h2>VS13 · Governing static records</h2><p>' + _val(critical["candidate_count"]) +
            ' static candidates yielded ' + _val(critical["critical_state_count"]) + ' source records flagged by the governing criteria. ' +
            'The selection retains ties and both signs. PMM requires the full demand population. ' +
            'Each reported vector uses components from a single source row.</p>')
        extrema = [{**m, **{c["criterion"]: c["magnitude"] for c in m["criteria"]}} for m in critical["members"]]
        content += _table((("member_id", "Column"), ("candidate_count", "Static candidate"),
            ("expected_static_states", "Expected source coverage"), ("source_subset_coverage", "Subset coverage"),
            ("N_COMPRESSION_MAX", "Compression (kN)"), ("N_TENSION_MAX", "Tension magnitude (kN)"),
            ("M2_ABS_MAX", "|M2| (kN·cm)"), ("M3_ABS_MAX", "|M3| (kN·cm)"),
            ("V2_ABS_MAX", "|V2| (kN)"), ("V3_ABS_MAX", "|V3| (kN)"), ("T_ABS_MAX", "|T| (kN·cm)")), extrema)
        content += ('<p>Each column is an independent extreme. Use the complete vectors and the criterion-to-state_id links ' +
            'in the JSON export for concurrent force components.</p>')
        content += ('<h2>Longitudinal reinforcement area limits · TBDY 2018 7.3.2.1</h2><p>' +
            _val(bounds["calculated_member_count"]) + '/' + _val(bounds["selected_member_count"]) +
            ' columns evaluated using Ac=b2×b3, As,min=0.01Ac and As,max=0.04Ac. ' +
            'Limits are inclusive. Ductility class, actual cage, bar diameter and count, and lap splice conditions require separate verification. ' +
            'The 6% limit at lap splices applies separately from the general 4% upper limit.</p>')
        content += _table((("member_id", "Column"), ("story", "Story"), ("section_name", "Section"),
            ("gross_area_cm2", "Ac (cm²)"), ("minimum_as_cm2", "As,min (cm²)"), ("maximum_as_cm2", "As,max (cm²)"),
            ("provided_as_cm2", "Verified installed As"), ("status", "Area calculation"), ("reason", "Open issue")), bounds["rows"])
        content += '<p>Numerical comparison with source AsMin ' + _val(bounds["source_comparison_counts"]) + '</p>'
        content += ('<p>Source AsMin is a model output. Differences from the reference bounds are numerical comparisons. ' +
            'Code compliance and engineering acceptance require further evidence. ' +
            'A governing axial demand for the code combination G+Q+E still requires verification.</p>')
        content += '<p>Preliminary calculation SHA-256 ' + _val(prechecks["result_sha256"]) + '</p>'
    stability = report.get("column_stability")
    if stability:
        content += ('<h2>VS14 · Section stiffness and lengths</h2><p>' + _val(stability["calculated_section_count"]) +
            ' columns with ' + _val(stability["distinct_section_count"]) + ' distinct rectangular sections and ' +
            _val(stability["native_property_match_count"]) + ' matching A, I and r source comparisons. ' +
            'E×I is the gross stiffness calculated with the observed modulus of elasticity. Effective and analysis stiffness require separate evidence. ' +
            'The report evaluates r=√(I/A) and the TS500 0.30h approximation separately.</p>')
        stiffness_rows = []
        for row in stability["sections"]:
            section, elastic = row["section"] or {}, row["elastic"] or {}
            stiffness_rows.append({**row, **section, **elastic, **row["lengths"]})
        content += _table((("member_id", "Column"), ("section_name", "Section"), ("i22_mm4", "I22 (mm⁴)"),
            ("i33_mm4", "I33 (mm⁴)"), ("r22_exact_mm", "r22 (mm)"), ("r33_exact_mm", "r33 (mm)"),
            ("observed_E_MPa", "E (MPa)"), ("object_i_j_m", "I–J (m)"), ("output_face_span_m", "Output spacing (m)"),
            ("property_comparison_status", "Source comparison")), stiffness_rows)
        content += ('<p>TS500 moment magnification requires verified clear length, k, sidesway classification, creep, ' +
            'end-moment curvature signs and analysis basis. ' +
            'The decision is NOT_PROVEN because the clear length in the text of 7.29 conflicts with the printed symbol lk.</p>')
        ecc = stability["eccentricity"]
        content += ('<h2>Minimum eccentricity reference · TS500 6.16</h2><p>Native T3 is the local 2 dimension and T2 is the local 3 dimension. e,min=15+0.03h (mm), with h=T2 for M2 and ' +
            'h=T3 for M3. ' + _val(ecc["state_count"]) + ' static source records with ' + _val(ecc["axis_comparison_count"]) +
            ' axis records. ' + _val(ecc["status_counts"]) + '. Rows without compression are listed separately. ' +
            'The rule applies to design end moments. Comparisons at interior stations serve as numerical references. ' +
            'Source vectors and full row traces are available in the JSON export.</p>')
        content += _table((("member_id", "Column"), ("candidate_count", "Static record"),
            ("m2_counts", "M2 source comparison"), ("m3_counts", "M3 source comparison")), ecc["members"])
        content += '<p>Stiffness and eccentricity SHA-256 ' + _val(stability["result_sha256"]) + '</p>'
        content += '<p>Dayanak: <a href="' + escape(stability["reference_url"], quote=True) + '">TS500/2000 copy (EMU)</a>.</p>'
    cages = report.get("column_cages")
    if cages:
        content += ('<h2>VS15 · Proposed reinforcement layouts</h2><p>' + _val(cages["bound_member_count"]) +
            ' columns with three proposed layouts each, 16Φ24, 16Φ28 and 16Φ32. The proposed Φ12 tie uses the TS500 7.4.1 minimum diameter. Installed or selected reinforcement requires separate evidence. ' +
            'CSI cover is measured to the outside face of the tie. Cover to the longitudinal bar center equals model cover plus proposed tie diameter plus φ/2. ' +
            'Model bar names are identifiers. Bar diameters come from the proposal.</p>')
        content += _table((("profile_id","Section profile"),("label","Proposal"),("as_cm2","As (cm²)"),
            ("rho_percent","ρ (%)"),("center_offset_mm","Cover to bar center (mm)"),
            ("minimum_clear_spacing_mm","Clear spacing (mm)"),("area_ratio_status","Area comparison"),
            ("spacing_status","Spacing coverage"),("reason","Open issue")),cages["candidates"])
        for cage in cages["candidates"]:
            layout = next((p["layout"] for p in (report.get("column_transverse") or {}).get("proposals",[])
                if p["candidate_id"]==cage["candidate_id"]),None)
            if cage["geometry_status"] == "PROPOSED_GEOMETRY_CALCULATED": content += _column_cage_svg(cage,layout)
        content += ('<p>The proposals cover longitudinal layouts. Tie and crosstie detailing, aggregate diameter, confinement, splices, ' +
            'bar availability and project material factor acceptance require verification. ' +
            'The three layouts are evaluated as candidates for engineering review.</p>')
        content += '<p>Reinforcement proposals SHA-256 '+_val(cages["result_sha256"])+ '</p>'
    pmm = report.get("column_pmm")
    if pmm:
        content += ('<h2>Conditional PMM · Full static source population</h2><p>' + _val(pmm["static_state_count"]) +
            ' static states × 3 layouts = ' + _val(pmm["assessment_count"]) + ' comparisons using the original source forces. ' +
            'N=−P. M2 and M3 use the CSI local signs. γc=1.5 and γs=1.15 are calculation scenario inputs pending project acceptance. ' +
            'Steel strain is evaluated at each bar center. The circular disk intersection area and first moments account for overlap with the concrete.</p>')
        content += '<p>Numerical states '+_val(pmm["status_counts"])+'. Open issues '+_val(pmm["reason_counts"])+'.</p>'
        summary_rows = []
        for item in pmm["members"]:
            summary_rows.append({**item,"maximum_resolved_utilization":round(item["maximum_resolved_utilization"],6)
                if item["maximum_resolved_utilization"] is not None else None,
                "critical_keys":[s["native_key"] for s in item["critical_resolved_states"]]})
        content += _table((("member_id","Column"),("story","Story"),("candidate_label","Proposal"),("as_cm2","As (cm²)"),
            ("static_state_count","Static record"),("maximum_resolved_utilization","Maximum resolved conditional ratio"),
            ("critical_keys","Governing source key"),("status_counts","Numerical coverage"),
            ("numeric_population_complete","Full numerical population")),summary_rows)
        content += ('<p>Angular sampling starts at 72, 144 and 288 and can refine to 1152. The force residual is ≤1 N. ' +
            'The difference between consecutive radial solutions is ≤0.001 kN·m plus a 0.2% relative allowance. These are observed convergence measures. ' +
            'Unresolved solutions and numerical boundary cases require review. The conditional ratio divides moment demand at fixed N by ' +
            'the strain-compatible capacity at the same N and moment direction. The ETABS design PMM ratio is a separate quantity. ' +
            'The solver finds N(c,θ)=Nsource and M2·u3−M3·u2=0 together within the finest angular bracket, ' +
            'with a direction residual ≤1000 N·mm. Axial equilibrium is solved at each intermediate angle using strain compatibility.</p>')
        content += ('<p>The calculation uses the source moments before minimum eccentricity or second-order adjustments. ' +
            'The complete seismic design population, actual reinforcement, detailing and final selection remain <strong>DENIED / NOT_PROVEN / NOT_READY</strong>. ' +
            'The full JSON includes each source vector, candidate ID, convergence history and resolved θ/c/N/M2/M3 point.</p>')
        content += '<p>Conditional PMM SHA-256 '+_val(pmm["result_sha256"])+ '</p>'
        content += '<p>Calculation references '+', '.join('<a href="'+escape(url,quote=True)+'">'+escape(name)+'</a>'
            for name,url in cages["references"].items())+'</p>'
    transverse = report.get("column_transverse")
    if transverse:
        content += ('<h2>VS16 · Proposed ties and crossties</h2><p>' + _val(transverse["bound_member_count"]) +
            ' columns with transverse reinforcement material linked to its native record. The Φ12/100 proposal uses one closed perimeter tie and ' +
            'three crossties per direction, with five assumed effective legs per direction. Lines show projected centerlines. Hooks, bends and vertical placement require verification. ' +
            'Native tie names and leg counts identify source records.</p>')
        content += _table((("profile_id","Section profile"),("confinement_material","Transverse reinforcement material"),
            ("observed_fywk_mpa","Source fywk (MPa)"),("scenario_fywd_mpa","Scenario fywd (MPa)"),
            ("steel_grade_compliance","Steel grade acceptance")),transverse["profiles"])
        proposal_rows = []
        for p in transverse["proposals"]:
            for name,axis in p["axes"].items():
                proposal_rows.append({**p,**axis,**axis["confinement"],"core_area_mm2":p["layout"]["core_area_mm2"]})
        content += _table((("candidate_label","Longitudinal proposal"),("shear_axis","Shear direction"),("bk_axis","bk ekseni"),
            ("core_area_mm2","Ack (mm²)"),("bk_mm","bk (mm)"),("asw_mm2","Asw (mm²)"),("ash_mm2","Ash (mm²)"),
            ("high_axial_required_ash_mm2","Ash at high N (mm²)"),("low_axial_required_ash_mm2","Ash at low N (mm²)"),
            ("maximum_lateral_leg_spacing_mm","Horizontal leg spacing (mm)"),("confinement_spacing_max_mm","Maximum confinement spacing s (mm)")),proposal_rows)
        content += ('<p>Ack is the outside-to-outside confined area, and bk is the distance between the outermost tie centerlines (TBDY 7.0). Ash uses leg projections perpendicular to bk. ' +
            'Asw uses legs parallel to the shear direction. Their numerical equality here follows from the orthogonal layout. ' +
            'birbirinin yerine konmaz. Denklem 7.1: max[0,30·s·bk·(Ac/Ack−1)·fck/fywk; 0,075·s·bk·fck/fywk]. ' +
            'The Nd≤0.20Acfck branch uses two-thirds of the high-load value. Both branches are shown pending verification of the full seismic axial load population. ' +
            'The separate spacing references are 50≤s≤min(bmin/3,6φlongitudinal,150) and horizontal spacing≤25φtie.</p>')
        content += ('<p>Actual confinement length requires verified clear length between beam faces and cantilever classification. ' +
            'The regular-column reference is max(ln/6,1.5hmax,500). The lower end of a cantilever uses 2hmax. Proposed hooks use ' +
            '135°/135°, inside bend diameter≥5φ and straight tail≥max(6φ,80). Fabrication details, overall compliance ' +
            'and final reinforcement selection remain NOT_PROVEN.</p>')
        content += '<p>Transverse reinforcement proposal SHA-256 '+_val(transverse["result_sha256"])+ '</p>'
    shear = report.get("column_shear")
    if shear:
        content += ('<h2>Conditional shear · Full static source population</h2><p>' + _val(shear["static_state_count"]) +
            ' static vectors × 3 proposals × 2 local directions = ' + _val(shear["assessment_count"]) +
            ' comparisons. For V2, bw=T2 and d=T3−cover to longitudinal bar center. For V3, bw=T3 and d=T2−cover to longitudinal bar center. ' +
            'Reference depth d uses the center of the opposite outer longitudinal layer. Design section acceptance remains open.</p>')
        content += ('<p>TS500 8.1 scenario with fctk=0.35√fck, fctd=fctk/1.5 and Vcr=0.65fctd·bw·d·(1+γ|N|/Ac), ' +
            'γ=0.07 in compression and γ=−0.30 in tension. Vc=0.8Vcr, Vw=(Asw/s)·fywd·d and Vr=Vc+Vw. A separate scenario uses Vc=0. ' +
            'A negative cracking factor leaves the branch with concrete contribution unresolved. The equilibrium Asw/s calculation ' +
            'covers |V|−Vc. Minimum reinforcement and detailing require separate checks.</p>')
        content += ('<p>Actual design Ve is NOT_PROVEN. The calculations use the recorded static-source V. ' +
            'The mandatory Vc=0 branch of TBDY 7.3.7.6 requires verified confinement location, seismic-only shear divided by total seismic-combination shear &gt;0.5 and ' +
            'Nd≤0.05Acfck. The JSON lists 0.85Ac√fck and the TS500 8.7 limit ' +
            '0.22fcd·bw·d as separate source comparisons. Applying the TS500 beam web provision to columns requires verification. ' +
            'Torsion interaction and second-order effects are outside this calculation.</p>')
        summary_rows = []
        for item in shear["members"]:
            ts,zero = item["branches"]["ts500"],item["branches"]["zero_concrete"]
            summary_rows.append({**item,"ts500_ratio":ts["maximum_source_utilization"],
                "zero_ratio":zero["maximum_source_utilization"],
                "critical_ts500":[r["native_key"] for r in ts["critical_source_states"]],
                "critical_zero":[r["native_key"] for r in zero["critical_source_states"]]})
        content += '<p>Numerical coverage '+_val(shear["status_counts"])+'. Open issues '+_val(shear["reason_counts"])+'.</p>'
        content += '<details><summary>Source comparisons by column, proposal and direction</summary>'+_table(
            (("member_id","Column"),("story","Story"),("candidate_label","Longitudinal proposal"),("shear_axis","Direction"),
             ("static_state_count","Static record"),("ts500_ratio","Maximum |V|/Vr · TS500"),("zero_ratio","Maximum |V|/Vr · Vc=0"),
             ("critical_ts500","Governing TS500 source"),("critical_zero","Governing Vc=0 source"),("status_counts","Numerical coverage")),summary_rows)+'</details>'
        content += '<p>Shear calculation SHA-256 '+_val(shear["result_sha256"])+'. <strong>DENIED / NOT_PROVEN / NOT_READY</strong>.</p>'
        content += '<p>Calculation references '+', '.join('<a href="'+escape(url,quote=True)+'">'+escape(name)+'</a>'
            for name,url in shear["references"].items())+'</p>'
    joints = report.get("column_joints")
    if joints:
        from .column_engine.column_joints import joint_summaries, joint_tie_summaries
        content += ('<h2>VS17 · Column–beam joint references</h2><p>' + _val(joints["joint_node_count"]) +
            ' native joints, ' + _val(joints["column_end_count"]) + ' column ends and ' + _val(joints["geometric_limit_count"]) +
            ' directional limits. Each end scenario assumes concentric, orthogonal sections at the joint center. ' +
            'Each row uses geometry from its end column. The stated lower column supplies the confinement reference. ' +
            'Physical joint faces and eccentricities require evidence beyond the native end connectivity.</p>')
        content += ('<p>TBDY 7.5.1 requires beams on all four sides and each beam width ≥75% of the corresponding column width. ' +
            'The confined and unconfined scenarios use 1.7 and 1.0, respectively, multiplied by bj×h×√fck. For a concentric joint, bj is governed by ' +
            'the column width and the narrowest beam width plus h. Dimensions are in mm, strength in MPa and results in kN. ' +
            '<strong>Joint Ve and SCWB are NOT_PROVEN</strong> pending beam reinforcement and seismic-compatible capacity states.</p>')
        content += '<p>Coverage '+_val(joints["status_counts"])+'. End scenarios '+_val(joints["enclosure_counts"])+'.</p>'
        if joints["graph"].get("reason"): content += '<p>Source link '+_val(joints["graph"]["reason"])+'.</p>'
        ends = joint_summaries(joints) if "rows" in joints else joints.get("end_summaries",[])
        content += '<details><summary>Column ends, beam connections and conditional shear limits</summary>'+_table((
            ("member_id","Geometry column"),("end","End"),("point_id","Joint"),("enclosure_scenario","Concentric classification"),
            ("beam_ids","Beams"),("limit_V2_kn","V2 limit (kN)"),("limit_V3_kn","V3 limit (kN)"),
            ("missing_faces","Face without a beam"),("narrow_faces","Narrow-beam face"),("status","Coverage"),("reason","Open issue")),ends)+'</details>'
        content += ('<h3>Joint confinement references · Eq. 7.1 basis</h3><p>The two lower-column axial load branches supply ' +
            'Ash/s references mapped to the physical direction. TBDY 7.5.2.3 applies the 40% and 60% factors to the same Φ12/100 proposal, ' +
            'using spacing limits of 150 and 100 mm and a minimum diameter of 8 mm. Capacity-based shear may require more reinforcement. ' +
            'The full joint requirement and actual reinforcement remain open.</p>')
        ties = joint_tie_summaries(joints) if "rows" in joints else joints.get("tie_summaries",[])
        content += '<details><summary>Confinement references by lower column, direction and proposal</summary>'+_table((
            ("member_id","End column"),("end","End"),("point_id","Joint"),("lower_column_id","Lower column"),
            ("axis","End direction"),("lower_axis","Lower column direction"),("candidate_label","Longitudinal proposal"),
            ("required_high_mm2","Ash at high N (mm²)"),("required_low_mm2","Ash at low N (mm²)"),
            ("proposed_ash_mm2","Proposed Ash (mm²)"),("spacing_mm","Proposed s (mm)"),("tie_reason","Open issue")),ties)+'</details>'
        content += '<p>Joint derivation SHA-256 '+_val(joints["result_sha256"])+'. '+', '.join(
            '<a href="'+escape(url,quote=True)+'">'+escape(name)+'</a>' for name,url in joints["references"].items())+'</p>'
    kinematics = report.get("column_kinematics")
    if kinematics:
        from .column_engine.column_kinematics import kinematic_summaries
        content += ('<h2>VS18 · Column end forces and joint movements</h2><p>' +
            _val(kinematics["linked_member_case_count"])+'/'+_val(kinematics["expected_member_case_count"])+
            ' column–combination source links. I/J forces come from the same single-valued static combination. '+
            'Intermediate stations remain in the demand trace. Output sections and end joints are reported at their respective locations. '+
            '<strong>Analysis order is NOT_PROVEN. Cm, β and magnified design moments are pending.</strong></p>')
        content += ('<p>Global U/R values are converted to verified I→J local axes. '+
            'L is the joint-to-joint length, with α2=−Δu3/L and α3=Δu2/L. R−α is the small joint rotation relative to the column chord. '+
            'Section end rotation, curvature and independent P–δ require separate calculations. The source table reports rounded displacements, '+
            'so a zero cell is limited by source precision.</p>')
        summary = kinematic_summaries(kinematics) if "rows" in kinematics else kinematics.get("summaries", [])
        content += '<details><summary>Source end forces for the same combination</summary>'+_table((
            ("member_id","Column"),("output_case","Combination"),("i_element","I analysis element"),("i_station_m","I station (m)"),
            ("j_element","J analysis element"),("j_station_m","J station (m)"),("i_P","I P (kN)"),("j_P","J P (kN)"),
            ("i_M2","I M2 (kN·m)"),("j_M2","J M2 (kN·m)"),("i_M3","I M3 (kN·m)"),("j_M3","J M3 (kN·m)"),
            ("status","Source link"),("force_reason","Open issue")),summary)+'</details>'
        content += '<details><summary>Joint movements and column chord</summary>'+_table((
            ("member_id","Column"),("output_case","Combination"),("point_i","I joint"),("point_j","J joint"),
            ("object_i_j_length_m","I–J boyu (m)"),("output_cut_span_m","Output-section spacing (m)"),
            ("delta_local_m","Δu1/2/3 (m)"),("chord_alpha2_rad","α2 (rad)"),("chord_alpha3_rad","α3 (rad)"),
            ("joint_i_relative_r2_rad","I R2−α2"),("joint_i_relative_r3_rad","I R3−α3"),
            ("joint_j_relative_r2_rad","J R2−α2"),("joint_j_relative_r3_rad","J R3−α3"),
            ("kinematics_reason","Open issue")),summary)+'</details>'
        content += '<details><summary>Recorded analysis stiffness basis</summary>'+_table((
            ("case_name","Case"),("stiffness_type","Stiffness setting"),("nonlinear_case_raw","Initial case record"),
            ("status","Source status"),("reason","Open issue")),kinematics["analysis_basis"]["cases"])+(
            '<p>Analysis order and full second-order behavior require independent verification of the linear static case and P-Delta settings. '+
            'A Nonlinear Case / None entry leaves the initial condition unverified.</p></details>')
        content += '<p>End derivation SHA-256 '+_val(kinematics["result_sha256"])+'. '+', '.join(
            '<a href="'+escape(url,quote=True)+'">'+escape(name)+'</a>' for name,url in kinematics["references"].items())+'</p>'
    sensitivity = report.get("column_sensitivity")
    if sensitivity:
        from .column_engine.column_sensitivity import sensitivity_summaries
        content += ('<h2>VS19 · Effective length and stiffness sensitivity</h2><p>'+
            _val(sensitivity["static_state_count"])+' static source records, '+_val(sensitivity["state_axis_count"])+
            ' axis records. '+_val(sensitivity["stiffness_scenario_count"])+' EI scenarios, '+
            _val(sensitivity["euler_reference_count"])+' Euler references and '+_val(sensitivity["zero_length_reference_count"])+
            ' lengths at which the equation denominator is zero. All intermediate stations and ties are retained.</p>')
        content += ('<p>TS500 7.19/7.21 gives EI(N·mm²)=0.4EcIc/(1+Rm) and Nk(kN)=π²EI/(1000lk(mm)²). Rm=0, 0.5 and 1 are scenario inputs. '+
            'Actual creep and effective stiffness require verification. The calculation uses i=0.30h and shows √(I/A) separately. '+
            'The 22i value is conditional for sidesway, 40i is an upper bound for sidesway prevented, '+
            'and 100i is the slenderness ceiling of the approximate method. Actual lk requires separate evidence.</p>')
        content += ('<p>lk,0(mm)=π√[EI/(1.3×1000×Nsource(kN))] is the length at which the Eq. 7.24 denominator equals zero. '+
            '<strong>Allowable effective length and the Euler length for Nk=N are separate quantities.</strong> '+
            'The approximate method remains limited to 100i. A positive denominator is a numerical result. '+
            'Engineering stability, Cm, β and design moments remain open.</p>')
        axes = sensitivity.get("axes", [])
        axis_rows, euler_rows = [], []
        for row in axes:
            axis_rows.append({**row, "ei_family": [format(s["effective_ei_nmm2_scenario"], ".6g") for s in row["scenarios"]]})
            for scenario in row["scenarios"]:
                euler_rows.append({"member_id":row["member_id"], "axis":row["axis"], "rm":scenario["creep_ratio_scenario"],
                    "nk_22":scenario["length_references"][0]["nk_kn_scenario"],
                    "nk_40":scenario["length_references"][1]["nk_kn_scenario"],
                    "nk_100":scenario["length_references"][2]["nk_kn_scenario"]})
        content += '<details><summary>Section, radius and EI scenarios</summary>'+_table((
            ("member_id","Column"),("axis","Axis"),("ec_mpa_observed","Ec (MPa)"),("gross_inertia_mm4","Ic (mm⁴)"),
            ("radius_reference_mm","i=0,30h (mm)"),("radius_exact_mm","√(I/A) (mm)"),
            ("length_22i_mm","22i (mm)"),("length_40i_mm","40i (mm)"),("length_100i_mm","100i (mm)"),
            ("ei_family","EI: Rm=0/0,5/1 (N·mm²)"),("status","Source"),("reason","Open issue")),axis_rows)+'</details>'
        content += '<details><summary>Euler loads at reference effective lengths</summary>'+_table((
            ("member_id","Column"),("axis","Axis"),("rm","Rm scenario"),("nk_22","Nk: 22i (kN)"),
            ("nk_40","Nk: 40i (kN)"),("nk_100","Nk: 100i (kN)")),euler_rows)+'</details>'
        summary = sensitivity_summaries(sensitivity) if "rows" in sensitivity else sensitivity.get("summaries", [])
        content += '<details><summary>Minimum denominator-zero lengths by column and axis</summary>'+_table((
            ("member_id","Column"),("axis","Axis"),("recorded_state_count","Static record"),
            ("maximum_source_n_kn","Maximum source N (kN)"),("minimum_zero_lengths_mm","lk,0: Rm 0/0,5/1 (mm)"),
            ("zero_lengths_exceed_100i","Beyond 100i"),("critical_source_states","All governing ties"),
            ("status_counts","Numerical coverage")),summary)+'</details>'
        content += '<p>Numerical coverage of reference denominators '+_val(sensitivity["denominator_status_counts"])+'.</p>'
        content += '<details><summary>Recorded axial force variation</summary>'+_table((
            ("member_id","Column"),("output_case","Combination"),("recorded_static_station_count","Station"),
            ("n_i_kn","I N (kN)"),("n_j_kn","J N (kN)"),("end_n_j_minus_i_kn","NJ−NI (kN)"),
            ("recorded_range_kn","N range across all records (kN)"),("recorded_values_status","Source observation")),
            sensitivity.get("axial_profiles", []))+('<p>TS500 7.6.2 requires a constant section and axial force, linear elastic analysis and a minimum-eccentricity basis. '+
            'Equal recorded N values address only one part of that evidence.</p></details>')
        content += ('<p>Sensitivity derivation SHA-256 '+_val(sensitivity["result_sha256"])+'. '+', '.join(
            '<a href="'+escape(url,quote=True)+'">'+escape(name)+'</a>' for name,url in sensitivity["references"].items())+
            ' · <strong>DENIED / NOT_PROVEN / NOT_READY</strong>.</p>')
    historical = report.get("historical_reconciliation")
    if historical:
        content += '<h2>Historical D7-B6 totals</h2>' + _table((
            ("story", "Story"), ("output_case", "Case"), ("column_count", "Column"),
            ("native_signed_p_sum_kN", "Native ΣP (kN)"), ("historical_signed_p_kN", "Tarihsel ΣP (kN)"),
            ("difference_kN", "Fark (kN)"), ("numeric_match", "Numerical match")), historical["items"])
        content += '<p>The physical cut, analysis generation and story φ authority require separate source verification.</p>'
    content += '<h2>Inputs for the next calculations</h2>' + _table((
        ("topic", "Work package"), ("available", "Source or available path"), ("remaining", "Link to verify")),
        report.get("engineering_evidence_gaps", report["engineering_gaps"]))
    content += ('<h2>Traceability</h2><p>Source ZIP SHA-256 ' + _val(report["source_archive_sha256"]) +
        '<br>Database SHA-256 ' + _val(report.get("database_sha256")) +
        '<br>Calculation SHA-256 ' + _val(report["result_sha256"]) + '</p>')
    if report.get("column_overview"):
        from .column_overview_report import overview_html
        from .column_quality_report import quality_html
        from .scwb_report import scwb_html
        from .beam_report import beam_html
        from .scenario_report import scenario_html
        quality = quality_html(report["column_pmm_quality"]) if report.get("column_pmm_quality") else ""
        scwb = scwb_html(report["column_scwb"]) if report.get("column_scwb") else ""
        beams = beam_html(report["beam_end_references"]) if report.get("beam_end_references") else ""
        scenarios = scenario_html(report['scwb_scenarios']) if report.get('scwb_scenarios') else ''
        content = overview_html(report["column_overview"]) + scenarios + scwb + beams + quality + '<details class="calculation-details"><summary>Source tables, formulas and intermediate calculations</summary>' + content + '</details>'
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><title>YENI · Column engineering summary</title>' +
        '<style>body{font:14px/1.5 system-ui;margin:32px;color:#243345}h1{font-size:23px}h2{margin-top:30px}' +
        'table{border-collapse:collapse;width:100%;font-size:11px}th,td{border:1px solid #cfd8e3;padding:6px;text-align:left}' +
        'th{background:#eaf0f6}p{overflow-wrap:anywhere}.overview-scroll{overflow-x:auto}.column-overview td{font-variant-numeric:tabular-nums}' +
        'details{margin:12px 0;border:1px solid #cfd8e3;border-radius:6px;padding:10px}summary{cursor:pointer;font-weight:600}' +
        'pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px;background:#f4f7fa;padding:12px}' +
        '@media print{thead{display:table-header-group}tr{break-inside:avoid}}</style>' + content + '</html>')


def _load_source(directory: Path, expected_sha: str) -> dict[str, Any]:
    source_file = directory / "input.source"
    if source_file.is_symlink() or not source_file.is_file():
        raise ReportUnavailable("Source file unavailable")
    if source_file.stat().st_size > _MAX_SOURCE_BYTES:
        raise ReportUnavailable("Archived source exceeds size limit")
    raw = archive_bytes(source_file)
    if sha256(raw).hexdigest() != expected_sha:
        raise ReportUnavailable("Archived source hash mismatch")
    decoded = json.loads(raw)
    if not isinstance(decoded, dict):
        raise ReportUnavailable("Archived source must be an object")
    return decoded


def _vs05_check_inventory(checks: list[dict], story_drift: dict | None,
                          b1: Mapping[str, Any] | None = None,
                          b1_source_status: str | None = None,
                          b2: Mapping[str, Any] | None = None,
                          wall_geometry: Mapping[str, Any] | None = None,
                          source_controls: Mapping[str, Any] | None = None,
                          earthquake_combinations: Mapping[str, Any] | None = None) -> dict:
    """Separate historical checks and source-derived checks; no fake code PASS."""
    entries = [{"check_id": c["check_id"], "evaluation": "BOUNDED_EXISTING"}
               for c in checks]
    if story_drift is not None:
        if story_drift.get("check_id") != "STORY_DRIFT":
            raise ValueError("UNEXPECTED_STORY_DRIFT_CHECK_ID")
        entries.append({"check_id": "STORY_DRIFT", "evaluation": "SOURCE_NUMERICAL",
                        "status": story_drift["status"],
                        "formal_compliance": "NOT_PROVEN"})
    if b1 is not None:
        if (b1.get("check_id") != "WEAK_STORY_B1"
                or b1.get("formal_compliance") != "NOT_PROVEN"
                or not isinstance(b1.get("b1_numerical"), Mapping)
                or b1["b1_numerical"].get("formal_compliance") != "NOT_PROVEN"
                or b1_source_status != "SOURCE_BOUND_NUMERICAL"):
            raise ValueError("B1_INVENTORY_SOURCE_CONTRACT_INVALID")
        numerical = b1["b1_numerical"]
        pairs = numerical.get("computed_story_direction_pairs")
        expected = numerical.get("expected_story_direction_pairs")
        if (type(pairs) is not int or type(expected) is not int
                or pairs < 1 or pairs != expected):
            raise ValueError("B1_INVENTORY_PAIR_COUNT_INVALID")
        entries.append({
            "check_id": "WEAK_STORY_B1",
            "evaluation": "CONDITIONAL_SOURCE_NUMERICAL",
            "status": numerical["numeric_condition"],
            "source_status": b1_source_status,
            "evaluated_count": pairs,
            "expected_count": expected,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        })
    elif b1_source_status is not None:
        # An attempted B1 source MUST remain visible even when it failed.
        entries.append({
            "check_id": "WEAK_STORY_B1",
            "evaluation": "BLOCKED_SOURCE",
            "status": "BLOCKED_SOURCE_BINDING",
            "source_status": b1_source_status,
            "evaluated_count": 0,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        })
    if b2 is not None:
        if (b2.get("check_id") != "SOFT_STORY_B2"
                or b2.get("formal_compliance") != "NOT_PROVEN"
                or b2.get("engineering_release") != "NOT_READY"):
            raise ValueError("B2_INVENTORY_SOURCE_CONTRACT_INVALID")
        entries.append({
            "check_id": "SOFT_STORY_B2",
            "evaluation": ("CONDITIONAL_SOURCE_NUMERICAL"
                           if b2["comparison_coverage"]["resolved"] else "BLOCKED_SOURCE"),
            "status": b2["numeric_condition"], "source_status": b2["status"],
            "expected_count": b2["expected_count"],
            "evaluated_count": b2["evaluated_count"],
            "comparison_coverage": b2["comparison_coverage"],
            "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY",
        })
    if wall_geometry is not None:
        if (wall_geometry.get("check_id") != "WALL_GEOMETRY_CHECK"
                or wall_geometry.get("formal_compliance") != "NOT_PROVEN"
                or wall_geometry.get("engineering_release") != "NOT_READY"):
            raise ValueError("WALL_GEOMETRY_INVENTORY_CONTRACT_INVALID")
        entries.append({"check_id": "WALL_GEOMETRY_CHECK",
            "evaluation": "CONDITIONAL_SOURCE_NUMERICAL" if wall_geometry["evaluated_count"] else
                          "NOT_APPLICABLE" if wall_geometry["status"] == "NOT_APPLICABLE" else "BLOCKED_SOURCE",
            "status": wall_geometry["numeric_condition"], "source_status": wall_geometry["status"],
            "expected_count": wall_geometry["expected_count"], "evaluated_count": wall_geometry["evaluated_count"],
            "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"})
    if source_controls is not None:
        from .source_control_bundle import CHECKS as SOURCE_CHECKS
        allowed = {c.check_id for c in SOURCE_CHECKS}
        for check in source_controls["checks"]:
            if (check.get("check_id") not in allowed or check.get("formal_compliance") != "NOT_PROVEN"
                    or check.get("engineering_release") != "NOT_READY"):
                raise ValueError("SOURCE_CONTROL_INVENTORY_CONTRACT_INVALID")
            entries.append({"check_id": check["check_id"],
                "evaluation": "CONDITIONAL_SOURCE_NUMERICAL" if check["evaluated_count"] else "BLOCKED_SOURCE",
                "status": check["status"], "expected_count": check["expected_count"],
                "evaluated_count": check["evaluated_count"], "formal_compliance": "NOT_PROVEN",
                "engineering_release": "NOT_READY"})
    if earthquake_combinations is not None:
        from .earthquake_combinations import CHECKS as COMBINATION_CHECKS
        allowed = {c.check_id for c in COMBINATION_CHECKS}
        for check in earthquake_combinations["checks"]:
            if (check.get("check_id") not in allowed or check.get("formal_compliance") != "NOT_PROVEN"
                    or check.get("engineering_release") != "NOT_READY"):
                raise ValueError("EARTHQUAKE_COMBINATION_INVENTORY_CONTRACT_INVALID")
            entries.append({"check_id": check["check_id"],
                "evaluation": "CONDITIONAL_SOURCE_NUMERICAL" if check["evaluated_count"] else
                              "NOT_APPLICABLE" if check["status"] == "NOT_APPLICABLE" else "BLOCKED_SOURCE",
                "status": check["status"], "expected_count": check["expected_count"],
                "evaluated_count": check["evaluated_count"], "not_applicable_count": check["not_applicable_count"],
                "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY"})
    ids = [e["check_id"] for e in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("DUPLICATE_REPORTED_CHECK_ID")
    return {"entries": entries, "count": len(entries)}


def _vs05_summary_row(drift: dict) -> dict:
    """Numerical coverage does not imply normative checks met or failed."""
    expected = drift["expected_story_case_direction_count"]
    evaluated = drift["evaluated_story_case_direction_count"]
    if type(expected) is not int or type(evaluated) is not int or not (0 <= evaluated <= expected):
        raise ValueError("STORY_DRIFT_INVALID_COVERAGE")
    return {"check_id": "STORY_DRIFT", "status": drift["status"],
            "expected_count": expected, "evaluated_count": evaluated,
            "met_count": 0, "unmet_count": 0, "not_applicable_count": 0,
            "not_proven_count": expected}


def _dominant_modal_periods(source: Mapping[str, Any], modal_result: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Derive dominant X/Y modal periods from captured period + participation tables (fail-closed)."""
    from math import isfinite

    if not isinstance(source, Mapping):
        return None
    period_table = ((source.get("analysis_sources") or {}).get("tables") or {}).get("Modal Periods And Frequencies")
    if not isinstance(period_table, Mapping) or period_table.get("status") != "CAPTURED":
        return None
    p_rows = period_table.get("rows")
    if not isinstance(p_rows, list) or not p_rows:
        return None

    m_table = source.get("table")
    m_rows = m_table.get("rows") if isinstance(m_table, Mapping) else None
    if not isinstance(m_rows, list) or not m_rows:
        m_rows = (modal_result or {}).get("rows") if isinstance(modal_result, Mapping) else None
    if not isinstance(m_rows, list) or not m_rows:
        return None

    active_case = None
    if isinstance(modal_result, Mapping) and isinstance(modal_result.get("case"), str) and modal_result["case"].strip():
        active_case = modal_result["case"].strip()

    periods: dict[tuple[str, int], float] = {}
    for row in p_rows:
        if not isinstance(row, Mapping):
            continue
        case = row.get("Case")
        if not isinstance(case, str) or not case.strip():
            continue
        case = case.strip()
        if active_case is not None and case != active_case:
            continue
        try:
            mode = int(str(row.get("Mode", "")).strip())
            period = float(str(row.get("Period", "")).strip())
        except (TypeError, ValueError):
            return None
        if mode <= 0 or not isfinite(period) or period <= 0.0:
            return None
        periods[(case, mode)] = period

    if not periods:
        return None

    best_x: dict[str, Any] | None = None
    best_y: dict[str, Any] | None = None
    for row in m_rows:
        if not isinstance(row, Mapping):
            continue
        case = row.get("Case")
        if not isinstance(case, str) or not case.strip():
            case = active_case
        if not isinstance(case, str) or not case.strip():
            continue
        case = case.strip()
        if active_case is not None and case != active_case:
            continue
        try:
            mode = int(str(row.get("Mode", "")).strip())
            ux = float(str(row.get("UX", "")).strip())
            uy = float(str(row.get("UY", "")).strip())
        except (TypeError, ValueError):
            continue
        period = periods.get((case, mode))
        if period is None or not isfinite(ux) or not isfinite(uy):
            continue
        if best_x is None or ux > best_x["ux_ratio"]:
            best_x = {"case": case, "mode": mode, "period_s": period, "ux_ratio": ux}
        if best_y is None or uy > best_y["uy_ratio"]:
            best_y = {"case": case, "mode": mode, "period_s": period, "uy_ratio": uy}

    if best_x is None and best_y is None:
        return None
    out: dict[str, Any] = {"basis": "MAX_MODAL_PARTICIPATION_UX_UY"}
    if best_x is not None:
        out["x"] = best_x
    if best_y is not None:
        out["y"] = best_y
    return out


def build_complete_report(root: Path, run_id: str) -> dict[str, Any]:
    """Load an exact run and render only the recorded results for finalized runs."""
    from .engineering.pipeline_snapshot import SEALED_SCHEMAS, read_receipts, read_snapshot

    if not isinstance(run_id, str) or _RUN.fullmatch(run_id) is None:
        raise ReportUnavailable("Invalid run ID")
    directory = Path(root) / run_id
    if directory.is_symlink() or not directory.is_dir():
        raise ReportUnavailable("Run directory unavailable")
    modal = _read_receipt(directory, "modal")
    if modal is None:
        raise ReportUnavailable("Modal receipt unavailable")
    try:
        input_sha = modal["input_sha256"]
        verified_source = []
        receipts = read_receipts(directory, input_sha=input_sha)
        snapshot = read_snapshot(directory, input_sha=input_sha, receipts=receipts, on_verified_source=verified_source.append)
        if snapshot is not None and snapshot["schema"] in SEALED_SCHEMAS:
            stages = snapshot["results"]
            evidence = stages["report_evidence"]
            return _assemble_complete_report(run_id, verified_source[0], receipts, stages, evidence, snapshot)
        return _build_legacy_report(directory, _load_source(directory, input_sha), receipts, snapshot)
    except (OSError, TypeError, ValueError, KeyError) as exc:
        if isinstance(exc, ReportUnavailable):
            raise
        raise ReportUnavailable("Recorded report cannot be verified") from exc


def _build_legacy_report(directory: Path, source: dict[str, Any],
                         receipts: Mapping[str, Mapping[str, Any]],
                         snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep compatibility with runs predating complete result snapshots."""
    modal = _read_modal_run(directory)
    quick = receipts.get("quick-geometry")
    if modal is None or quick is None:
        raise ReportUnavailable("Complete modal and geometry receipts required")
    if quick.get("input_sha256") != modal["input_sha256"]:
        raise ReportUnavailable("Modal and geometry sources conflict")
    try:
        geometry_source = source.get("geometry_capture")
        geometry = evaluate_geometry_capture(geometry_source)
    except (OSError, UnicodeError, ValueError, TypeError, KeyError) as exc:
        raise ReportUnavailable("Geometry source cannot be verified") from exc
    if geometry != quick["payload"]:
        raise ReportUnavailable("Geometry receipt does not match current evaluator")

    new_checks = None
    if "next_capture" in source:
        from .next_checks import evaluate_next_capture
        receipt = receipts.get("quick-extra")
        if receipt is None or receipt.get("input_sha256") != modal["input_sha256"]:
            raise ReportUnavailable("Missing VS03 receipt for captured VS03 sources")
        new_checks = evaluate_next_capture(source["next_capture"], geometry_source)
        if new_checks != receipt["payload"]:
            raise ReportUnavailable("VS03 source/receipt mismatch")
    vs04 = None
    vs04_receipt = None
    vs04_numerics = None
    vs04_numeric_receipt = None
    vs04_readiness = None
    vs04_readiness_receipt = None
    vs04_pipeline = None
    vs04_pipeline_receipt = None
    if "analysis_sources" in source:
        from .analysis_sources import review_analysis_sources
        vs04_receipt = receipts.get("vs04-schema")
        if vs04_receipt is None or vs04_receipt.get("input_sha256") != modal["input_sha256"]:
            raise ReportUnavailable("Missing or invalid VS04 source schema receipt")
        vs04 = review_analysis_sources(source["analysis_sources"])
        if vs04 != vs04_receipt["payload"]:
            raise ReportUnavailable("VS04 source/receipt mismatch")
        vs04_numeric_receipt = receipts.get("vs04-numerics")
        expected = source["analysis_sources"].get("numeric_stage_required") is True
        if expected and (vs04_numeric_receipt is None or
                         vs04_numeric_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS04 required numerical source receipt unavailable")
        if vs04_numeric_receipt is not None:
            from .analysis_numerics import evaluate_analysis_numerics
            if vs04_numeric_receipt.get("input_sha256") != modal["input_sha256"]:
                raise ReportUnavailable("VS04 numerical source input hash mismatch")
            vs04_numerics = evaluate_analysis_numerics(source["analysis_sources"])
            if vs04_numerics != vs04_numeric_receipt["payload"]:
                raise ReportUnavailable("VS04 numerical source/receipt mismatch")
        vs04_readiness_receipt = receipts.get("vs04-readiness")
        readiness_required = source["analysis_sources"].get("readiness_stage_required") is True
        if readiness_required and (vs04_readiness_receipt is None or
                                   vs04_readiness_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS04-E required readiness receipt unavailable")
        if vs04_readiness_receipt is not None:
            from .normative_basis import review_normative_readiness
            if vs04_readiness_receipt.get("input_sha256") != modal["input_sha256"]:
                raise ReportUnavailable("VS04-E readiness input hash mismatch")
            vs04_readiness = review_normative_readiness(source["analysis_sources"])
            if vs04_readiness != vs04_readiness_receipt["payload"]:
                raise ReportUnavailable("VS04-E readiness source/receipt mismatch")
        vs04_pipeline_receipt = receipts.get("vs04-pipeline")
        pipeline_required = source["analysis_sources"].get("pipeline_stage_required") is True
        if pipeline_required and (vs04_pipeline_receipt is None or
                                  vs04_pipeline_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS04 E-J required source pipeline receipt missing")
        if vs04_pipeline_receipt is not None:
            from .live_source_pipeline import evaluate_single_run_source_pipeline
            if vs04_pipeline_receipt.get("input_sha256") != modal["input_sha256"]:
                raise ReportUnavailable("VS04 E-J pipeline input hash mismatch")
            vs04_pipeline = evaluate_single_run_source_pipeline(source)
            if (vs04_pipeline != vs04_pipeline_receipt["payload"] or
                    vs04_pipeline.get("status") !=
                    "SOURCE_PIPELINE_EVALUATED_PENDING_ENGINEERING_REVIEW"):
                raise ReportUnavailable("VS04 E-J source/receipt content mismatch")

    # VS05 STORY_DRIFT is a candidate source-numeric check in this SAME
    # immutable run; verify the stage receipt by re-evaluating source.
    story_drift = None
    story_drift_receipt = receipts.get("vs05-story-drift")
    if ("vs05_delta_source" in source or
            "vs05_delta_capture_error" in source):
        if (story_drift_receipt is None or
                story_drift_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("VS05 STORY_DRIFT receipt missing or foreign")
        from .story_drift_binding import bind_story_drift
        story_drift = bind_story_drift(
            source.get("vs05_delta_source"),
            capture_error=source.get("vs05_delta_capture_error"))
        if story_drift != story_drift_receipt["payload"]:
            raise ReportUnavailable("VS05 STORY_DRIFT source/receipt mismatch")
    elif story_drift_receipt is not None:
        raise ReportUnavailable("Orphan VS05 STORY_DRIFT receipt")

    # R08 source/check record: immutable one-run seal, exact re-evaluation
    # on every export; no new analysis and no trust in stored numeric payload.
    r08_second_order = None
    r08_receipt = receipts.get("r08-second-order")
    if ("r08_second_order_source" in source or
            "r08_second_order_capture_error" in source):
        if (r08_receipt is None or
                r08_receipt.get("input_sha256") != modal["input_sha256"]):
            raise ReportUnavailable("R08 GLOBAL_SECOND_ORDER receipt missing or foreign")
        from .story_second_order import bind_story_second_order
        r08_second_order = bind_story_second_order(
            source.get("r08_second_order_source"),
            capture_error=source.get("r08_second_order_capture_error"))
        if r08_second_order != r08_receipt["payload"]:
            raise ReportUnavailable("R08 GLOBAL_SECOND_ORDER source/receipt mismatch")
    elif r08_receipt is not None:
        raise ReportUnavailable("Orphan R08 GLOBAL_SECOND_ORDER receipt")

    from .engineering.analysis_setup import DESIGN_COMBOS, STAGE, bind_analysis_setup, project_analysis_setup_reconciliation
    analysis_setup = None
    setup_receipt = receipts.get(STAGE)
    if "vs04_basis_probe" in source:
        analysis_setup = bind_analysis_setup(source)
        basis = source["vs04_basis_probe"]
        table_reads = basis.get("table_reads") if isinstance(basis, Mapping) else None
        if setup_receipt is None:
            if isinstance(table_reads, Mapping) and DESIGN_COMBOS in table_reads:
                raise ReportUnavailable("R03 analysis setup receipt missing")
        elif (setup_receipt.get("input_sha256") != modal["input_sha256"]
                or setup_receipt["payload"] != analysis_setup):
            raise ReportUnavailable("R03 analysis setup source/receipt mismatch")
    elif setup_receipt is not None:
        raise ReportUnavailable("Orphan R03 analysis setup receipt")

    from .engineering.column_axial import STAGE as AXIAL_STAGE, evaluate_column_axial
    axial = None
    axial_receipt = receipts.get(AXIAL_STAGE)
    if "column_axial" in source:
        if axial_receipt is None or axial_receipt["input_sha256"] != modal["input_sha256"]:
            raise ReportUnavailable("Column axial receipt missing or bound to another capture")
        try:
            axial = evaluate_column_axial(source, geometry, new_checks, setup=analysis_setup)
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            raise ReportUnavailable("Column axial source cannot be verified") from exc
        if axial != axial_receipt["payload"]:
            raise ReportUnavailable("Column axial source/receipt mismatch")
    elif axial_receipt is not None:
        raise ReportUnavailable("Orphan column axial receipt")

    pmm = None
    from .engineering.column_pmm import STAGE as PMM_STAGE, evaluate_column_pmm

    pmm_receipt = receipts.get(PMM_STAGE)
    member_request = (source.get("column_axial") or {}).get("request") or {}
    if member_request.get("pmm_member"):
        if pmm_receipt is None or pmm_receipt["input_sha256"] != modal["input_sha256"]:
            raise ReportUnavailable("Column PMM receipt missing or bound to another capture")
        try:
            pmm = evaluate_column_pmm(source, geometry, axial)
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            raise ReportUnavailable("Column PMM source cannot be verified") from exc
        if pmm != pmm_receipt["payload"]:
            raise ReportUnavailable("Column PMM source/receipt mismatch")
    elif pmm_receipt is not None:
        raise ReportUnavailable("Orphan column PMM receipt")

    stages = {
        "result": modal["result"], "geometry": geometry, "extra": new_checks, "vs04": vs04,
        "vs04_numerics": vs04_numerics, "vs04_readiness": vs04_readiness, "vs04_pipeline": vs04_pipeline,
        "story_drift": story_drift, "r08_second_order": r08_second_order, "analysis_setup": analysis_setup,
        "column_axial": axial, "column_pmm": pmm,
    }
    if snapshot is not None:
        old_stages = snapshot["results"]
        for key in ("beam_r10", "r10_live", "column_gates", "analysis_setup_reconciliation",
                    "r08_local_slenderness", "r14_closure"):
            stages[key] = old_stages.get(key)
    else:
        beam_r10 = r10_live = column_gates = None
        if axial is not None:
            from .engineering.beam_r10_live import project_beam_r10_live
            from .engineering.column_live_gates import project_column_gates
            from .engineering.column_r10_live import project_column_r10_live

            beam_r10 = project_beam_r10_live(source, geometry, axial, pmm, new_checks)
            r10_live = project_column_r10_live(source, geometry, axial, pmm, new_checks, beam_live=beam_r10)
            column_gates = project_column_gates(
                source, axial, pmm, local_axis_angle_deg=(r10_live or {}).get("local_axis_angle_deg"),
            )
        stages.update(beam_r10=beam_r10, r10_live=r10_live, column_gates=column_gates,
                      analysis_setup_reconciliation=(
                          project_analysis_setup_reconciliation(analysis_setup, source) if analysis_setup is not None else None
                      ), r08_local_slenderness=None, r14_closure=None)

    from .engineering.pipeline import derive_report_evidence

    evidence = derive_report_evidence(source, stages)
    if pmm is not None and snapshot is None:
        from .engineering.column_r08_local_live import project_column_r08_local_live
        from .engineering.column_r14_closure import project_column_r14_and_r15_closure

        local = project_column_r08_local_live(
            source, geometry, axial, pmm, evidence["r08_second_order"], r10_live=stages["r10_live"],
        )
        stages["r08_local_slenderness"] = local
        stages["r14_closure"] = project_column_r14_and_r15_closure(
            geometry=geometry, axial=axial, pmm=pmm, r08_second_order=evidence["r08_second_order"],
            r08_local=local, beam_r10=stages["beam_r10"], r10_live=stages["r10_live"],
            analysis_setup_reconciliation=stages["analysis_setup_reconciliation"],
        )
    return _assemble_complete_report(directory.name, source, receipts, stages, evidence, snapshot)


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


def _joint_shear_tables(r10, c29_detail=None):
    if not isinstance(r10, Mapping):
        return {}
    members = r10.get("per_member")
    ends_src = ([e for m in members.values() if isinstance(m, Mapping) for e in (m.get("member_joint_ends") or ())]
                if isinstance(members, Mapping) else list(r10.get("member_joint_ends") or ()))
    beam_ends = [e for e in ends_src if isinstance(e, Mapping) and e.get("status") == "JOINT_GEOMETRIC_REFERENCES_CALCULATED"]
    if not beam_ends:
        return {}
    beam_ends.sort(key=lambda e: (
        str(e.get("story") or ""),
        str(e.get("label") or ""),
        int(e["member_id"]) if str(e.get("member_id", "")).isdigit() else str(e.get("member_id") or ""),
        str(e.get("end") or ""),
    ))
    c29_open = {
        str(j["joint_id"])
        for j in ((c29_detail or {}).get("joints") or ())
        if isinstance(j, Mapping) and j.get("joint_id") and (
            not j.get("registered_3d_collision_free")
            or (j.get("fabrication_trial") or {}).get("outstanding")
        )
    }
    confinement_rows, shear_rows = [], []
    proven_ends = wall_ends = narrow_ends = enclosed_ends = 0
    proven_complete_axes = proven_axes = wall_axes = 0
    for end in beam_ends:
        col_tag = (f"{end['label']} / {end['member_id']} · {end['end']}"
                   if end.get("label") else f"{end['member_id']} · {end['end']}")
        pt_id = str(end.get("point_id") or "—")
        faces = end.get("faces") or {}
        face_list = [f"{face}: {info['frame_id']}/{info['native_end']} ({info['beam_width_mm']:.0f})"
                     for face in ("2+", "2-", "3+", "3-")
                     for info in (faces.get(face),) if isinstance(info, Mapping)]
        gaps = []
        if end.get("missing_faces"):
            gaps.append("missing " + ", ".join(end["missing_faces"]))
        if end.get("narrow_faces"):
            narrow_ends += 1
            gaps.append("narrow " + ", ".join(end["narrow_faces"]))
        enclosure = end.get("enclosure_scenario") or "—"
        if enclosure == "ENCLOSED":
            enclosed_ends += 1
        gamma = "1.7" if enclosure == "ENCLOSED" else ("1.0" if enclosure == "UNENCLOSED" else "—")
        enclosure_cell = f"{enclosure} ({gamma})"
        end_axes = [a for a in (end.get("axes") or ()) if isinstance(a.get("calculation"), Mapping)]
        first_calc = end_axes[0]["calculation"] if end_axes else {}
        col_dims = (f"{first_calc['b_mm']:.0f} × {first_calc['h_mm']:.0f}"
                    if first_calc.get("b_mm") is not None and first_calc.get("h_mm") is not None else "—")
        geom_hold = end.get("geometry_hold")
        end_proven = bool(end_axes) and all(a["calculation"].get("physical_geometry_proven") is True for a in end_axes)
        if geom_hold == "WALL_PANEL_AT_JOINT":
            wall_ends += 1
            basis_cell = "Hold · wall panel at joint"
        elif end_proven:
            proven_ends += 1
            basis_cell = "Proven (.e2k centered faces)"
        else:
            basis_cell = "Assumed centered sections"
        confinement_rows.append([str(end.get("story") or "—"), col_tag, pt_id, col_dims,
                                 ", ".join(face_list) or "—", "; ".join(gaps) or "None (4 faces ≥ 0.75b)",
                                 enclosure_cell, basis_cell])
        for axis_entry in end_axes:
            axis = str(axis_entry.get("axis") or "—")
            calc = axis_entry["calculation"]
            sh = axis_entry.get("joint_shear_ve") or {}
            digit = axis[-1] if axis in ("V2", "V3") else ""
            axis_beams = [f"{f}: {faces[f]['frame_id']}/{faces[f]['native_end']}"
                          for f in (f"{digit}+", f"{digit}-") if isinstance(faces.get(f), Mapping)]
            proven = calc.get("physical_geometry_proven") is True
            if geom_hold == "WALL_PANEL_AT_JOINT":
                wall_axes += 1
                face_cell = "Hold · wall panel"
            elif proven:
                proven_axes += 1
                face_cell = "Proven (.e2k)"
            else:
                face_cell = "Assumed centered"
            bj_h = f"{calc['bj_mm']:.1f} × {calc['h_mm']:.1f}"
            sway = (f"{sh['sway_a_ve_kn']:.3f} / {sh['sway_b_ve_kn']:.3f}"
                    if sh.get("sway_a_ve_kn") is not None and sh.get("sway_b_ve_kn") is not None else "—")
            vkol = sh.get("v_kol_used_kn")
            scope_ok = sh.get("column_shear_scope_complete") is True
            exp_n = len(sh.get("expected_seismic_combinations") or ())
            miss_n = len(sh.get("missing_column_shear_combinations") or ())
            vkol_tag = (f"Roof ({exp_n}/{exp_n})"
                        if sh.get("v_kol_basis") == "ROOF_JOINT_NO_UPPER_COLUMN_VKOL_ZERO"
                        else f"Signed ({exp_n - miss_n}/{exp_n})" if scope_ok
                        else f"Vkol=0 bound ({exp_n - miss_n}/{exp_n} signed)")
            vkol_cell = f"{vkol:.3f} · {vkol_tag}" if vkol is not None else "—"
            ve = sh.get("governing_ve_kn")
            vmax = sh.get("geometric_limit_kn", calc.get("geometric_limit_kn"))
            util = sh.get("utilization")
            within = sh.get("within_geometric_limit")
            if proven and ve is not None and vmax is not None and scope_ok:
                proven_complete_axes += 1
            holds = []
            if geom_hold == "WALL_PANEL_AT_JOINT":
                holds.append("wall panel at joint")
            elif not proven:
                holds.append("face offsets unverified")
            if ve is None:
                holds.append("joint shear Ve unrecorded")
            elif not scope_ok:
                holds.append("signed column Vkol open")
            if pt_id in c29_open:
                holds.append("C29 bar-clash hold")
            if ve is not None and within is False:
                decision = "Exceeds Vmax" + (" · " + "; ".join(holds) if holds else "")
            elif ve is not None and not holds:
                decision = "Within Vmax · proven geometry & Vkol"
            elif ve is not None:
                decision = "Within Vmax (screening) · " + "; ".join(holds)
            else:
                decision = "Hold · " + ("; ".join(holds) or "inputs unavailable")
            shear_rows.append([str(end.get("story") or "—"), col_tag, f"{pt_id} · {axis}",
                               ", ".join(axis_beams) or "—", enclosure_cell, bj_h, face_cell,
                               sway, vkol_cell,
                               f"{ve:.3f}" if ve is not None else "—",
                               f"{vmax:.3f}" if vmax is not None else "—",
                               f"{100.0 * util:.2f}" if util is not None else "—",
                               decision])
    conf_summary = (f"{proven_ends} geometry-proven / {len(confinement_rows)} beam-connected column ends "
                    f"({enclosed_ends} enclosed, {len(confinement_rows) - enclosed_ends} unenclosed, "
                    f"{narrow_ends} with narrow faces, {wall_ends} wall-coupled holds).")
    shear_summary = (f"{proven_complete_axes} proven geometry & Vkol / {len(shear_rows)} joint-axis checks "
                     f"({proven_axes} geometry-proven, {wall_axes} wall-coupled holds).")
    return {
        "joint_confinement_table": {
            "title": "6.1 · Beam–column joint confinement and effective width",
            "headers": ["Storey", "Column / ID · end", "Joint", "Column b × h (mm)",
                        "Incident beams (face: ID/end bw mm)", "Missing / narrow faces",
                        "Enclosure (γj)", "Geometry basis"],
            "rows": confinement_rows,
            "status": conf_summary,
            "note": (conf_summary + " TBDY 2018 §§7.5.1–7.5.2.2, Fig. 7.10. Enclosed joints (γj = 1.7) require "
                     "beams framing into all four column faces with bw ≥ 0.75 b; all other joints take γj = 1.0. "
                     "Standalone centered joints verify offset-free cardinal points in the reconciled .e2k export; "
                     "wall-coupled joints remain separate holds."),
        },
        "joint_shear_table": {
            "title": "6.2 / 6.3 · Beam–column joint shear demand Ve and limit Vmax",
            "headers": ["Storey", "Column / ID · end", "Joint · axis", "Incident beams", "Enclosure (γj)",
                        "bj × h (mm)", "Face geometry", "Sway A / B Ve (kN)", "Vkol (kN) · basis",
                        "Governing Ve (kN)", "Vmax (kN)", "Ve / Vmax (%)", "Decision"],
            "rows": shear_rows,
            "status": shear_summary,
            "note": (shear_summary + " TBDY 2018 §§7.5.2.1–7.5.2.2, Eqs. 7.11–7.13. Ve = 1.25 fyk (As1 + As2) − Vkol "
                     "against Vmax = γj bj h √fck. Roof joints resolve Vkol = 0 across all assigned seismic cases; "
                     "interior joints without signed seismic column cuts retain the conservative Vkol = 0 screening "
                     "bound. Anchorage and transverse ties (§7.5.2.3) remain separate checks. NOT_PROVEN."),
        },
    }


def _wall_capacity_shear_table(building):
    if not isinstance(building, Mapping):
        return {}
    walls = building.get("wall_sections") or {}
    boundaries = building.get("wall_boundaries") or {}
    piers = walls.get("piers") or ()
    batch_rows = (walls.get("batch") or {}).get("rows") or ()
    wall_items = boundaries.get("walls") or ()
    if not piers and not batch_rows and not wall_items:
        return {}

    branch_labels = {
        "ALTERNATIVE_D_LIMIT": "Alt. D-limit",
        "PRIMARY_EQ_7_16": "Primary Eq. 7.16",
        "SQUAT_WALL_VE_EQUALS_VD": "Squat Ve = Vd",
        "INTERVAL_STRADDLES_D_LIMIT_UPPER_BOUND": "Alt. D-limit (upper bound)",
    }
    rows = []
    evaluated_rows = satisfied_rows = hold_rows = 0
    rect_members = set()

    for pier in piers:
        pier_name = str(pier.get("pier") or "—")
        for mid in pier.get("members") or ():
            rect_members.add(mid)
        detail = pier.get("reinforcement") or {}
        vr_kn = detail.get("vr_kn")
        vmax_s = detail.get("solid_strut_limit_kn")
        vmax_c = detail.get("coupled_strut_limit_kn")
        vr_cell = f"{vr_kn:.3f}" if isinstance(vr_kn, (int, float)) else "—"
        vmax_cell = (
            f"{vmax_s:.3f} / {vmax_c:.3f}"
            if isinstance(vmax_s, (int, float)) and isinstance(vmax_c, (int, float))
            else "—"
        )
        sections = list(pier.get("seismic_sections") or ())
        if not sections:
            hold_reason = walls.get("source_reason") or pier.get("cage_reason") or "pier section forces unavailable"
            for mid in pier.get("members") or ("—",):
                hold_rows += 1
                rows.append([
                    pier_name, str(mid), "—", "—", "—", "—", "—", "—", "—", "—",
                    vr_cell, vmax_cell, "—", f"Hold · {hold_reason}",
                ])
            continue

        member_order = {m: idx for idx, m in enumerate(reversed(pier.get("members") or ()))}
        sections.sort(key=lambda r: (
            r.get("z_m") if isinstance(r.get("z_m"), (int, float)) else float("inf"),
            member_order.get(r.get("member"), 999),
            0 if r.get("face") == "Bottom" else 1,
            str(r.get("combination") or ""),
        ))
        for cut in sections:
            z_val = cut.get("z_m")
            z_txt = f" ({z_val:+.2f} m)" if isinstance(z_val, (int, float)) else ""
            cut_cell = f"{cut.get('story') or '—'} · {cut.get('member') or '—'} · {cut.get('face') or '—'}{z_txt}"
            combo = str(cut.get("combination") or "—")
            cap = cut.get("capacity_shear") or {}
            hbs = cap.get("height_branches") or {}
            if cap.get("status") in {
                "CAPACITY_SHEAR_SATISFIED",
                "EXCEEDS_WEB_SHEAR_RESISTANCE",
                "EXCEEDS_SECTION_UPPER_LIMIT",
            } and hbs:
                evaluated_rows += 1
                if cap["status"] == "CAPACITY_SHEAR_SATISFIED":
                    satisfied_rows += 1
                bkey = (
                    "LOWEST_MODELLED_WALL_BASE"
                    if isinstance(z_val, (int, float)) and z_val < 0.0 and "LOWEST_MODELLED_WALL_BASE" in hbs
                    else cap.get("governing_base_scenario") or next(iter(hbs))
                )
                hb = hbs[bkey]
                sb = hb["branches"]["solid"]
                cb = hb["branches"]["coupled"]
                solid_lim = max(b["branches"]["solid"]["ve_limit_height_kn"] for b in hbs.values())
                coupled_lim = max(b["branches"]["coupled"]["ve_limit_height_kn"] for b in hbs.values())
                solid_ve = max(b["branches"]["solid"]["ve_height_kn"] for b in hbs.values())
                coupled_ve = max(b["branches"]["coupled"]["ve_height_kn"] for b in hbs.values())
                solid_vr_r = max(b["branches"]["solid"]["ve_over_vr"] for b in hbs.values())
                coupled_vr_r = max(b["branches"]["coupled"]["ve_over_vr"] for b in hbs.values())
                solid_vm_r = max(b["branches"]["solid"]["ve_over_ve_max"] for b in hbs.values())
                coupled_vm_r = max(b["branches"]["coupled"]["ve_over_ve_max"] for b in hbs.values())
                b_codes = {
                    b["branches"][kd]["governing_branch_local"]
                    for b in hbs.values()
                    for kd in ("solid", "coupled")
                }
                if len(b_codes) == 1:
                    branch_txt = branch_labels.get(next(iter(b_codes)), next(iter(b_codes)))
                else:
                    branch_txt = " / ".join(branch_labels.get(c, c) for c in sorted(b_codes))
                base_cell = f"{hb['base_member']} Bot ({hb['base_z_m']:+.2f} m) · {hb['hw_over_lw']:.2f} · {hb['beta_v']:.1f}"
                nd_cell = f"[{hb['nd_interval_kn'][0]:.2f}, {hb['nd_interval_kn'][1]:.2f}]"
                mp_md_cell = (
                    f"[{hb['mp_interval_knm'][0]:.2f}, {hb['mp_interval_knm'][1]:.2f}] / "
                    f"{hb['md_raw_knm']:.2f} ({hb['moment_ratio_interval'][0]:.2f}–{hb['moment_ratio_interval'][1]:.2f})"
                )
                vd_cell = f"{cap['vd_raw_kn']:.3f}"
                ve_prime_cell = f"{sb['ve_prime_interval_kn'][0]:.3f}–{sb['ve_prime_interval_kn'][1]:.3f}"
                lim_cell = f"{solid_lim:.3f} / {coupled_lim:.3f}"
                sel_cell = f"{solid_ve:.3f} / {coupled_ve:.3f} · {branch_txt}"
                ratio_cell = (
                    f"{100.0 * solid_vr_r:.2f}/{100.0 * coupled_vr_r:.2f}% · "
                    f"{100.0 * solid_vm_r:.2f}/{100.0 * coupled_vm_r:.2f}%"
                )
                if cap.get("within_vr") and cap.get("within_ve_max"):
                    decision = f"Within Vr & Ve,max · {branch_txt} (envelope ordinates)"
                elif not cap.get("within_ve_max"):
                    decision = f"Exceeds Ve,max · {branch_txt}"
                else:
                    decision = f"Exceeds Vr (within Ve,max) · {branch_txt}"
                rows.append([
                    pier_name, cut_cell, combo, base_cell, nd_cell, mp_md_cell,
                    vd_cell, ve_prime_cell, lim_cell, sel_cell,
                    f"{sb['vr_kn']:.3f}", f"{sb['ve_max_kn']:.3f} / {cb['ve_max_kn']:.3f}",
                    ratio_cell, decision,
                ])
            else:
                hold_rows += 1
                hold_reason = cap.get("reason") or cut.get("reason") or walls.get("source_reason") or "inputs unavailable"
                rows.append([
                    pier_name, cut_cell, combo, "—", "—", "—", "—", "—", "—", "—",
                    vr_cell, vmax_cell, "—", f"Hold · {hold_reason}",
                ])

    if batch_rows:
        for group in batch_rows:
            members = group.get("members") or ()
            if group.get("pier") and any(m in rect_members for m in members):
                continue
            hold_rows += 1
            p_label = str(group.get("pier") or "Unassigned")
            cut_cell = f"{group.get('story') or '—'} · {', '.join(str(m) for m in members) or '—'}"
            if group.get("pier"):
                decision = "Hold · multi-panel basement pier (net-web/shell checks in 7.11 & 7.22)"
            else:
                decision = f"Hold · unassigned wall panel ({group.get('reason') or 'pier assignment required'})"
            rows.append([
                p_label, cut_cell, "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", decision,
            ])
    else:
        for item in wall_items:
            if item.get("member_id") in rect_members:
                continue
            hold_rows += 1
            p_label = str(item.get("pier") or "Unassigned")
            cut_cell = f"{item.get('story') or '—'} · {item.get('member_id') or '—'}"
            reason = item.get("reason") or item.get("status") or "pier stack and forces required"
            rows.append([
                p_label, cut_cell, "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", "—", f"Hold · {reason}",
            ])

    if not rows:
        return {}
    exp_cuts = walls.get("expected_capacity_shear") or 0
    summary = (
        f"{satisfied_rows} satisfied / {evaluated_rows} evaluated rectangular pier cuts "
        f"(expected {exp_cuts}; {hold_rows} separate multi-panel or unassigned wall hold rows)."
    )
    return {
        "wall_capacity_shear_table": {
            "title": "7.4 · Wall capacity shear and resistance (TBDY Eqs. 7.16–7.18)",
            "headers": [
                "Pier", "Storey · Wall · Face", "Combination", "Base · Hw/lw · βv",
                "Base Nd (kN)", "(Mp)t / (Md)t (kN·m · ratio)", "Raw Vd (kN)",
                "Eq. 7.16 Ve' (kN)", "1.2D / 1.4D Ve,lim (kN)", "Selected Ve (kN) · branch",
                "Web Vr (kN)", "Ve,max solid / coupled (kN)", "Ve / Vr · Ve / Ve,max (%)", "Decision",
            ],
            "rows": rows,
            "status": summary,
            "note": (
                summary + " TBDY 2018 §§7.6.6.3 & 7.6.7.1, Eqs. 7.16–7.18, Fig. 7.12c. "
                "Hardened base plastic moment (Mp)t uses fck and 1.25 fyk over the base compression interval; "
                "primary candidate Ve' = βv ((Mp)t / (Md)t) Vd is compared against the 1.2D (solid) and 1.4D (coupled) "
                "limits under both modelled-base (-5.15 m) and rigid-basement (0.00 m) scenarios, then checked "
                "separately against web Vr (Eq. 7.17) and section upper limit Ve,max (Eq. 7.18: 0.85 / 0.65 Ach √fck). "
                "Native response-spectrum combinations supply component envelope ordinates; multi-panel basement piers "
                "and unassigned wall panels remain explicit separate holds. NOT_PROVEN."
            ),
        },
    }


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
    for d in result["directions"]:
        case = f'{d["axis"]} · {d["case"]}'
        compared = 0
        agreements = 0
        for r in d["rows"]:
            compared += r["etabs_fi_kn"] is not None
            agreements += r["agrees_at_printed_precision"] is True
            rows.append([case, r["story"], fmt(r["weight_kn"]), fmt(r["height_above_base_m"], 2),
                         fmt(100 * Decimal(r["wihi_share"])), fmt(r["distributed_kn"]), fmt(r["roof_extra_kn"]),
                         fmt(r["fi_kn"]), fmt(r["etabs_fi_kn"]), fmt(r["difference_kn"]), fmt(r.get("fi_at_etabs_base_kn"))])
        totals.append([case, fmt(d["equivalent_base_shear_kn"]), fmt(d["sum_fi_kn"]), fmt(d["reaction_kn"]),
                       fmt(d["sum_etabs_fi_kn"]), fmt(d["etabs_balance_kn"]), fmt(d["base_difference_kn"]),
                       f'{compared}/{len(d["rows"])}', f'{agreements}/{len(d["rows"])}'])
        m = d.get("mass_reconstruction")
        if m:
            mass_settings.append(f'{case} uses {fmt(m["active_mass_t"])} t above the base. '
                                 f'With g = {m["g_m_s2"]} m/s² this gives {fmt(m["active_weight_kn"])} kN '
                                 f'and VtE = {fmt(m["equivalent_base_shear_kn"], 6)} kN.')
            for r in d["rows"]:
                mass_rows.append([case, r["story"], fmt(r["horizontal_mass_t"]), str(m["physical_count"]),
                                  fmt(r["mass_physical_count_fi_kn"]), str(m["declared_count"]),
                                  fmt(r["mass_declared_count_fi_kn"]), fmt(r["etabs_fi_kn"]), fmt(r["mass_difference_kn"], 6)])
        empty = ", ".join(d["empty_above"])
        settings.append(f'{case} uses {fmt(d["period_s"], 3)} s. The pattern ends at {d["top"]}.'
                        + (f' The verified empty levels above the physical roof are {empty}.' if empty else ""))
    origin = (f'Physical base elevation {result["base_z_m"]} m, physical roof {result["roof"]}, '
              f'ΣWi = {fmt(result["weight_kn"])} kN. ' + " ".join(dict.fromkeys(settings)))
    issue = result.get("source_issue")
    solved = result.get("solved_at") or "see solver log"
    note = (f'{result["method"]}. {origin} The roof addition uses the physical storey count. '
            'Fi at the ETABS total uses the same WiHi shares and roof rule with the opposing signed base reaction. '
            'ETABS Fi is the upper minus lower signed Bottom-cut shear, using a free surface above the roof. '
            f'Solution {solved}, EDB {result["generation"]["edb_sha256"][:12]}.')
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


def _assemble_complete_report(run_id: str, source: Mapping[str, Any],
                              receipts: Mapping[str, Mapping[str, Any]], stages: Mapping[str, Any],
                              evidence: Mapping[str, Any], snapshot: Mapping[str, Any] | None) -> dict[str, Any]:
    """Format archived evidence and attach provenance. No check evaluation."""
    from .engineering.pipeline_snapshot import SEALED_SCHEMAS

    modal = receipts.get("modal")
    quick = receipts.get("quick-geometry")
    schema = receipts.get("schema")
    geometry = stages["geometry"]
    if modal is None or quick is None or schema is None or geometry is None:
        raise ReportUnavailable("Complete modal and geometry receipts required")
    source_columns = source.get("geometry_capture")
    source_mode = schema["payload"]["source_mode"]
    example = source.get("example_context")
    synthetic_example = (isinstance(example, Mapping)
                         and example.get("classification") == "CONTRACT_FIXTURE"
                         and example.get("origin") == "GENERATED_OFFLINE_NOT_ETABS")
    shown_case = modal["payload"]["case"]
    full_projection = snapshot is not None and snapshot["schema"] in SEALED_SCHEMAS
    building = stages.get("building_design", evidence.get("building_design"))
    physical = (building or {}).get("support_dispositions")
    support_view = project_support_decisions(physical) if physical else None
    candidate_schedule = _column_candidate_schedule(stages, evidence)
    profile = evidence.get("seismic_project_profile")
    if profile is None and source_mode == "LIVE_ETABS":
        from .engineering.seismic_profile import project_seismic_profile
        wall_batch = ((building or {}).get("wall_sections") or {}).get("batch") or {}
        profile = project_seismic_profile(source, physical_scope=evidence.get("physical_story_scope"),
                                          basement=(wall_batch.get("modal_base") or {}).get("basement_reference"))
    profile_origin = "SEALED_RUN_RESULT" if "seismic_project_profile" in evidence else "ARCHIVED_SOURCE_DEFAULTS"
    modal_definition = next(item for item in check_registry() if item["check_id"] == "modal_mass_95")
    geo_checks = geometry.get("checks", [])
    required_geometry = {"column_rect_min", "beam_width_min", "beam_depth_min", "beam_depth_width"}
    if len(geo_checks) != len(required_geometry) or {c["check_id"] for c in geo_checks} != required_geometry:
        raise ReportUnavailable("Incomplete geometry check population")
    checks = [{**modal_definition, **stages["result"], "check_id": "modal_mass_95",
               "formal_compliance": "NOT_PROVEN"}, *geo_checks]
    new_checks = stages["extra"]
    if new_checks is not None:
        checks.extend(new_checks["checks"])

    vs04, vs04_numerics = stages["vs04"], stages["vs04_numerics"]
    vs04_readiness, vs04_pipeline = stages["vs04_readiness"], stages["vs04_pipeline"]
    axial = stages["column_axial"]
    story_drift, r08_second_order = evidence["story_drift"], evidence["r08_second_order"]
    vs06_b1_result, vs06_b1_source_status = evidence["vs06_b1_result"], evidence["vs06_b1_source_status"]
    b2, wall_geometry = evidence["soft_story_b2"], evidence["wall_geometry"]
    source_controls = evidence["source_controls"]
    earthquake_combinations = evidence["earthquake_combinations"]

    def receipt_hash(stage: str) -> str | None:
        receipt = receipts.get(stage)
        return receipt["receipt_sha256"] if receipt is not None else None

    frame_rows = ((source_columns or {}).get("tables", {}).get("FRAME_ASSIGNMENTS", {})
                  .get("rows", []) or [])
    frame_types = dict(sorted(Counter(str(row.get("Type", "UNKNOWN")) for row in frame_rows).items()))
    table_descriptors: dict[str, Any] = {}
    for role, table in (source_columns or {}).get("tables", {}).items():
        table_descriptors[role] = {
            "table_key": table.get("table_key"), "record_count": table.get("row_count"),
            "capture_status": table.get("status"), "fields": table.get("fields"),
            "field_metadata": table.get("field_metadata"),
        }
    metadata = source.get("capture_metadata") or {}
    source_table = source.get("table", {})
    counts = {
        "geometry_item_evaluations": sum(int(x.get("expected_count", 0)) for x in geo_checks),
        "geometry_evaluated": sum(int(x.get("evaluated_count", 0)) for x in geo_checks),
        "geometry_meets": sum(int(x.get("met_count", 0)) for x in geo_checks),
        "geometry_does_not_meet": sum(int(x.get("unmet_count", 0)) for x in geo_checks),
        "geometry_not_proven": sum(int(x.get("not_proven_count", 0)) for x in geo_checks),
        "geometry_not_applicable": sum(int(x.get("not_applicable_count", 0)) for x in geo_checks),
    }
    source_scope = ("modal 95% + 4 RC geometry screens"
                    + (" + concrete fck + A1 X/Y observed classification" if new_checks else "")
                    + (" + VS04-D analysis schema and five source arithmetic observations"
                       if vs04 else ""))
    if vs04_pipeline and vs04_pipeline.get("pipeline_contract_version") == "v2":
        source_scope += (
            " + VS04 E–J six source-only stages "
            "(initial E/F/G coverage retained; selected-case modal "
            "source reconciled when proven) "
            "+ five NOT_PROVEN regulatory evidence gates"
        )
    elif vs04:
        source_scope += " (E–J historical source evidence if recorded)"
    inventory = _vs05_check_inventory(
        checks, story_drift, vs06_b1_result, vs06_b1_source_status, b2, wall_geometry, source_controls,
        earthquake_combinations)
    if axial is not None:
        inventory["entries"].append({
            "check_id": axial["check_id"], "evaluation": "SELECTED_COMBINATION_NUMERICAL",
            "status": axial["status"], "expected_count": axial["expected_member_combination_count"],
            "evaluated_count": axial["evaluated_member_combination_count"],
            "formal_compliance": axial["formal_compliance"],
        })
        inventory["count"] += 1
    if r08_second_order is not None:
        inventory["entries"].append({
            "check_id": "GLOBAL_SECOND_ORDER",
            "evaluation": ("CONDITIONAL_SOURCE_NUMERICAL" if
                           r08_second_order["evaluated_story_direction_count"] else
                           "BLOCKED_SOURCE"),
            "status": r08_second_order["status"],
            "expected_count": r08_second_order["expected_story_direction_count"],
            "evaluated_count": r08_second_order["evaluated_story_direction_count"],
            "formal_compliance": "NOT_PROVEN", "engineering_release": "NOT_READY",
        })
        inventory["count"] += 1
    if earthquake_combinations is not None:
        source_scope += " + VS10 orthogonal combination coefficients / observed directional coverage (TBDY NOT_PROVEN)"
    if source_controls is not None:
        source_scope += " + VS09 concrete upper strength / modal method source subconditions (TBDY NOT_PROVEN)"
    if wall_geometry is not None:
        source_scope += " + WALL_GEOMETRY_CHECK observed panel subconditions (TBDY NOT_PROVEN)"
    if b2 is not None:
        source_scope += " + SOFT_STORY_B2 assumed Avg Drift/h adjacent-source arithmetic (TBDY NOT_PROVEN)"
    if vs06_b1_result is not None:
        pair_count = vs06_b1_result["b1_numerical"]["computed_story_direction_pairs"]
        source_scope += (" + WEAK_STORY_B1 X/Y source numerical "
                         + str(pair_count) + " physically observed-story pairs"
                         + " (infill assumptions; TBDY NOT_PROVEN)")
    elif vs06_b1_source_status is not None:
        source_scope += " + WEAK_STORY_B1 source BLOCKED (no numeric result)"
    if r08_second_order is not None:
        source_scope += (" + GLOBAL_SECOND_ORDER source-numerical " +
                         str(r08_second_order["evaluated_story_direction_count"]) +
                         "/" + str(r08_second_order["expected_story_direction_count"]) +
                         " story-direction records (global P-Delta NOT_PROVEN)")
    if story_drift is not None:
        source_scope += (" + STORY_DRIFT ETABS-derived source numerical "
                         + str(story_drift["evaluated_story_case_direction_count"])
                         + "/" + str(story_drift["expected_story_case_direction_count"])
                         + " records (TBDY NOT_PROVEN)")
    return {
        "schema": "tbdy.next.complete.engineering.report.v1",
        "run_id": run_id,
        "design_stage_provenance": {
            "status": "SEALED_PIPELINE_STAGE_RESULTS" if snapshot is not None else "UNSEALED_LEGACY_RECOMPUTATION",
            "snapshot_results_sha256": snapshot.get("results_sha256") if snapshot else None,
            "method": snapshot.get("method") if snapshot else None,
            "full_report_projection_only": full_projection,
            **({"remaining_scope": "This archived run predates complete result snapshots."}
               if not full_projection else {}),
        },
        "title": (f"TBDY Next Engine — {inventory['count']} bounded checks"
                  + (" + VS04 E–J source evidence" if vs04_pipeline else "")
                  + " (not full TBDY design)"),
        "model": ntpath.basename(str(metadata.get("model_filename", ""))) or None,
        "captured_at_utc": modal["captured_at_utc"],
        "source_mode": source_mode,
        **({"example_context": {key: example.get(key) for key in ("classification", "origin", "name", "scope")}}
           if synthetic_example else {}),
        "modal_case": shown_case,
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "scope": source_scope,
        "check_inventory": inventory,
        "vs04_source_summary": ({
            "pipeline_contract_version": vs04_pipeline.get("pipeline_contract_version"),
            "source_observed_count": vs04_pipeline.get("source_observed_count", 0),
            "source_diagnostic_resolved_count": vs04_pipeline.get(
                "source_diagnostic_resolved_count", 0),
            "source_unresolved_count": vs04_pipeline.get("source_unresolved_count", 0),
            "conditional_component_count": vs04_pipeline.get(
                "conditional_component_count", 0),
            "source_component_count": vs04_pipeline.get("source_component_count", 0),
            "regulatory_checks_executed": 0,
            "formal_compliance": "NOT_PROVEN",
        } if vs04_pipeline and vs04_pipeline.get("pipeline_contract_version") == "v2"
            else None),
        "vs04": vs04,
        "vs04_numerics": vs04_numerics,
        "vs04_readiness": vs04_readiness,
        "vs04_pipeline": display_check_group(vs04_pipeline),
        **{key: stages[key] for key in (
            "analysis_setup", "analysis_setup_reconciliation", "column_axial", "column_pmm",
            "column_gates", "beam_r10", "r10_live", "r08_local_slenderness", "r14_closure",
        ) if stages[key] is not None},
        **({"preflight_model_audit": stages["analysis_setup_reconciliation"]["preflight_model_audit"]}
           if isinstance(stages.get("analysis_setup_reconciliation"), Mapping)
           and stages["analysis_setup_reconciliation"].get("preflight_model_audit") is not None else {}),
        **({"dominant_modal_periods": _dom_periods}
           if (_dom_periods := _dominant_modal_periods(source, modal)) is not None else {}),
        **{key: value for key, value in evidence.items() if value is not None},
        **({"equivalent_period_table": _equivalent_period_table(
            evidence["equivalent_periods"], evidence.get("period_report_edition"))}
           if evidence.get("equivalent_periods") else {}),
        **({"floor_opening_table": _floor_opening_table(evidence["floor_opening_area"])}
           if evidence.get("floor_opening_area") else {}),
        **({"raft_contact_table": _raft_contact_table(evidence["raft_contact"])}
           if evidence.get("raft_contact") else {}),
        **(_raft_punching_tables(evidence["raft_punching"]) if evidence.get("raft_punching") else {}),
        **({"support_decision_report": support_view} if support_view else {}),
        **({"raft_column_report": project_raft_columns(evidence["raft_column_inventory"], support_view)}
           if evidence.get("raft_column_inventory") else {}),
        **({"floor_projection_table": _floor_projection_table(evidence["floor_projections"])}
           if evidence.get("floor_projections") else {}),
        **({"vertical_support_table": _vertical_support_table(evidence["vertical_support_paths"])}
           if evidence.get("vertical_support_paths") else {}),
        **(_equivalent_storey_tables(evidence["equivalent_storey_forces"])
           if evidence.get("equivalent_storey_forces") else {}),
        **({"project_seismic_axial_table": _project_seismic_axial_table(evidence["project_seismic_axial"])}
           if evidence.get("project_seismic_axial") else {}),
        **({"project_storey_weight_table": _storey_weight_table(r08_second_order)}
           if r08_second_order and r08_second_order.get("weight_base_reaction_kn") and r08_second_order.get("results") else {}),
        **({"storey_theta_table": _storey_theta_table(r08_second_order, evidence["storey_theta_factors"])}
           if r08_second_order and r08_second_order.get("results") and evidence.get("storey_theta_factors") else {}),
        **({"project_member_drift_table": _project_member_drift_table(evidence["project_member_drift"])}
           if evidence.get("project_member_drift") else {}),
        **({"drift_reference_table": _drift_reference_table(evidence["drift_report_comparison"])}
           if evidence.get("drift_report_comparison") else {}),
        **({"slab_thickness_table": _slab_thickness_table(building["slab_thickness"])}
           if building and "slab_thickness" in building else {}),
        **({"slab_flexure_table": _slab_flexure_table(building["slab_flexure"])}
           if building and "slab_flexure" in building else {}),
        **({"slab_serviceability_table": _slab_serviceability_table(building["slab_serviceability"])}
           if building and "slab_serviceability" in building else {}),
        **({"beam_serviceability_table": _beam_serviceability_table(building["beam_serviceability"])}
           if building and "beam_serviceability" in building else {}),
        **({"diaphragm_transfer_table": _diaphragm_transfer_table(building["diaphragm_transfer"])}
           if building and "diaphragm_transfer" in building else {}),
        **({"building_design": building} if building is not None else {}),
        "seismic_project_profile": profile, "seismic_profile_origin": profile_origin,
        "wall_design_calculations": wall_design_calculations((building or {}).get("wall_sections")),
        "column_candidate_schedule": candidate_schedule,
        **_beam_span_tables(evidence.get("beam_span_flexure")),
        **_beam_end_table(stages.get("beam_r10"), evidence.get("beam_span_flexure")),
        **_joint_shear_tables(stages.get("r10_live"), (building or {}).get("c29_joint_detail")),
        **_wall_capacity_shear_table(building),
        **column_magnification_tables(stages.get("r08_local_slenderness"), candidate_schedule=candidate_schedule,
                                      results_sha256=(snapshot or {}).get("results_sha256")),
        "vs03": display_check_group(new_checks),
        "checks": [display_check(check) for check in checks],
        "material_member_groups": material_member_groups(checks),
        **({"modal_mass_table": _modal_mass_table(stages["result"], source_table)}
           if "first_95_mode_x" in stages["result"] else {}),
        "modal_source_table": {
            "table_key": source_table.get("table_key"), "fields": source_table.get("fields"),
            "row_count": source_table.get("row_count"), "rows": source_table.get("rows"),
        },
        "geometry_source_summary": {
            "status": geometry.get("status"),
            "source_units": geometry.get("source_units"),
            "source_row_count": geometry.get("source_row_count"),
            "column_connectivity_count": geometry.get("column_connectivity_count"),
            "beam_connectivity_count": geometry.get("beam_connectivity_count"),
            "frame_types": frame_types,
            "tables": table_descriptors,
            "material_types": (source_columns or {}).get("material_types"),
        },
        "evaluation_counts": counts,
        "capture_metadata": metadata,
        "source_provenance": {
            "input_sha256": modal["input_sha256"],
            "modal_receipt_sha256": modal["receipt_sha256"],
            "geometry_receipt_sha256": quick["receipt_sha256"],
            "vs04_schema_receipt_sha256": receipt_hash("vs04-schema"),
            "vs04_numerics_receipt_sha256": receipt_hash("vs04-numerics"),
            "vs04_readiness_receipt_sha256": receipt_hash("vs04-readiness"),
            "vs04_pipeline_receipt_sha256": receipt_hash("vs04-pipeline"),
            "story_drift_receipt_sha256": receipt_hash("vs05-story-drift"),
            "r08_second_order_receipt_sha256": receipt_hash("r08-second-order"),
            **({"analysis_setup_receipt_sha256": receipt_hash("r03-analysis-setup")}
               if stages["analysis_setup"] is not None else {}),
            **({"column_axial_receipt_sha256": receipt_hash("column-axial")} if axial is not None else {}),
            **({"column_pmm_receipt_sha256": receipt_hash("column-pmm")} if stages["column_pmm"] is not None else {}),
            **({"engine_results_receipt_sha256": receipt_hash("engine-results")}
               if snapshot is not None else {}),
            "note": "These are local source/receipt fingerprints, not third-party authorization.",
        },
        "source_snapshot": source,  # Full raw 7 tables + exact material facts for independent review.
        "report_note": (
            "All numeric results are recorded as observed numerical subconditions. "
            "The applicable full TBDY/TS500 requirements, model-analysis validity and release "
            "have not been independently established. Export includes project metadata and "
            "source rows; review before sharing."
        ),
    }


def _val(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return escape(str(value), quote=True)


_DECIMAL_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_DIMENSION_FIELDS = re.compile(r"(?:^|_)(?:knm?|nmm\d*|mpa|mm\d*|cm\d*|m[234]|ton)(?:_|$)", re.I)
_ETABS_MASS_FIELDS = frozenset(("UX", "UY", "UZ", "RX", "RY", "RZ",
                                "SumUX", "SumUY", "SumUZ", "SumRX", "SumRY", "SumRZ"))
_ETABS_OTHER_NUMERIC = frozenset(("Period", "Frequency", "CircFreq", "Eigenvalue",
                                  "FX", "FY", "FZ", "MX", "MY", "MZ", "Drift", "K_proxy"))


def _number_html(value: Any, places: int) -> str:
    raw = str(value)
    if type(value) not in (float, int, Decimal, str) or not _DECIMAL_TEXT.fullmatch(raw):
        return _val(value)
    number = Decimal(raw)
    if number.is_zero():
        shown = "0"
    elif number.adjusted() > 14 or number.adjusted() < -places:
        mantissa, power = format(number, ".2E").split("E")
        shown = f"{mantissa.rstrip('0').rstrip('.')}e{power}"
    else:
        shown = format(number, f".{places}f").rstrip("0").rstrip(".")
    if shown == raw:
        return _val(value)
    return f'<span title="{_val(value)}">{escape(shown)}</span>'


def _cell_html(key: str, value: Any) -> str:
    if key == "vertical_equilibrium_residual_kn":
        return _number_html(value, 8)
    if key == "members_by_story" and isinstance(value, list):
        return "<br>".join(f"{_val(row['story'])} · {_val(row['member_ids_text'])}" for row in value)
    if (key.startswith(("theta_", "normalized_", "adjacent_normalized_", "relative_error_"))
            or key in ("Drift", "drift_raw", "etabs_story_drift_ratio", "average_drift_m",
                       "adjacent_average_drift_m", "etabs_avg_drift_m_candidate",
                       "etabs_reconciliation_residual_mm", "maximum_absolute_difference",
                       "lambda_effective_ratio")):
        return _number_html(value, 6)
    if (_DIMENSION_FIELDS.search(key)
            or key in ("FX", "FY", "FZ", "MX", "MY", "MZ", "K_proxy")):
        return _number_html(value, 2)
    if (type(value) in (float, Decimal) or key in _ETABS_MASS_FIELDS
            or key in _ETABS_OTHER_NUMERIC or key.endswith(("_m", "_s"))
            or key.startswith(("eta_", "beta_", "candidate_", "coefficient_"))
            or "ratio" in key
            or key in ("value", "limit", "factor", "common_factor", "threshold", "b2", "b3",
                       "fc", "fy", "length", "j_offset", "face_span",
                       "circular_frequency_rad_sec", "eigenvalue_rad2_sec2",
                       "expected_circular_frequency_rad_sec", "expected_eigenvalue_rad2_sec2",
                       "expected_frequency_cyc_sec", "observed_reciprocal_product")):
        return _number_html(value, 4)
    return _val(value)


def _table(columns: tuple[tuple[str, str], ...], rows: list[Mapping[str, Any]], cls: str = "") -> str:
    header = "".join(f"<th>{escape(title)}</th>" for _, title in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{_cell_html(key, item.get(key))}</td>" for key, _ in columns) + "</tr>"
        for item in rows
    )
    return f'<table class="{cls}"><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>'


def _with_material_members(items: list[dict], roster: list[dict]) -> list[dict]:
    by_material = defaultdict(list)
    for group in roster:
        if group["material_name"] is not None:
            by_material[group["material_name"]].append(group)
    return [{**item, **group} for item in items
            for group in by_material.get(item.get("material_name"), [{}])]


def _opening_anchorage_table(panel):
    evidence = panel["opening_anchorage"]
    title = _val(f'{panel["wall"]} / {evidence["joint"]} · {evidence["side"]} end')
    upper = evidence.get("upper_detail") or {}
    lower = evidence.get("lower_detail") or {}
    dowel = upper.get("dowelling", {})
    rows = []
    if upper:
        rows.append({"zone":"Upper overlap", "bar":upper["bar_mm"], "shape":"Continuous across both webs",
            "levels":len(upper["levels_m"]), "axes":upper["face_axes_mm"], "lb":upper["required_full_yield_mm"],
            "length":upper["minimum_straight_each_side_mm"], "open":upper["coordination"]})
        web = upper.get("receiving_web_check")
        if web:
            rows[-1]["open"] += f' Receiving web, {web["checks"]} signed or bounded checks, maximum steel ratio {web["steel_max"]:.3f}.'
        rows.append({"zone":"Dedicated transfer steel", "bar":dowel["bar_mm"], "shape":"Two straight dowels per level",
            "levels":len(dowel["levels_m"]), "axes":dowel["face_axes_mm"], "lb":dowel["ld_mm"],
            "length":dowel["straight_each_side_mm"], "open":f'Steel demand / capacity {dowel["steel_ratio"]:.3f}'})
    if lower:
        rows.append({"zone":"Free edge and soffit shoulder", "bar":lower["bar_mm"], "shape":"Integral U in plan",
            "levels":len(lower["levels_m"]), "axes":lower["face_axes_mm"], "lb":lower["required_full_yield_mm"],
            "length":lower["straight_leg_each_from_tangent_mm"],
            "open":f'Tangent {lower["tangent_inside_face_mm"]:.1f} mm, inside bend Ø {lower["inside_bend_diameter_mm"]:.1f} mm. '+lower["coordination"]})
        trim = lower["trim_bars"]
        hook = trim.get("foundation_hook")
        if hook:
            rows.append({"zone":"Mat " + hook["object"], "bar":trim["diameter_mm"], "shape":"Opposed 90° trimming-bar hooks",
                "levels":1, "axes":trim["x_from_open_edge_mm"], "lb":hook["required_hook_projection_mm"],
                "length":hook["projection_mm"], "open":f'Tail {hook["tail_mm"]:.0f} mm, bottom cover {hook["available_bottom_cover_mm"]:.0f} mm. '+hook["limits"]})
    forces = []
    for control in evidence.get("local_controls", []):
        strip = control["overlap_strip"] or {}
        sides = strip.get("sides", {})
        forces.append({**control, "strip":strip.get("bounds_m"), "sides":{k:v["global_kn_knm"] for k,v in sides.items()},
                       "jump":strip.get("jump_kn_knm")})
    return (f"<details><summary>{title} · proposed opening anchorage · HOLD</summary><p>"
            + _val(evidence.get("open_input") or "Dimensions are proposed. Original nodal equilibrium and common-strip shell resultants are reported separately.")
            + "</p>" + _table((("zone","Zone"),("shape","Path"),("bar","Ø (mm)"),("levels","Levels"),
                ("axes","Bar offsets (mm)"),("lb","Required length or hook projection (mm)"),("length","Proposed length or projection (mm)"),
                ("open","Coordination")),rows)
            + "<p>Global FX, FY, FZ (kN) and MX, MY, MZ (kN·m) about the audit node. Each strip uses the two outward shell faces over identical elevations. An empty strip lies outside the overlap.</p>"
            + _table((("case","Signed combination"),("point","Node"),("z_m","z (m)"),
                ("opposite_corner_count","Opposite native corners"),("native_balanced","Native balance"),
                ("strip","Overlap strip (m)"),("sides","Resultants by wall ID"),("jump","Sum")), forces) + "</details>")


def _basement_pier_tables(piers):
    groups = piers.get("basement_piers", [])
    if not groups:
        return ""
    inventory, cuts, layouts, pressure, ends, shells, alternatives = [], [], [], [], [], [], []
    membrane, edge_rows, through_bars = [], [], []
    returns, bridge_rows, bridge_series, bridge_phases, starters = [], [], [], [], []
    remote_walls = []
    opening_details = []
    for pier in groups:
        name = pier["pier"]
        geom = pier.get("geometry", {})
        inventory.append({**pier, **geom})
        for layout in pier.get("two_way_support_layouts", []):
            transfer = layout.get("transfer_connection") or {}
            if transfer and layout["column"] == "joint " + transfer["shared_joints"][0]:
                channel = transfer.get("coordinated_trial") or {}
                remote = channel.get("remote_endpoint_comparisons") or {}
                column = remote.get("column") or {}
                lap = column.get("zoned_transition") or {}
                if lap:
                    corner = remote["corner"]
                    overlap = remote.get("overlap") or {}
                    shell = lap["regional_shell"]
                    ties = lap["crank_tie_equilibrium"]
                    rows = [
                        (corner["joint"],"Corner and crosstie clear distance (mm)",overlap.get("clear_mm"),
                         overlap.get("required_mm"),channel["checks"]["remote_corner_and_overlap"]),
                        (column["joint"],"Regional shell corners within selection limit",
                         sum(r["satisfied"] for r in shell["stations"]),shell["corner_count"],shell["satisfied"]),
                        (column["joint"],"Outward bends with individually balanced transverse ties",
                         ties["balanced_hook_pairs"],ties["bar_count"],not ties["unbraced"]),
                        (column["joint"],"Intersections in simultaneous bend-tie layout",
                         ties["common_plane_assembly"]["interfering_pairs"],0,ties["common_plane_assembly"]["satisfied"])]
                    for face, val in sorted(lap["straight_lap_enclosure"].items()):
                        rows.append((column["joint"],"Longitudinal bars enclosing straight lap, face "+face,
                                     val["installed_outside_verticals"],val["minimum_count"],val["satisfied"]))
                    remote_walls.extend(dict(zip(("joint","check","observed","criterion","satisfied"),row)) for row in rows)
                trial = transfer.get("synchronized_trial", {})
                for case in trial.get("series_interface_checks", {}).get("combinations", []):
                    bridge_series.append({**case,"link":transfer["link"]})
                for phase in trial.get("phase_trials", []):
                    hoop = phase.get("boundary_hoop_checks") or []
                    bridge_phases.append({"link":transfer["link"],"pitch":trial["hoop_pitch_mm"],
                        "straight":"all" if phase["straight_phase"] is None else phase["straight_phase"],
                        "turn":"all" if phase["turn_phase"] is None else phase["turn_phase"],
                        "paths":phase["checked_bar_paths"],"clear":min((r["clear_lower_mm"] for r in hoop),default=None),
                        "dowel":phase["W55_dowel_ratio"],"limit":trial["selection_limit"],
                        "mutual":(phase.get("mutual_governing") or {}).get("margin_mm"),
                        "vertical":(phase.get("link_vertical_governing") or {}).get("margin_mm"),
                        "ties":(phase.get("link_crosstie_governing") or {}).get("surface_separation_mm")})
                for member, clearance in transfer.get("receiving_clearance_by_member", {}).items():
                    bridge_rows.append({**clearance, "member": member, "link": transfer["link"],
                                        "receiving": transfer["receiving_panel"], "status": transfer["status"]})
            proof=layout.get("continuous_web")
            for starter in (proof or {}).get("straight_starters", []):
                if starter not in starters:
                    starters.append(starter)
            if proof:
                through_bars.append({**proof,**proof["governing"],"checked":len(proof["reversal_checks"])})
        for cut in pier["cuts"]:
            native = cut.get("native_kn_knm", {})
            bounds = {key: [native["Min"][key], native["Max"][key]] for key in native.get("Min", {})}
            cuts.append({"pier": name, **cut, **bounds})
        for panel in geom.get("panels", []):
            h, v = panel.get("horizontal", {}), panel.get("vertical", {})
            if panel.get("opening_anchorage"):
                opening_details.append(_opening_anchorage_table(panel))
            field = panel.get("two_way_shell") or {}
            for check in field.get("checks") or ([{"status": field.get("reason")}] if field else []):
                shells.append({"pier":name,"wall":panel["wall"], **check})
            proposal = field.get("proposed_detail") or {}
            combined = proposal.get("membrane_and_plate") or {}
            for check in combined.get("checks", []):
                membrane.append({"pier":name,"wall":panel["wall"],**check})
            for side, edge in panel.get("native_support_edges", {}).items():
                transfer = (proposal.get("ends", {}).get(side, {}).get("transfer") or {})
                for cut in edge["cuts"]:
                    edge_rows.append({"pier":name,"wall":panel["wall"],"end":side,"column":edge["column"] or panel["support_sections"][side]["joint"],**cut,
                        "checks":f'{edge["balanced_static_interior"]}/{edge["checked_static_interior"]}',
                        "steel":transfer.get("steel_resistance_kn_m"),"concrete":transfer.get("concrete_limit_kn_m"),
                        "status":edge["status"]})
            if "native_support_edges" in panel:
                h,v = proposal.get("horizontal", {}),proposal.get("vertical", {})
            if proposal:
                for side, end in (proposal.get("ends") or {"":{}}).items():
                    if end.get("bar_paths"):
                        returns.append({"wall": panel["wall"], "joint": end["joint"], "shape": end["return_shape"],
                                        "receivers": end["receiving_members"], "cover": end["nominal_cover_mm"],
                                        "required": end["required_straight_development_mm"],
                                        "tail": end["specified_straight_development_mm"], "status": end["status"]})
                    bar = proposal.get("horizontal", {})
                    upright = proposal.get("vertical", {})
                    pmms = proposal.get("cut_pmm", [])
                    alternatives.append({"wall":panel["wall"],"side":side,"column":end.get("column") or end.get("joint"),
                        "h":bar.get("diameter_mm"),"hp":bar.get("pitch_mm"),"v":upright.get("diameter_mm"),
                        "vp":upright.get("pitch_mm"),"pmm_count":len(pmms),
                        "pmm":max((c["upper_utilization"] for c in pmms),default=None),
                        "provided":end.get("specified_embedment_mm"),"available":end.get("column_available_mm"),
                        "clear":end.get("template_longitudinal_clearance_mm"),"limit":end.get("entry_required_mm"),
                        "joint":end.get("layout_status") or end.get("status"),"cover":bar.get("cover_mm"),"stagger":bar.get("curtain_inset_mm"),
                        "anchor":end.get("bar_path") or end.get("anchorage_type"),"schedule":panel.get("schedule_status"),
                        "open":panel.get("reason") or proposal.get("open_input") or proposal.get("reason")})
            from .engineering.basement_pier_design import pressure_ends
            for side, end in pressure_ends(panel).items():
                transfer = end["transfer"]
                ends.append({"pier": name, "wall": panel["wall"], "side": side, "column": end["column"] or end.get("joint"),
                             "aggregate":end.get("maximum_aggregate_mm"), "clear":end.get("template_longitudinal_clearance_mm"),
                             "limit":end.get("entry_required_mm"),
                             "diameter": h["diameter_mm"], "required": (end.get("hook") or end).get("required_projection_mm",end["position_i_mm"]),
                             "available": end["column_available_mm"], "provided": end["specified_embedment_mm"],
                             "dowel": transfer.get("diameter_mm"), "pitch": transfer.get("pitch_mm"),
                             "reaction": transfer.get("peak_reaction_kn_m"), "resistance": transfer.get("resistance_kn_m"),
                             "ratio": transfer.get("peak_ratio"), "status": end["status"]})
            layouts.append({"pier": name, **panel, **v, "h_dia": h.get("diameter_mm"), "h_pitch": h.get("pitch_mm"),
                            "v_dia": v.get("diameter_mm"), "v_pitch": v.get("pitch_mm")})
            for row in h.get("cuts", []):
                pressure.append({"pier": name, "wall": panel["wall"], **row,
                                 "mr": h["design_moment_resistance_knm_m"], "vcr": h["diagonal_cracking_kn_m"]})
    return "".join(("<h4>Basement pier sections and pressure design</h4>", "".join(opening_details),
        "<p>Each pier-end resultant is resolved over the clear webs with an affine vertical stress distribution. "
        "Supporting columns keep their concrete and reinforcement. The proposed two-curtain grids carry vertical "
        "section demand and horizontal bending from the assigned uniform pressure. The one-metre strips span "
        "between columns with zero relative transverse support displacement. The two-way comparison uses the native "
        "shell bending and transverse shear where available. The combined design uses signed or bounded membrane, plate "
        "and shear actions at each native corner. A schedule requires two developed ends and a compatible shared support layout.</p>",
        _table((("pier","Pier"),("story","Storey"),("members","Shell IDs"),("reserved_column_ids","Reserved column IDs"),
                ("nominal_area_m2","ETABS nominal area (m²)"),("shell_footprint_union_m2","Footprint union (m²)"),
                ("clear_web_area_m2","Clear webs (m²)"),("evaluated_cut_combinations","Satisfied end combinations"),
                ("expected_cut_combinations","Expected end combinations"),("status","Conditional scope"),("reason","Open input")), inventory),
        "<details><summary>Native forces and net-web PMM at both pier ends</summary>",
        _table((("pier","Pier"),("face","End"),("combination","Combination"),("basis","Force basis"),
                ("P","P (kN)"),("V2","V2 (kN)"),("V3","V3 (kN)"),("T","T (kN·m)"),("M2","M2 (kN·m)"),
                ("M3","M3 (kN·m)"),("pmm_upper","PMM upper ratio"),
                ("equilibrium_error_kn_knm","Max. N / first moment residuals (kN, kN·m, kN·m)"),("status","Result")), cuts),
        "</details><details><summary>Proposed reinforcement on each web face</summary>",
        _table((("pier","Pier"),("wall","Wall"),("member","Shell ID"),("span_m","Column centres (m)"),
                ("clear_length_m","Column faces (m)"),("h_dia","Horizontal Ø (mm)"),("h_pitch","Horizontal pitch (mm)"),
                ("v_dia","Vertical Ø (mm)"),("v_pitch","Vertical pitch (mm)"),("stations_per_face","Vertical bars per face"),
                ("crossties","Crossties"),("governing_face","PMM end"),("governing_combination","PMM combination"),
                ("pmm_upper","PMM upper ratio"),("reason","Open input")), layouts),
        "</details><details><summary>Uniform pressure by panel and combination</summary>",
        _table((("pier","Pier"),("wall","Wall"),("combination","Combination"),("pressure_kn_m2","Pressure (kN/m²)"),
                ("moment_bound_knm_m","Moment upper (kN·m/m)"),("mr","Moment resistance (kN·m/m)"),
                ("moment_ratio","Bending ratio"),("reaction_bound_kn_m","Reaction upper (kN/m)"),
                ("vcr","Diagonal cracking resistance (kN/m)"),("cracking_shear_ratio","Cracking ratio")), pressure), "</details>",
        ("<details><summary>Two-way shell bending and transverse shear per metre</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("combination","Combination"),("axis","Direction"),("action","Check"),
                 ("element","Element"),("point","Point"),("basis","Demand basis"),("demand","Demand"),("resistance","Section resistance"),
                 ("unit","Unit"),("ratio","Original cage ratio"),("proposed_resistance","Two-way cage resistance"),
                 ("proposed_ratio","Two-way cage ratio"),("status","Original cage result")), shells) +
         "<p>Symmetric layers at zero membrane force. Bending includes twisting at the same corner.</p>" +
         _table((("wall","Wall"),("side","End"),("column","Column ID"),("h","Horizontal Ø (mm)"),("hp","Pitch (mm)"),
                 ("v","Vertical Ø (mm)"),("vp","Pitch (mm)"),("pmm_count","Pier PMM cuts"),("pmm","Highest PMM ratio"),
                 ("cover","Nominal cover (mm)"),("stagger","Curtain stagger (mm)"),("anchor","Anchor"),
                 ("provided","Provided projection (mm)"),("available","Available (mm)"),("clear","Entry clear (mm)"),
                 ("limit","Required (mm)"),("joint","Shared support layout"),("schedule","Panel schedule"),("open","Open design input")), alternatives) +
         "</details>" if shells else ""),
        ("<details><summary>Combined membrane, bending and transverse shear at shell corners</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("combination","Combination"),("action","Check"),("element","Shell"),
                 ("point","Point"),("local_3_face","Local 3 face"),("demand_kn_m","Demand (kN/m)"),
                 ("resistance_kn_m","Resistance (kN/m)"),("utilization","Utilization")), membrane) + "</details>" if membrane else ""),
        ("<details><summary>Wall return development along receiving webs</summary>" +
         _table((("wall","Wall"),("joint","Joint"),("shape","Bar shape"),("receivers","Receiving shell IDs"),
                 ("cover","Cover (mm)"),("required","Full bond length (mm)"),("tail","Straight length provided (mm)"),
                 ("status","End result")), returns) + "</details>" if returns else ""),
        ("<details><summary>Serial interface friction and differential bond by combination</summary>" +
         _table((("link","Link"),("combination","Combination"),("i_kn_m","I (kN/m)"),("j_kn_m","J (kN/m)"),
                 ("series_demand_kn_m","Serial demand (kN/m)"),("friction_ratio","Friction ratio"),
                 ("face_envelope_difference_kn_m","Difference of face peaks (kN/m)"),
                 ("tension_difference_upper_equivalent_kn_m","Same-height difference bound (kN/m)"),
                 ("bond_required_mm","Required bond (mm)"),("bond_ratio","Bond ratio")), bridge_series)
         + "</details>" if bridge_series else ""),
        ("<details><summary>Hoop-synchronized transfer reinforcement trials</summary>" +
         _table((("link","Link"),("pitch","Hoop pitch (mm)"),("straight","W31 phase"),("turn","W55 phase"),
                 ("paths","Bar paths"),("clear","Hoop clearance (mm)"),("dowel","W55 dowel ratio"),
                 ("limit","Selection limit"),("mutual","Mutual margin (mm)"),("vertical","Link vertical margin (mm)"),
                 ("ties","Crosstie separation (mm)")), bridge_phases) + "</details>" if bridge_phases else ""),
        ("<details><summary>Transfer panel and receiving boundary cage</summary>" +
         _table((("member","Incident shell"),("link","Transfer shell"),("receiving","Receiving shell"),
                 ("role","Bar"),("clear_mm","Clearance (mm)"),("required_mm","Required (mm)"),
                 ("status","Joint result")), bridge_rows) + "</details>" if bridge_rows else ""),
        ("<details><summary>Bridge continuity at the remote wall ends</summary>" +
         _table((("joint","Joint"),("check","Check"),("observed","Observed"),("criterion","Required"),
                 ("satisfied","Satisfied")),remote_walls) + "</details>" if remote_walls else ""),
        ("<details><summary>Developed terminations of scheduled spans</summary>" +
         _table((("member","Receiving shell"),("through_column","Column"),("full_bond_mm","Full bond (mm)"),
                 ("straight_starter_mm","Starter beyond column face (mm)"),("available_mm","Available (mm)")),
                starters) + "</details>" if starters else ""),
        ("<details><summary>Continuous horizontal bars through interior columns</summary>" +
         _table((("column","Column"),("members","Wall IDs"),("diameter_mm","Diameter (mm)"),("pitch_mm","Pitch (mm)"),
                 ("one_piece_length_mm","Unspliced length (mm)"),("checked","Point–combination checks"),
                 ("combination","Governing combination"),("point","Node"),("required_bond_mm","Reversal bond demand (mm)"),
                 ("available_bond_mm","Available bond (mm)"),("ratio","Bond utilization")), through_bars) + "</details>"
         if through_bars else ""),
        ("<details><summary>Vertical wall–column edge tractions and nodal equilibrium</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("end","End"),("column","Column"),("combination","Combination"),
                 ("element","Shell"),("point","Point"),("traction_source","Governing extraction"),
                 ("field_bound_kn_m","Corner bound (kN/m)"),("nodal_bound_kn_m","Interior nodal bound (kN/m)"),
                 ("normal_tension_kn_m","Normal tension bound (kN/m)"),
                 ("native_shear_kn_m","Shear (kN/m)"),("equivalent_friction_demand_kn_m","Shear + μ tension (kN/m)"),
                 ("steel","Steel limit (kN/m)"),("concrete","Concrete limit (kN/m)"),("checks","Balanced interior static states"),
                 ("status","Edge result")), edge_rows) + "</details>" if edge_rows else ""),
        ("<details><summary>Pressure transfer and bar development at columns</summary>" +
         _table((("pier","Pier"),("wall","Wall"),("side","End"),("column","Support column"),("diameter","Web Ø (mm)"),
                 ("required","Required bond (mm)"),("available","Available (mm)"),("provided","Proposed embedment (mm)"),
                 ("dowel","Dowel Ø (mm)"),("pitch","Pitch (mm)"),("reaction","Reaction (kN/m)"),
                 ("resistance","Resistance (kN/m)"),("ratio","Utilization"),("aggregate","Dmax (mm)"),("clear","Entry clear (mm)"),
                 ("limit","Required clear (mm)"),("status","Result")), ends) +
         "</details>" if ends else "")))


def _basement_reference_tables(base):
    if not base:
        return ""
    periods = [{**r, "decision": r.get("status") or base.get("period_reason")} for r in base["periods"]]
    perimeter = base.get("perimeter") or {}
    paths = [{**p, "from_m": b["bottom_m"], "to_m": b["top_m"],
              "route": " → ".join(perimeter["wall_labels"][wall] for wall in p["wall_ids"]) if p["connected"] else "Disconnected"}
             for b in perimeter.get("bands", ()) for p in b.get("open_side_paths", ())]
    sides = [{**side, "from_m": b["bottom_m"], "to_m": b["top_m"]}
             for b in (base.get("perimeter") or {}).get("bands", ()) for side in b["sides"]]
    return "".join(("<h3>Basement periods and design base</h3><p>", _val(base["status"]), "</p>",
        _val(base.get("period_reason") or base.get("reason") or ""), _table((("direction","Direction"),
        ("full_period_s","Native full T (s)"),("matrix_full_period_s","Full matrix T (s)"),("upper_period_s","Upper T (s)"),
        ("period_ratio","Full / upper"),("limit","Limit"),("matrix_full_mass_ratio","Full effective mass fraction"),
        ("upper_mass_ratio","Upper effective mass fraction"),("decision","Period condition")), periods),
        "<p>Foundation (m) ", _val(base.get("foundation_m")), " · Candidate (m) ", _val(base.get("candidate_m")),
        " · Design base (m) ", _val(base.get("design_base_m")), "</p>",
        "<details><summary>Basement perimeter by elevation</summary>", _table((("from_m","From (m)"),("to_m","To (m)"),
        ("side","Side"),("span_m","Projected length (m)"),("on_outline_m","Wall centreline (m)"),
        ("gap_m","Remaining projected length (m)")), sides),
        _table((("from_m","From (m)"),("to_m","To (m)"),("side","Open side"),("route","Wall path between its ends")), paths),
        _val(perimeter.get("interpretation")),
        "</details>"))


def _wall_batch_tables(batch, calculations=None):
    if not batch:
        return ""
    overview, forces, moments = [], [], []
    for wall in batch["rows"]:
        key = {"pier": wall.get("pier"), "storey": wall["story"], "members": ", ".join(wall["members"])}
        design, assigned = wall["design"], wall.get("assigned", {})
        overview.append({**key, **{k: (design.get(k) or {}).get("ratio") for k in ("shear","horizontal_joint","pmm","wall_beam")},
                         "compression": (assigned.get("axial") or {}).get("ratio"), "scheduled": design["scheduled_panels"],
                         "reason": wall.get("reason") or wall.get("area_reason") or wall.get("material_reason") or design.get("reason")
                         or "Conditional proposed design"})
        for direction, moment in wall["overturning"].items():
            moments.append({**key, **moment, "direction": direction, "z": wall["native_bottom_z_m"]})
        for c in wall["cuts"]:
            fr = c.get("reference_friction", {})
            web = c.get("reference_web", {})
            forces.append({**key, **c, "vr": web.get("vr_kn"), "shear_ratio": web.get("source_v2_ratio"),
                           "vs": fr.get("resistance_kn"), "friction_ratio": fr.get("upper_utilization"), "joint_result": fr.get("status")})
    identity = (("pier","Pier"),("storey","Storey"),("members","Wall IDs"))
    governing = []
    if calculations:
        columns = tuple((name, name) for name in calculations["headers"])
        for group in calculations["groups"]:
            key = {"pier": group.get("pier") or "Unassigned", "storey": group["story"], "members": ", ".join(group["members"])}
            governing.extend({**key, **dict(zip(calculations["headers"], row, strict=True))} for row in group["rows"])
        governing_html = '<h4 id="wall-design-calculations">Governing wall design calculations</h4>' + _table(identity + columns, governing)
    else:
        governing_html = ""
    transition_views = []
    for view in batch.get("transition_tables", {}).values():
        columns = view["columns"]
        transition_views.append("<details><summary>" + _val(view["title"]) + "</summary><p>" + _val(view["note"])
                                + "</p>" + _table(tuple((key,key) for key in columns),
                                                  [dict(zip(columns,row,strict=True)) for row in view["rows"]]) + "</details>")
    modal = batch.get("modal_base") or {}
    modal_rows, panels, bands = [], [], []
    for st in modal.get("storeys", ()):
        for item in st["directions"] or [{}]:
            modal_rows.append({**item, "story": st["story"], "z": st["cut_z_m"], "state": st.get("reason") or st["status"],
                               "modes": f'{st["modes_balanced"]}/{st["modes_expected"]}', "walls": st.get("walls"),
                               "columns": st.get("columns")})
    for wall in batch["rows"]:
        profile = wall.get("physical_profile") or {}
        group = {"pier": wall.get("pier") or "Unassigned", "storey": wall["story"]}
        panels.extend({**group, **p} for p in profile.get("panels", ()))
        bands.extend({**group, **b} for b in profile.get("bands", ()))
    return "".join(("<h3>All wall checks</h3><p>One row per pier and storey. Unassigned wall objects are listed individually. "
                    "Values in this table are utilization ratios.</p>",
        _table(identity+(("compression","Net-area compression"),("shear","Design shear"),
               ("horizontal_joint","Design joint friction"),("pmm","Section PMM"),("wall_beam","Wall–beam strength"),
               ("scheduled","Scheduled panels"),("reason","Design result or open input")), overview),
        governing_html,
        "<details><summary>Wall forces, reference reinforcement and resistance by combination</summary>"
        "<p>Two Ø12/200 horizontal curtains on parallel net webs. Horizontal plane reference uses 0.75% anchored vertical steel, "
        "μ = 1, tension reservation and two shear components. Ratios use the source combination at the indicated face. "
        "The design table uses its selected reinforcement and design shear.</p>",
        _table(identity+(("face","Face"),("combination","Combination"),("role","Role"),("compression_kn","Compression (kN)"),
               ("axial_limit_kn","Axial limit (kN)"),("abs_v2_kn","|V2| (kN)"),("vr","Eq. 7.17 Vr (kN)"),
               ("shear_ratio","Web ratio incl. strut cap"),("reference_plane_shear_kn","Plane shear bound (kN)"),
               ("vs","Plane resistance (kN)"),("friction_ratio","Plane ratio"),("joint_result","Joint result"),("reason","Open input")), forces),
        "</details><details><summary>Directional wall moments and whole-storey references</summary>",
        _table(identity+(("z","Bottom z (m)"),("direction","Excitation"),("case","Spectrum"),("component","Pier component"),
               ("magnitude_knm","Centroid moment (kN·m)"),("uncertainty_knm","Rounding bound (kN·m)"),
               ("combination_controls","Native equations")), moments),
        _table((("story","Storey"),("direction","Excitation"),("storey_moment_knm","Whole-storey bottom moment (kN·m)"),
                ("evaluated_groups","Recovered groups"),("expected_groups","Physical groups"),("project_reason","Project decision")),
               batch["overturning_storeys"]), "</details>",
        "<h3>Signed wall and storey actions</h3><p>Six signed components are summed at (0, 0, cut elevation) in every mode. "
        "The separate-wall comparison sums individual centroid amplitudes. The two common-origin columns diagnose equilibrium. The floor-load moment uses horizontal floor forces and their "
        "heights above the cut. A project overturning classification requires the adopted base and wall coupling model.</p>",
        _val(modal.get("spectrum_reason") or modal.get("reason") or modal.get("status")),
        _table((("story","Storey"),("z","Cut z (m)"),("walls","Walls"),("columns","Columns"),("modes","Balanced modes"),
                ("direction","Direction"),("wall_cqc_shear_kn","Wall shear (kN)"),("storey_cqc_shear_kn","Storey shear (kN)"),
                ("wall_to_storey_shear","Shear ratio"),("sum_individual_centroid_cqc_knm","Sum of individual wall centroid moments (periodic CQC, kN·m)"),
                ("horizontal_floor_mo_cqc_knm","Horizontal floor-load moment Mo (kN·m)"),
                ("individual_centroid_sum_to_floor_mo","Individual wall sum / Mo"),
                ("separate_piers_native_to_floor_mo","Native separate piers / Mo"),
                ("wall_common_origin_cqc_knm","Equilibrium at (0, 0, z): walls (kN·m)"),
                ("storey_common_origin_cqc_knm","Equilibrium at (0, 0, z): whole cut (kN·m)"),("state","Cut result")), modal_rows),
        _basement_reference_tables(modal.get("basement_reference")),
        *transition_views,
        "<details><summary>Assigned shell sections and pier geometry by elevation</summary>",
        _table((("pier","Pier"),("storey","Storey"),("member","Wall ID"),("label","Wall"),("section","Assigned section"),
                ("thickness_m","Thickness (m)"),("length_m","Length (m)"),("bottom_m","Bottom (m)"),("top_m","Top (m)"),
                ("i_edge_wall_ids","Shared full edge I"),("j_edge_wall_ids","Shared full edge J")), panels),
        _table((("pier","Pier"),("storey","Storey"),("bottom_m","From (m)"),("top_m","To (m)"),("members","Active wall IDs"),
                ("shell_area_m2","Gross shell area (m²)"),("net_area_m2","Net web area (m²)")), bands), "</details>"))


def _confinement_tables(building, wall_calculations=None):
    frames = building.get("frame_confinement")
    if not frames:
        return ""
    section = ["<h3>Confinement and wall boundary regions</h3><p>", _val(frames["scope"]), "</p>"]
    for family in ("columns", "beams"):
        rows = []
        for member in frames[family]:
            schedule = member.get("schedule") or {}
            rows.append({**member, **schedule, "stations": [
                f"{r['from_mm']:.1f} to {r['to_mm']:.1f}: {r['intervals']} × {r['pitch_mm']:.2f}"
                for r in schedule.get("runs", [])],
                "support": [f.get("basis") for f in member.get("faces", {}).values()] or member.get("face_z_m")})
        section.extend(["<details><summary>", family.capitalize(), " · tie schedules</summary>",
                        _table((("story", "Storey"), ("label", "Member"), ("member_id", "ETABS ID"),
                                ("required_end_length_mm", "Zone per end (mm)"), ("end_ties", "End ties"),
                                ("middle_ties", "Middle ties"), ("tie_count", "Distinct tie stations"),
                                ("stations", "Station ranges and pitches from I (mm)"),
                                ("support", "End basis or column face elevations (m)"), ("reason", "Open input")), rows),
                        "</details>"])
    wall = building.get("wall_boundaries") or {}
    section.extend(["<h4>Rectangular pier boundary proposal</h4><p>", _val(wall.get("scope")), "</p>"])
    pier_rows = [{**p, **p["adopted_constant_detail"]} for p in wall.get("piers", [])]
    section.append(_table((("pier", "Pier"), ("member_ids", "ETABS wall IDs"), ("bottom_z_m", "Base (m)"),
                           ("top_z_m", "Top (m)"), ("end_width_mm", "Width per end (mm)"),
                           ("minimum_as_per_end_mm2", "Minimum As per end (mm²)"),
                           ("bars_per_end", "Ø14 bars per end"), ("provided_as_per_end_mm2", "Proposed As (mm²)"),
                           ("pitch_limit_mm", "Maximum critical tie pitch (mm)")), pier_rows))
    directions = [{"pier": p["pier"], "direction": axis, **p["transverse_cage"], **detail}
                  for p in wall.get("piers", []) for axis, detail in p["transverse_cage"].get("directions", {}).items()]
    section.append(_table((("pier", "Pier"), ("direction", "Hoop leg direction"), ("grade", "Proposed steel"),
                           ("cover_mm", "Cover (mm)"), ("tie_diameter_mm", "Tie Ø (mm)"), ("spacing_mm", "Pitch (mm)"),
                           ("legs", "Legs"), ("largest_leg_gap_mm", "Max leg gap (mm)"),
                           ("required_ash_mm2", "Required Ash (mm²)"), ("provided_ash_mm2", "Provided Ash (mm²)")),
                          directions))
    section.extend(["<details><summary>Wall object coverage</summary>",
                    _table((("story", "Storey"), ("label", "Wall"), ("member_id", "ETABS ID"), ("pier", "Pier"),
                            ("status", "Boundary result"), ("reason", "Open input")), wall.get("walls", [])), "</details>"])
    piers = building.get("wall_sections")
    if piers:
        section.append(_wall_batch_tables(piers.get("batch"), wall_calculations))
        section.extend(["<h3>Pier section design</h3><p>Signed gravity demand · ",
                        _val(piers.get("basis") or piers.get("source_reason")), " · ",
                        _val(piers["evaluated_gravity"]), " / ", _val(piers["expected_gravity"]),
                        " cut combinations. Full project-qualified seismic design · ", _val(piers["evaluated_seismic_design"]),
                        " / ", _val(piers["expected_seismic"]), ". Native seismic component envelopes · ",
                        _val(piers["observed_seismic_envelopes"]), ".</p>"])
        details = [{"pier": p["pier"], **(p.get("reinforcement") or {}), "reason": p.get("cage_reason")}
                   for p in piers["piers"]]
        section.append(_table((("pier", "Pier"), ("boundary_bars_per_end", "Ø14 per end"),
            ("web_bar_diameter_mm", "Web Ø (mm)"), ("web_stations_per_face", "Vertical bars per web face"),
            ("web_vertical_pitch_mm", "Vertical bars at (mm)"), ("web_horizontal_pitch_mm", "Horizontal bars at (mm)"),
            ("steel_area_mm2", "Full vertical steel (mm²)"), ("vr_kn", "In-plane Vr (kN)"), ("reason", "Open input")), details))
        rows = [{"pier": p["pier"], **r, **(r.get("forces_kn_knm") or {})}
                for p in piers["piers"] for r in p["gravity_rows"]]
        section.extend(["<details><summary>Signed pier section results</summary>",
            _table((("pier", "Pier"), ("member", "Wall ID"), ("story", "Storey"), ("face", "End"),
                    ("combination", "Combination"), ("output_case", "ETABS output"), ("step", "State"),
                    ("compression_kn", "N, compression positive (kN)"), ("M2", "M2 (kN·m)"), ("M3", "M3 (kN·m)"),
                    ("radial_capacity_knm", "Capacity at N (kN·m)"), ("pmm_ratio", "PMM utilization"),
                    ("V2", "V2 (kN)"), ("v2_over_vr", "|V2| / Vr"), ("status", "Result"), ("reason", "Open input")),
                   rows), "</details>"])
        shear = []
        for p in piers["piers"]:
            for r in p.get("seismic_shear", []):
                bounds = r.get("branches", {})
                shear.append({"pier": p["pier"], **r, "solid_kn": bounds.get("solid", {}).get("ve_upper_kn"),
                              "coupled_kn": bounds.get("coupled", {}).get("ve_upper_kn")})
        section.extend(["<h4>In-plane seismic shear</h4><p>", _val(piers.get("satisfied_shear_bounds")),
            " / ", _val(piers.get("expected_shear_bounds")), " cut combinations satisfy the upper bound for both wall types. ",
            "The amplified native horizontal response is used once. Both treatments of the vertical earthquake term are included.</p>",
            "<details><summary>Seismic shear by wall end and assigned combination</summary>",
            _table((("pier", "Pier"), ("story", "Storey"), ("member", "Wall ID"), ("face", "End"),
                    ("combination", "ETABS wall assignment"), ("control_combination", "Amplified control"), ("d", "D"),
                    ("solid_kn", "Solid wall upper Ve (kN)"), ("coupled_kn", "Coupled wall upper Ve (kN)"),
                    ("upper_utilization", "Governing upper ratio"), ("status", "Outcome"), ("reason", "Open input")), shear),
            "</details>"])
        if "expected_height_cuts" in piers:
            panel_rows, joint_rows, design_rows, connections = [], [], [], []
            for p in piers["piers"]:
                for panel in p.get("panel_details", []):
                    panel_rows.append({"pier": p["pier"], **panel, **panel.get("dimensions", {}),
                                       **panel.get("web_crossties", {})})
                for joint in p.get("construction_joints", []):
                    joint_rows.append({"pier": p["pier"], **joint})
                for conn in p.get("strong_wall_connections", []):
                    connections.append({"pier": p["pier"], **conn, "beams": ", ".join(
                        term["beam"] + "/" + term["face"] for term in conn.get("selected_beam_ends", []))})
                for cut in p.get("seismic_sections", []):
                    design_rows.append({"pier": p["pier"], **cut,
                        "pmm_bound": cut.get("pmm", {}).get("upper_utilization")})
            section.extend(["<h4>Seismic wall sections and horizontal joints</h4><p>",
                _val(piers.get("conditional_seismic_sections")), " / ", _val(piers["expected_height_cuts"]),
                " assigned cut combinations satisfy the conditional section, connection and detailing checks. ",
                "Both foundation and rigid-basement reference levels are checked. The shear ordinate at one-third ",
                "height uses linear interpolation between the two ends of its own panel. Axial demand uses the ",
                "model live load. The PMM upper utilization includes the full axial interval and both bending signs.</p>",
                "<details><summary>Heightwise design at physical faces</summary>",
                _table((("pier","Pier"),("member","Wall ID"),("story","Storey"),("face","Face"),("z_m","z (m)"),
                        ("combination","Assigned strength combination"),("nd_interval_kn","N interval (kN)"),
                        ("axial_ratio","Compression / 0.35 fck Ac"),("m2_design_knm","Design |M2| (kN·m)"),
                        ("m3_design_knm","Design |M3| (kN·m)"),("pmm_bound","PMM upper ratio"),
                        ("ve_upper_kn","In-plane Ve upper (kN)"),("shear_upper_ratio","Shear upper ratio"),
                        ("status","Section result"),("chain_status","Conditional design"),("open_section_checks","Open checks"),
                        ("reason","Open input")), design_rows),
                "</details><details><summary>Proposed roughened, anchored horizontal joints</summary>",
                _table((("pier","Pier"),("upper_member","Upper wall ID"),("z_m","z (m)"),("combination","Combination"),
                        ("ve_in_plane_upper_kn","In-plane Ve upper (kN)"),("available_friction_steel_mm2","Available As (mm²)"),
                        ("resistance_kn","Joint resistance (kN)"),("upper_utilization","Upper ratio"),("status","Outcome")),
                       joint_rows), "</details><details><summary>Physical web crosstie layout</summary>",
                _table((("pier","Pier"),("member","Wall ID"),("story","Storey"),("required_thickness_mm","Required bw (mm)"),
                        ("provided_thickness_mm","Proposed bw (mm)"),("diameter_mm","Crosstie Ø (mm)"),
                        ("stations_per_layer","Stations"),("layers","Layers"),("vertical_pitch_mm","Layer spacing (mm)"),
                        ("count","Crossties"),("minimum_ties_in_full_m2","Minimum in 1 m²"),("status","Outcome")),
                       panel_rows), "</details><details><summary>Strong-axis wall and selected beam end moments</summary>",
                _table((("pier","Pier"),("story","Storey"),("combination","Combination"),("beams","Beam ID / end"),
                        ("mr_wall_lower_knm","Wall Mr lower sum (kN·m)"),("required_mr_knm","1.2 × beam Mr upper sum (kN·m)"),
                        ("upper_utilization","Upper ratio"),("status","Outcome"),("reason","Open input")), connections),
                "</details>"])
        section.append(_basement_pier_tables(piers))
    return "".join(section)


def _faz3_beam_and_c29_tables(building: Mapping[str, Any]) -> str:
    parts: list[str] = []
    coup = building.get("coupling_beams") or {}
    c_rows = [r for r in (coup.get("beams") or ()) if r.get("applicability") == "WALL_TO_WALL_ROLE_REVIEW"]
    if c_rows:
        parts.extend([
            "<h3>Coupling-beam classification and TBDY 7.6.8 qualification</h3>",
            _table((
                ("story", "Storey"), ("label", "Beam"), ("member_id", "ETABS ID"),
                ("structural_role", "Physical role"), ("physical_clear_span_mm", "Clear span ln (mm)"),
                ("ln_over_h_physical", "ln / h"), ("ve_physical_kn", "Physical Ve (kN)"),
                ("tbdy_7_6_8_1_shear_threshold_kn", "1.5 bw d fctd (kN)"),
                ("vr_confinement_kn", "Vr conf (kN)"), ("status", "Result"),
            ), c_rows),
        ])
    indep = building.get("beam_independent_design") or {}
    if indep:
        coverage = indep.get("demand_coverage") or {}
        summary_row = [{
            "beam_count": indep.get("beam_count"),
            "qualified": indep.get("qualified_beam_count"),
            "imported": coverage.get("imported"), "selected": coverage.get("selected"),
            "expected": coverage.get("expected"), "missing": coverage.get("missing"),
            "vectors": indep.get("native_force_vectors_checked"),
            "max_p_ratio": indep.get("max_axial_over_0_10_ac_fck"),
            "max_n0": indep.get("max_n0_m3_utilization"),
            "max_box": indep.get("max_axial_interval_box_utilization"),
            "max_web_tau": indep.get("max_combined_shear_torsion_web_ratio"),
            "uls_status": indep.get("uls_axial_flexure_torsion_status"),
            "sls_status": indep.get("serviceability_status"),
        }]
        parts.extend([
            "<h3>Independent beam axial-flexure, TS 500 8.2 torsion and end topology</h3>",
            _table((
                ("beam_count", "Physical beams"), ("qualified", "ULS qualified"),
                ("expected", "Expected rows"), ("imported", "Imported rows"), ("selected", "Assigned rows"),
                ("vectors", "Native rows checked"), ("missing", "Missing required rows"),
                ("max_p_ratio", "Max |P| / (0.10 Ac fck)"), ("max_n0", "Max N=0 ratio"),
                ("max_box", "Max [Nmin, Nmax] box ratio"), ("max_web_tau", "Max (V+T) web ratio"),
                ("uls_status", "ULS outcome"), ("sls_status", "Serviceability scope"),
            ), summary_row),
        ])
        held = [{"member_id": b["member_id"], "status": b["uls_status"],
                 "issues": ", ".join(b["demand_coverage"]["issues"])}
                for b in indep.get("beams", ()) if b.get("uls_status") not in (None, "ULS_QUALIFIED")]
        if held:
            parts.append(_table((("member_id", "Beam ID"), ("status", "ULS outcome"), ("issues", "Coverage issues")), held))
        ties = [{**b["governing_stirrup"], "status": b["uls_status"]} for b in indep.get("beams", ())
                if b.get("governing_stirrup")]
        if ties:
            parts.extend(["<details><summary>Governing beam stirrup demands by physical station</summary>",
                _table((("member_id", "Beam ID"), ("load_case", "Combination"), ("basis", "Demand basis"),
                        ("element", "Element"), ("object_station_m", "Object station (m)"),
                        ("element_station_m", "Element station (m)"), ("zone", "Tie zone"),
                        ("asw_mm2", "Asw (mm²)"), ("pitch_mm", "Pitch (mm)"), ("v2_kn", "V2 (kN)"),
                        ("v2_step", "V2 step"), ("t_knm", "T (kN·m)"), ("t_step", "T step"),
                        ("ratio", "Stirrup ratio"), ("status", "ULS outcome")), ties), "</details>"])
    c29 = building.get("c29_joint_detail") or {}
    if c29.get("status") and c29["status"] != "NOT_APPLICABLE_OUTSIDE_C29_STACK":
        parts.append(_table((("status", "C29 detailing outcome"), ("reason", "Applicability"),
                             ("inspected_beam_ends", "Inspected ends"), ("verified_beam_ends", "Verified ends")), [c29]))
    if c29.get("joints"):
        j_rows = [{
            **j,
            "selection_role": c29.get("selection_role"),
            "approval": c29.get("original_project_approval"),
        } for j in c29["joints"]]
        parts.extend([
            "<h3>C29 three-storey 3D joint and reinforcement takeoff</h3>",
            _table((
                ("story", "Storey"), ("joint_id", "Joint"), ("column_id", "Column"),
                ("enclosure", "Enclosure"), ("hoop_station_count", "Joint hoops"),
                ("max_hoop_pitch_mm", "Max pitch (mm)"),
                ("naive_2d_min_clearance_mm", "2D overlay min clear (mm)"),
                ("registered_3d_min_clearance_mm", "3D registered min clear (mm)"),
                ("registered_3d_governing_pair", "Governing pair and clearance (mm)"),
                ("checked_pairs", "Pairs checked"), ("expected_pairs", "All pairs"),
                ("registered_3d_clash_count", "Clashing pairs"),
                ("selection_role", "Role"), ("approval", "Project approval"),
            ), j_rows),
        ])
    return "".join(parts)


def _preflight_audit_section(preflight: Mapping[str, Any] | None) -> str:
    if not isinstance(preflight, Mapping) or not preflight.get("checks"):
        return ""
    counts = preflight.get("status_counts") or {}
    counts_txt = " · ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    rows = [
        {
            "id": c.get("id"),
            "status": c.get("status"),
            "reasons": ", ".join(c.get("reasons") or ()) or "—",
        }
        for c in preflight["checks"]
        if isinstance(c, Mapping)
    ]
    return (
        '<section class="preflight-audit"><h2>TBDY-2018 Pre-Flight Model Audit Gate</h2>'
        f'<p><strong>Profile:</strong> {_val(preflight.get("profile_id"))} '
        f'({_val(preflight.get("mode"))}, scope={_val(preflight.get("scope"))}) · '
        f'<strong>Gate decision:</strong> {_val(preflight.get("gate_decision"))} · '
        f'<strong>Counts:</strong> {_val(counts_txt or "—")} · '
        f'<strong>Result SHA-256:</strong> {_val(preflight.get("result_sha256"))}</p>'
        + _table((("id", "Check"), ("status", "Status"), ("reasons", "Reasons")), rows)
        + '</section>'
    )


def render_preflight_audit_html(audit: Mapping[str, Any], *, model_name: str | None = None) -> str:
    """Render a standalone printable HTML document for a pre-flight model audit result."""
    section = _preflight_audit_section(audit)
    model_line = f"<p><strong>Model:</strong> {_val(model_name)}</p>" if model_name else ""
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>TBDY-2018 Pre-Flight Model Audit Gate</title>"
        "<style>body{font-family:Arial,sans-serif;max-width:960px;margin:24px auto;padding:0 16px;color:#15202b}"
        "h1{font-size:20px;margin:0 0 6px}h2{font-size:14px;margin:14px 0 6px;border-bottom:2px solid #1f3a5f;padding-bottom:3px}"
        "table{border-collapse:collapse;width:100%;font-size:12px;margin:10px 0}"
        "th,td{border:1px solid #d4deea;padding:6px 8px;text-align:left}th{background:#e8eff7}"
        ".banner{background:#f7f2e7;border-left:4px solid #b57c00;padding:8px 12px;margin:10px 0;font-size:12px}"
        "@media print{body{margin:0;max-width:unset}}</style></head><body>"
        "<h1>TBDY Next Engine — Pre-Flight Model Audit Report</h1>"
        f"{model_line}"
        f"<div class='banner'><strong>Formal compliance:</strong> {_val(audit.get('formal_compliance', 'NOT_PROVEN'))} · "
        f"<strong>Engineering release:</strong> {_val(audit.get('engineering_release', 'NOT_READY'))}</div>"
        f"{section}</body></html>\n"
    )


def build_printable_html(report: Mapping[str, Any]) -> str:
    """Self-contained print-ready HTML. All five checks and every member row."""
    checks = report["checks"]
    preflight_obj = report.get("preflight_model_audit")
    if preflight_obj is None and isinstance(report.get("analysis_setup_reconciliation"), Mapping):
        preflight_obj = report["analysis_setup_reconciliation"].get("preflight_model_audit")
    preflight_section = _preflight_audit_section(preflight_obj)
    building_section = ""
    building = report.get("building_design")
    if building:
        packet = building.get("g1_contract") or {}
        review_rows = [{"gap":k, **v} for k,v in packet.get("gaps", {}).items()]
        floor_rows = [{"storey": story, **values} for story, values in building["storeys"].items()]
        building_section = (
            '<section><h2>Whole-building calculation</h2>'
            + _table((("storey", "Storey"), ("expected", "Physical columns"), ("conditional", "Conditional designs"),
                      ("hold", "Open"), ("failed", "Numerical failures")), floor_rows)
            + _table((("name", "Calculation"), ("expected", "Expected"), ("evaluated", "Calculated"),
                      ("outcome", "Result or outstanding input")), building["checks"])
            + (printable_support_summary(report["support_decision_report"]) if report.get("support_decision_report") else "")
            + (("<h3>G1 Supervisor decisions</h3>" + _table((("gap","GAP"),("status","Project status"),
                ("supervisor_approval","Supervisor decision")), review_rows)) if packet.get("supervisor_acceptance")
               else ("<h3>G1 Supervisor closure candidates</h3>" + _table((("gap","GAP"),("closure_ready","Ready for review"),
                ("supervisor_approval","Supervisor decision")), review_rows) if review_rows else ""))
            + (("<h3>G2 Supervisor review</h3>" + _table((("gap","GAP"),("status","Project status"),
                 ("closure_ready","Ready for review")), [{"gap":k,**v} for k,v in building["g2_contract"]["gaps"].items()]))
               if building.get("g2_contract") else "")
            + '<h3>Governing selected beam</h3>'
            + _table((("story", "Storey"), ("label", "Beam"), ("check", "Check"), ("full_ve_kn", "Ve (kN)"),
                      ("resistance_kn", "Resistance (kN)"), ("utilization", "Utilization")),
                     [building["governing_beam"]] if building["governing_beam"] else [])
            + _faz3_beam_and_c29_tables(building)
            + _confinement_tables(building, report.get("wall_design_calculations"))
            + '<details><summary>Columns and reasons for a hold</summary>'
            + _table((("story", "Storey"), ("label", "Column"), ("member_id", "ETABS ID"), ("status", "Result"),
                      ("reason", "Frame basis hold"), ("failures", "Numerical failures"), ("open_gates", "Open checks")),
                     building["columns"]) + '</details></section>')
    example = report.get("example_context") or {}
    synthetic_example = (example.get("classification") == "CONTRACT_FIXTURE"
                         and example.get("origin") == "GENERATED_OFFLINE_NOT_ETABS")
    example_notice = (
        '<div class="warning"><strong>SYNTHETIC CONTRACT FIXTURE — NO LIVE ETABS ANALYSIS.</strong> '
        'The recorded source was generated offline to exercise the production calculation pipeline. '
        'Its LIVE_ETABS label identifies the reused input schema, not a solver execution. '
        + _val(example.get("name")) + '</div>' if synthetic_example else '')
    source_description = "synthetic source inputs" if synthetic_example else "ETABS source data"
    displayed_source = "CONTRACT_FIXTURE / GENERATED_OFFLINE" if synthetic_example else report["source_mode"]
    modal, geometry, extras = checks[0], checks[1:5], checks[5:]
    summary_cols = (
        ("check_id", "Check"), ("status", "Numerical status"),
        ("expected_count", "Element-check pairs"), ("evaluated_count", "Calculated"),
        ("met_count", "Pass"), ("unmet_count", "Fail"),
        ("not_applicable_count", "Out of scope"), ("not_proven_count", "Unresolved"),
    )
    summary_rows = [
        {"check_id": modal["check_id"], "status": modal["status"],
         "expected_count": 1, "evaluated_count": 1, "met_count": int(modal["status"] == "MEETS_NUMERICAL_CRITERION"),
         "unmet_count": int(modal["status"] != "MEETS_NUMERICAL_CRITERION"),
         "not_applicable_count": 0, "not_proven_count": 0},
        *geometry, *extras,
    ]
    drift_summary = report.get("story_drift")
    if isinstance(drift_summary, Mapping):
        summary_rows.append(_vs05_summary_row(drift_summary))
    r08_summary = report.get("r08_second_order")
    if isinstance(r08_summary, Mapping):
        summary_rows.append({
            "check_id": "GLOBAL_SECOND_ORDER",
            "status": r08_summary["status"],
            "expected_count": r08_summary.get("declared_story_direction_count",
                                              r08_summary["expected_story_direction_count"]),
            "evaluated_count": r08_summary["evaluated_story_direction_count"],
            "met_count": 0, "unmet_count": 0,
            "not_applicable_count": r08_summary.get("not_applicable_story_direction_count", 0),
            "not_proven_count": r08_summary["expected_story_direction_count"],
        })
    b1_summary = next((row for row in report.get("check_inventory", {}).get("entries", [])
                       if row["check_id"] == "WEAK_STORY_B1"), None)
    if b1_summary:
        summary_rows.append(dict(b1_summary, met_count=0, unmet_count=0, not_applicable_count=0,
                                 not_proven_count=b1_summary.get("expected_count")))
    b2 = report.get("soft_story_b2")
    wall_geometry = report.get("wall_geometry")
    source_controls = report.get("source_controls")
    if isinstance(source_controls, Mapping):
        summary_rows.extend(source_controls["checks"])
    earthquake_combinations = report.get("earthquake_combinations")
    if isinstance(earthquake_combinations, Mapping):
        summary_rows.extend(earthquake_combinations["checks"])
    if isinstance(wall_geometry, Mapping):
        summary_rows.append({"check_id": "WALL_GEOMETRY_CHECK", "status": wall_geometry["status"],
            "expected_count": wall_geometry["expected_count"], "evaluated_count": wall_geometry["evaluated_count"],
            "met_count": 0, "unmet_count": 0, "not_applicable_count": wall_geometry["not_applicable_count"],
            "not_proven_count": wall_geometry["expected_count"] - wall_geometry["not_applicable_count"]})
    if isinstance(b2, Mapping):
        summary_rows.append({
            "check_id": "SOFT_STORY_B2", "status": b2["status"],
            "expected_count": b2["expected_count"],
            "evaluated_count": b2["evaluated_count"],
            "met_count": 0, "unmet_count": 0, "not_applicable_count": 0,
            "not_proven_count": b2["expected_count"],
        })
    section_cols = (
        ("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Assigned section"),
        ("material_name", "Material"), ("material_classification", "Material classification"),
        ("width_mm", "t2 mm"), ("depth_mm", "t3 mm"),
        ("value", "Check value"), ("limit", "Limit"), ("ratio", "Ratio"),
        ("status", "Status"), ("reason", "Diagnostic"),
    )
    group_cols = (("member_count", "Members"), ("members_by_story", "ETABS Unique IDs by story")) + section_cols[2:]
    check_sections = []
    for i, check in enumerate(geometry, 1):
        desc = (f"<h2>{i:02d}. {_val(check.get('title'))}</h2>"
                f"<p><strong>{_val(check.get('code_ref'))}</strong> · "
                f"Numerical status {_val(check.get('status'))} · "
                f"Coverage {_val(check.get('expected_count'))}, "
                f"Calculated {_val(check.get('evaluated_count'))}, "
                f"Fail {_val(check.get('unmet_count'))}, "
                f"Out of scope {_val(check.get('not_applicable_count'))}, "
                f"Unresolved {_val(check.get('not_proven_count'))}</p>")
        items = check.get("items", [])
        grouped = _table(group_cols, check.get("member_groups") or geometry_groups(items))
        detail = ('<details><summary>Individual member rows</summary>' + _table(section_cols, items) + '</details>') if items else ''
        check_sections.append(f'<section class="percheck">{desc}{grouped}{detail}</section>')
    roster_cols = (("member_count", "Members"), ("member_type", "Member type"),
                   ("material_classification", "Material classification"), ("members_by_story", "ETABS Unique IDs by story"))
    material_roster = (report.get("material_member_groups")
                       if "material_member_groups" in report else material_member_groups(geometry))
    extra_cols = (("story", "Story"), ("direction", "Direction"),
                  ("source_case", "Case"), ("material_name", "Material"),
                  ("fck_mpa", "fck MPa"), ("eta_bi", "ηbi"),
                  ("value", "Value"), ("limit", "Limit"),
                  ("status", "Status"), ("reason", "Reason"))
    for check in extras:
        columns = extra_cols
        items = check.get("items", [])
        if check.get("check_id") == "concrete_fck_25":
            columns = extra_cols[3:5] + extra_cols[7:] + roster_cols
            items = _with_material_members(items, material_roster)
        check_sections.append('<section class="percheck"><h2>' + _val(check.get("title")) +
                              '</h2><p>Source-based check. Formal compliance is NOT_PROVEN.</p>' +
                              _table(columns, items) + '</section>')
    vs04_sections = []
    profile = report.get("seismic_project_profile") or {}
    if profile.get("fields"):
        review = profile.get("review") or {}
        height = profile.get("height_basis") or {}
        physical = height.get("physical") or {}
        section = ['<section><h2>Seismic project parameters</h2>']
        if review:
            section.append('<p>Strength-design input review · ' + _val(review["status"]) + '</p>')
            section.extend('<p>' + _val(issue) + '</p>' for issue in review["issues"])
        section.append(_table((("key", "Parameter"), ("value", "Value"), ("origin", "Source"), ("basis", "Basis")),
                              [dict(key=k, **v) for k, v in profile["fields"].items()]))
        if physical:
            section.append(_table((("storey", "Physical storey"), ("height_m", "Storey height (m)")), physical["storeys"]))
            section.append('<p>Profile base (m) ' + _val(height["profile_base_m"]) + ' · Physical roof (m) ' +
                           _val(height["roof_m"]) + ' · Sum of physical heights (m) ' + _val(physical["total_m"]) + '</p>')
        if review.get("checks"):
            section.append(_table((("field", "Parameter"), ("value", "Input"), ("expected", "Recalculated"),
                                   ("basis", "TBDY 2018"), ("satisfied", "Consistent")), review["checks"]))
        if profile.get("height_scenarios"):
            section.append(_table((("base_m", "Candidate base (m)"), ("height_m", "HN (m)"), ("DTS", "DTS"),
                                   ("assumed_DD", "Assumed motion level"), ("BYS", "Conditional BYS")), profile["height_scenarios"]))
        vs04_sections.append(''.join(section) + '</section>')
    analysis_setup = report.get("analysis_setup")
    if isinstance(analysis_setup, Mapping):
        vs04_sections.append(_analysis_setup_html(
            analysis_setup, (report.get("source_provenance") or {}).get("analysis_setup_receipt_sha256"),
            reconciliation=report.get("analysis_setup_reconciliation")))
    if report.get("column_axial") is not None:
        vs04_sections.append(_column_axial_html(report["column_axial"],
                                               report["source_provenance"]["column_axial_receipt_sha256"],
                                               report.get("column_axial_expected_instances")))
    if report.get("column_pmm") is not None:
        vs04_sections.append(_column_pmm_html(report["column_pmm"],
                                             report["source_provenance"]["column_pmm_receipt_sha256"],
                                             report.get("column_pmm_reinforcement"),
                                             (report.get("r10_live") or {}).get("engineer_column_selection")))
    if report.get("column_candidate_schedule") is not None:
        vs04_sections.append(_column_candidate_schedule_html(report["column_candidate_schedule"]))
    if report.get("mixed_demand_components") is not None:
        vs04_sections.append(_mixed_components_html(report["mixed_demand_components"]))
    if report.get("native_demand_sources") is not None:
        vs04_sections.append(_native_demand_sources_html(report["native_demand_sources"]))
    pmm_scope = report.get("column_pmm_expected_instances")
    if pmm_scope is not None:
        mesh = pmm_scope.get("analysis_mesh") or {}
        members = mesh.get("members") or {}
        configured = pmm_scope.get("configured_output_cuts") or {}
        mesh_details = (f'<p>Analysis mesh table {_val(mesh["mesh_table_status"])} · '
                        f'Output station assignments {_val(mesh["station_table_status"])} · '
                        f'{sum(member["roster_bound"] for member in members.values())} / {len(members)} '
                        'column element rosters bound.</p>') if mesh else ""
        scope_rows = []
        for item in pmm_scope["instances"]:
            coverage = item.get("analysis_element_coverage") or {}
            required = item.get("configured_cut_coverage") or {}
            cut_gap = configured.get(item["element_id"], {}).get("reason")
            missing_configured = [
                f'{cut["object_station_m"]:.4f} / {cut["analysis_element_id"]} / {cut["element_station_m"]:.4f} ({status})'
                for key, status in (("missing_cuts", "missing"), ("ambiguous_cuts", "ambiguous"))
                for cut in required.get(key, ())
            ]
            scope_rows.append({**item,
                               "expected_elements": ", ".join(coverage.get("expected_analysis_element_ids", ())),
                               "missing_elements": ", ".join(coverage.get("missing_analysis_element_ids", ())),
                               "unmapped_elements": ", ".join(coverage.get("unmapped_analysis_element_ids", ())),
                               "configured_cuts": (f'{required["matched_count"]} / {required["required_count"]}'
                                                   if required else None),
                               "missing_configured_cuts": ", ".join(missing_configured) or cut_gap})
        vs04_sections.append(
            '<section class="percheck"><h2>PMM source coverage</h2>'
            f'<p>{_val(pmm_scope["numerically_complete_signed_pair_count"])} / '
            f'{_val(pmm_scope["expected_member_combination_count"])} expected column–combination pairs '
            'have complete signed results for their observed stations. Independent analysis cut inventory '
            + ('verified.' if pmm_scope["independent_cut_census_proven"] else 'not verified.') + '</p>'
            + mesh_details
            + _table((("element_id", "ETABS Unique ID"), ("combination", "Combination"),
                      ("expected_elements", "Expected analysis elements"), ("missing_elements", "Elements without forces"),
                      ("unmapped_elements", "Unmapped force elements"),
                      ("minimum_object_station_count", "Configured station minimum"),
                      ("observed_object_station_count", "Distinct object stations"),
                      ("configured_cuts", "Matched configured cuts"),
                      ("missing_configured_cuts", "Cut evidence (object station m / element ID / element station m)"),
                      ("section_rows_evaluated", "Evaluated cuts"), ("execution_status", "Status"),
                      ("reason", "Evidence gap")), scope_rows)
            + '</section>'
        )
    if report.get("column_gates") is not None:
        vs04_sections.append(_column_gates_html(report["column_gates"]))
    if report.get("beam_r10") is not None:
        vs04_sections.append(_beam_r10_html(report["beam_r10"]))
    if report.get("r10_live") is not None:
        vs04_sections.append(_column_r10_html(report["r10_live"]))
    if report.get("column_slenderness_evidence") is not None:
        vs04_sections.append(_column_slenderness_html(report["column_slenderness_evidence"],
                                                      report.get("r08_local_slenderness")))
    local_order = report.get("r08_local_slenderness") or {}
    adopted_order_html = _adopted_second_order_html(local_order)
    if adopted_order_html:
        vs04_sections.append(adopted_order_html)
    local_members = (local_order.get("per_member") or {"single": local_order}).values()
    mat_rows = []
    for member in local_members:
        transition = member.get("coupled_wall_transition")
        if transition:
            vs04_sections.append(_coupled_transition_html(transition))
        support = member.get("mat_horizontal_support")
        if support:
            flags = support.get("global_dof_restrained") or {}
            drift = support.get("spectral_joint_reference") or {}
            mat_rows.append({"member": member.get("member_id"), **support,
                             "dof": ", ".join(dof for dof, fixed in flags.items() if fixed),
                             "x_m": drift.get("X", {}).get("relative_m"),
                             "y_m": drift.get("Y", {}).get("relative_m")})
    if mat_rows:
        vs04_sections.append(
            '<section class="percheck"><h2>R08 · Mat horizontal support</h2>'
            + _table((("member", "Column"), ("base_joint_id", "Base joint"), ("upper_joint_id", "Upper joint"),
                      ("dof", "Restrained global DOFs"), ("x_m", "RSX relative Ux (m)"),
                      ("y_m", "RSY relative Uy (m)"), ("status", "Boundary status"), ("reason", "Open reason")), mat_rows)
            + '</section>'
        )
    restraint_rows = [
        {"member": row.get("member_id"), "axis": axis, **case}
        for row in local_members
        for axis, branch in ((row.get("effective_length_reference") or {}).get("axes") or {}).items()
        for case in branch["cases"]
    ]
    if restraint_rows:
        vs04_sections.append(
            '<section class="percheck"><h2>TS 500 · Conditional effective lengths</h2>'
            '<p>Frame inertia and slab flange comparisons with assumed sway and support. Euler loads use Rm = 0.</p>'
            + _table((("member", "Column"), ("axis", "Moment axis"), ("section", "Section basis"),
                      ("support", "End condition"), ("sway", "Sway assumption"), ("k", "k"),
                      ("lk_mm", "Effective length (mm)"), ("lk_over_i", "Slenderness"),
                      ("nk_rm0_kn", "Euler load (kN)"), ("status", "TS 500 screen")), restraint_rows)
            + '</section>'
        )
    if report.get("alpha_iteration") is not None:
        vs04_sections.append(_alpha_feedback_html(report["alpha_iteration"]))
    if report.get("r14_closure") is not None:
        vs04_sections.append(_column_r14_r15_html(report["r14_closure"]))
    if report.get("vs04"):
        v = report["vs04"]
        source_tables = ((report.get("source_snapshot") or {}).get("analysis_sources") or {}).get("tables") or {}
        overview = [dict(t) for t in (v.get("tables") or [])]
        vs04_sections.append('<section class="percheck"><h2>VS04 · Unverified analysis source schema</h2>'
                            '<p>Formal compliance remains NOT_PROVEN pending separate code checks and verification of the analysis generation '
                            'and combination roles.</p>'
                            + _table((("table_key","ETABS table"),("status","Source status"),
                                      ("row_count","Rows"),("fields","Fields"),
                                      ("schema_sha256","Schema SHA-256"),("reason_codes","Blockers")), overview)
                            + "</section>")
        for record in overview:
            key = record.get("table_key")
            raw = source_tables.get(key) if isinstance(source_tables, Mapping) else None
            if not isinstance(raw, Mapping):
                continue
            fields = raw.get("fields") or []
            rows = raw.get("rows") or []
            if isinstance(fields, list) and isinstance(rows, list) and len(fields) == len(set(fields)):
                columns = tuple((name,name) for name in fields if isinstance(name,str))
                vs04_sections.append('<section class="percheck"><h2>VS04 raw ETABS source · '
                                    + _val(key) + "</h2>"
                                    + _table(columns, rows, "modal-grid") + "</section>")
    readiness = report.get("vs04_readiness")
    if readiness:
        cols = (("check_id", "Required code calculation"),("code_ref", "TBDY"),
                ("status", "Evidence status"),("missing_evidence", "Missing dependencies"),
                ("source_only_hints", "Observed partial evidence"))
        vs04_sections.append('<section class="percheck"><h2>VS04-E · TBDY code evidence gates</h2>'
                             '<p>This section records source arithmetic. '
                             'Five code checks are pending. '
                             'Building compliance is NOT_PROVEN and release is NOT_READY.</p>'
                             + _table(cols, readiness.get("checks", [])) + '</section>')
    numeric = report.get("vs04_numerics")
    if numeric:
        numeric_cols = (("component", "Source quantity"), ("status", "Source status"),
                        ("expected_row_count", "Displayed rows"),
                        ("observed_row_count", "Arithmetic observation"),
                        ("reason_codes", "Engeller"))
        vs04_sections.append('<section class="percheck"><h2>VS04 · Numerical source consistency</h2>'
                             '<p>Source arithmetic completed with zero code checks. '
                             'The physical meaning of the drift results and the analysis generation await verification.</p>'
                             + _table(numeric_cols, numeric.get("results", [])) + '</section>')
        for result in numeric.get("results", []):
            vs04_sections.append('<section class="percheck"><h2>VS04 · '
                                 + _val(result.get("component")) + '</h2>'
                                 + _table(tuple((k, k) for k in (
                                     tuple(result.get("items", [{}])[0].keys())
                                     if result.get("items") else ("reason",))),
                                     result.get("items") or []) + '</section>')
    pipeline = report.get("vs04_pipeline")
    if pipeline:
        source_cols = (("check_id", "Source check"), ("title", "Component"),
                       ("source_status", "Initial source status"),
                       ("status", "Resolved source status"),
                       ("execution_status", "Execution"),
                       ("coverage", "Original coverage / selected case"),
                       ("reason_codes", "Capture status / reason"),
                       ("missing_evidence", "Missing code evidence"),
                       ("formal_compliance", "TBDY compliance"))
        vs04_sections.append('<section class="percheck"><h2>VS04 E–J · Single-run source trace</h2>'
                             '<p>The eight code checks require their own evidence. '
                             'Mass reconciliation, spectrum and base shear are source-based or conditional screenings. '
                             'Full VtE, βtE and effective story drift remain NOT_PROVEN.</p>'
                             + _table(source_cols, pipeline.get("checks", [])) + '</section>')
        diag = pipeline.get("modal_display_selection_reconciliation")
        if diag:
            resolved = (diag.get("status") ==
                        "SOURCE_DISPLAY_SELECTION_DEPENDENCY_RECONCILED")
            diag_summary = (
                'The initial table read remains recorded as failed. The original E/F/G counts are preserved. '
                'Reading with RSX/RSY selected returned 200 rows that matched the H/I source checks. '
                'This confirms the table\'s selection dependency.'
                if resolved else
                'Reconciliation of the initial read and selected-case sources is pending. '
                'The missing source evidence remains open.'
            )
            vs04_sections.append(
                '<section class="percheck"><h2>VS04 E/F/G · Case selection dependency</h2>'
                '<p>' + _val(diag_summary) +
                ' TBDY compliance is NOT_PROVEN.</p>'
                + _table((("table_key", "ETABS table ID"),
                          ("status", "Source diagnosis"),
                          ("original_read_still_failed", "Initial read remains failed"),
                          ("selected_case_row_count", "RSX/RSY rows"),
                          ("reason_codes", "Reasons"),
                          ("analysis_generation_proven", "Analysis generation evidence")),
                         [diag]) + '</section>'
            )
        conditional = (pipeline.get("stages") or {}).get("vs04_j") or {}
        if conditional.get("conditional_eq_4_19_minimum_term_kn") is not None:
            vs04_sections.append('<section class="percheck"><h2>VS04-J · Conditional base shear lower-bound term</h2>'
                                 '<p>The calculation uses source candidates for m, I and SDS. '
                                 'Engineering acceptance and the VtE calculation require separate evidence.</p>'
                                 + _table((("source_mass_candidate_ton", "Candidate mass (t)"),
                                           ("candidate_importance_factor", "Aday I"),
                                           ("candidate_SDS", "Aday SDS"),
                                           ("conditional_eq_4_19_minimum_term_kn",
                                            "Conditional lower-bound term (kN)")),
                                          [conditional]) + '</section>')
    physical_scope = report.get("physical_story_scope")
    if isinstance(physical_scope, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>Physical story coverage · B1 / B2 / STORY_DRIFT / R08</h2>'
            '<p>Status ' + _val(physical_scope["status"]) +
            ' · Physical stories ' + _val(physical_scope["physical_story_count"]) +
            ' / Defined stories ' + _val(physical_scope["defined_story_count"]) +
            '. NOT_APPLICABLE applies only when a complete Frame, Area, Wall and Joint inventory confirms an empty story. '
            'Formal TBDY acceptance requires separate evidence.</p>' +
            _table((("story", "Story"), ("applicability", "Coverage"), ("frames", "Frame"),
                    ("areas", "Area"), ("walls", "Wall (subset of Area)"), ("joints", "Joint"),
                    ("reason", "Reason")), physical_scope["stories"]) +
            '<p>Open issue ' + _val(physical_scope["reason_codes"]) +
            ' · Coverage SHA-256 ' + _val(physical_scope["scope_sha256"]) + '</p></section>')
    drift_check = report.get("story_drift")
    if isinstance(drift_check, Mapping):
        drift_cols = (("story", "Story"), ("case", "Analysis case"),
                      ("direction", "Direction"), ("height_m", "h (m)"),
                      ("etabs_story_drift_ratio", "ETABS Drift"),
                      ("etabs_derived_delta_mm", "Candidate Δ (mm)"),
                      ("etabs_reconciliation_residual_mm", "Fark (mm)"))
        vs04_sections.append(
            '<section class="percheck"><h2>STORY_DRIFT · Source-based story drift</h2>'
            '<p>Status ' + _val(drift_check.get("status")) +
            ' · Calculated ' + _val(drift_check.get("evaluated_story_case_direction_count")) +
            ' / ' + _val(drift_check.get("expected_story_case_direction_count")) +
            '. Results use ETABS Drift × story height. '
            'Nonconcurrent RSX/RSY joint maxima were kept as individual values.</p>'
            ' TBDY compliance is NOT_PROVEN.</p>' +
            _table(drift_cols, drift_check.get("items", [])) +
            '<h3>Missing story, case and direction results</h3>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction")),
                   drift_check.get("missing_story_case_direction", [])) +
            '</section>')
    r08_record = report.get("r08_second_order")
    if isinstance(r08_record, Mapping) and not report.get("storey_theta_table"):
        dr = r08_record.get("direction_results", {})
        direction_rows = [
            {"axis": axis, **(dr.get(axis) or {})} for axis in ("X", "Y")
        ]
        vs04_sections.append(
            '<section class="percheck" data-check-panel="GLOBAL_SECOND_ORDER">'
            '<h2>R08 · Global second-order P–Δ · TBDY 2018 4.9.2</h2>'
            '<p>Source numerical status ' + _val(r08_record.get("status")) +
            ' · Story-direction results ' + _val(r08_record.get("evaluated_story_direction_count")) +
            '/' + _val(r08_record.get("expected_story_direction_count")) +
            '. Stage one calculates a numerical indicator candidate from ETABS source data. '
            'Column and wall mean drift, seismic mass weights, '
            'spectral amplification and analysis generation still require acceptance. '
            '<strong>FORMAL COMPLIANCE: NOT_PROVEN · RELEASE: NOT_READY</strong>.</p>' +
            (_table((("story", "Out-of-scope stories"), ("reason", "Reason")),
                    r08_record["excluded_stories"]) if r08_record.get("excluded_stories") else '') +
            _table((("story", "Story"), ("direction", "Direction"), ("case", "Case"),
                    ("story_height_m", "h (m)"),
                    ("cumulative_seismic_weight_kn_candidate", "Toplam W (kN)"),
                    ("reduced_story_shear_kn_candidate", "Vi (kN)"),
                    ("etabs_avg_drift_m_candidate", "Candidate mean Δ (m)"),
                    ("theta_ii_candidate", "Candidate θII"),
                    ("source_numeric_status", "Source status")),
                   r08_record.get("results", [])) +
            '<h3>Numerical candidates by direction</h3>' +
            _table((("axis", "Direction"), ("theta_max_candidate", "Candidate θmax"),
                    ("theta_limit_reference", "θ limit reference"),
                    ("beta_ii_candidate", "Candidate βII"),
                    ("applied_to_design_forces", "Applied to design forces")),
                   direction_rows) +
            '<p>Source blockers ' + _val(r08_record.get("reason_codes", [])) +
            ' · Kabul eksikleri: ' + _val(r08_record.get("missing_authorities", [])) +
            ' · Source SHA-256 ' + _val(r08_record.get("source_sha256")) +
            '</p></section>')
    ledger = report.get("vs06_story_slot_ledger")
    if isinstance(ledger, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-A · STORY_DRIFT source coverage ledger</h2>'
            '<p>The archive shows all defined stories before the verified empty-story exclusions. '
            'The current applicable coverage is in STORY_DRIFT above.</p>'
            '<p>Expected records: ' + _val(ledger.get("expected_slot_count")) +
            ' · Calculated from source ' + _val(ledger.get("source_numeric_count")) +
            ' · Missing source ' + _val(ledger.get("source_missing_count")) +
            '. The ledger accounts for all rows. Physical applicability and TBDY compliance are NOT_PROVEN. '
            'Missing rows remain unresolved.</p>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction"),
                    ("source_status", "Source"), ("source_delta_mm", "Candidate Δ (mm)"),
                    ("physical_applicability", "Fiziksel uygulanabilirlik"),
                    ("normative_status", "TBDY durumu"), ("reason_code", "Open evidence")),
                   ledger.get("slots", [])) + '</section>')

    physical = report.get("vs06_physical_source_review")
    if isinstance(physical, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-B · Physical source and spectral concurrence evidence</h2>'
            '<p>The archive reviews evidence at column ends. The physical story coverage table shows the current complete inventory '
            'and verified empty-story exclusions.</p>'
            '<p>Observed column connections ' + _val(physical.get("endpoint_linked_column_count")) +
            ' / ' + _val(physical.get("observed_column_count")) +
            ' · Independent RSX/RSY point maxima ' +
            _val(physical.get("response_spectrum_independent_max_rows")) +
            ' · Verified concurrent design displacement pairs ' +
            _val(physical.get("signed_concurrent_spectrum_design_pairs_proven")) +
            '. Observations cover the inspected columns. Whole-building coverage and exclusions require a complete inventory. '
            'Physical applicability and code compliance remain NOT_PROVEN.</p>' +
            '<h3>Observed connections by story</h3>' +
            _table((("story", "Story"), ("assigned_columns_observed", "Assigned columns"),
                    ("endpoint_linked_columns_observed", "Matched ends"),
                    ("member_presence_evidence", "Source finding"),
                    ("physical_story_applicability", "Uygulanabilirlik")),
                   physical.get("observed_stories", [])) +
            '<h3>Evidence limits by story, spectrum case and direction</h3>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction"),
                    ("source_status", "Displacement source"),
                    ("member_presence_evidence", "Physical source"),
                    ("physical_applicability", "Uygulanabilirlik"),
                    ("signed_concurrent_spectrum_delta_available", "Concurrent Δ"),
                    ("regulatory_status", "Code")),
                   physical.get("slots", [])) +
            '<h3>Unresolved column end connections</h3>' +
            _table((("column", "Column"), ("story", "Story"), ("reason", "Open evidence")),
                   physical.get("unresolved_columns", [])) + '</section>')

    project_table = ("project-storey-drift", "project_storey_drift_table") if report.get("project_storey_drift_table") else (
        "project-member-drift", "project_member_drift_table")
    for section_id, key in (project_table, ("drift-reference", "drift_reference_table"),
                            ("project-seismic-axial", "project_seismic_axial_table"),
                            ("project-storey-weights", "project_storey_weight_table"),
                            ("storey-second-order", "storey_theta_table"),
                            ("column-magnification", "column_magnification_table"),
                            ("column-magnification-inputs", "column_magnification_inputs"),
                            ("column-capacity-point", "column_capacity_point_table"),
                            ("column-capacity-point-inputs", "column_capacity_point_inputs"),
                            ("beam-span-flexure", "beam_span_flexure_table"),
                            ("beam-span-flexure-inputs", "beam_span_flexure_inputs"),
                            ("beam-end-shear", "beam_end_shear_table"),
                            ("joint-confinement", "joint_confinement_table"),
                            ("beam-column-joint-shear", "joint_shear_table"),
                            ("wall-capacity-shear", "wall_capacity_shear_table"),
                            ("equivalent-periods", "equivalent_period_table"),
                            ("modal-mass", "modal_mass_table"),
                            ("floor-opening-area", "floor_opening_table"),
                            ("slab-minimum-thickness", "slab_thickness_table"),
                            ("slab-strip-flexure", "slab_flexure_table"),
                            ("slab-serviceability", "slab_serviceability_table"),
                            ("beam-serviceability", "beam_serviceability_table"),
                            ("diaphragm-transfer", "diaphragm_transfer_table"),
                            ("raft-contact-pressure", "raft_contact_table"),
                            ("raft-punching", "raft_punching_table"),
                            ("raft-punching-inputs", "raft_punching_inputs"),
                            ("floor-plan-projections", "floor_projection_table"),
                            ("vertical-support-paths", "vertical_support_table"),
                            ("equivalent-storey-forces", "equivalent_storey_force_table"),
                            ("equivalent-storey-balance", "equivalent_storey_force_totals"),
                            ("equivalent-storey-mass", "equivalent_storey_mass_comparison")):
        data = report.get(key)
        if not data:
            continue
        headers = [(str(i), label) for i, label in enumerate(data["headers"])]
        rows = [{str(i): cell for i, cell in enumerate(row)} for row in data["rows"]]
        panel = ' data-check-panel="GLOBAL_SECOND_ORDER"' if key == "storey_theta_table" else ''
        vs04_sections.append(f'<section class="percheck" id="{section_id}"{panel}><h2>' + _val(data["title"])
                             + '</h2><p>' + _val(data["note"]) + '</p>' + _table(headers, rows) + '</section>')

    if report.get("raft_column_report"):
        vs04_sections.append(printable_raft_columns(report["raft_column_report"]))

    accounting = report.get("v01_v36_accounting")
    if accounting:
        columns = (("card", "Card"), ("detail", "Check scope"), ("evaluated", "Evaluated"),
                   ("expected", "Expected"), ("disposition", "Disposition"), ("source", "Source"))
        vs04_sections.append('<section class="percheck" id="building-card-coverage"><h2>V01–V36 · '
                             'Coverage of this run</h2>' + _table(columns, accounting["cards"]) + '</section>')

    readiness = report.get("vs06_effective_drift_readiness")
    if isinstance(readiness, Mapping):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-C1 · TBDY 4.9 effective interstory drift readiness</h2>'
            '<p>The archive accounts for all defined stories. The C2 scenario applies verified '
            'empty-story exclusions.</p>'
            '<p>Expected story-direction checks in the 94-node dependency graph ' +
            _val(readiness.get("expected_story_direction_instances")) +
            ' · ETABS numerical source candidates ' +
            _val(readiness.get("source_numeric_primary_instances")) +
            ' · Missing primary sources ' +
            _val(readiness.get("source_missing_primary_instances")) +
            '; aday FCR NOT_PROVEN: ' +
            _val(readiness.get("candidate_fcr_not_proven")) +
            '. The formal calculation for Eq. (4.32)–(4.34) remains pending. '
            'Concurrent design displacements and empty-story exclusions require '
            'separate evidence.</p>' +
            _table((("check_instance_id", "DAG CheckInstance"),
                    ("case", "ETABS case"), ("source_numeric_status", "Source"),
                    ("etabs_derived_delta_mm_candidate", "Source candidate Δ (mm)"),
                    ("member_presence_evidence", "Physical source"),
                    ("physical_applicability", "Uygulanabilirlik"),
                    ("formula_execution", "Equation execution"),
                    ("regulatory_status", "TBDY durumu"),
                    ("required_source_evidence", "Missing code evidence")),
                   readiness.get("check_instances", [])) +
            '</section>')

    scenario = report.get("vs06_drift_scenario")
    if isinstance(scenario, Mapping) and not scenario.get("site_spectra"):
        wall = scenario.get("wall_candidate_inventory") or {}
        options = scenario.get("scenario_input") or {}
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-C2 · TBDY 4.9 effective interstory drift · Numerical scenario</h2>'
            '<p>Brittle infill uses Eq. (4.34a) and 0.008κ. Flexible connections use Eq. (4.34b) and '
            '0.016κ, subject to separate test evidence of connection capacity. '
            'The table uses the observed ETABS Story Drifts × h values. '
            'Physical displacement concurrence and formal compliance require separate evidence. '
            '<strong>FORMAL COMPLIANCE: NOT_PROVEN</strong>.</p>' +
            _table((("r", "Default / scenario R"), ("i", "Scenario I"),
                    ("lambda", "Scenario λ"), ("material", "System"),
                    ("wall_type", "Infill connection"), ("coverage_pct", "Infill share (%)"),
                    ("wall_height_m", "Assumed wall h (m)"),
                    ("opening_pct", "Openings (%)"), ("wall_mode", "Wall source mode"),
                    ("wall_load_pattern", "ETABS wall load pattern")),
                   [options]) +
            '<p>Load pattern ' + _val(wall.get("load_pattern")) + ' observation ' + _val(wall.get("source_status")) +
            ' · Candidate beams ' + _val(wall.get("candidate_beam_count")) +
            ' · Aday toplam uzunluk (m): ' + _val(wall.get("candidate_total_length_m")) +
            ' · Assumed net infill face area (m²) ' +
            _val(wall.get("assumed_net_face_area_m2")) +
            '. Physical infill presence and B1 effective shear area require '
            'additional evidence beyond the load assignment.</p>' +
            _table((("story", "Story"), ("case", "Case"), ("direction", "Direction"),
                    ("source_delta_mm", "Source candidate Δ (mm)"),
                    ("effective_delta_mm", "Scenario effective Δ (mm)"),
                    ("lambda_effective_ratio", "λ δ / h"),
                    ("limit", "Limit"), ("utilization_ratio", "Utilization ratio"),
                    ("conditional_numeric_condition", "Conditional numerical result"),
                    ("formal_compliance", "Formal compliance")),
                   scenario.get("rows", [])) +
            '<p>Scenario SHA-256: ' + _val(scenario.get("scenario_sha256")) +
            ' · Source SHA-256 ' + _val(scenario.get("input_sha256")) +
            '. Test-based capacity evidence for flexible connections ' +
            _val(scenario.get("flexible_branch_capacity_accepted")) +
            '.</p></section>')

    b1 = report.get("vs06_b1_result")
    if isinstance(b1, Mapping):
        b1_numeric = b1.get("b1_numerical") or {}
        area_rows = []
        for story in b1.get("story_direction_areas", []):
            for d in ("X", "Y"):
                item = story.get(d) or {}
                area_rows.append({"story": story.get("story"), "direction": d,
                    "Aw_m2": item.get("column_Aw_m2"),
                    "Ag_m2": item.get("wall_Ag_m2"),
                    "Ak_m2": item.get("infill_Ak_assumed_m2"),
                    "K_proxy": item.get("infill_shear_stiffness_proxy_kN_m")})
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-D1 · B1 weak story · Numerical source scenario</h2>'
            '<p>TBDY 2018 Table 3.6 and 3.6.2.3 give Ae = Aw+Ag+0.15Ak. '
            'Column and wall geometry comes from the source. Brick thicknesses of 9 and 19 cm and '
            'door and window deductions are assumptions. Formal compliance is NOT_PROVEN.</p>'
            '<p>ηci,min: ' + _number_html(b1_numeric.get("eta_ci_min"), 4) +
            ' · Numerical decision ' + _val(b1_numeric.get("numeric_condition")) +
            ' · Physical story coverage ' + _val(b1.get("physical_source_coverage", "UNKNOWN")) +
            ' · Default brittle infill ' +
            _val((b1.get("parameters") or {}).get("wall_type")) + '</p>' +
            _table((("story", "Story"), ("direction", "Direction"),
                    ("Aw_m2", "Aw (m²)"), ("Ag_m2", "Ag (m²)"),
                    ("Ak_m2", "Assumed Ak (m²)"),
                    ("K_proxy", "K_proxy (kN/m)")), area_rows) +
            _table((("lower_story", "Lower story"), ("upper_story", "Upper story"),
                    ("direction", "Direction"), ("eta_ci", "ηci"),
                    ("numeric_condition", "Numerical status")),
                   b1_numeric.get("paired_results", [])) +
            '<h3>Calculation assumptions</h3><ol>' +
            ''.join('<li>' + escape(str(item)) + '</li>'
                    for item in b1.get("assumptions_notes", [])) +
            '</ol><p>Source SHA-256 ' +
            _val((b1.get("provenance") or {}).get("geometry_capture_sha256")) +
            ' / ' +
            _val((b1.get("provenance") or {}).get("wall_load_capture_sha256")) +
            '. Engineering release is NOT_READY.</p></section>')
    elif report.get("vs06_b1_source_status"):
        vs04_sections.append(
            '<section class="percheck"><h2>VS06-D1 · B1 source mapping</h2>'
            '<p>' + _val(report.get("vs06_b1_source_status")) +
            '.</p></section>')

    if isinstance(b2, Mapping):
        coverage = b2["comparison_coverage"]
        vs04_sections.append(
            '<section class="percheck" data-check-panel="SOFT_STORY_B2">'
            '<h2>B2 soft story · Conditional source calculation</h2>'
            '<p>TBDY 2018 Table 3.6 / §3.6.2.1 gives ηki = '
            '(Avg Driftᵢ / hᵢ) / (Avg Driftⱼ / hⱼ). The story above and the story below are checked separately. '
            'The threshold is ηki &gt; 2.0. Formal B2 classification '
            '<strong>NOT_PROVEN</strong>.</p>'
            '<p>Source status ' + _val(b2["status"]) + ' · Calculation ' +
            _val(b2["numeric_condition"]) + '. Resolved neighbor pairs ' +
            _val(coverage["resolved"]) + '/' + _val(coverage["expected"]) +
            ' · Unresolved ' + _val(coverage["unresolved"]) +
            ' · Coverage ' + _val(b2.get("source_coverage_status", "UNKNOWN")) + '.</p>' +
            _table((("story", "Out-of-scope stories"), ("applicability", "Status"),
                    ("reason", "Reason")), b2.get("excluded_stories", [])) +
            '<details><summary>Story elevations and intermediate point mapping</summary>' +
            '<p>Only top-plane points support the story elevation. Intermediate and lower-boundary points preserve the story height. '
            'The physical story coverage table contains the complete object inventory '
            'by story.</p>' +
            _table((("story", "Story"), ("lower_elevation_m", "Lower elevation (m)"),
                    ("upper_elevation_m", "Upper elevation (m)"), ("at_level_points", "Top-plane point"),
                    ("intermediate_points", "Intermediate elevation points"),
                    ("lower_boundary_points", "Lower-boundary point")),
                   (b2.get("story_order") or {}).get("point_story_span_counts", [])) + '</details>' +
            _table((("story", "Story"), ("direction", "Direction"), ("case", "Case"),
                    ("height_m", "h (m)"), ("average_drift_m", "Avg Drift (m)"),
                    ("status", "Source"), ("reason", "Missing or failed")),
                   b2["source_rows"]) +
            _table((("story", "Story checked"), ("adjacent_story", "Adjacent story"),
                    ("neighbour_role", "Neighbor relation"), ("direction", "Direction"), ("case", "Case"),
                    ("normalized_mean", "Avg Driftᵢ / hᵢ"),
                    ("adjacent_normalized_mean", "Avg Driftⱼ / hⱼ"),
                    ("eta_ki_candidate", "Candidate ηki"), ("status", "Numerical status"),
                    ("reason_codes", "Open issue")),
                   b2["items"]) +
            '<h3>Calculation scope and assumptions</h3><ul>' +
            ''.join('<li>' + _val(s) + '</li>' for s in b2["assumptions_notes"]) +
            '</ul><p>Source / calculation ' + _val(b2["source_payload_sha256"]) +
            ' / ' + _val(b2["result_sha256"]) + '</p><p>Open source evidence ' +
            _val(b2["reason_codes"]) + '. ENGINEERING_RELEASE=NOT_READY.</p></section>')

    if isinstance(wall_geometry, Mapping):
        panel_rows = []
        for row in wall_geometry["items"]:
            panel_rows.append({**row, **{s["rule"]: s["status"] for s in row["subconditions"]}})
        vs04_sections.append(
            '<section class="percheck" data-check-panel="WALL_GEOMETRY_CHECK">'
            '<h2>Shear wall section geometry · Conditional source checks</h2>'
            '<p>TBDY 2018 7.6.1.2 / 7.6.1.2(a). Panels calculated ' +
            _val(wall_geometry["evaluated_count"]) + '/' + _val(wall_geometry["expected_count"]) +
            ' · Numerical criteria ' + _val(wall_geometry["subconditions_evaluated"]) +
            ' · Failed criteria ' + _val(wall_geometry["subconditions_unmet"]) +
            '. Formal compliance NOT_PROVEN.</p>' +
            _table((("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Section"),
                    ("story_height_m", "Story h (m)"), ("panel_height_m", "h panel (m)"),
                    ("panel_length_m", "l panel (m)"), ("thickness_mm", "bw (mm)"),
                    ("panel_length_thickness_ratio", "l panel / bw"),
                    ("ordinary_branch_minimum_mm", "Standart dal bw,min (mm)"),
                    ("panel_ratio", "Ratio ≥ 6"), ("thickness_250", "bw ≥ 250 mm"),
                    ("thickness_h16", "bw ≥ h/16"), ("reason", "Open issue")), panel_rows) +
            '<h3>Applicability and calculation limits</h3><ul>' +
            ''.join('<li>' + _val(s) + '</li>' for s in wall_geometry["assumptions_notes"]) + '</ul>' +
            _table((("code_ref", "Clause"), ("status", "Status"), ("reason", "Missing evidence")),
                   wall_geometry["unevaluated_requirements"]) +
            '<p>Source ' + _val(wall_geometry["source_payload_sha256"]) +
            ' · Result ' + _val(wall_geometry["result_sha256"]) +
            ' · Source diagnostic ' + _val(wall_geometry["reason_codes"]) + '</p></section>')

    for bundle in (source_controls, earthquake_combinations):
        if not isinstance(bundle, Mapping):
            continue
        for check in bundle["checks"]:
            if check["check_id"] == "concrete_fck_80":
                columns = (("material_name", "Material"), ("fck_mpa", "Source Fc (MPa)"),
                    ("limit", "Upper limit (MPa)"), ("strength_scope_observation", "Numerical coverage"),
                    ("status", "Criterion"), ("reason", "Open issue"))
                columns += roster_cols
            elif check["check_id"] == "modal_combination_spacing":
                columns = (("direction", "Direction"), ("source_case", "Case"), ("modal_case", "Modal case"),
                    ("modal_combination", "Modal combination"), ("directional_combination", "Directional combination"),
                    ("mode_count", "Mode count"), ("maximum_period_ratio", "Maximum short-to-long period ratio"),
                    ("spacing_status", "SRSS separation criterion"), ("method_condition", "Selected method criterion"),
                    ("reason", "Open issue"))
            elif check["check_id"] == "earthquake_100_30":
                columns = (("combination", "Combination"), ("operator", "Operation"),
                    ("coefficient_x", "X factor"), ("coefficient_y", "Y factor"),
                    ("common_factor", "Common magnitude"), ("minor_major_ratio", "Smaller / larger"),
                    ("dominant_direction", "Dominant direction"), ("status", "Criterion"), ("reason", "Coverage / diagnostic"))
            else:
                columns = (("common_factor", "Common magnitude"), ("other_case_coefficients", "Other case factors"),
                    ("x_combinations", "X-dominant combinations"), ("y_combinations", "Y-dominant combinations"),
                    ("missing_directions", "Unobserved direction"), ("observed_sign_patterns", "Observed signs"),
                    ("unresolved_combination", "Unresolved combinations"), ("status", "Source coverage"),
                    ("reason", "Open issue"))
            pair_tables = []
            alternatives = [{"envelope": item["combination"], **term}
                for item in check["items"] for term in item.get("envelope_alternatives", [])]
            if alternatives:
                pair_tables.append('<details><summary>Envelope alternatives are evaluated individually</summary>' +
                    _table((("envelope", "Envelope"), ("ref", "Alternative"), ("factor", "Factor"),
                            ("ref_type", "Source type")), alternatives) + '</details>')
            for item in check["items"]:
                if item.get("pairs"):
                    pair_tables.append('<details><summary>' + _val(item["source_case"]) +
                        ' · ' + _val(item["tested_adjacent_pair_count"]) + ' adjacent pairs / ' +
                        _val(item["all_distinct_pair_count"]) + ' distinct pairs</summary>' +
                        _table((("short_mode", "Shorter-period mode"), ("long_mode", "Longer-period mode"),
                            ("short_period_s", "Shorter period (s)"), ("long_period_s", "Longer period (s)"),
                            ("period_ratio", "Ratio"), ("limit", "Exclusive upper bound (<)"),
                            ("status", "SRSS separation criterion")), item["pairs"]) + '</details>')
            vs04_sections.append('<section class="percheck" data-check-panel="' +
                escape(check["check_id"], quote=True) + '"><h2>' + _val(check["title"]) + '</h2><p>' +
                _val(check["code_ref"]) + ' · Calculated ' + _val(check["evaluated_count"]) + '/' +
                _val(check["expected_count"]) + ' · Out of scope ' + _val(check["not_applicable_count"]) +
                ' · ' + _val(check["status"]) +
                '. Formal compliance NOT_PROVEN.</p>' + _table(columns,
                    _with_material_members(check["items"], material_roster)
                    if check["check_id"] == "concrete_fck_80" else check["items"]) +
                ''.join(pair_tables) + '<h3>Coverage and open conditions</h3><ul>' +
                ''.join('<li>' + _val(n) + '</li>' for n in check["assumptions_notes"]) + '</ul><p>' +
                _val(check["unevaluated_requirements"]) + '</p><p>Source ' +
                _val(check["source_provenance"]) + ' · Calculation ' + _val(check["result_sha256"]) +
                ' · Diagnostic ' + _val(check["reason_codes"]) + '</p></section>')

    a1_warnings = [
        c for c in extras if c.get("check_id") in ("a1_torsion_x", "a1_torsion_y")
        and any(item.get("status") == "A1_OBSERVED" for item in c.get("items", []))
    ]
    if a1_warnings:
        vs04_sections.append('<section class="percheck"><h2>A1 torsional irregularity · Source warning</h2>'
                             '<p>At least one story and direction has ηbi &gt; 1.2. '
                             'A final compliance decision requires verification of the eccentricity application '
                             'and the complete TBDY scope.</p>'
                             + _table((("check_id", "Direction"), ("status", "Source classification")),
                                      a1_warnings) + '</section>')
    modal_table = report["modal_source_table"]
    fields = modal_table.get("fields") or []
    modal_cols = tuple((field, field) for field in fields)
    modal_section = (
        f'<section class="percheck"><h2>Modal source table · {_val(modal_table.get("row_count"))} rows</h2>'
        f'<p>Initial calculation X={_number_html(modal.get("sum_ux"), 4)}, Y={_number_html(modal.get("sum_uy"), 4)}, '
        f'Threshold={_number_html(modal.get("required_ratio"), 4)}, governing mode={_val(modal.get("governing_mode_count"))}; '
        f'significant modes X={_val(modal.get("significant_modes_x"))}, '
        f'Y={_val(modal.get("significant_modes_y"))}.</p>'
        + _table(modal_cols, modal_table.get("rows") or [], "modal-grid") + "</section>"
    )
    census = report["geometry_source_summary"]
    census_rows = [{"type": k, "count": v} for k,v in census["frame_types"].items()]
    material_facts = (census.get("material_types") or {}).get("facts", {})
    materials = [{"name": name, "code": fact.get("material_type_code"),
                  "status": fact.get("status"), "concrete": fact.get("is_concrete")}
                 for name, fact in sorted(material_facts.items())]
    tables = [{"role": role, "key": tab.get("table_key"), "count": tab.get("record_count"),
               "status": tab.get("capture_status"), "fields": ", ".join(tab.get("fields") or [])}
              for role, tab in census["tables"].items()]
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>TBDY Next Engine — {_val(report['run_id'])}</title>
<style>
@page {{size: A4 landscape; margin: 10mm}}
* {{box-sizing:border-box}} body {{font:12px/1.48 system-ui,Arial,sans-serif; color:#1c3045; margin:22px auto; max-width:1450px; padding:0 18px}}
h1 {{font-size:24px; margin:0 0 4px}} h2 {{font-size:17px; padding-top:10px; border-top:2px solid #d3dce7; margin:20px 0 8px}}
h3 {{font-size:14px}} .muted {{color:#52687f}} .warning {{padding:9px 13px; border-left:4px solid #986a16; background:#fbf4e9; margin:15px 0}}
.grid {{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:15px 0}} .grid div {{background:#f2f6fa;padding:11px;border:1px solid #d9e2ea}}
table {{border-collapse:collapse;width:100%;margin:10px 0 18px;font-size:10px}}
th,td {{border:1px solid #d4deea;padding:4px 5px;text-align:left;overflow-wrap:anywhere}}
th {{background:#e8eff7;font-weight:650}} tr:nth-child(even) td {{background:#f7f9fc}}
.modal-grid {{font-size:9px}} .modal-grid td,.modal-grid th {{padding:3px}}
.percheck {{break-before:page;page-break-before:always}} thead {{display:table-header-group}} tr {{break-inside:avoid;page-break-inside:avoid}}
.toolstrip {{margin-bottom:24px}} .toolstrip button {{background:#245d89;color:white;padding:9px 15px;border:0;border-radius:5px;cursor:pointer}}
@media print {{body {{margin:0;max-width:unset;padding:0;font:10px/1.3 Arial,sans-serif}} .toolstrip {{display:none}} h1 {{font-size:20px}} h2 {{font-size:14px}} table {{font-size:8px}} .modal-grid {{font-size:7px}}}}
{raft_css if report.get("raft_column_report") else ""}</style></head><body>
<div class="toolstrip">Press <strong>Ctrl+P</strong> to print or save as PDF.</div>
<h1>TBDY Next Engine — Engineering Check Report</h1>
{example_notice}
{preflight_section}
{building_section}
<p class="muted">{_val((report.get('check_inventory') or {}).get('count', len(checks)))} limited-scope checks from {source_description}. The STORY_DRIFT numerical result leaves TBDY compliance NOT_PROVEN.</p>
<p class="muted">Hover over a rounded value to see the original. The JSON export also includes full precision.</p>
<div class="warning"><strong>FORMAL COMPLIANCE = NOT_PROVEN · ENGINEERING RELEASE = NOT_READY.</strong>
The report covers the numerical checks documented below. Full TBDY and TS500 compliance requires further evidence.</div>
<div class="grid">
<div><strong>Model</strong><p>{_val(report.get('model'))}</p></div>
<div><strong>Run / date</strong><p>{_val(report['run_id'])}<br>{_val(report['captured_at_utc'])}</p></div>
<div><strong>Source / modal case</strong><p>{_val(displayed_source)}<br>{_val(report['modal_case'])}</p></div>
</div>
<h2>Check summary</h2>
{_table(summary_cols, summary_rows)}
<p class="muted">Geometry totals count element-check pairs. Each element may appear in several checks.</p>
<h2>ETABS model inventory and materials</h2>
{_table((("type","Element type"),("count","Count")), census_rows)}
{_table((("name","Material"),("code","ETABS code"),("status","Source status"),("concrete","Concrete")), materials)}
<h3>Members by material</h3>
{_table((("material_name", "Material"),) + roster_cols, material_roster)}
<h2>Source table headers and row counts</h2>
{_table((("role","Role"),("key","Native table name"),("count","Row"),("status","Status"),("fields","Observed fields")), tables)}
<h2>Traceability</h2>
<p><strong>Input SHA-256</strong> {_val(report['source_provenance']['input_sha256'])}<br>
<strong>Modal receipt SHA-256:</strong> {_val(report['source_provenance']['modal_receipt_sha256'])}<br>
<strong>Geometry receipt SHA-256:</strong> {_val(report['source_provenance']['geometry_receipt_sha256'])}<br>
<strong>Pipeline results SHA-256:</strong> {_val((report.get('design_stage_provenance') or {}).get('snapshot_results_sha256'))}</p>
{modal_section}
{''.join(vs04_sections)}
{''.join(check_sections)}
<p class="muted">The JSON export contains the raw source tables, all element rows and material type evidence.
This report replays the archived source with the original evaluators and verifies the stored results.</p>
</body></html>'''
    return html


__all__ = ["ReportUnavailable", "build_complete_report", "build_printable_html"]



def _column_axial_html(result: Mapping[str, Any], receipt_sha: str,
                       ledger: Mapping[str, Any] | None = None) -> str:
    plan = result["combination_plan"]
    columns = [{**item, **(item.get("governing") or {}), "column_status": item["status"]}
               for item in result["columns"]]
    combinations = []
    for item in result["columns"]:
        for check in item.get("combination_checks", []):
            combinations.append({"story": item["story"], "element_id": item["element_id"], **check})
    basis = {"ETABS_STRENGTH": "ETABS Strength selections", "ASSIGNED_DESIGN": "Assigned design combinations",
             "SAVED_DEFAULTS": "Recorded custom combination list"}.get(plan["source"], "Combination source unavailable")
    assignment = plan.get("design_assignment")
    coverage = ""
    if ledger is not None:
        coverage = (f'<p>Expected column–combination coverage: {_val(ledger["evaluated_count"])} / '
                    f'{_val(ledger["expected_count"])} · {_val(ledger["not_proven_count"])} unresolved'
                    + (' · Scope evidence incomplete' if not ledger["scope_complete"] else '')
                    + '</p>')
        if ledger["dependency_blockers"]:
            coverage += '<p>Source issues: ' + _val(', '.join(ledger["dependency_blockers"])) + '</p>'
    return (
        '<section class="percheck"><h2>Column axial compression · TS 500 Eq. (7.7)</h2>'
        + coverage
        + f'<p><strong>{_val(result["status"])}</strong> · {_val(basis)} · '
        f'{_val(result["completed_column_count"])}/{_val(result["expected_column_count"])} columns · '
        f'{_val(result["evaluated_member_combination_count"])}/{_val(result["expected_member_combination_count"])} '
        f'column–combination pairs · {_val(result["native_force_row_count"])} native rows.</p>'
        f'<p>ETABS concrete factor γc {_val(result["gamma_c"])}. The selected combinations and native output '
        'stations define the TS 500 numerical comparison. The JSON export includes the signed native force arrays.</p>'
        + (_table((("group", "Design group"), ("names", "Assigned ETABS combinations")),
                  [{"group": group, "names": ", ".join(names)} for group, names in assignment["groups"].items()])
           if assignment else '')
        + ('<ul>' + ''.join('<li>' + _val(code) + '</li>' for code in plan["blockers"]) + '</ul>'
           if plan["blockers"] else '')
        + _table((("name", "Combination"), ("operator", "Operator"), ("force_semantics", "Native force type")),
                 plan["combinations"])
        + _table((("story", "Story"), ("element_id", "ETABS Unique ID"), ("section", "Section"),
                  ("material_name", "Material"), ("combination", "Governing observed combination"),
                  ("object_station_m", "Object station (m)"), ("analysis_element", "Analysis element ID"),
                  ("element_station_m", "Element station (m)"), ("step_type", "Step"),
                  ("nd_kn", "Nd (kN)"), ("ts500_limit_kn", "TS 500 limit (kN)"),
                  ("ratio", "Nd / limit"), ("column_status", "Status"), ("reason", "Evidence gap")), columns)
        + ('<details><summary>Check results by combination</summary>'
           + _table((("element_id", "ETABS Unique ID"), ("combination", "Combination"), ("force_row_count", "Rows"),
                     ("object_station_m", "Object station (m)"), ("step_type", "Step"),
                     ("nd_kn", "Nd (kN)"), ("ratio", "Nd / limit"), ("status", "Status"),
                     ("reason", "Evidence gap")), combinations) + '</details>' if combinations else '')
        + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
    )


def _column_pmm_html(result: Mapping[str, Any], receipt_sha: str, reinforcement: dict | None = None,
                     selection: Mapping[str, Any] | None = None) -> str:
    if result.get("scope") == "ALL_COLUMNS" or result.get("member_id") == "ALL":
        member_rows = [
            {
                "member_id": m.get("member_id"),
                "story": m.get("story"),
                "section": m.get("section"),
                "status": m.get("status"),
                "stations": f"{m.get('evaluated_station_count', 0)}/{m.get('expected_station_count', 0)}",
                "exceed": m.get("observed_exceedance_count", 0),
                "reason": m.get("reason"),
            }
            for m in result.get("members") or ()
        ]
        return (
            '<section class="percheck"><h2>4.4 · Column PMM (all columns population)</h2>'
            f'<p>{_val(result.get("evaluated_column_count"))}/{_val(result.get("expected_column_count"))} columns · '
            f'{_val(result["status"])} · {_val(result["evaluated_station_count"])}/{_val(result["expected_station_count"])} stations.</p>'
            + _table(
                (("member_id", "Member ID"), ("story", "Story"), ("section", "Section"),
                 ("status", "Status"), ("stations", "Stations"), ("exceed", "Exceedances"), ("reason", "Note")),
                member_rows,
            )
            + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
        )
    section = reinforcement or result["section_evidence"]
    minimum = (section or {}).get("tbdy_longitudinal_minimum")
    minimum_summary = ''
    if isinstance(minimum, Mapping):
        minimum_label = {
            "BELOW_MINIMUM": "Does not satisfy As ≥ 0.01 Ac",
            "MEETS_MINIMUM": "Satisfies As ≥ 0.01 Ac",
        }.get(minimum.get("status"), "Minimum reinforcement evidence unavailable")
        minimum_summary = (
            '<p>TBDY 2018 §7.3.2.1 requires As ≥ 0.01 Ac for column longitudinal reinforcement.</p>'
            + _table((("as_mm2", "Recorded As (mm²)"), ("ac_mm2", "Gross Ac (mm²)"),
                      ("rho_percent", "Recorded As / Ac (%)"), ("minimum_percent", "TBDY minimum (%)"),
                      ("minimum_area_mm2", "Required As (mm²)"), ("minimum_check", "TBDY requirement")), [{
                "as_mm2": section.get("longitudinal_steel_area_mm2"),
                "ac_mm2": section.get("gross_section_area_mm2"),
                "rho_percent": section.get("longitudinal_reinforcement_percent"),
                "minimum_percent": minimum.get("minimum_percent"),
                "minimum_area_mm2": minimum.get("minimum_area_mm2"),
                "minimum_check": minimum_label,
            }])
        )
    candidate_summary = ''
    if selection and selection.get("member_id") == result["member_id"] and selection.get("selected"):
        candidate = selection["selected"]
        required = selection.get("tbdy_minimum_longitudinal_area_mm2")
        if required is None and isinstance(minimum, Mapping):
            required = minimum.get("minimum_area_mm2")
        policy_floor = selection.get("minimum_longitudinal_area_mm2")
        candidate_summary = (
            '<h3>Engine-selected column reinforcement candidate</h3>'
            '<p>Approval pending. The PMM station results above use the recorded ETABS reinforcement basis.</p>'
            + _table((("label", "Proposed cage"), ("area_mm2", "Candidate As (mm²)"),
                      ("rho_percent", "Candidate As / Ac (%)"), ("required_as_mm2", "TBDY required As (mm²)")), [{
                **candidate, "required_as_mm2": required,
            }])
            + (f'<p>Selection policy floor As {_val(policy_floor)} mm².</p>'
               if policy_floor is not None and policy_floor != required else '')
        )
    return (
        '<section class="percheck"><h2>4.4 · Column PMM and minimum eccentricity</h2>'
        f'<p>ETABS Unique ID {_val(result["member_id"])} · {_val(result["story"])} · {_val(result["section"])} · '
        f'{_val(result["status"])} · {_val(result["evaluated_station_count"])}/{_val(result["expected_station_count"])} '
        'static combination stations.</p>'
        '<p>Signed ETABS station forces and the TS 500 minimum eccentricity floor define this section comparison. '
        'Analysis order, verification of selected reinforcement and engineering approval remain open.</p>'
        + (f'<p>{_val(result["reason"])}</p>' if result["reason"] else '')
        + _table((("name", "Combination"), ("expected_station_count", "Expected stations"),
                  ("evaluated_station_count", "Evaluated stations"), ("status", "Status"), ("reason", "Evidence gap")),
                 result["combinations"])
        + (_table((("combination", "Combination"), ("analysis_element_id", "Analysis element ID"),
                   ("object_station_m", "Object station (m)"), ("element_station_m", "Element station (m)"),
                   ("nd_kn", "Nd (kN)"), ("m2_knm", "M2 (kN·m)"), ("m3_knm", "M3 (kN·m)"),
                   ("m2_design_knm", "M2 with e_min (kN·m)"), ("m3_design_knm", "M3 with e_min (kN·m)"),
                   ("utilization", "Section utilization"), ("status", "Status"), ("reason", "Evidence gap")),
                  result["rows"]) if result["rows"] else '')
        + ('<h3>Column section and reinforcement</h3>'
           + _table((("reinforcement_role", "ETABS reinforcement basis"), ("t2_mm", "Local 2 extent (mm)"),
                     ("t3_mm", "Local 3 extent (mm)"), ("bar_count", "Longitudinal bars"),
                     ("longitudinal_bar_diameter_mm", "Bar diameter (mm)"),
                     ("cover_to_tie_mm", "Cover to tie (mm)"), ("tie_diameter_mm", "Tie diameter (mm)"),
                     ("tie_spacing_mm", "Tie spacing (mm)"), ("tie_bars_parallel_2", "Tie bars parallel to local 2"),
                     ("tie_bars_parallel_3", "Tie bars parallel to local 3")), [section])
           + minimum_summary
           + '<p>Crosstie placement, anchorage and maximum unsupported leg spacing require verified detailing.</p>'
           if section else '')
        + candidate_summary
        + f'<p>Calculation receipt SHA-256 {_val(receipt_sha)}</p></section>'
    )


def _column_candidate_schedule_html(schedule: Mapping[str, Any]) -> str:
    return (
        '<section class="percheck" id="column-candidate-schedule"><h2>Selected column reinforcement candidates</h2>'
        f'<p>{_val(schedule["bound_column_count"])}/{_val(schedule["expected_column_count"])} columns bound in the same run. '
        'Algorithm-selected candidates; approval pending. As ≥ 0.01 Ac: TBDY 2018 §7.3.2.1. '
        'Ties and crossties: TBDY 2018 §7.3.4.1–7.3.4.2. '
        'The selected-cage results below are distinct from the recorded ETABS template PMM results. '
        'Magnified PMM uses the recorded reference assumptions; spectral corners are independent bounds, not simultaneous force vectors.</p>'
        + _table((("member_id", "ETABS Unique ID"), ("story", "Story"), ("section", "Section"),
                  ("label", "Selected candidate"), ("bar_count", "Bars"), ("diameter_mm", "Bar Ø (mm)"),
                  ("area_mm2", "Selected As (mm²)"), ("rho_percent", "As / Ac (%)"),
                  ("minimum_area_mm2", "Minimum As (mm²)"), ("cover_to_tie_mm", "Cover to tie (mm)"),
                  ("minimum_clear_spacing_mm", "Clear bar spacing (mm)"),
                  ("tie_diameter_mm", "Tie Ø (mm)"), ("confinement_spacing_mm", "Confinement pitch (mm)"),
                  ("midspan_spacing_mm", "Midspan pitch (mm)"),
                  ("legs_v2", "Legs V2"), ("legs_v3", "Legs V3"),
                  ("crossties_parallel_v2", "Crossties V2"), ("crossties_parallel_v3", "Crossties V3"),
                  ("crosstie_max_spacing_a_mm", "Tied-bar spacing a (mm)"),
                  ("all_tbdy_checks_met", "Recorded transverse criteria met"),
                  ("pmm_max_utilization", "Selected static PMM utilization"),
                  ("magnified_pmm_utilization", "Magnified reference PMM utilization"),
                  ("spectral_bound_utilization", "Spectral bound utilization"),
                  ("binding_status", "Same-run cage binding"), ("selection_status", "Selection status")), schedule["rows"])
        + '<p>Hooks, anchorage, splice locations and physical confinement lengths remain subject to detailing verification.</p></section>'
    )


def _column_gates_html(gates: Mapping[str, Any]) -> str:
    axial, reinforcement = gates["axial_gates"], gates.get("reinforcement_gate")
    summary = [{
        "chk005": axial["chk005_exceedance_count"], "chk004": axial["chk004_proven_exceedance_count"],
        "unassigned": axial["chk004_exceeds_reference_but_role_unassigned_count"],
        "basis": axial["seismic_applicability_basis"], "pairs": axial["evaluated_pair_count"],
        "status": gates["status"], "formal": gates["formal_compliance"]}]
    return (
        '<section class="percheck"><h2>Recorded ETABS reinforcement gates · CHK-004 / CHK-005 / CHK-117</h2>'
        '<p>These gates retain the original ETABS reinforcement basis. Engine-selected candidates are listed separately above.</p>'
        '<p>Same axial and PMM results as above, evaluated against TS 500 Eq. (7.7), TBDY 7.3.1.2 and TBDY 7.3.2.1. '
        'A locally proven FAIL is never folded into NOT_PROVEN; no PASS or READY is issued.</p>'
        + _table((("pairs", "Evaluated pairs"), ("chk005", "CHK-005 exceedances"),
                  ("chk004", "CHK-004 proven exceedances"), ("unassigned", "CHK-004 reference exceedances, role unassigned"),
                  ("basis", "Seismic role basis"), ("status", "Gate status"), ("formal", "Formal compliance")), summary)
        + (_table((("role", "Reinforcement role"), ("rho", "ρ = Ast/Ac"), ("rho_min", "ρ min"),
                   ("would_fail_if_selected", "Would fail if selected"), ("status", "Gate status")), [reinforcement])
           if reinforcement else '')
        + _table((("code", "Open gate"), ("status", "Status")), gates["open_gates"])
        + _table((("code", "Local finding"), ("status", "Status"), ("count", "Count")), gates["local_findings"])
        + '</section>')


def _recorded_capacity_shear_html(uid, member: Mapping[str, Any]) -> str:
    shear = member.get("column_transverse_and_shear") or {}
    parts = []
    dependency = shear.get("capacity_shear_dependency") or {}
    if dependency:
        parts.append(f'<p>Column {_val(uid)} · capacity shear · {_val(dependency.get("status"))} · '
                     f'{_val(", ".join(dependency.get("reason_codes") or ()))}</p>')
    for key, label in (("capacity_shear_ve", "model reinforcement"),
                       ("engineer_capacity_shear_ve", "reinforcement selection")):
        result = shear.get(key) or {}
        spectral = result.get("assigned_spectral")
        if spectral:
            parts.append(f'<h4>Column {_val(uid)} · assigned seismic capacity shear</h4>')
            parts.append(f'<p>{_val(spectral["status"])} · offset-based clear length '
                         f'{_val(spectral["clear_length_m"])} m · {_val(", ".join(spectral["reasons"]))}</p>')
            spectral_rows = []
            for axis in spectral["axes"].values():
                for item in axis["cases"]:
                    ends = item.get("end_moments", {})
                    cap = item.get("cap_control", {})
                    spectral_rows.append({**item, "mp_i": ends.get("I", {}).get("mp_upper_knm"),
                                          "mp_j": ends.get("J", {}).get("mp_upper_knm"),
                                          "cap_case": cap.get("combination"), "cap_kn": cap.get("abs_max_kn"),
                                          "bounded_control": cap.get("bounded_ve_kn"),
                                          "cap_nd": cap.get("minimum_nd_kn"), "cap_zero_u": cap.get("zero_concrete_utilization")})
            parts.append(_table((("axis","Local shear"), ("combination","Assigned combination"),
                ("mp_i","I-end Mp upper (kN·m)"), ("mp_j","J-end Mp upper (kN·m)"), ("vd_floor_kn","Analysis floor (kN)"),
                ("ve_upper_kn","Unreduced design check (kN)"), ("cap_case","Model capacity combination"),
                ("cap_kn","Model control (kN)"), ("bounded_control","D-bounded scenario (kN)"),
                ("cap_nd","Control minimum Nd (kN)"), ("cap_zero_u","Control Ve/Vsw"),
                ("minimum_nd_kn","Minimum compression (kN)"), ("concrete_basis","Concrete basis"),
                ("vr_used_kn","Vr used (kN)"), ("tbdy_eq7_7_limit_kn","Eq. (7.7) limit (kN)"),
                ("resistance_utilization","Ve/Vr"), ("status","Case status"), ("reason","Unresolved input")), spectral_rows))
        rows = []
        for axis, values in (result.get("axes") or {}).items():
            for case in values.get("cases") or ():
                cut = case.get("vd_governing_cut") or {}
                rows.append({**case, "axis": axis, "element": cut.get("analysis_element_id"),
                             "object_station_m": cut.get("object_station_m"), "element_station_m": cut.get("element_station_m"),
                             "signed_shear_kn": cut.get("signed_shear_kn"), "step_type": cut.get("step_type"),
                             "step_number": cut.get("step_number"),
                             "reasons": ", ".join(case.get("reason_codes") or ()) or None})
        if rows:
            parts.append(f'<h4>Column {_val(uid)} · capacity shear · {label}</h4>')
            parts.append(_table((
                ("axis", "Local axis"), ("combination", "Combination"), ("ve_unreduced_kn", "Unreduced capacity term (kN)"),
                ("vd_floor_kn", "Analysis shear floor Vd (kN)"), ("ve_scwb_scenario_kn", "Final Ve (kN)"),
                ("status", "Case status"), ("reasons", "Open reasons")), rows))
            if any("vd_floor_kn" in row for row in rows):
                cols = (("axis", "Local axis"), ("combination", "Combination"), ("element", "Governing analysis element"),
                        ("object_station_m", "ObjSta (m)"), ("element_station_m", "ElmSta (m)"),
                        ("step_type", "Step type"), ("step_number", "Step number"), ("signed_shear_kn", "Signed shear (kN)"),
                        ("vd_expected_cut_count", "Expected cuts"), ("vd_observed_cut_count", "Observed cuts"))
                if any(row.get("alpha_demand_revision_sha256") for row in rows):
                    cols += (("alpha_demand_revision_sha256", "Alpha demand revision"),)
                parts.append(_table(cols, rows))
        elif result.get("execution_status") == "NOT_RUN":
            parts.append(f'<p>Column {_val(uid)} · capacity shear · {label} · '
                         f'{_val(result["status"])}</p>')
    return "".join(parts)


def _recorded_joint_calculations_html(r10: Mapping[str, Any]) -> str:
    """Display recorded member/end/axis results, including all-column captures."""
    members = r10.get("per_member")
    member_rows = (list(members.items()) if isinstance(members, Mapping) and members
                   else [(r10.get("member_id"), r10)])
    parts = ['<h3>Recorded joint calculation details</h3>'
             '<p>Values below belong to the saved calculation. A dash means the field was not recorded; '
             'missing legacy results and physical-axis mappings are not reconstructed by the report.</p>']
    for uid, member in member_rows:
        if not isinstance(member, Mapping):
            continue
        parts.append(_recorded_capacity_shear_html(uid, member))
        ends = member.get("member_joint_ends") or ()
        selection = (member.get("engineer_column_selection") or {}).get("selected") or {}
        if not ends:
            parts.append(f'<p>Column {_val(uid)}: joint calculation details were not recorded.</p>')
        for end in ends:
            parts.append(
                '<article class="calculation-trace">'
                f'<h4>Column {_val(end.get("member_id", uid))} · joint {_val(end.get("point_id"))} '
                f'· end {_val(end.get("end"))}</h4>'
                f'<p>Story {_val(end.get("story"))} · Section {_val(end.get("section_name"))} '
                f'· Selected candidate {_val(selection.get("label"))} '
                f'· AxisAngle {_val(member.get("local_axis_angle_deg"))} deg '
                f'· Enclosure {_val(end.get("enclosure_scenario"))} '
                f'· Status {_val(end.get("status"))} · Reason {_val(end.get("reason"))}</p>')
            axes = end.get("axes") or ()
            if not axes:
                parts.append('<p>Joint axis calculations were not recorded.</p></article>')
                continue
            geometry, identities, shears, ties, face_terms, shear_cases = [], [], [], [], [], []
            for axis in axes:
                key = axis.get("axis")
                calculation = axis.get("calculation") or {}
                shear = axis.get("joint_shear_ve") or {}
                tie = axis.get("joint_transverse_7_5_2_3") or {}
                geometry.append({**calculation, "axis": key, "axis_status": axis.get("status")})
                identities.append({
                    "axis": key,
                    "target_axis": tie.get("target_axis", shear.get("target_axis")),
                    "global_direction": tie.get("global_direction", shear.get("global_direction")),
                    "lower_column_id": tie.get("lower_column_id"), "lower_axis": tie.get("lower_axis"),
                    "axis_mapping_status": tie.get("axis_mapping_status"),
                })
                shears.append({**shear, "axis": key,
                               "status": shear.get("status", "NOT_RECORDED")})
                ties.append({**tie, "axis": key,
                             "record_status": tie.get("status", "RECORDED" if tie else "NOT_RECORDED")})
                for face, term in (shear.get("faces") or {}).items():
                    face_terms.append({**term, "axis": key, "face": face})
                for case in shear.get("column_shear_cases") or ():
                    shear_cases.append({**case, "axis": key})
            parts.append(_table((
                ("axis", "Target local axis"), ("target_axis", "Recorded target axis"),
                ("global_direction", "Global direction [X, Y, Z]"),
                ("lower_column_id", "Lower column"), ("lower_axis", "Lower local axis"),
                ("axis_mapping_status", "Physical-axis mapping")), identities))
            parts.append(_table((
                ("axis", "Axis"), ("b_mm", "b (mm)"), ("h_mm", "h (mm)"), ("bj_mm", "bj (mm)"),
                ("fck_mpa", "fck (MPa)"), ("centered_sections_assumed", "Centered sections assumed"),
                ("physical_geometry_proven", "Physical geometry proven"),
                ("axis_status", "Geometry status")), geometry))
            parts.append('<h5>Joint shear · TBDY 7.5.2.1–7.5.2.2</h5>' + _table((
                ("axis", "Axis"), ("sway_a_tension_kn", "Sway A beam tension (kN)"),
                ("sway_b_tension_kn", "Sway B beam tension (kN)"),
                ("v_kol_used_kn", "Column shear deduction (kN)"),
                ("sway_a_ve_kn", "Sway A Ve (kN)"), ("sway_b_ve_kn", "Sway B Ve (kN)")), shears))
            parts.append(_table((
                ("axis", "Axis"), ("v_kol_basis", "Deduction basis"),
                ("v_kol_applicability", "Deduction applicability and unresolved conditions")), shears))
            parts.append(_table((
                ("axis", "Axis"), ("governing_ve_kn", "Governing joint Ve (kN)"),
                ("geometric_limit_kn", "Joint limit (kN)"), ("utilization", "Utilization"),
                ("within_geometric_limit", "Within recorded limit"), ("status", "Shear status"),
                ("reason", "Reason"), ("formal_compliance", "Formal compliance")), shears))
            parts.append(_table((
                ("axis", "Axis"), ("upper_column_ids", "Upper columns"),
                ("lower_column_ids", "Lower columns"),
                ("expected_seismic_combinations", "Expected seismic combinations"),
                ("missing_column_shear_combinations", "Unresolved combinations"),
                ("column_shear_scope_complete", "Deduction scope complete"),
                ("column_topology_issues", "Topology issues")), shears))
            if face_terms:
                parts.append(_table((
                    ("axis", "Axis"), ("face", "Column face"), ("frame_id", "Beam"),
                    ("native_end", "Beam end"), ("present", "Beam present"),
                    ("fyk_mpa", "fyk (MPa)")), face_terms))
                parts.append(_table((
                    ("axis", "Axis"), ("face", "Column face"),
                    ("as_top_mm2", "Selected top As (mm²)"), ("as_bot_mm2", "Selected bottom As (mm²)"),
                    ("t_top_kn", "Top tension (kN)"), ("t_bot_kn", "Bottom tension (kN)")), face_terms))
            if shear_cases:
                parts.append(_table((
                    ("axis", "Axis"), ("combination", "Combination"),
                    ("upper_shear_kn", "Upper shear (kN)"), ("lower_shear_kn", "Lower shear (kN)"),
                    ("deduction_kn", "Deduction (kN)"), ("status", "Case status"),
                    ("missing_column_ids", "Columns without a bound cut")), shear_cases))
            parts.append('<h5>Joint transverse reinforcement · TBDY 7.5.2.3</h5>' + _table((
                ("axis", "Axis"), ("lower_required_ash_mm2", "Lower required Ash (mm²)"),
                ("lower_spacing_mm", "Lower pitch (mm)"),
                ("fraction_of_lower_required_density", "Required fraction of lower Ash/s"),
                ("required_ash_per_s_mm2_per_mm", "Required joint Ash/s (mm²/mm)"),
                ("axial_branch", "Axial branch"), ("record_status", "Record status"),
                ("reason", "Reason")), ties))
            parts.append(_table((
                ("axis", "Axis"), ("required_ash_at_joint_spacing_mm2", "Required joint Ash (mm²)"),
                ("proposed_ash_mm2", "Selected joint Ash (mm²)"),
                ("required_to_proposed_ratio", "Required / selected Ash"),
                ("all_references_met", "All recorded references met")), ties))
            parts.append(_table((
                ("axis", "Axis"), ("tie_diameter_mm", "Tie Ø (mm)"),
                ("joint_spacing_mm", "Selected pitch (mm)"), ("spacing_limit_mm", "Code pitch cap (mm)"),
                ("max_whole_spacing_for_selected_tie_mm", "Maximum whole-mm pitch for selected tie (mm)"),
                ("spacing_reference_met", "Spacing reference met"),
                ("diameter_reference_met", "Diameter reference met")), ties))
            parts.append('</article>')
    return ''.join(parts)


def _column_r10_html(r10: Mapping[str, Any]) -> str:
    enclosure = ", ".join(f"{k}:{v}" for k, v in (r10.get("enclosure_counts") or {}).items()) or None
    summary = [{
        "member_id": r10.get("member_id"),
        "angle": r10.get("local_axis_angle_deg"),
        "joint_ends": r10.get("joint_end_count"),
        "enclosure": enclosure,
        "narrow": r10.get("narrow_beam_joint_count"),
        "scwb_joints": len(r10.get("scwb_joints") or ()),
        "formal": r10.get("formal_compliance"),
    }]
    end_rows = []
    for end in r10.get("member_joint_ends") or ():
        v_lims = ", ".join(
            f"{a['axis']}:{a['calculation']['geometric_limit_kn']:.2f} kN"
            for a in end.get("axes") or ()
            if isinstance(a.get("calculation"), Mapping) and a["calculation"].get("geometric_limit_kn") is not None
        ) or None
        end_rows.append({
            "end": end.get("end"), "point_id": end.get("point_id"),
            "enclosure_scenario": end.get("enclosure_scenario"),
            "missing_faces": ", ".join(end.get("missing_faces") or ()) or None,
            "narrow_faces": ", ".join(end.get("narrow_faces") or ()) or None,
            "limits": v_lims, "status": end.get("status"),
        })
    has_eng_scwb = any(isinstance(j.get("engineer_selected_scwb"), Mapping) for j in r10.get("scwb_joints") or ())
    scwb_rows = []
    axial_ends = {}
    interval_checks = {}
    for j in r10.get("scwb_joints") or ():
        eng_s = j.get("engineer_selected_scwb") if isinstance(j.get("engineer_selected_scwb"), Mapping) else {}
        exception = j.get("low_axial_exception") or {}
        checked = j.get("seismic_axial_interval_check")
        if checked:
            identity = (j["joint_id"], j["direction"])
            interval_checks[identity] = {**checked, "joint": identity[0], "direction": identity[1],
                                         "reasons": ", ".join(checked.get("reasons") or ()) or None}
        for end in exception.get("column_ends", ()):
            axial_ends[j.get("joint_id"), end["member_id"]] = {
                "joint": j.get("joint_id"), "member": end["member_id"], "side": end["physical_side"],
                "end": end["end"], "station": end["configured_cut"][1], "seismic_case": end["governing_seismic_combination"],
                "seismic": end["max_seismic_nd_kn"],
                "case": end["governing_combination"], "nd": end["max_nd_kn"], "limit": end["limit_kn"],
                "decision": exception.get("status"),
            }
        scwb_rows.append({
            "joint_id": j.get("joint_id"), "target_end": j.get("target_end"), "direction": j.get("direction"),
            "column_ids": ", ".join(j.get("column_ids") or ()),
            "beam_ids": ", ".join(j.get("beam_ids") or ()) or None,
            "sampled_min_mrc": j.get("sampled_minimum_column_sum_knm"),
            "sampled_min_mrb": j.get("sampled_minimum_beam_sum_knm"),
            "min_scwb_ratio": j.get("sampled_minimum_normalized_ratio"),
            "eng_min_mrb": eng_s.get("sampled_minimum_beam_sum_knm"),
            "eng_scwb_ratio": eng_s.get("sampled_minimum_normalized_ratio"),
            "low_axial": exception.get("status"),
            "status": j.get("status"),
        })
    eng_col = r10.get("engineer_column_selection")
    eng_col_rows = []
    if isinstance(eng_col, Mapping):
        sel = eng_col.get("selected") or {}
        cands = eng_col.get("candidates_by_diameter") or {}
        for d_key, cand in cands.items():
            if not isinstance(cand, Mapping):
                continue
            tr = cand.get("selected_transverse") or {}
            eng_col_rows.append({
                "role": "SELECTED" if sel.get("diameter_mm") == cand.get("diameter_mm") and cand.get("eligible") else "CANDIDATE",
                "diam": f"Φ{d_key}",
                "cage": cand.get("label") or cand.get("pmm_error"),
                "rho": round(cand["rho_percent"], 2) if cand.get("rho_percent") is not None else None,
                "pmm": f"OK ({cand['pmm_max_utilization']:.3f})" if cand.get("pmm_satisfied") and cand.get("pmm_max_utilization") is not None else (
                    f"FAIL ({cand['pmm_max_utilization']:.3f})" if cand.get("pmm_max_utilization") is not None else cand.get("pmm_error")
                ),
                "stirrups": (f"{tr.get('confinement_label')} / {tr.get('midspan_label')}" if tr else None),
                "legs": (f"{tr.get('legs_v2')}/{tr.get('legs_v3')}" if tr else None),
                "alerts": ", ".join(tr.get("alerts") or ()) or ("OK" if cand.get("eligible") else "BLOCKED"),
            })
    trans = r10.get("column_transverse_and_shear")
    trans_rows = []
    if isinstance(trans, Mapping):
        conf = trans.get("confinement") or {}
        for axis in ("V2", "V3"):
            item = conf.get(axis)
            if isinstance(item, Mapping):
                trans_rows.append({
                    "axis": axis, "asw_mm2": item.get("asw_mm2"),
                    "provided_ash_mm2": item.get("ash_mm2"),
                    "req_ratio": item.get("eq71_a_mm2"),
                    "req_floor": item.get("eq71_b_mm2"),
                    "s_bound": item.get("high_axial_spacing_bound_mm"),
                    "max_util": trans.get("max_v2_ts500_utilization") if axis == "V2" else trans.get("max_v3_ts500_utilization"),
                    "status": trans.get("status"),
                })
    scwb_cols: tuple[tuple[str, str], ...] = (
        ("joint_id", "Joint"), ("target_end", "End"), ("direction", "Dir"),
        ("column_ids", "Columns"), ("beam_ids", "Beams"),
        ("sampled_min_mrc", "Min sum Mrc (kN·m)"), ("sampled_min_mrb", "Min sum Mrb (kN·m)"),
        ("min_scwb_ratio", "Min SCWB ratio"),
    )
    if has_eng_scwb:
        scwb_cols = scwb_cols + (
            ("eng_min_mrb", "Eng. min sum Mrb (kN·m)"),
            ("eng_scwb_ratio", "Eng. SCWB ratio"),
        )
    if any(row["low_axial"] for row in scwb_rows):
        scwb_cols += (("low_axial", "7.3.5.3(a) low-axial exception"),)
    scwb_cols = scwb_cols + (("status", "SCWB status"),)
    lengths = r10.get("physical_clear_lengths") or {}
    length_rows = []
    for row in (lengths.get("per_member") or {}).values():
        faces = row.get("faces") or {}
        i_face, j_face = faces.get("I") or {}, faces.get("J") or {}
        mesh = row.get("wall_mesh") or {}
        joints = mesh.get("joint_ids") or {}
        walls = mesh.get("walls") or i_face.get("walls_below") or []
        length_rows.append({**row, "i_point": i_face.get("joint_id") or joints.get("I"),
                            "j_point": j_face.get("joint_id") or joints.get("J"),
                            "i_top": i_face.get("top_z_m"), "j_soffit": j_face.get("soffit_z_m"),
                            "wall_ids": ", ".join(wall["wall_id"] for wall in walls),
                            "wall_segments": (f'{mesh["segments_with_common_shell_edge"]}/{mesh["element_count"]}'
                                              if mesh else None)})
    return (
        '<section class="percheck"><h2>Column R10 · Joints, SCWB and shear/confinement</h2>'
        '<p>Recorded joint, SCWB and transverse results from the saved pipeline run. '
        'Selected reinforcement and capacity references are shown where recorded; '
        'formal compliance stays NOT_PROVEN.</p>'
        + _table((("member_id", "Target column"), ("angle", "AxisAngle (deg)"), ("joint_ends", "Column ends checked"),
                  ("enclosure", "Enclosure counts"), ("narrow", "Narrow-beam ends"),
                  ("scwb_joints", "SCWB joint checks"), ("formal", "Formal compliance")), summary)
        + ('<h3>ETABS model support faces and column clear length</h3>' +
           _table((("member_id", "Column"), ("i_point", "Joint I"), ("i_top", "Lower support top Z (m)"),
                   ("j_point", "Joint J"), ("j_soffit", "Upper support soffit Z (m)"),
                   ("physical_length_m", "Physical clear length (m)"), ("offset_length_m", "Native cut span (m)"),
                   ("wall_ids", "Wall objects"), ("wall_segments", "Segments sharing shell edges"),
                   ("status", "Geometry status"), ("reason", "Open reason")), length_rows)
           if length_rows else '')
        + (f'<p>Support face source: {_val(lengths["source_error"])}</p>' if lengths.get("source_error") else '')
        + (_table((("end", "End"), ("point_id", "Point"), ("enclosure_scenario", "Enclosure"),
                   ("missing_faces", "Missing faces"), ("narrow_faces", "Narrow faces"),
                   ("limits", "Centered 7.5 limits"), ("status", "Status")), end_rows) if end_rows else '')
        + (_table(scwb_cols, scwb_rows) if scwb_rows else '')
        + ('<h3>Axial force at the connected column ends · TBDY 7.3.5.3(a)</h3>' +
           _table((("joint", "Joint"), ("member", "Column"), ("side", "Side"), ("end", "End"),
                   ("station", "Object station (m)"), ("seismic_case", "Governing seismic combination"),
                   ("seismic", "Max seismic Nd (kN)"), ("case", "Governing over all assignments"), ("nd", "Max assigned Nd (kN)"),
                   ("limit", "0.10 Ac fck (kN)"), ("decision", "Joint decision")), list(axial_ends.values()))
           if axial_ends else '')
        + ('<h3>Strong-column check over assigned seismic axial-force intervals · TBDY 7.3.5.2</h3>'
           '<p>Selected column cages and selected beam end capacities at N = 0. Both sway signs use the full '
           'axial-force interval at each connected column end. A ratio lower bound above 1 satisfies this reference.</p>'
           + _table((("joint", "Joint"), ("direction", "Direction"), ("governing_combination", "Governing combination"),
                     ("governing_sway", "Sway sign"), ("column_sum_lower_knm", "Lower ΣMr column (kN·m)"),
                     ("required_sum_upper_knm", "Upper 1.2 ΣMr beam (kN·m)"), ("minimum_ratio_lower", "Ratio lower bound"),
                     ("evaluated_checks", "Evaluated"), ("expected_checks", "Expected"), ("status", "Result"),
                     ("reasons", "Open reasons")), list(interval_checks.values())) if interval_checks else '')
        + (_table((("role", "Choice"), ("diam", "Φ (mm)"), ("cage", "Bar grid"), ("rho", "Rho (%)"),
                   ("pmm", "PMM (max util)"), ("stirrups", "Stirrups (conf/span)"),
                   ("legs", "Legs V2/V3"), ("alerts", "TBDY/TS500 checks")), eng_col_rows)
           if eng_col_rows else '')
        + (_table((("axis", "Axis"), ("asw_mm2", "Asw (mm²)"), ("provided_ash_mm2", "Provided Ash (mm²)"),
                   ("req_ratio", "7.3.4.1(a) Ash (mm²)"), ("req_floor", "7.3.4.1(b) Ash (mm²)"),
                   ("s_bound", "Max s bound (mm)"), ("max_util", "Max TS500 Vd/Vr"), ("status", "Status")), trans_rows) if trans_rows else '')
        + _recorded_joint_calculations_html(r10)
        + '<h3>Recorded stage open-basis codes</h3><ul>'
        + ''.join(f'<li>{_val(item)}</li>' for item in r10.get("open_basis") or ()) + '</ul>'
        + '</section>'
    )


def _beam_r10_html(beam_r10: Mapping[str, Any]) -> str:
    rows = []
    eng_rows = []
    for beam in beam_r10.get("beams") or ():
        st = beam.get("engineer_stirrups") or {}
        st_conf = (st.get("confinement") or {}).get("label")
        st_span = (st.get("span") or {}).get("label")
        st_label = f"{st_conf} / {st_span}" if st_conf and st_span else None
        st_alerts = ", ".join(st.get("alerts") or ()) or None
        eng_ve_eq = (beam.get("engineer_shear_ve") or {}).get("earthquake_capacity_shear_term_kn")
        for end_key in ("I", "J"):
            end = (beam.get("ends") or {}).get(end_key)
            if not isinstance(end, Mapping):
                continue
            cand = (end.get("candidates") or {}).get(str(end.get("default_diameter_mm", 20))) or {}
            cap = cand.get("capacity") or {}
            rows.append({
                "beam_id": beam.get("member_id"),
                "label": beam.get("label"),
                "section": beam.get("section_name"),
                "end": end_key,
                "top_label": cand.get("top_label"),
                "bottom_label": cand.get("bottom_label"),
                "layout": cand.get("layout_mode"),
                "pos_m3": cap.get("positive_m3_knm"),
                "neg_m3": cap.get("negative_m3_knm"),
                "ve_eq_kn": (beam.get("shear_ve") or {}).get("earthquake_capacity_shear_term_kn"),
                "status": end.get("status"),
            })
            eng = end.get("engineer_selection")
            if isinstance(eng, Mapping):
                e_cap = eng.get("capacity") or {}
                t_req = eng.get("effective_target_top_mm2")
                b_req = eng.get("effective_target_bottom_mm2")
                eng_rows.append({
                    "beam_id": beam.get("member_id"),
                    "label": beam.get("label"),
                    "station": end_key,
                    "top": eng.get("top_label"),
                    "top_area": (f"{eng['area_top_mm2']:.0f} / {t_req:.0f}" if eng.get("area_top_mm2") is not None and t_req is not None else None),
                    "bottom": eng.get("bottom_label"),
                    "bot_area": (f"{eng['area_bottom_mm2']:.0f} / {b_req:.0f}" if eng.get("area_bottom_mm2") is not None and b_req is not None else None),
                    "stirrups": st_label,
                    "mr": (f"{e_cap['positive_m3_knm']:.1f} / {e_cap['negative_m3_knm']:.1f}" if e_cap.get("positive_m3_knm") is not None and e_cap.get("negative_m3_knm") is not None else None),
                    "ve_eq_kn": eng_ve_eq,
                    "alerts": st_alerts or eng.get("selection_status"),
                })
        eng_mid = beam.get("engineer_midspan")
        if isinstance(eng_mid, Mapping):
            m_cap = eng_mid.get("capacity") or {}
            t_req = eng_mid.get("effective_target_top_mm2")
            b_req = eng_mid.get("effective_target_bottom_mm2")
            eng_rows.append({
                "beam_id": beam.get("member_id"),
                "label": beam.get("label"),
                "station": "MID",
                "top": eng_mid.get("top_label"),
                "top_area": (f"{eng_mid['area_top_mm2']:.0f} / {t_req:.0f}" if eng_mid.get("area_top_mm2") is not None and t_req is not None else None),
                "bottom": eng_mid.get("bottom_label"),
                "bot_area": (f"{eng_mid['area_bottom_mm2']:.0f} / {b_req:.0f}" if eng_mid.get("area_bottom_mm2") is not None and b_req is not None else None),
                "stirrups": st_label,
                "mr": (f"{m_cap['positive_m3_knm']:.1f} / {m_cap['negative_m3_knm']:.1f}" if m_cap.get("positive_m3_knm") is not None and m_cap.get("negative_m3_knm") is not None else None),
                "ve_eq_kn": eng_ve_eq,
                "alerts": st_alerts or eng_mid.get("selection_status"),
            })
    return (
        '<section class="percheck"><h2>Beam R10 · Required areas, CHK-132 cages and N=0 signed M3</h2>'
        f'<p>Status: {_val(beam_r10.get("status"))} · Beams evaluated: {_val(beam_r10.get("calculated_beam_count"))}/{_val(beam_r10.get("beam_count"))} '
        '· Candidate scenarios only; formal compliance remains NOT_PROVEN.</p>'
        + (_table((("beam_id", "Beam"), ("label", "Label"), ("station", "Zone"),
                   ("top", "Top (cont + ilave)"), ("top_area", "Top As prov/req (mm²)"),
                   ("bottom", "Bottom (cont + ilave)"), ("bot_area", "Bot As prov/req (mm²)"),
                   ("stirrups", "Stirrups (conf/span)"), ("mr", "+Mr / -Mr (kN·m)"),
                   ("ve_eq_kn", "Eng Eq Ve (kN)"), ("alerts", "Alerts / Status")), eng_rows)
           if eng_rows else '')
        + (_table((("beam_id", "Beam"), ("label", "Label"), ("section", "Section"), ("end", "End"),
                   ("top_label", "Top Φ20"), ("bottom_label", "Bottom Φ20"), ("layout", "CHK-132 layout"),
                   ("pos_m3", "+Mr (kN·m)"), ("neg_m3", "-Mr (kN·m)"), ("ve_eq_kn", "Eq Ve term (kN)"),
                   ("status", "Status")), rows) if rows else '<p>No bound beam design ends in capture.</p>')
        + '</section>'
    )


def _transition_design_html(trace: Mapping[str, Any]) -> str:
    case_rows = [{"case":case,"count":len(names),"assigned":", ".join(names)} for case,names in trace["case_roles"].items()]
    pairs = [{"from":r["from_combination"],"to":r["to_combination"],"cases":r["isolated_cases"],
              "matched":r["matched"],"expected":r["expected"]} for r in trace["signed_design_increments"]]
    directions = []
    for row in trace["scale"]:
        for idx,level in enumerate(("A","D")):
            current=row.get(level,{})
            directions.append({"axis":row["axis"],"mesh":level,"equivalent":row["equivalent_case"],"rs":row["spectrum_case"],
                               "vte":row["model_reference_shear_kn"][idx],"sf":row["scale_m_s2"],
                               "vrs":current.get("as_applied_spectrum_kn"),"status":row["qualification"]})
    soil_curves, edge = [], []
    for model in trace["models"]:
        for case,group in model["soffit"].items():
            for pos in group["stations"]:
                soil_curves.append({"pitch":model["pitch_m"],"case":case,**pos})
        live=model["native_interface"]
        if live:
            for case,owners in live["edge_cases"].items():
                for owner,action in owners.items():
                    edge.append({"pitch":model["pitch_m"],"case":case,"owner":owner,**action["global_at_origin"]})
    shared=(("pitch","Vertical pitch (m)"),("case","Case"))
    html=('<section class="percheck"><h2>Assigned C104 design demands and W22/W23 transfer</h2><p>'
          + _val(trace["within_budget"]) + ' of ' + _val(trace["expected"])
          + ' native component comparisons meet the fixed mesh budget. ' + _val(trace["decision"]) + '.</p>'
          + _table((("case","Case"),("count","Assigned combinations"),("assigned","Combination names")),case_rows)
          + '<h3>Directional modal scaling</h3><p>The ETABS case scale is in m/s². The native design rows carry that scale once.</p>'
          + _table((("mesh","Mesh"),("axis","Direction"),("equivalent","Reference case"),("vte","Global reference (kN)"),
                    ("rs","Spectrum case"),("sf","Case scale (m/s²)"),("vrs","As-applied shear (kN)"),("status","Project scale status")),directions)
          + '<h3>Signed increments isolated in assigned combinations</h3>'
          + _table((("from","From"),("to","To"),("cases","Signed case factors"),("matched","Both meshes matched"),("expected","Expected")),pairs)
          + '<h3>C104 frame at four common faces</h3><p>Frame P, V2 and V3 are in kN. T, M2 and M3 are in kN·m. Each spectral extremum retains its native step.</p>'
          + _table((("face","Face"),("case","Assigned combination"),("step","Step"),("component","Component"),("a","Mesh A"),
                    ("d","Mesh D"),("difference","D − A"),("limit","Budget"),("within_budget","Within budget")),trace["assigned_comparison"])
          + '<h3>W22 lower edge at the transition</h3>'
          + _table((*shared,("x_m","Global x (m)"),("cumulative_fz_kn","Cumulative Fz (kN)"),
                    ("cumulative_x_fz_knm","Cumulative (x − xO) Fz (kN·m)")),soil_curves))
    if edge:
        html += ('<h3>Measured point actions along the W22/W23 vertical edge</h3>'
                 + _table((*shared,("owner","Area object"),("FX","Fx (kN)"),("FY","Fy (kN)"),("FZ","Fz (kN)"),
                           ("MX","Mx (kN·m)"),("MY","My (kN·m)"),("MZ","Mz (kN·m)")),edge))
    scales=[]
    checks=[]
    for row in trace["scale"]:
        for name in ("A","D"):
            observed=row.get(name) or {}
            for cut,measurement in (("Whole model",observed),("Story cut at +0.00 m in the same solution",observed.get("same_solution_story_cut_at_0m") or {})):
                for choice in measurement.get("conditional_on_this_cut",[]):
                    scales.append({"mesh":name,"axis":row["axis"],"cut":cut,"eq":measurement["reference_kn"],
                                   "rs":measurement["as_applied_spectrum_kn"],**choice})
    for model in trace["models"]:
        data=model["native_interface"]
        balance=data["whole_wall_balance"] if data else model["retained_w22"]["whole_wall_balance"]
        for row in balance["cases"]:
            checks.append({"pitch":model["pitch_m"],"case":row["case"],"owner":row["owner"],"balanced":row["balanced"],
                           "force":max(abs(v) for v in row["residual"][:3]),"moment":max(abs(v) for v in row["residual"][3:])})
    if scales:
        html+=('<h3>Directional scale by load and cut</h3><p>The factors below multiply the as-applied response under each stated hypothesis. '
               'The story cut uses the full model mass source. An adopted upper-building analysis requires its own mass and boundary qualification.</p>'
               +_table((("mesh","Mesh"),("axis","Axis"),("cut","Physical boundary"),("eq","Static reference (kN)"),
                        ("rs","As-applied modal (kN)"),("gamma","Assumed gamma"),("additional_factor_on_observed","Additional factor")),scales))
    html+=('<h3>Complete wall free bodies</h3>'
           +_table((*shared,("owner","Physical wall"),("force","Max absolute force residual (kN)"),
                    ("moment","Max absolute moment residual (kN·m)"),("balanced","Within fixed budget")),checks))
    crossed=trace.get("crossed_meshes")
    if crossed:
        columns=(("face","Physical face"),("case","Case or combination"),("component","Component"),
                 ("a","A"),("b","B"),("c","C"),("d","D"),("b_minus_a_vertical","Vertical B − A"),
                 ("c_minus_a_horizontal","Horizontal C − A"),("interaction","Interaction D − B − C + A"))
        html+=('<details><summary>Four-mesh signed effects on assigned frame forces and moments</summary>'
               +_table((("step","Native step"),*columns),crossed["assigned_frame_components"])+'</details>'
               +'<details><summary>Four-mesh signed effects on coupled section resultants</summary>'
               +_table(columns,crossed["signed_coupled_components"])+'</details>')
    for name,model in trace.get("d_refinement",{}).get("models",{}).items():
        cols=(("face","Face"),("case","Case"),("component","Component"),("a","D reference"),("d","Refined"),
              ("previous_increment","Previous increment"),("difference","New increment"),("limit","Budget"),("within_budget","Within budget"))
        frame=model["assigned_frame_components"];sections=model["signed_sections"]
        bodies=model["whole_wall_balance"]["cases"]
        html+=(f'<h3>{escape(name)} relative to D</h3><p>Assigned frame components within budget: '
               f'{model["assigned_within_budget"]}/{len(frame)}. Signed section components within budget: '
               f'{model["section_within_budget"]}/{len(sections)}. Balanced W22, W23 and joint enclosures: '
               f'{sum(b["balanced"] for b in bodies)}/{len(bodies)}.</p>'
               +'<details><summary>Assigned frame components at matched faces</summary>'+_table((("step","ETABS step"),*cols),frame)+'</details>'
               +'<details><summary>Signed section resultants at matched faces</summary>'+_table(cols,sections)+'</details>')
    return html+'</section>'


def _coupled_transition_html(result: Mapping[str, Any]) -> str:
    components = (("N", "N (kN)"), ("V2", "V2 (kN)"), ("V3", "V3 (kN)"),
                  ("T", "T (kN·m)"), ("M2", "M2 (kN·m)"), ("M3", "M3 (kN·m)"))
    rows, balance = [], []
    for model in result["models"]:
        for case, record in model["cases"].items():
            identity = {"mesh": model["pitch_m"], "case": case}
            for cut, actions in record["cuts"].items():
                rows.append({**identity, "cut": cut, **actions})
            for field in ("lateral_and_soffit_transfer", "applied_body_load", "signed_residual"):
                balance.append({**identity, "term": field, "status": record["balance_status"], **record[field]})
    keys = (("mesh", "Vertical mesh pitch (m)"), ("case", "Signed static case"))
    trace = result.get("design_trace")
    return ('<section class="percheck"><h2>R08 · Coupled wall transition</h2>'
            + '<p>Column ' + _val(result["member_id"]) + '. Common global origin (m) '
            + _val(result["origin_global_m"]) + '. Bracketing elevations (m) '
            + _val(result["bracketing_cuts_m"]) + '. ' + _val(result["axes"]) + '</p>'
            + _table((*keys, ("cut", "Cut side"), *components), rows)
            + '<h3>Thin-body equilibrium</h3>'
            + _table((*keys, ("term", "Boundary or load"), *components, ("status", "Balance")), balance)
            + '<h3>Component convergence</h3>'
            + _table((("case", "Case"), ("face", "Cut side"), ("component", "Component"),
                      ("coarse", "50 mm"), ("fine", "25 mm"), ("delta", "Signed difference"),
                      ("tolerance", "Tolerance"), ("within_tolerance", "Within budget")), result["convergence"])
            + '<p>' + _val(result["second_order_status"]) + '. ' + _val(result["reinforcement_status"])
            + '.</p></section>' + (_transition_design_html(trace) if trace else ''))


def _column_slenderness_html(evidence: Mapping[str, Any], local: Mapping[str, Any] | None = None) -> str:
    scenario_rows = []
    if isinstance(local, Mapping):
        stiff = local.get("stiffness_and_euler") or {}
        for row in local.get("combination_scenarios") or ():
            for axis in ("M2", "M3"):
                ax = (row.get("axes") or {}).get(axis) or {}
                if ax.get("adopted_magnification") is not None:
                    continue  # The adopted calculation is displayed with its actual K/Rm below.
                slen_ns = ax.get("slenderness_sway_prevented_k1") or {}
                mag_ns = ax.get("magnification_sway_prevented_k1") or {}
                scenario_rows.append({
                    "combination": row.get("combination"),
                    "axis": axis,
                    "nd_kn": row.get("governing_nd_kn"),
                    "nk_kn": (stiff.get(axis) or {}).get("preferred_nk_kn"),
                    "end_ratio": ax.get("signed_end_moment_ratio"),
                    "lk_over_i": slen_ns.get("lk_over_i"),
                    "limit": slen_ns.get("neglect_limit"),
                    "beta_ref": mag_ns.get("beta"),
                    "status": slen_ns.get("status"),
                })
    stations = ", ".join(str(station) for station in evidence["observed_object_stations_m"]) or None
    inputs = "".join(f"<li>{_val(item)}</li>" for item in evidence["unverified_inputs"])
    span = (f'<p>Slenderness length {_val(local.get("candidate_span_mm"))} mm · '
            f'{_val(local.get("span_basis"))}</p>' if local else '')
    return (
        '<section class="percheck"><h2>4.5 · Slenderness and moment magnification</h2>'
        f'<p>ETABS Unique ID {_val(evidence["member_id"])} · {_val(evidence["story"])} · '
        f'{_val(evidence["section"])} · {_val(evidence["status"])}</p>'
        + span
        + _table((("frame_length_m", "Frame length I–J (m)"), ("i_joint_id", "Joint I"),
                  ("j_joint_id", "Joint J"), ("stations", "Observed object stations (m)"),
                  ("analysis_order", "Analysis order"), ("global_pdelta_status", "R08 story precheck")),
                 [{**evidence, "stations": stations}])
        + (_table((("combination", "Static combination"), ("axis", "Axis"), ("nd_kn", "Nd (kN)"),
                   ("nk_kn", "Nk ref k=1 (kN)"), ("end_ratio", "M1/M2"),
                   ("lk_over_i", "lk/i"), ("limit", "TS500 limit"),
                   ("beta_ref", "Beta ref (no-sway)"), ("status", "Reference status")),
                  scenario_rows) if scenario_rows else '')
        + '<h3>Inputs requiring verification</h3><ul>' + inputs + '</ul></section>'
    )


def _adopted_second_order_html(local: Mapping[str, Any]) -> str:
    """Project recorded adopted inputs and results; never rerun a calculation."""
    members = (local.get("per_member") or {"single": local}).values()
    basis_rows, factor_rows, balance_rows, pair_rows, pair_basis_rows = [], [], [], [], []
    refined_rows, refined_levels, mesh_changes = [], [], []
    deformation_rows, method_rows = [], []
    revised_factors, full_span_rows = [], []
    story_force_rows, story_stiffness_rows, story_balance_rows = [], [], []
    idealization_rows, idealization_cases, idealization_cuts = [], [], []
    for member in members:
        basis = member.get("adopted_second_order_basis") or {}
        if not basis:
            continue
        member_basis = basis.get("member") or {}
        stiffness = member.get("stiffness_and_euler") or {}
        application = member.get("axial_idealization_application") or {}
        if application:
            premises = member.get("axial_idealization_evidence") or {}
            idealization_rows.append({
                "member": member.get("member_id"), "method": application.get("method"),
                "status": application.get("status"), "premises": premises.get("status"),
                "requested": application.get("requested_combinations"),
                "variable": application.get("observed_variable_combinations"),
                "reason": premises.get("reason") or premises.get("reasons"),
                "reference": application.get("decision_reference"),
                "approval": application.get("engineering_approval"),
            })
            idealization_cases.extend({"member": member.get("member_id"), "combination": name, **item}
                                      for name, item in (application.get("combinations") or {}).items())
            idealization_cuts.extend({"member": member.get("member_id"), **row}
                for row in (member.get("magnified_selected_pmm") or {}).get("rows", ())
                if row.get("axial_idealization_method"))
        for axis, inputs in (member_basis.get("axes") or {}).items():
            actual = stiffness.get(axis) or {}
            basis_rows.append({"member": member.get("member_id"), "axis": axis,
                "basis_id": basis.get("basis_id"), "k": actual.get("effective_length_factor_k"),
                "rm": actual.get("reference_creep_ratio_rm"), "ei_method": inputs.get("ei_method"),
                "ln": actual.get("free_length_ln_mm"), "lk": actual.get("effective_length_lk_mm"),
                "ei": actual.get("selected_ei_nmm2"), "nk": actual.get("selected_nk_kn"),
                "sway": inputs.get("sway"), "global_policy": basis.get("global_factor_policy"),
                "status": member.get("second_order_basis_status"),
                "source_reference": inputs.get("decision_reference")})
        for combo in member.get("combination_scenarios") or ():
            for axis, row in (combo.get("axes") or {}).items():
                factors = row.get("adopted_magnification") or {}
                if factors:
                    factor_rows.append({"member": member.get("member_id"), "axis": axis,
                        "combination": combo.get("combination"), **factors})
        balance = member.get("gravity_axial_balance") or {}
        for name, combo in (balance.get("combinations") or {}).items():
            balance_rows.extend({
                "member": member.get("member_id"), "combination": name, "status": combo["status"],
                "start_m": interval["start_cut"][1], "end_m": interval["end_cut"][1],
                **interval,
            } for interval in combo["intervals"])
        paired = member.get("gravity_order_pair") or {}
        if paired:
            pair_basis_rows.append({"member": member.get("member_id"), "status": paired["status"],
                                    "mesh": paired.get("analysis_elements"), "reason": paired.get("reason"),
                                    "ei": paired.get("stiffness_comparison"), "governing": paired.get("governing"),
                                    "control_status": paired.get("control_status"), **(paired.get("cut_counts") or {})})
        for row in paired.get("rows", ()):
            pair_rows.append({"member": member.get("member_id"), **row,
                "etabs_utilization": row.get("second_pmm_utilization", (row.get("second_order_pmm") or {}).get("utilization")),
                "second_pmm_status": row.get("second_pmm_status", (row.get("second_order_pmm") or {}).get("status")),
                "second_pmm_reason": row.get("second_pmm_reason", (row.get("second_order_pmm") or {}).get("reason"))})
        refinement = paired.get("refinement") or {}
        uid = member.get("member_id")
        for change in refinement.get("changes", ()):
            common = change.get("common_node_deformation") or {}
            mesh_changes.append({"member": uid, "common_node_status": common.get("status"), **change})
            for name, case in common.get("cases", {}).items():
                deformation_rows.extend({"member": uid, "combination": name,
                    "before": change["before"], "after": change["after"], **row} for row in case["samples"])
            span = change.get("full_span_deformation_comparison") or {}
            if span:
                full_span_rows.extend({"member": uid, "before": change["before"], "after": change["after"],
                    "combination": name, "method": span.get("method"), "clear_length_m": span.get("clear_length_m"),
                    "status": span.get("status"), **case} for name, case in (span.get("cases") or {}).items())
        comparison = refinement.get("method_comparison") or {}
        for row in comparison.get("rows", ()):
            for cut in row["refined_cuts"] or [{}]:
                method_rows.append({"member": uid, **row, **cut,
                    "divisions": comparison["divisions"], "revised_ts500_status": comparison["revised_ts500_status"]})
        for level in refinement.get("levels", ()):
            refined_levels.append({"member": member.get("member_id"), "convergence": refinement["status"],
                                   **level, **(level.get("cut_counts") or {})})
            refined_rows.extend({"member": member.get("member_id"), "divisions": level["divisions"], **row}
                                for row in level.get("rows", ()))
            revised_factors.extend({"member": uid, "divisions": level["divisions"],
                                    "model": level["model_sha256"], "generation": level.get("analysis_generation"), **row}
                                   for row in level.get("revised_axis_factors", ()))
            story = level.get("revised_story_basis") or {}
            expected = Counter(r["kind"] for r in story.get("expected_contributors", ()))
            for case, result in story.get("cases", {}).items():
                external = result.get("free_body")
                if external is None:
                    continue
                forces = defaultdict(list)
                for contributor in result["contributors"]:
                    forces[contributor["kind"]].append(contributor["vertical_kn"])
                story_balance_rows.append({
                    "story": story.get("story"), "z": story.get("cut_z_m"), "divisions": level["divisions"],
                    "case": result.get("native_case", case), "count": [result["evaluated_count"], result["expected_count"]],
                    "column": fsum(forces["COLUMN"]) if len(forces["COLUMN"]) == expected["COLUMN"] else None,
                    "wall": fsum(forces["WALL"]) if len(forces["WALL"]) == expected["WALL"] else None,
                    "signed": result["signed_vertical_sum_kn"], "compression": result["supported_compression_kn"],
                    "applied": external["upper_external_applied_kn"], "weight": external["upper_self_weight_kn"],
                    "vertical_equilibrium_residual_kn": result["equilibrium_residual_kn"],
                    "status": {True: "PASS", False: "FAIL", None: "UNVERIFIED"}[result.get("equilibrium_within_tolerance")],
                })
            conditional = story.get("conditional_frame_basis")
            if conditional is not None:
                identity = {"member": uid, "divisions": level["divisions"], "story": story.get("story"),
                            "conditional_scope": conditional.get("scope"), "conditional_status": conditional.get("status"),
                            "conditional_reference": conditional.get("decision_reference")}
                for name, full in story.get("cases", {}).items():
                    frame = conditional.get("cases", {}).get(name, {})
                    story_force_rows.append({**identity, "combination": name,
                        "full_count": [full["evaluated_count"], full["expected_count"]],
                        "full_vertical_kn": full["signed_vertical_sum_kn"],
                        "full_equilibrium_kn": full.get("free_body_load_kn"),
                        "full_residual_kn": full.get("equilibrium_residual_kn"),
                        "full_status": full["status"], "full_reasons": full["reasons"],
                        "frame_count": [frame["evaluated_count"], frame["expected_count"]] if frame else None,
                        "frame_nd_kn": frame.get("nd_kn"), "frame_status": frame.get("status"),
                        "frame_reasons": frame.get("reasons") or conditional.get("reasons")})
                for axis, full in story.get("axes", {}).items():
                    frame = conditional.get("axes", {}).get(axis, {})
                    story_stiffness_rows.append({**identity, "axis": axis,
                        "full_count": [full["evaluated_count"], full["expected_count"]],
                        "full_status": full["status"], "full_reasons": full["reasons"],
                        "frame_count": [frame["evaluated_count"], frame["expected_count"]] if frame else None,
                        "frame_nk_kn": frame.get("nk_kn"), "frame_status": frame.get("status"),
                        "frame_reasons": frame.get("reasons") or conditional.get("reasons"),
                        "excluded_coupled_column_ids": conditional.get("excluded_coupled_column_ids"),
                        "excluded_wall_ids": conditional.get("excluded_wall_ids")})
    if not basis_rows:
        return ""
    return ('<section class="percheck"><h2>Second order · Adopted calculation basis</h2>'
        '<p>These inputs were supplied for the recorded calculation. Their use does not grant engineering approval. '
        'The selected section, effective stiffness, length and amplification below belong to the same recorded run.</p>'
        + _table((("member", "Column"), ("axis", "Axis"), ("basis_id", "Basis"),
                  ("k", "K used"), ("rm", "Rm used"), ("ln", "Clear length (mm)"),
                  ("lk", "Effective length (mm)"), ("ei_method", "EI method"),
                  ("ei", "Selected EI (N·mm²)"), ("nk", "Selected Nk (kN)"),
                  ("sway", "Sway assumption"), ("global_policy", "Global treatment"),
                  ("status", "Calculation status"), ("source_reference", "Decision reference")), basis_rows)
        + (_table((("member", "Column"), ("combination", "Combination"), ("axis", "Axis"),
                   ("beta", "Member factor"), ("beta_story", "Story factor"),
                   ("final_factor", "TS 500 factor used"), ("status", "Factor status")), factor_rows)
           if factor_rows else '')
        + ('<h3>Adopted self-weight axial idealization</h3>'
           '<p>Physical axial force varies along the member. For the explicitly named signed combinations, '
           'the existing coefficient calculation uses the maximum compression. Each section retains its own '
           'axial force for minimum eccentricity and PMM capacity. This is an adopted numerical idealization '
           'outside the constant-axial-force condition of TS 500 7.6.2; conservatism and engineering acceptance '
           'are not established. The source-premise checks do not grant method approval.</p>'
           + _table((("member", "Column"), ("method", "Idealization"), ("status", "Application"),
                     ("premises", "Source premises"), ("requested", "Declared combinations"),
                     ("variable", "Observed variable-N combinations"), ("reason", "Unresolved premise"),
                     ("reference", "Decision reference"), ("approval", "Engineering approval")), idealization_rows)
           + (_table((("member", "Column"), ("combination", "Combination"), ("nmin_kn", "Minimum N (kN)"),
                      ("nmax_kn", "Maximum N (kN)"), ("coefficient_nd_kn", "N used for coefficient (kN)"),
                      ("expected_cut_count", "Expected cuts"), ("evaluated_cut_count", "Evaluated cuts")),
                     idealization_cases) if idealization_cases else '')
           + (_table((("member", "Column"), ("combination", "Combination"), ("object_station_m", "Station (m)"),
                      ("analysis_element_id", "Element"), ("nd_kn", "Local N for section (kN)"),
                      ("coefficient_nd_kn", "N for coefficient (kN)"), ("beta_m2", "Local M2 factor"),
                      ("beta_m3", "Local M3 factor"), ("magnified_m2_design_knm", "Design M2 (kN·m)"),
                      ("magnified_m3_design_knm", "Design M3 (kN·m)"), ("utilization", "PMM utilization"),
                      ("status", "Section outcome")), idealization_cuts) if idealization_cuts else '')
           if idealization_rows else '')
        + ('<h3>Gravity axial equilibrium between signed cuts</h3>'
           + _table((("member", "Column"), ("combination", "Combination"), ("start_m", "Start (m)"),
                     ("end_m", "End (m)"), ("native_axial_change_kn", "Native ΔP (kN)"),
                     ("predicted_self_weight_change_kn", "Self-weight ΔP (kN)"),
                     ("residual_kn", "Residual (kN)"), ("status", "Balance status")), balance_rows)
           if balance_rows else '')
        + ('<h3>Matched ETABS gravity cases and TS 500</h3>'
           '<p>The ETABS pair is a comparison input. The TS 500 magnification remains the selected demand calculation. '
           'Native P uses tension-positive sign. Local P–δ mesh convergence requires a separate check.</p>'
           + _table((("member", "Column"), ("control_status", "First-order control"), ("status", "PMM status"),
                     ("expected", "Expected"), ("evaluated", "Evaluated"), ("failed", "Failed"), ("unresolved", "Unresolved"),
                     ("mesh", "Analysis elements"),
                     ("ei", "ETABS and TS 500 EI (N·mm²)"), ("governing", "Governing P–Delta PMM"),
                     ("reason", "Source issue")), pair_basis_rows)
           + _table((("member", "Column"), ("combination", "Combination"), ("object_station_m", "Station (m)"),
                     ("original", "Original force vector"), ("control", "Control force vector"),
                     ("control_difference", "Control minus original"), ("second", "P–Delta force vector"),
                     ("ts500_m2_knm", "TS 500 M2 (kN·m)"), ("ts500_m3_knm", "TS 500 M3 (kN·m)"),
                     ("etabs_utilization", "P–Delta PMM"), ("second_pmm_status", "P–Delta cut status"),
                     ("second_pmm_reason", "P–Delta cut reason"), ("ts500_utilization", "TS 500 PMM")), pair_rows)
           if pair_basis_rows else '')
        + ('<h3>Matched-stiffness gravity mesh comparison</h3>'
           + ('<h4>Upper free-body vertical equilibrium</h4>'
              + _table((("story", "Story"), ("z", "Cut elevation (m)"), ("divisions", "Partitions"),
                        ("case", "First-order case"), ("count", "Contributors [read, expected]"),
                        ("column", "Signed columns (kN)"), ("wall", "Signed walls (kN)"),
                        ("signed", "Signed sum read (kN)"), ("compression", "Compression read (kN)"),
                        ("applied", "Applied gravity, downward (kN)"), ("weight", "Self-weight, downward (kN)"),
                        ("vertical_equilibrium_residual_kn", "Upward minus downward (kN)"),
                        ("status", "Balance status")), story_balance_rows)
              if story_balance_rows else '')
           + ('<h4>Full story free body and conditional frame-column compression</h4>'
              + _table((("member", "Column"), ("story", "Story"), ("divisions", "Partitions"),
                        ("combination", "Combination"), ("full_count", "Full contributor count [read, expected]"),
                        ("full_vertical_kn", "Signed vertical resultants read (kN)"),
                        ("full_equilibrium_kn", "Upper free-body gravity (kN)"),
                        ("full_residual_kn", "Vertical equilibrium residual (kN)"),
                        ("full_status", "Full free-body status"), ("full_reasons", "Full free-body issues"),
                        ("frame_count", "Frame-column count [read, expected]"), ("frame_nd_kn", "Frame Nd (kN)"),
                        ("frame_status", "Frame force status"), ("frame_reasons", "Frame force issues")), story_force_rows)
              if story_force_rows else '')
           + ('<h4>Full story and conditional isolated-column critical loads</h4>'
              + _table((("member", "Column"), ("story", "Story"), ("divisions", "Partitions"), ("axis", "Axis"),
                        ("full_count", "Full contributor count [credited, expected]"),
                        ("full_status", "Full critical-load status"), ("full_reasons", "Full critical-load issues"),
                        ("frame_count", "Isolated column count [credited, expected]"), ("frame_nk_kn", "Isolated Nk (kN)"),
                        ("frame_status", "Isolated critical-load status"), ("frame_reasons", "Isolated critical-load issues"),
                        ("excluded_coupled_column_ids", "Coupled column IDs"), ("excluded_wall_ids", "Wall IDs"),
                        ("conditional_scope", "Conditional scope"), ("conditional_status", "Conditional basis status"),
                        ("conditional_reference", "Decision reference")), story_stiffness_rows)
              if story_stiffness_rows else '')
           + ('<h4>Revised TS 500 coefficients</h4>'
              + _table((("member", "Column"), ("divisions", "Partitions"), ("combination", "Combination"),
                        ("axis", "Axis"), ("ei_nmm2", "EI (N·mm²)"), ("k", "K"), ("ln_mm", "Clear length (mm)"),
                        ("lk_mm", "Effective length (mm)"), ("nk_kn", "Member Nk (kN)"),
                        ("coefficient_nd_kn", "Coefficient Nmax (kN)"), ("story_nd_kn", "Story Nd (kN)"),
                        ("story_nk_kn", "Story Nk (kN)"), ("member_denominator", "Member denominator"),
                        ("story_denominator", "Story denominator"), ("story_load_ratio_limit", "Story load ratio limit"),
                        ("final_factor", "Beta used"), ("eq729_selected_branch", "Eq. 7.29 branch"),
                        ("story_scope", "Story basis scope"), ("status", "Status"), ("reason", "Reason"),
                        ("generation", "Analysis generation"), ("model", "Model revision")), revised_factors)
              if revised_factors else '')
           + ('<h4>Full-span deformation</h4>'
              + _table((("member", "Column"), ("combination", "Combination"), ("before", "Coarser mesh"),
                        ("after", "Finer mesh"), ("method", "Recovery"), ("clear_length_m", "Compared length (m)"),
                        ("before_peak", "Coarser peak"), ("after_peak", "Finer peak"),
                        ("max_component_differences", "Signed component differences"),
                        ("max_vector_difference", "Vector difference"),
                        ("withheld_joint_max", "Residual at additional fine joints"),
                        ("error_budget", "Error budget (mm)"), ("status", "Outcome")), full_span_rows)
              if full_span_rows else '')
           + _table((("member", "Column"), ("divisions", "Partitions"), ("status", "PMM status"),
                     ("expected", "Expected"), ("evaluated", "Evaluated"), ("failed", "Failed"), ("unresolved", "Unresolved"),
                     ("common_original_physical_cuts", "Common cuts"), ("additional_physical_cuts", "Additional cuts"),
                     ("stiffness_comparison", "ETABS and TS 500 EI"), ("convergence", "Mesh convergence"),
                     ("governing", "Governing P–Delta cut"),
                     ("sampled_chord_peaks", "Native-node peak value and location"),
                     ("ts500_status", "Revised TS 500 scope"), ("ts500_reason", "Revised TS 500 issue"),
                     ("reason", "Source issue")), refined_levels)
           + (_table((("member", "Column"), ("before", "Coarser mesh"), ("after", "Finer mesh"),
                      ("shared_signed_cuts", "Shared signed cuts"),
                      ("max_common_absolute_difference", "Maximum common difference (kN or kN·m)"),
                      ("forces_within_tolerance", "Signed forces within tolerance"),
                      ("full_mesh_extrema_within_tolerance", "Full-mesh extrema within tolerance"),
                      ("full_mesh_pmm_within_tolerance", "Full-mesh PMM within tolerance"),
                      ("common_node_status", "Common joint deformation"),
                      ("node_chord_bow_within_tolerance", "Native-node peaks within tolerance"),
                      ("full_span_peak_status", "Full-span peak status")), mesh_changes)
              if mesh_changes else '')
           + ('<h4>Chord-relative displacements on common native joints</h4>'
              + _table((("member", "Column"), ("combination", "Combination"), ("before", "Coarser mesh"),
                        ("after", "Finer mesh"), ("station_m", "Station from I face (m)"),
                        ("before_xy_mm", "Coarser X/Y (mm)"), ("after_xy_mm", "Finer X/Y (mm)"),
                        ("difference_mm", "Vector difference (mm)")), deformation_rows)
              if deformation_rows else '')
           + ('<h4>Gravity methods at common physical cuts</h4>'
              + _table((("member", "Column"), ("combination", "Combination"), ("physical_station_m", "Station (m)"),
                        ("side", "Refined cut side"), ("original_nd_kn", "Original local N (kN)"),
                        ("original_coefficient_nd_kn", "Original coefficient N (kN)"),
                        ("original_first_m2_m3_knm", "Original first order M2/M3 (kN·m)"),
                        ("first_nd_kn", "Revised first order N (kN)"), ("revised_nmax_kn", "Revised first order Nmax (kN)"),
                        ("first_m2_m3_knm", "Revised first order M2/M3 (kN·m)"),
                        ("second_nd_kn", "Direct second order N (kN)"),
                        ("second_m2_m3_knm", "Direct second order M2/M3 (kN·m)"),
                        ("second_minus_first_signed_knm", "Signed change (kN·m)"),
                        ("second_minus_first_abs_knm", "Magnitude change (kN·m)"),
                        ("direct_design_m2_m3_knm", "Direct design M2/M3 (kN·m)"),
                        ("original_ts500_design_m2_m3_knm", "Original TS 500 design M2/M3 (kN·m)"),
                        ("revised_ts500_m2_m3_knm", "Revised TS 500 design M2/M3 (kN·m)"),
                        ("original_ts500_pmm", "Original TS 500 PMM"), ("direct_pmm", "Direct second order PMM"),
                        ("revised_ts500_pmm", "Revised TS 500 PMM"),
                        ("revised_ts500_pmm_status", "Revised PMM status"),
                        ("revised_ts500_story_scope", "Revised story basis scope"),
                        ("direct_minus_original_design_knm", "Direct minus original design M2/M3 (kN·m)"),
                        ("revised_ts500_minus_direct_design_knm", "Revised TS 500 minus direct M2/M3 (kN·m)"),
                        ("governing_comparison", "Governing method"), ("revised_ts500_status", "Revised TS 500 status")),
                       method_rows)
              if method_rows else '')
           + _table((("member", "Column"), ("divisions", "Partitions"), ("combination", "Combination"),
                     ("physical_station_m", "Physical station (m)"), ("analysis_element_id", "ETABS element"),
                     ("side", "Cut side"), ("control", "Revised first order"), ("second", "Revised P–Delta"),
                     ("second_pmm_utilization", "P–Delta PMM"), ("second_pmm_status", "P–Delta cut status"),
                     ("second_pmm_reason", "P–Delta cut reason"), ("ts500_utilization", "Revised TS 500 PMM"),
                     ("ts500_pmm_status", "Revised TS 500 cut status"),
                     ("ts500_story_scope", "Revised story basis scope"),
                     ("ts500_pmm_reason", "Revised TS 500 cut reason")), refined_rows)
           if refined_levels else '') + '</section>')


def _alpha_feedback_html(record: Mapping[str, Any]) -> str:
    """Display stored iteration evidence. No qualification, solver or arithmetic."""
    qualification = record.get("final_qualification") or {}
    feasibility = record.get("final_feasibility") or {}
    reasons = sorted(set(qualification.get("reason_codes") or ())
                     | set(feasibility.get("reason_codes") or ())
                     | set(feasibility.get("failure_codes") or ()))
    cases = [{**case, "eligible": ", ".join(case.get("eligible_member_ids", ())),
              "amplified": ", ".join(case.get("amplification_member_ids", case.get("eligible_member_ids", ()))),
              "low_n_credit": ", ".join(case.get("low_axial_credit_member_ids", ())),
              "reasons": ", ".join(case.get("reason_codes", ()))}
             for case in qualification.get("cases", ())]
    trace = [{"iteration": step["iteration"], "members": ", ".join(step["changed_member_ids"]),
              "demand_sha": step["demand_revision_sha256"],
              "joint_consumers": ", ".join((step.get("actions") or {}).get("joint_consumer_member_ids", ()))}
             for step in record.get("trace", ())]
    applicability = [{**row, "member_count": len(row["expected_member_ids"]), "end_count": len(row["ends"])}
                     for row in qualification.get("story_applicability", ())]
    static = record.get("supplementary_static_reference") or {}
    reference_rows = [{**r, "reasons": ", ".join(r["reason_codes"])} for r in static.get("cases", ())]
    static_html = ""
    if static:
        static_html = ('<h3>Supplementary signed static earthquake reference</h3>'
            '<p>Each assigned gravity combination is paired with both signs of one supplementary '
            'earthquake case at unit factor. Compression is checked at every captured cut. The signed '
            'earthquake shear is projected onto the global direction at the common column bottom. '
            'These reference combinations have no design assignment.</p>'
            + _table((("case", "Earthquake"), ("story", "Story"), ("direction", "Global direction"),
                      ("bound_count", "Bound"), ("expected_count", "Expected"), ("credited_count", "Low-N credit"),
                      ("vis_kn", "Vis (kN)"), ("vik_kn", "Vik (kN)"), ("alpha", "Alpha"), ("factor", "1/alpha"),
                      ("status", "Result"), ("reasons", "Open reasons")), reference_rows))
        if static.get("reason_codes"):
            static_html += '<p>' + escape(", ".join(static["reason_codes"])) + '</p>'
        for row in reference_rows:
            if row["status"] != "SIGNED_STATIC_REFERENCE":
                continue
            members = [{**t, "elm": t["source_cut"][2], "obj": t["source_cut"][1], "station": t["source_cut"][3],
                        "max_nd": t["governing_axial"]["max_nd_kn"]} for t in row["terms"]]
            label = escape(" / ".join((row["case"], row["story"], row["direction"])))
            static_html += ('<details><summary>' + label + ' · signed column shears</summary>'
                + _table((("member_id", "Column"), ("elm", "Element"), ("obj", "ObjSta (m)"), ("station", "ElmSta (m)"),
                          ("v2_kn", "V2 (kN)"), ("v3_kn", "V3 (kN)"), ("signed_shear_kn", "Global V (kN)"),
                          ("max_nd", "Maximum Nd (kN)"), ("limit_kn", "0.10 Ac fck (kN)")), members)
                + '</details>')
    return ('<section class="percheck"><h2>D3 · Recorded alpha demand feedback</h2>'
        '<p>The selected-cage calculation checks each physical column end in both directions. '
        'A required revision uses the original signed source.</p>'
        + _table((("status", "Terminal state"), ("iteration_count", "Iterations"),
                  ("max_iterations", "Limit"), ("feedback_consumed", "Reference feedback consumed"),
                  ("sha256", "Recorded revision")), [record])
        + ('<p>' + escape(", ".join(reasons)) + '</p>' if reasons else '')
        + (('<h3>Assigned seismic combinations · applicability of §7.3.6</h3>'
            + _table((("story", "Story"), ("direction", "Direction"), ("member_count", "Columns"),
                      ("end_count", "Ends"), ("status", "Alternative"), ("applied_demand_factor", "Demand factor")),
                     applicability)) if applicability else '')
        + static_html
        + _table((("story", "Story"), ("direction", "Direction"), ("combination", "Combination"),
                  ("alpha", "Alpha"), ("factor", "Factor"), ("eligible", "Vis columns"),
                  ("amplified", "1/alpha columns"), ("low_n_credit", "Optional low-N credit"),
                  ("status", "Input status"), ("reasons", "Open reasons")), cases)
        + _table((("iteration", "Iteration"), ("members", "Re-selected columns"),
                  ("joint_consumers", "Rechecked joint consumers"), ("demand_sha", "Demand revision")), trace)
        + '</section>')


def _recorded_static_pmm_html(columns: list[Mapping[str, Any]]) -> str:
    """Project the sealed governing cut; never derive a capacity from a ratio."""
    parts = ['<h3>Recorded governing static PMM calculations</h3>'
             '<p>N is compression-positive; M2 and M3 retain the recorded local axes. '
             'Radial capacity and reserve apply at the stated N, moment direction and selected cage. '
             'These reference results do not establish engineering acceptance. '
             'A dash means the field was not recorded.</p>']
    for column in columns:
        pillar = (column.get("pillars") or {}).get("second_order_selected_pmm") or {}
        station = pillar.get("governing_static_station")
        parts.append('<article class="calculation-trace">'
                     f'<h4>Column {_val(column.get("member_id"))} · story {_val(column.get("story"))}</h4>'
                     f'<p>Selected longitudinal cage {_val(pillar.get("longitudinal_label"))} '
                     f'· Selected transverse cage {_val(pillar.get("transverse_label"))} '
                     f'· Selection {_val(pillar.get("selection_status"))} '
                     f'· PMM status {_val(pillar.get("magnified_pmm_status"))}</p>')
        if not isinstance(station, Mapping) or not station:
            parts.append('<p>Governing static station was not recorded. '
                         'No force, capacity or reserve is reconstructed from the summary ratio.</p></article>')
            continue
        parts.append(_table((
            ("combination", "Governing combination"), ("object_station_m", "Object station (m)"),
            ("analysis_element_id", "Analysis element"), ("element_station_m", "Element station (m)"),
            ("step_type", "Step type"), ("step_number", "Step number"),
            ("nd_kn", "N, compression positive (kN)")), [station]))
        parts.append(_table((
            ("first_order_m2_knm", "Source M2 (kN·m)"), ("first_order_m3_knm", "Source M3 (kN·m)"),
            ("first_order_m2_design_knm", "M2 after eccentricity floor (kN·m)"),
            ("first_order_m3_design_knm", "M3 after eccentricity floor (kN·m)")), [station]))
        parts.append(_table((
            ("beta_m2", "Local M2 factor"), ("beta_m3", "Local M3 factor"),
            ("global_beta_ii_applied", "Applied global factor"),
            ("magnified_m2_design_knm", "Design M2 (kN·m)"),
            ("magnified_m3_design_knm", "Design M3 (kN·m)")), [station]))
        parts.append(_table((
            ("moment_demand_knm", "Resultant design moment (kN·m)"),
            ("radial_capacity_knm", "Radial capacity at recorded N (kN·m)"),
            ("moment_reserve_knm", "Moment reserve (kN·m)"), ("utilization", "Utilization"),
            ("status", "Station status")), [station]))
        parts.append('</article>')
    return ''.join(parts)


def _column_r14_r15_html(r14: Mapping[str, Any]) -> str:
    if r14.get("scope") == "ALL_COLUMNS":
        summary = [{
            "expected": r14.get("expected_column_count"),
            "evaluated": r14.get("evaluated_column_count"),
            "closed": r14.get("numerically_closed_count"),
            "failed": r14.get("normative_fail_count"),
            "partial": r14.get("partial_or_unbound_count"),
            "status": r14.get("status"),
            "formal": r14.get("formal_compliance"),
        }]
        cols_tbl = [
            {
                "member_id": c.get("member_id"),
                "story": c.get("story"),
                "section": c.get("section"),
                "status": c.get("status"),
                "pmm_util": (c.get("pillars") or {}).get("second_order_selected_pmm", {}).get("max_magnified_utilization"),
                "ve_util": (c.get("pillars") or {}).get("column_shear_ve", {}).get("max_ve_ts500_utilization"),
                "scwb_ratio": (c.get("pillars") or {}).get("scwb_and_story_alpha", {}).get("min_scwb_ratio"),
                "vj_util": (c.get("pillars") or {}).get("joint_shear_and_transverse", {}).get("max_vj_utilization"),
                "failures": ", ".join(c.get("normative_failures") or ()) or None,
            }
            for c in r14.get("columns") or ()
        ]
        sa = r14.get("story_alpha") or {}
        sa_rows = [
            {
                "story": s.get("story"),
                "direction": s.get("direction"),
                "denom": f"{s.get('evaluated_column_count')}/{s.get('story_column_count')} ({s.get('denominator_status')})",
                "combo": s.get("governing_combination"),
                "alpha_i": s.get("governing_alpha_i"),
                "action": s.get("demand_feedback_action"),
            }
            for s in sa.get("stories") or ()
        ]
        return (
            '<section class="percheck"><h2>R14 / R15 · Building-wide column closure &amp; story αi</h2>'
            '<p>Full population closure ledger across all columns (R15). Formal compliance remains NOT_PROVEN pending source approvals.</p>'
            + _table((("expected", "Expected"), ("evaluated", "Evaluated"), ("closed", "Numerically closed"),
                      ("failed", "Normative fails"), ("partial", "Partial/unbound"),
                      ("status", "Building status"), ("formal", "Compliance")), summary)
            + (_table((("story", "Story"), ("direction", "Dir"), ("denom", "Column denominator"),
                       ("combo", "Governing combo"), ("alpha_i", "αi (Eq. 7.4)"), ("action", "Demand feedback")), sa_rows)
               if sa_rows else '')
            + _table((("member_id", "Column"), ("story", "Story"), ("section", "Section"),
                      ("status", "R14 Status"), ("pmm_util", "2nd-Order PMM"),
                      ("ve_util", "Ve/Vr"), ("scwb_ratio", "Min normalized SCWB ratio"), ("vj_util", "Vj util"),
                      ("failures", "Normative failures")), cols_tbl)
            + _recorded_static_pmm_html(r14.get("columns") or [])
            + '</section>'
        )
    p = r14.get("pillars") or {}
    row = [{
        "member_id": r14.get("member_id"),
        "story": r14.get("story"),
        "status": r14.get("status"),
        "pmm_util": (p.get("second_order_selected_pmm") or {}).get("max_magnified_utilization"),
        "ve_util": (p.get("column_shear_ve") or {}).get("max_ve_ts500_utilization"),
        "scwb_ratio": (p.get("scwb_and_story_alpha") or {}).get("min_scwb_ratio"),
        "vj_util": (p.get("joint_shear_and_transverse") or {}).get("max_vj_utilization"),
        "failures": ", ".join(r14.get("normative_failures") or ()) or None,
    }]
    return (
        '<section class="percheck"><h2>R14 · Single-column end-to-end closure</h2>'
        + _table((("member_id", "Column"), ("story", "Story"), ("status", "R14 Status"),
                  ("pmm_util", "2nd-Order PMM"), ("ve_util", "Ve/Vr"), ("scwb_ratio", "Min normalized SCWB ratio"),
                  ("vj_util", "Vj util"), ("failures", "Normative failures")), row)
        + _recorded_static_pmm_html([r14])
        + '</section>'
    )


def _analysis_setup_html(setup: Mapping[str, Any], receipt_sha: str | None = None,
                         *, reconciliation: Mapping[str, Any] | None = None) -> str:
    selected = setup["design_selection_count"]
    summary = (
        f'Case definitions {_val(setup["case_definition_count"])} · '
        f'Combination definitions {_val(len(setup["defined_combination_names"]) if setup["typed_graph_source_sha256"] else None)} · '
        f'Design selection {_val(selected if selected is not None else "Source unavailable")}'
    )
    diagnostics = setup["diagnostics"]
    capture_scope = ("The archived combination selection and static case settings come from separate captures."
                     if setup["source_capture_scope"] == "SEPARATE_CAPTURES" else "")
    reconciled_html = ""
    if isinstance(reconciliation, Mapping):
        assigned = reconciliation.get("assigned_design_families") or {}
        stiff = reconciliation.get("cracked_section_stiffness_audit") or {}
        archive = reconciliation.get("archived_analysis_order") or {}
        catalog = assigned.get("project_role_catalog") or {}
        blockers = reconciliation.get("reconciled_blocker_codes") or setup["blocker_codes"]
        reconciled_html = (
            f'<p><strong>Force request roles</strong> '
            f'{_val(assigned.get("bound_families") or "None bound")} · '
            f'Complete native project roles {_val(sorted(catalog.get("available_groups") or []))} · '
            f'Unresolved catalog roles {_val(assigned.get("remaining_unassigned_families") or [])} · '
            f'Outside calculation {_val(reconciliation.get("project_roles_outside_calculation") or [])}</p>'
            + (f'<p><strong>Archived solver order</strong> {_val(archive["source_analysis_order"])} · '
               f'{len(archive["solved_case_guids"])} solved cases</p>' if archive else '')
            + f'<p><strong>TBDY Table 4.2 section modifiers</strong> '
            f'{_val(stiff.get("status"))} (columns 0.70: {_val(stiff.get("all_columns_match_0_70"))}, '
            f'beams 0.35: {_val(stiff.get("all_beams_match_0_35"))})</p>'
        )
    else:
        blockers = setup["blocker_codes"]
    return (
        '<section class="percheck" data-check-panel="ANALYSIS_BASIS_GATE">'
        '<h2>R03 · ETABS analysis and concrete design setup</h2>'
        f'<p><strong>{_val(setup["status"])}</strong> · {summary}</p>'
        '<p>Strength selection comes from the ETABS design list. Project load roles and analysis generation require separate verification.</p>'
        + (f'<p>{capture_scope}</p>' if capture_scope else '')
        + reconciled_html
        + _table((("design_type", "ETABS design list"), ("combination", "Combination")),
                 setup["design_selection"] or [])
        + _table((("combination", "Defined combination"), ("operator", "ETABS operation"),
                  ("spectral_case_references", "Spectrum case references"),
                  ("observed_design_types", "Design lists captured"),
                  ("nonconcurrent_source_reasons", "Vector restriction")),
                 setup["combination_audit"])
        + _table((("case", "Linear static case"), ("stiffness_setting", "StiffType"),
                  ("nonlinear_case", "NonlinCase")), setup["linear_static_settings"])
        + '<p>Open evidence</p><ul>' + ''.join('<li>' + _val(s) + '</li>' for s in blockers)
        + '</ul>'
        + ('<details><summary>Source diagnostic</summary><pre>' + _val(diagnostics) + '</pre></details>' if diagnostics else '')
        + '<p>Source table SHA-256 ' + _val(setup["source_tables_sha256"])
        + (' · R03 receipt SHA-256 ' + _val(receipt_sha) if receipt_sha else '')
        + '</p></section>'
    )


def build_column_127_gate_html(bundle: Mapping[str, Any]) -> str:
    """Render sealed P0 gate report for column 127/C88 without performing calculations."""
    p0 = bundle["p0_gate_report"]
    verdict = p0["verdict_summary"]
    reinf = p0["p0b_gates"]["f03_reinforcement_states"]
    trans = p0["p0b_gates"]["f07_transverse_topology"]
    setup = p0["p0c_model_analysis_setup_audit"]
    station_rows = [
        {
            "station_m": s["object_station_m"],
            "nd_kn": round(s["nd_compression_kn"], 4),
            "m2_raw": round(s["e_min_gate"]["m2_raw_knm"], 4),
            "m3_raw": round(s["e_min_gate"]["m3_raw_knm"], 4),
            "m2_design": round(s["e_min_gate"]["m2_design_knm"], 4),
            "m3_design": round(s["e_min_gate"]["m3_design_knm"], 4),
            "raw_pmm": round(s["raw_pmm_utilization"], 6),
            "emin_pmm": round(s["pmm_with_e_min_utilization"], 6),
            "axial_status": s["axial_cap_gate"]["status"],
        }
        for s in p0["p0b_gates"]["f02_grav_ult_stations"]
    ]
    reinf_rows = [
        reinf["etabs_template_12phi20"],
        reinf["proposed_scenario_16phi24"],
        reinf["selected_if_template_12phi20_used"],
    ]
    trans_rows = [
        {"case": "Proposed reinforcement", **trans["proposed_16phi24"]},
        {"case": "ETABS template (conditional)", **trans["etabs_template_12phi20_phi10_s150"]},
    ]
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>Column 127 / C88 — P0 engineering gates</title>"
        "<style>body{font:13px/1.5 system-ui,sans-serif;max-width:1280px;margin:28px auto;padding:0 20px;color:#1c3045}"
        "table{border-collapse:collapse;width:100%;margin:10px 0 20px;font-size:12px}"
        "th,td{border:1px solid #d4deea;padding:6px 8px;text-align:left}"
        "th{background:#e8eff7}.warn{padding:10px 14px;border-left:4px solid #986a16;background:#fbf4e9;margin:14px 0}</style>"
        "</head><body>"
        f"<h1>Column {_val(p0['member'])} ({_val(p0['label'])}) · Story {_val(p0['story'])} · Section {_val(p0['section_name'])}</h1>"
        "<div class='warn'><strong>FORMAL COMPLIANCE = NOT_PROVEN · ENGINEERING RELEASE = NOT_READY · PRODUCTION_READY = NO</strong></div>"
        "<h2>P0-B · Grav_Ult stations (F01 axial limit, F02 e_min and PMM)</h2>"
        + _table(
            (
                ("station_m", "Station (m)"),
                ("nd_kn", "Nd (kN)"),
                ("m2_raw", "Raw M2 (kN·m)"),
                ("m3_raw", "Raw M3 (kN·m)"),
                ("m2_design", "Design M2 (kN·m)"),
                ("m3_design", "Design M3 (kN·m)"),
                ("raw_pmm", "Raw PMM ratio"),
                ("emin_pmm", "PMM ratio with e_min"),
                ("axial_status", "CHK-005 / CHK-004"),
            ),
            station_rows,
        )
        + "<h2>P0-B · F03 longitudinal reinforcement</h2>"
        + _table(
            (
                ("role", "Role"),
                ("bar_count", "Count"),
                ("bar_diameter_mm", "Diameter (mm)"),
                ("rho", "ρ"),
                ("status", "Status"),
                ("diameter_basis", "Diameter source"),
                ("formal_compliance", "Compliance"),
                ("reason_codes", "Reason"),
            ),
            reinf_rows,
        )
        + "<h2>P0-B · F07 transverse reinforcement leg topology (CHK-123)</h2>"
        + _table(
            (
                ("case", "Cage"),
                ("max_ai_mm", "Maximum ai (mm)"),
                ("ai_limit_25_phi_e_mm", "25φe limit (mm)"),
                ("vertical_spacing_s_mm", "s (mm)"),
                ("s_max_limit_mm", "Maximum s (mm)"),
                ("status", "Status"),
                ("reason_codes", "Reason"),
            ),
            trans_rows,
        )
        + _analysis_setup_html(setup)
        + f"<p><strong>Sealed report SHA-256</strong> {_val(p0['result_sha256'])}</p>"
        + f"<p><strong>Summary decision</strong> {_val(verdict)}</p>"
        + "</body></html>"
    )


def _native_demand_sources_html(record):
    modal = record.get("spectral_modal_parameters") or {}
    precision = modal.get("native_numeric_precision") or {}
    torsion = modal.get("native_torsion_definitions") or {}
    spectrum = modal.get("spectrum_response_evidence") or {}
    diaphragm = spectrum.get("diaphragm_force_context") or {}
    cut_scope = record.get("torsion_cut_scope") or {}
    spectrum_html = ('<h4>Signed spectrum amplitude evidence</h4>'
        f'<p>Expected case–mode rows {_val(spectrum.get("expected_case_mode_count"))}. '
        f'Comparison at printed precision {_val(spectrum.get("display_status_counts"))}. '
        f'Unadjusted native-curve references {_val(spectrum.get("curve_reference_count"))}.</p>'
        '<p>The comparison uses the signed participation factor and eigenvalue for the same mode. '
        'Applied amplitudes, effective modal damping and accidental-torsion forces require separate evidence.</p>'
        + _table((("case", "Spectrum case"), ("modal_case", "Modal case"), ("axis", "Excitation axis"),
                  ("curve_status", "Native spectrum curve"), ("damping_status", "Case damping definition"),
                  ("constant_ratio", "Constant damping ratio"), ("overrides", "Mode overrides")),
                 [{**c, "damping_status": c["case_damping"]["status"],
                   "constant_ratio": c["case_damping"].get("constant_ratio"),
                   "overrides": c["case_damping"].get("overrides")} for c in spectrum.get("cases", [])])
        + ''.join('<details><summary>' + _val(c.get("case")) + ' · Modal amplitude comparisons</summary>'
                  + _table((("mode", "Mode"), ("status", "Display comparison"),
                            ("amplitude_from_displayed_acceleration_m", "Amplitude from displayed acceleration (m)"),
                            ("absolute_difference_m", "Absolute difference (m)"),
                            ("printed_interval_budget_m", "Printed interval allowance (m)"),
                            ("unadjusted_curve_amplitude_m", "Unadjusted native-curve amplitude (m)"),
                            ("case_damping_ratio", "Case damping ratio"), ("effective_display_ratio", "Displayed effective ratio"),
                            ("curve_error", "Curve input gap"), ("reason", "Source gap")), c.get("rows", []))
                  + '</details>' for c in spectrum.get("cases", []))
        + f'<p>Modal XML capture {_val(spectrum.get("modal_xml_status"))}. '
        f'Diaphragm forces {_val(diaphragm.get("status"))}. '
        f'Isolated contributions {_val(cut_scope.get("isolated_contribution_count"))} / '
        f'{_val(cut_scope.get("expected_case_cut_count"))} configured case–cuts.</p>') if spectrum else ''
    numeric_html = ('<h4>Native modal numeric precision</h4>'
        f'<p>{_val(precision.get("status"))} · {_val(precision.get("bound_mode_count"))} / '
        f'{_val(precision.get("expected_mode_count"))} modal modes. '
        'Available native period, frequency, eigenvalue and participation results retain API numeric values. '
        'Spectrum amplitudes and active damping still retain display precision; force reconstruction remains unqualified.</p>'
        + _table((("modal_case", "Modal case"), ("bound_mode_count", "Bound native modes"),
                  ("expected_mode_count", "Expected modes")), precision.get("cases", []))
        + f'<p>Source gaps: {_val(precision.get("reason_codes"))}</p>'
        + '<details><summary>Native modal precision evidence</summary>'
        + _table((("modal_case", "Modal case"), ("mode", "Mode"), ("status", "Status"),
                  ("participation_identity_basis", "Participation mode identity basis"),
                  ("period_api_values", "Native period / frequency / eigenvalue"),
                  ("participation_api_values", "Native participation / mass / stiffness"),
                  ("display_absolute_differences", "Differences from displayed source"),
                  ("reason_codes", "Source gaps")), precision.get("rows", [])) + '</details>') if precision else ''
    torsion_html = ('<h4>Accidental-torsion source limits</h4>'
        f'<p>{_val(torsion.get("status"))} · {_val(torsion.get("bound_case_count"))} / '
        f'{_val(torsion.get("expected_case_count"))} case definitions. '
        'Default eccentricity is a ratio; diaphragm overrides are absolute lengths in metres. '
        'An override requires story identity. These settings do not isolate applied torsion forces.</p>'
        + _table((("case", "Spectrum case"), ("default_ratio", "Native default ratio"),
                  ("override_count", "Length overrides"), ("override_lengths_m", "Native overwrite lengths (m)"),
                  ("status", "Definition status"), ("reason_codes", "Source gaps")), torsion.get("cases", []))
        + f'<p>{_val(torsion.get("contribution_status"))}</p>') if torsion else ''
    modal_html = ('<h3>Native response-spectrum modal parameters</h3>'
        f'<p>{_val(modal.get("status"))} · {_val(modal.get("bound_mode_rows"))} / '
        f'{_val(modal.get("expected_mode_rows"))} case–mode rows. '
        'Uses the recorded selected-case table; the failed initial unselected read remains unchanged.</p>'
        '<p>Amplitudes and active damping retain native display precision. They are not yet qualified '
        'for modal force reconstruction. Eccentricity definitions do not prove accidental-torsion '
        'contributions. No concurrent vector or story-alpha authority is granted.</p>'
        + _table((("case", "Spectrum case"), ("modal_case", "Modal case"), ("active_axis", "Local excitation axis"),
                  ("bound_mode_count", "Bound modes"), ("expected_mode_count", "Expected modes"),
                  ("active_damping_min", "Min active damping ratio"), ("active_damping_max", "Max active damping ratio"),
                  ("modal_combination", "Modal combination"), ("directional_combination", "Directional combination"),
                  ("eccentricity_ratio", "Defined eccentricity ratio"), ("accidental_torsion_status", "Torsion evidence"),
                  ("status", "Parameter status"), ("reason_codes", "Source gaps")), modal.get("cases", []))
        + numeric_html + spectrum_html + torsion_html
        + f'<p>Remaining requirements: {_val(modal.get("remaining_requirements"))}</p>') if modal else ''
    return ('<section class="percheck"><h2>Native load-case and modal force coverage</h2>'
            f'<p>{_val(record["status"])} · {_val(record.get("completed_member_case_count"))} / '
            f'{_val(record.get("expected_member_case_count"))} member–case pairs. '
            f'Load patterns captured: {_val(record.get("load_pattern_definitions_captured"))}.</p>'
            '<p>Coverage uses the configured analysis-element-side cuts and the independently captured '
            'modal period inventory. Complete source coverage does not prove spectral force concurrence, '
            'SCWB axial-demand policy, story shear allocation or engineering acceptance.</p>'
            '<p>Primitive response-spectrum cases retain native scalar Max results. No Min row or '
            'simultaneous six-component force vector is synthesized.</p>'
            f'<p>Source gaps: {_val(record.get("reason_codes"))}</p>'
            + _table((("member_id", "ETABS Unique ID"), ("case", "Native case"),
                      ("case_type", "Case type"), ("force_semantics", "Force semantics"),
                      ("expected_mode_count", "Expected modes"),
                      ("observed_mode_count", "Observed modes"),
                      ("expected_cut_slices", "Required cut/step rows"),
                      ("matched_cut_slices", "Matched cut/step rows"),
                      ("status", "Source status"), ("reason_codes", "Evidence gaps")), record.get("rows", []))
            + modal_html + '</section>')


def _mixed_components_html(record):
    """Read-only scalar-envelope evidence; no inference or recomputation."""
    replay = record.get("primitive_replay") or {}
    replay_text = ('<p>Same-capture primitive-case replay: ' + _val(replay.get("status"))
        + ' · matched cuts ' + _val(replay.get("matched_cut_count")) + ' / ' + _val(replay.get("expected_cut_count"))
        + ' · scalar comparisons ' + _val(replay.get("scalar_comparisons"))
        + ' · outside tolerance ' + _val(replay.get("over_tolerance_components"))
        + '. Static centers and spectral radii are reconstructed from the recorded case forces and '
        'combination coefficients, then compared with both native limits.</p>') if replay and replay.get("status") != "NOT_CAPTURED" else (
        '<p>Observed midpoint and radius only. Separate primitive case forces were not captured for this record.</p>')
    rows = [{"member_id": r["member_id"], "combination": r["combination"], "status": r["status"],
             "expected_cut_count": r["expected_cut_count"], "required_cut_count": r["required_cut_count"],
             "observed_interval_count": len(r["cuts"]), "reason_codes": r["reason_codes"],
             "primitive_replay_status": (r.get("primitive_replay") or {}).get("status", "NOT_CAPTURED"),
             "matched_cut_count": (r.get("primitive_replay") or {}).get("matched_cut_count"),
             "mismatched_cut_count": (r.get("primitive_replay") or {}).get("mismatched_cut_count"),
             "unresolved_cut_count": (r.get("primitive_replay") or {}).get("unresolved_cut_count")}
            for r in record.get("rows", ())]
    return ('<section class="percheck"><h2>Recorded mixed/spectral scalar intervals</h2>'
            '<p>Native local P/V2/V3/T/M2/M3 bounds. Compression N reverses the P limits. '
            'No additional 100/30 or spectrum factor is applied. These intervals are NOT concurrent force '
            'vectors, and do NOT authorize story alpha or final design.</p>'
            + replay_text
            + '<p>Expected member-combination pairs: ' + _val(record.get("expected_pair_count"))
            + ' · record SHA-256: ' + _val(record.get("sha256")) + '</p>'
            + _table((("member_id", "Column"), ("combination", "Combination"), ("status", "Evidence status"),
                      ("required_cut_count", "Configured required cuts"), ("expected_cut_count", "All scoped cuts"),
                      ("observed_interval_count", "Observed intervals"),
                      ("primitive_replay_status", "Primitive replay"), ("matched_cut_count", "Matched cuts"),
                      ("mismatched_cut_count", "Mismatched cuts"), ("unresolved_cut_count", "Unresolved cuts"),
                      ("reason_codes", "Gaps")), rows)
            + '</section>')
