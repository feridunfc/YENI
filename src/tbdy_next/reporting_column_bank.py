"""Standalone HTML renderer for column force bank and SVG cage diagrams.

Extracted from ``reporting.py``; pure presentation with zero recalculation.
"""
from __future__ import annotations

from html import escape
from typing import Any, Mapping

from .reporting_html_primitives import _number_html, _table, _val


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
