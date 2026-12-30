"""Equivalent static storey loads and signed cut comparisons for workbench 2.3."""
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import re
from shlex import split

from ..base_shear_screening import G_STANDARD
from ..etabs_source_gateway_windows import verify
from ..normative_basis import eq_4_19_equivalent_base_shear_kn, eq_4_31_base_scale, equivalent_storey_loads
from ..spectrum_reconstruction import _spectrum
from .analysis_archive import _archive_bytes
from .equivalent_period import static_pattern_definitions
from .seismic_input_review import physical_height, spectral_checks


def _number(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _gravity_deck(deck, patterns):
    """Compare the ordered native inputs, allowing only save annotations and the named periods."""
    rows = []
    for raw in deck.splitlines():
        line = raw.strip()
        if not line or line.startswith("$ File ") or re.match(r"^ETABS UltimateC .* File saved as ", line):
            continue
        if line.startswith("SEISMIC "):
            tokens = split(line)
            if len(tokens) > 3 and tokens[1] in patterns and tokens[2] == "TSC-2018" and "USERT" in tokens:
                tokens[tokens.index("USERT") + 1] = "<period>"
                line = tuple(tokens)
        rows.append(line)
    return rows


def _storeys(scope, weights):
    if scope.get("status") != "PHYSICAL_SOURCE_CENSUS_COMPLETE" or not scope.get("source_inventory_complete"):
        return None
    mass_basis = (
        weights.get("weight_source_basis") == "ETABS_MASS_SUMMARY_BY_STORY"
        and bool(weights.get("source_sha256"))
        and weights.get("execution_status") == "SOURCE_NUMERICAL_ONLY"
    )
    if not mass_basis and (
        not weights.get("weight_source_sha256")
        or weights.get("physical_scope_sha256") != scope.get("scope_sha256")
    ):
        return None
    physical, empty = [], []
    for row in scope["stories"]:
        if row["applicability"] == "IN_SCOPE":
            physical.append(row)
        elif (row["reason"] == "VERIFIED_EMPTY_PHYSICAL_STORY"
              and all(row.get(field) == 0 for field in ("areas", "frames", "walls", "joints"))):
            empty.append(row)
        else:
            return None
    if not physical_height(physical):
        return None
    physical.sort(key=lambda r: Decimal(r["upper_elevation_m"]))
    if mass_basis:
        spans = (weights.get("physical_story_source_scope") or {}).get("point_story_span_counts") or []
        expected_spans = [
            (r["story"], Decimal(r["lower_elevation_m"]), Decimal(r["upper_elevation_m"]))
            for r in physical
        ]
        observed_spans = sorted(
            (
                (s["story"], Decimal(s["lower_elevation_m"]), Decimal(s["upper_elevation_m"]))
                for s in spans
                if all(k in s for k in ("story", "lower_elevation_m", "upper_elevation_m"))
            ),
            key=lambda item: item[2],
        )
        if observed_spans != expected_spans:
            return None
    base = Decimal(physical[0]["lower_elevation_m"])
    levels = []
    for row in physical:
        pairs = [r for r in weights["results"] if r["story"] == row["story"]]
        values = {_number(r.get("individual_seismic_weight_kn_candidate")) for r in pairs}
        if (len(pairs) != 2 or {r["direction"] for r in pairs} != {"X", "Y"} or len(values) != 1
                or None in values or min(values) <= 0):
            return None
        levels.append((row["story"], values.pop(), Decimal(row["upper_elevation_m"]) - base))
    if not mass_basis and abs(sum(w for _, w, _ in levels) - Decimal(weights["weight_base_reaction_kn"])) > Decimal("0.0001"):
        return None
    return levels, base, empty


def _native_tables(packet, generation, cases):
    if not packet:
        return {}, "Same-solution Base Reactions and Story Forces were not supplied"
    verify(packet)
    record = packet["capture"]
    verify(record)
    solved = packet.get("solved_cases")
    selected = set(record.get("case_selection_during", []))
    solved_ok = (
        (isinstance(solved, dict) and all(solved.get(c) == 4 for c in cases))
        or (isinstance(solved, list) and all(isinstance(c, str) for c in solved) and cases.issubset(set(solved)))
    )
    if (packet.get("generation") != generation
            or not solved_ok
            or not packet.get("combinations_restored") or not record.get("selection_restored")
            or not record.get("model_locked") or record.get("model_units_code") != 6
            or not cases.issubset(selected)):
        return {}, "Static capture does not match the solved generation, cases or kN units"
    return record.get("table_reads", {}), None


def _native_value(tables, table, case, component, story=None):
    capture = tables.get(table) or {}
    metadata = capture.get("field_metadata") or {}
    rows = capture.get("rows") or []
    if (capture.get("table_key") != table or capture.get("status") != "CAPTURED"
            or metadata.get("status") != "OK" or (metadata.get("units_by_field") or {}).get(component) != "kN"
            or capture.get("row_count") != len(rows)):
        return None
    selected = [r for r in rows if r.get("OutputCase") == case
                and (story is None or (r.get("Story") == story and r.get("Location") == "Bottom"))]
    if len(selected) != 1:
        return None
    row = selected[0]
    if (row.get("CaseType") != "LinStatic" or row.get("StepType") not in (None, "", "None", "Static", "Single Value")
            or row.get("StepNumber") not in (None, "", "None") and _number(row["StepNumber"]) != 0):
        return None
    return _number(row.get(component))


def _delta(value):
    return str(value) if value is not None else None


def _half_digit(value):
    return Decimal(1).scaleb(value.as_tuple().exponent) / 2


def _compare(case, axis, loads, tables, empty_above):
    component = "V" + axis
    reaction = _native_value(tables, "Base Reactions", case, "F" + axis)
    story_rows = (tables.get("Story Forces") or {}).get("rows", [])
    # Above the physical roof the exterior cut is free. A reported empty-storey
    # cut, even a nonzero one, takes precedence. Duplicate/invalid cuts stay unknown.
    above, above_bound = Decimal(0), Decimal(0)
    upper_label = "Free surface"
    for story in empty_above:
        if any(r.get("OutputCase") == case and r.get("Story") == story for r in story_rows):
            above = _native_value(tables, "Story Forces", case, component, story)
            above_bound = _half_digit(above) if above is not None else None
            upper_label = story
            break
    for row in reversed(loads):
        bottom = _native_value(tables, "Story Forces", case, component, row["story"])
        measured = above - bottom if above is not None and bottom is not None else None
        difference = Decimal(row["fi_kn"]) - measured if measured is not None else None
        bound = above_bound + _half_digit(bottom) if difference is not None else None
        row.update(cut_kn=_delta(bottom), upper_cut=upper_label, upper_cut_kn=_delta(above),
                   etabs_fi_kn=_delta(measured), difference_kn=_delta(difference),
                   agrees_at_printed_precision=abs(difference) <= bound if difference is not None else None)
        above, upper_label = bottom, row["story"]
        above_bound = _half_digit(bottom) if bottom is not None else None
    return reaction


def _mass_reconstruction(receipt, levels, axis, empty_above, sar, importance, sds, loads):
    tab = (receipt.get("table_reads") or {}).get("Mass Summary by Story") or {}
    field = "U" + axis
    meta = tab.get("field_metadata") or {}
    raw = tab.get("rows") or []
    if (tab.get("table_key") != "Mass Summary by Story" or tab.get("status") != "CAPTURED"
            or tab.get("row_count") != len(raw) or meta.get("status") != "OK"
            or (meta.get("units_by_field") or {}).get(field) != "ton"):
        return None
    masses = {r["Story"]: _number(r.get(field)) for r in raw}
    if (len(masses) != len(raw) or any((masses.get(name) or 0) <= 0 for name, _, _ in levels)
            or any(masses.get(name) != 0 for name in empty_above)):
        return None
    active_mass = sum(masses[name] for name, _, _ in levels)
    base = eq_4_19_equivalent_base_shear_kn(seismic_mass_kg=active_mass * 1000,
               reduced_spectral_acceleration_m_s2=sar * G_STANDARD, importance_factor=importance, sds_dd2=sds)
    mass_levels = [(name, masses[name] * G_STANDARD, height) for name, _, height in levels]
    count = len(levels) + len(empty_above)
    physical = equivalent_storey_loads(mass_levels, base["equivalent_base_shear_kn"])
    declared = equivalent_storey_loads(mass_levels, base["equivalent_base_shear_kn"], roof_storey_count=count)
    for row, phys, full in zip(loads, physical, declared, strict=True):
        native = _number(row["etabs_fi_kn"])
        row.update(horizontal_mass_t=str(masses[row["story"]]), mass_physical_count_fi_kn=phys["fi_kn"],
                   mass_declared_count_fi_kn=full["fi_kn"],
                   mass_difference_kn=_delta(Decimal(full["fi_kn"]) - native if native is not None else None))
    return {"mass_source_sha256": receipt.get("payload_sha256"), "active_mass_t": str(active_mass),
            "active_weight_kn": str(active_mass * G_STANDARD), "g_m_s2": str(G_STANDARD),
            "equivalent_base_shear_kn": base["equivalent_base_shear_kn"], "physical_count": len(levels),
            "declared_count": count, "roof_extra_kn": declared[-1]["roof_extra_kn"]}


def project_storey_forces(source, evidence, weights, *, current_export=None, packet=None):
    periods = evidence.get("equivalent_periods") or {}
    profile = (evidence.get("seismic_project_profile") or {}).get("fields") or {}
    stack = _storeys(evidence.get("physical_story_scope") or {}, weights or {})
    archive = source.get("analysis_archive") or {}
    if not stack or not periods.get("rows") or not archive or (profile.get("DD") or {}).get("value") != "DD-2":
        return None
    levels, base, empty = stack
    old = _archive_bytes(archive["model_export_base64"], 2_000_000)
    old_sha = sha256(old).hexdigest()
    if old_sha != periods["model_export_sha256"] or archive["observed_edb_sha256"] != periods["observed_edb_sha256"]:
        return None
    readback = (evidence.get("period_report_edition") or {}).get("current_native_readback")
    if readback:
        if current_export is None:
            return None
        generation = {k: readback[k] for k in ("edb_sha256", "export_sha256", "solver_log_sha256")}
        rows = readback["rows"]
        patterns = {r["pattern"] for r in rows}
        if (old_sha != readback["prior_export_sha256"] or sha256(current_export).hexdigest() != generation["export_sha256"]
                or _gravity_deck(old.decode("latin1"), patterns) != _gravity_deck(current_export.decode("latin1"), patterns)):
            raise ValueError("Current export cannot inherit the archived storey weights and geometry")
        deck = current_export.decode("latin1")
    else:
        generation = {"edb_sha256": archive["observed_edb_sha256"], "export_sha256": old_sha,
                      "solver_log_sha256": sha256(_archive_bytes(archive["log_base64"], 1_000_000)).hexdigest()}
        rows = [{**r, "case": r["static_case"]} for r in periods["rows"]]
        deck = old.decode("latin1")
    if (len(rows) != 2 or {r["direction"] for r in rows} != {"X", "Y"}
            or len({r["case"] for r in rows if r["case"]}) != 2):
        return None
    cases = {r["case"] for r in rows}
    definitions, assignments = static_pattern_definitions(deck, cases)
    tables, issue = _native_tables(packet, generation, cases)
    fields = {k: v.get("value") for k, v in profile.items()}
    checks = spectral_checks(profile)
    if len(checks) != 4 or not all(c["satisfied"] for c in checks):
        return None
    mass_source = (source.get("r08_second_order_source") or {}).get("spectrum_source") or {}
    if (mass_source.get("payload_sha256") != weights.get("case_source_sha256")
            or mass_source.get("model") != weights.get("model") or mass_source.get("model_units_code") != 6):
        mass_source = {}
    if mass_source:
        verify(mass_source)
    base_levels = {t[1]: _number(t[3]) for line in deck.splitlines() if line.lstrip().startswith("STORY ")
                   for t in [split(line)] if len(t) >= 4 and t[2] == "ELEV"}
    total = sum(w for _, w, _ in levels)
    result = {"method": "TBDY 2018 Eqs. 4.19, 4.22 and 4.23", "generation": generation,
              "solved_at": readback.get("final_completion_local") if readback else None,
              "capture_sha256": packet.get("payload_sha256") if packet else None, "source_issue": issue,
              "physical_scope_sha256": weights.get("physical_scope_sha256") or (evidence.get("physical_story_scope") or {}).get("scope_sha256"),
              "weight_source_sha256": weights.get("weight_source_sha256") or weights.get("source_sha256"),
              "base_z_m": str(base), "roof": levels[-1][0], "weight_kn": str(total), "expected_rows": len(levels) * 2,
              "directions": []}
    empty_levels = {r["story"]: Decimal(r["upper_elevation_m"]) for r in empty}
    for row in rows:
        axis, case, pattern = row["direction"], row["case"], row["pattern"]
        matches = definitions.get(pattern, [])
        terms = assignments.get(case, [])
        if (len(matches) != 1 or len(terms) != 1 or len(terms[0]) != 4
                or terms[0][:3] != ["LOADPAT", pattern, "SF"] or _number(terms[0][3]) != 1):
            return None
        cfg = matches[0]
        top = cfg.get("TOPSTORY")
        roof_z = base + levels[-1][2]
        if (cfg.get("DIR") != axis or cfg.get("PERIODTYPE") != "USER" or row.get("period_type") != "USER"
                or _number(cfg.get("USERT")) != _number(row.get("used_s")) or (_number(row.get("used_s")) or 0) <= 0
                or base_levels.get(cfg.get("BOTTOMSTORY")) != base
                or top != levels[-1][0] and (top not in empty_levels or empty_levels[top] <= roof_z)):
            return None
        names = {"R": "R" + axis.lower(), "D": "D" + axis.lower(), "I": "I", "Ss": "Ss", "S1": "S1", "TL": "TL"}
        if (cfg.get("SITECLASS") != fields.get("SiteClass")
                or any(_number(cfg.get(k)) is None or _number(cfg[k]) != _number(fields.get(v)) for k, v in names.items())):
            return None
        t = Decimal(cfg["USERT"])
        sds, sd1 = (Decimal(str(fields[key])) for key in ("SDS", "SD1"))
        sar = _spectrum(t, sds=sds, sd1=sd1, R=Decimal(cfg["R"]), D=Decimal(cfg["D"]),
                        I=Decimal(cfg["I"]), TL=Decimal(cfg["TL"]))
        shear = eq_4_19_equivalent_base_shear_kn(seismic_mass_kg=total * 1000 / G_STANDARD,
                    reduced_spectral_acceleration_m_s2=sar * G_STANDARD, importance_factor=cfg["I"], sds_dd2=sds)
        base_shear = Decimal(shear["equivalent_base_shear_kn"])
        loads = equivalent_storey_loads(levels, base_shear)
        outside = sorted((s for s, z in empty_levels.items() if roof_z < z <= empty_levels.get(top, roof_z)),
                         key=empty_levels.get)
        reaction = _compare(case, axis, loads, tables, outside)
        measured = [_number(r["etabs_fi_kn"]) for r in loads]
        summed = sum(Decimal(r["fi_kn"]) for r in loads)
        measured_sum = sum(measured) if None not in measured else None
        if reaction is not None and reaction < 0:
            for actual, same_base in zip(loads, equivalent_storey_loads(levels, -reaction), strict=True):
                actual["fi_at_etabs_base_kn"] = same_base["fi_kn"]
        reconstruction = _mass_reconstruction(mass_source, levels, axis, outside, sar, cfg["I"], sds, loads)
        result["directions"].append({"axis": axis, "case": case, "period_s": str(t), "top": top, "empty_above": outside,
            "mass_reconstruction": reconstruction,
            "sa_reduced_g": str(sar), "sds": str(sds), "sd1": str(sd1), **shear, "reaction_kn": _delta(reaction),
            "sum_fi_kn": str(summed), "sum_etabs_fi_kn": _delta(measured_sum),
            "base_difference_kn": _delta(summed + reaction if reaction is not None else None),
            "etabs_balance_kn": _delta(measured_sum + reaction if measured_sum is not None and reaction is not None else None),
            "rows": loads})
    return result


def evaluate_modal_base_shear_scaling(source, evidence, stages, forces, *, packet):
    """TBDY 2018 §4.8.4.1 / Eq. 4.31 modal base-shear scaling using eq_4_31_base_scale."""
    if not forces or not packet:
        return None

    assignments = ((evidence or {}).get("seismic_project_profile") or {}).get("assignments") or ()
    rs_case_by_axis = {}
    for assignment in assignments:
        if not isinstance(assignment, dict) or assignment.get("horizontal_tsc") is not True:
            continue
        axis = assignment.get("axis")
        if axis in ("X", "Y") and assignment.get("case"):
            rs_case_by_axis[axis] = assignment.get("case")

    if set(rs_case_by_axis) != {"X", "Y"}:
        return None

    tables, issue = _native_tables(packet, forces["generation"], set(rs_case_by_axis.values()))
    if issue or not tables:
        return None

    base_reactions = tables.get("Base Reactions")
    if not isinstance(base_reactions, dict) or base_reactions.get("status") != "CAPTURED":
        return None
    field_metadata = base_reactions.get("field_metadata")
    if not isinstance(field_metadata, dict) or field_metadata.get("status") != "OK":
        return None
    units_by_field = field_metadata.get("units_by_field")
    if not isinstance(units_by_field, dict) or units_by_field.get("FX") != "kN" or units_by_field.get("FY") != "kN":
        return None

    reaction_rows = base_reactions.get("rows") or ()
    if isinstance(reaction_rows, dict):
        reaction_rows = tuple(reaction_rows.values())

    rs_defs = {}
    rs_table = tables.get("Load Case Definitions - Response Spectrum")
    if isinstance(rs_table, dict):
        rs_rows = rs_table.get("rows") or ()
        if isinstance(rs_rows, dict):
            rs_defs = {str(name): row for name, row in rs_rows.items() if isinstance(row, dict)}
        else:
            for row in rs_rows:
                if isinstance(row, dict) and row.get("Name") is not None:
                    rs_defs[str(row["Name"])] = row

    governing_gamma_e = "0.90"
    gamma_e_basis = (
        "TBDY 2018 §4.8.4.1 fail-closed conservative gamma_E=0.90; "
        "A1/B2/B3 irregularity inventory and basement-boundary qualification "
        "are not yet formally closed (inventory_complete=False)."
    )

    rows = []
    for axis in ("X", "Y"):
        direction = next(
            (item for item in (forces.get("directions") or ()) if isinstance(item, dict) and item.get("axis") == axis),
            None,
        )
        if not isinstance(direction, dict):
            continue
        vte = _number(direction.get("equivalent_base_shear_kn"))
        rs_case = rs_case_by_axis[axis]
        matching_rows = [
            row for row in reaction_rows
            if isinstance(row, dict) and row.get("OutputCase") == rs_case and row.get("CaseType") == "LinRespSpec"
        ]
        if len(matching_rows) != 1:
            continue
        v_modal_signed = _number(matching_rows[0].get("F" + axis))
        if v_modal_signed is None:
            continue
        v_modal = abs(v_modal_signed)
        if vte is None or vte <= 0 or v_modal <= 0:
            continue

        branch_080 = eq_4_31_base_scale(
            equivalent_base_shear_kn=str(vte),
            modal_base_shear_kn=str(v_modal),
            irregularity_A1_B2_B3_any=False,
            irregularity_inventory_complete=True,
            basement_boundary_qualified=True,
        )
        branch_090 = eq_4_31_base_scale(
            equivalent_base_shear_kn=str(vte),
            modal_base_shear_kn=str(v_modal),
            irregularity_A1_B2_B3_any=True,
            irregularity_inventory_complete=True,
            basement_boundary_qualified=True,
        )
        gov = branch_090
        required_factor = Decimal(str(gov["required_scale_factor"]))
        minimum_modal_raw = gov.get("minimum_modal_base_shear_kn")
        scaling_required = required_factor > Decimal(1)

        rs_def = rs_defs.get(rs_case) or {}
        applied_sf = _number(rs_def.get("TransAccSF"))
        recommended_sf = str(applied_sf * required_factor) if applied_sf is not None and applied_sf > 0 else None

        rows.append({
            "axis": axis,
            "modal_case": rs_case,
            "static_case": direction.get("case"),
            "equivalent_base_shear_kn": str(vte),
            "modal_base_shear_kn": str(v_modal),
            "modal_to_equivalent_ratio": str(v_modal / vte),
            "governing_gamma_e": governing_gamma_e,
            "minimum_modal_base_shear_kn": str(minimum_modal_raw) if minimum_modal_raw is not None else None,
            "required_scale_factor": str(required_factor),
            "scaling_required": scaling_required,
            "applied_trans_acc_sf": str(applied_sf) if applied_sf is not None else None,
            "recommended_trans_acc_sf": recommended_sf,
            "branch_080": branch_080,
            "branch_090": branch_090,
            "status": "SCALING_REQUIRED" if scaling_required else "WITHIN_LIMIT",
        })

    if not rows:
        return None

    any_scaling_required = any(row["scaling_required"] for row in rows)
    return {
        "schema": "tbdy.next.modal-base-shear-scaling.v1",
        "code_ref": "TBDY 2018 §4.8.4.1 / Eq. 4.31",
        "generation": forces["generation"],
        "capture_sha256": packet.get("payload_sha256"),
        "evaluated_directions": len(rows),
        "expected_directions": 2,
        "governing_gamma_e": governing_gamma_e,
        "gamma_e_basis": gamma_e_basis,
        "any_scaling_required": any_scaling_required,
        "status": "SCALING_REQUIRED" if any_scaling_required else "WITHIN_LIMIT",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "directions": rows,
    }


def _static_direction_for_spectrum(forces, rs_case, axis):
    """Bind a spectrum case to its own ~Static counterpart; never reuse another pair."""
    wanted = "~Static" + str(rs_case)
    directions = [item for item in (forces.get("directions") or ()) if isinstance(item, dict)]
    exact = next(
        (item for item in directions if item.get("case") == wanted and item.get("axis") == axis),
        None,
    )
    if exact is not None:
        return exact
    matches = [
        item for item in directions
        if item.get("axis") == axis and str(item.get("case") or "").endswith(str(rs_case))
    ]
    if len(matches) == 1:
        return matches[0]
    axis_matches = [item for item in directions if item.get("axis") == axis]
    return axis_matches[0] if len(axis_matches) == 1 else None


def _governing_required_scale(rows, axis):
    values = []
    for row in rows:
        if row.get("axis") != axis:
            continue
        number = _number(row.get("required_scale_factor"))
        if number is not None:
            values.append(number)
    if not values:
        return None
    return str(max(values))


def discover_equivalent_static_cases(
    defined_cases,
    spectrum_cases=(),
    *,
    profile_static_cases=(),
    seismic_static_cases=(),
):
    """Discover primary equivalent-static cases without project-name literals."""
    names = [str(c) for c in (defined_cases or ()) if c]
    name_set = set(names)
    spectra = [str(c) for c in (spectrum_cases or ()) if c]
    found: list[str] = []
    for spectrum in spectra:
        candidate = "~Static" + spectrum
        if candidate in name_set and candidate not in found:
            found.append(candidate)
    if found:
        return tuple(found)
    for name in names:
        if not name.startswith("~Static"):
            continue
        if "+Ecc" in name or "-Ecc" in name:
            continue
        if name not in found:
            found.append(name)
    if found:
        return tuple(found)
    for name in (str(c) for c in (profile_static_cases or ()) if c):
        if name in name_set and name not in found:
            found.append(name)
    if found:
        return tuple(found)
    for name in (str(c) for c in (seismic_static_cases or ()) if c):
        if name in name_set and name not in found:
            found.append(name)
    return tuple(found)


def _packet_tables(packet):
    if not packet:
        return {}, "Same-solution Base Reactions and Story Forces were not supplied"
    verify(packet)
    record = packet["capture"]
    verify(record)
    return record.get("table_reads", {}) or {}, None


def _base_reaction_row(tables, case, case_type):
    capture = tables.get("Base Reactions") or {}
    rows = capture.get("rows") or []
    matching = [
        row for row in rows
        if isinstance(row, dict) and row.get("OutputCase") == case and row.get("CaseType") == case_type
    ]
    if not matching:
        return None
    maxima = [row for row in matching if str(row.get("StepType") or "") in ("Max", "Maximum")]
    chosen = maxima[0] if maxima else matching[0]
    return chosen


def project_native_storey_forces(packet, *, spectrum_cases=(), static_cases=(), weights=None):
    """Fill V07 storey shears from captured equivalent-static Base Reactions and Story Forces."""
    tables, issue = _packet_tables(packet)
    if issue or not tables:
        return None
    solved = packet.get("solved_cases") or []
    defined = list(solved) if isinstance(solved, (list, tuple)) else []
    cases = tuple(static_cases) or discover_equivalent_static_cases(defined, spectrum_cases)
    if not cases:
        captured_static = []
        for row in ((tables.get("Base Reactions") or {}).get("rows") or []):
            name = row.get("OutputCase") if isinstance(row, dict) else None
            if (isinstance(row, dict) and row.get("CaseType") == "LinStatic" and name
                    and (not defined or name in defined) and name not in captured_static):
                captured_static.append(name)
        cases = tuple(captured_static)
    if not cases:
        return None
    weight_by_story = {}
    if isinstance(weights, dict):
        for row in weights.get("results") or ():
            if isinstance(row, dict) and row.get("story") and row.get("individual_seismic_weight_kn_candidate") is not None:
                weight_by_story[str(row["story"])] = row.get("individual_seismic_weight_kn_candidate")
    directions = []
    expected_rows = 0
    for case in cases:
        reaction_row = _base_reaction_row(tables, case, "LinStatic")
        if reaction_row is None:
            continue
        fx = _number(reaction_row.get("FX"))
        fy = _number(reaction_row.get("FY"))
        if (fx is None or abs(fx) <= Decimal("1e-9")) and (fy is None or abs(fy) <= Decimal("1e-9")):
            continue
        axis = "X" if fx is not None and (fy is None or abs(fx) >= abs(fy)) else "Y"
        reaction = fx if axis == "X" else fy
        story_rows = [
            row for row in ((tables.get("Story Forces") or {}).get("rows") or [])
            if isinstance(row, dict) and row.get("OutputCase") == case and row.get("Location") == "Bottom"
        ]
        loads = []
        component = "V" + axis
        for row in story_rows:
            story = row.get("Story")
            cut = _number(row.get(component))
            loads.append({
                "story": story,
                "wi_kn": str(weight_by_story[story]) if story in weight_by_story else None,
                "cut_kn": _delta(cut),
                "etabs_fi_kn": None,
                "_cut": cut,
            })
        if loads:
            first_abs = abs(loads[0]["_cut"]) if loads[0]["_cut"] is not None else Decimal(0)
            last_abs = abs(loads[-1]["_cut"]) if loads[-1]["_cut"] is not None else Decimal(0)
            ordered = loads if first_abs >= last_abs else list(reversed(loads))
            above = Decimal(0)
            for row in reversed(ordered):
                bottom = row["_cut"]
                row["etabs_fi_kn"] = _delta(above - bottom if bottom is not None else None)
                above = bottom if bottom is not None else above
            loads = ordered
        for row in loads:
            row.pop("_cut", None)
        expected_rows += len(loads)
        directions.append({
            "axis": axis,
            "case": case,
            "equivalent_base_shear_kn": str(abs(reaction)) if reaction is not None else None,
            "reaction_kn": _delta(reaction),
            "rows": loads,
        })
    if not directions:
        return None
    return {
        "method": "NATIVE_EQUIVALENT_STATIC_TABLES",
        "generation": packet.get("generation"),
        "capture_sha256": packet.get("payload_sha256"),
        "source_issue": issue,
        "expected_rows": expected_rows,
        "directions": directions,
        "static_cases": list(cases),
    }


def evaluate_native_modal_base_shear_scaling(packet, forces, *, spectrum_pairs=()):
    """Compute V08 beta once from native static and spectrum base shears."""
    if not forces or not packet:
        return None
    tables, issue = _packet_tables(packet)
    if issue or not tables:
        return None
    rs_defs = {}
    rs_table = tables.get("Load Case Definitions - Response Spectrum") or {}
    for row in rs_table.get("rows") or ():
        if isinstance(row, dict) and row.get("Name") is not None:
            rs_defs[str(row["Name"])] = row
    pairs = list(spectrum_pairs)
    if not pairs:
        u1 = sorted(name for name, row in rs_defs.items() if row.get("LoadName") == "U1")
        u2 = sorted(name for name, row in rs_defs.items() if row.get("LoadName") == "U2")
        for x_name in u1:
            stem = x_name[:-1] if x_name[-1:].upper() == "X" else x_name
            match = next((y for y in u2 if y[:-1] == stem and y[-1:].upper() == "Y"), None)
            if match:
                pairs.append((x_name, match))
        if not pairs and u1 and u2:
            pairs.append((u1[0], u2[0]))
    governing_gamma_e = "0.90"
    gamma_e_basis = (
        "TBDY 2018 §4.8.4.1 fail-closed conservative gamma_E=0.90; "
        "A1/B2/B3 irregularity inventory and basement-boundary qualification "
        "are not yet formally closed (inventory_complete=False)."
    )
    rows = []
    for pair in pairs:
        for axis, rs_case in (("X", pair[0]), ("Y", pair[1])):
            direction = _static_direction_for_spectrum(forces, rs_case, axis)
            if not isinstance(direction, dict):
                continue
            vte = _number(direction.get("equivalent_base_shear_kn"))
            modal_row = _base_reaction_row(tables, rs_case, "LinRespSpec")
            if modal_row is None or vte is None or vte <= 0:
                continue
            v_modal_signed = _number(modal_row.get("F" + axis))
            if v_modal_signed is None:
                continue
            v_modal = abs(v_modal_signed)
            if v_modal <= 0:
                continue
            branch_090 = eq_4_31_base_scale(
                equivalent_base_shear_kn=str(vte),
                modal_base_shear_kn=str(v_modal),
                irregularity_A1_B2_B3_any=True,
                irregularity_inventory_complete=True,
                basement_boundary_qualified=True,
            )
            required_factor = Decimal(str(branch_090["required_scale_factor"]))
            rs_def = rs_defs.get(rs_case) or {}
            applied_sf = _number(rs_def.get("TransAccSF"))
            rows.append({
                "axis": axis,
                "modal_case": rs_case,
                "static_case": direction.get("case"),
                "equivalent_base_shear_kn": str(vte),
                "modal_base_shear_kn": str(v_modal),
                "modal_to_equivalent_ratio": str(v_modal / vte),
                "governing_gamma_e": governing_gamma_e,
                "minimum_modal_base_shear_kn": str(branch_090.get("minimum_modal_base_shear_kn")),
                "required_scale_factor": str(required_factor),
                "scaling_required": required_factor > Decimal(1),
                "applied_trans_acc_sf": str(applied_sf) if applied_sf is not None else None,
                "recommended_trans_acc_sf": str(applied_sf * required_factor) if applied_sf is not None and applied_sf > 0 else None,
                "status": "SCALING_REQUIRED" if required_factor > Decimal(1) else "WITHIN_LIMIT",
            })
    if not rows:
        return None
    any_scaling_required = any(row["scaling_required"] for row in rows)
    beta_x = _governing_required_scale(rows, "X")
    beta_y = _governing_required_scale(rows, "Y")
    return {
        "schema": "tbdy.next.modal-base-shear-scaling.v1",
        "code_ref": "TBDY 2018 §4.8.4.1 / Eq. 4.31",
        "generation": forces.get("generation") or packet.get("generation"),
        "capture_sha256": packet.get("payload_sha256"),
        "evaluated_directions": len(rows),
        "expected_directions": 2 * max(len(pairs), 1),
        "governing_gamma_e": governing_gamma_e,
        "gamma_e_basis": gamma_e_basis,
        "beta_x": beta_x,
        "beta_y": beta_y,
        "any_scaling_required": any_scaling_required,
        "status": "SCALING_REQUIRED" if any_scaling_required else "WITHIN_LIMIT",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "directions": rows,
        "source_issue": issue,
    }
