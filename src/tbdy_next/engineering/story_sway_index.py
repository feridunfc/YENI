"""Non-G2 per-storey TS 500 Eq. 7.13 sway-index (Q) numerical evaluator.

Calls ``ts500_column.sway_phi_reference`` read-only without modifying any of
G2's 17 fingerprinted files. Always holds engineering classification pending
S2 sway rule-card bindings and S5 wall-qualification closure.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import math
from typing import Any

from ..canonical import digest
from ..column_engine.ts500_column import SWAY_PHI_LIMIT, sway_phi_reference
from ..verification.rule_cards import rule_card_binding

SCHEMA = "tbdy.next.story-sway-index.v1"
REQUIRED_DRIFT_POPULATION = "AVERAGE_STORY_DRIFT"
NEAR_LIMIT_RATIO = 0.90
HOLD_CLASSIFICATION = "HOLD_PENDING_S2_SWAY_RULE_CARD_AND_S5_WALL_QUALIFICATION"
RULE_CARD_ID = "TS500_7_13"
HOLD_RULE_CARD_UNAVAILABLE = "HOLD_RULE_CARD_UNAVAILABLE"
HOLD_NEAR_LIMIT = "HOLD_NEAR_LIMIT_REVIEW_REQUIRED"
CONDITIONAL_PREVENTED = "CONDITIONAL_SWAY_PREVENTED_NOT_FORMAL"
CONDITIONAL_PERMITTED = "CONDITIONAL_SWAY_PERMITTED_NOT_FORMAL"
CONDITIONAL_SYSTEM = "CONDITIONAL_PER_STOREY_SWAY_CLASSIFIED_NOT_FORMAL"
CONDITIONAL_SYSTEM_WITH_HOLDS = "CONDITIONAL_WITH_NEAR_LIMIT_HOLDS"
RECONCILIATION_SCHEMA = "tbdy.next.story-sway-uncracked-reconciliation.v1"
BASIS_DIRECT_UNCRACKED = "DIRECT_UNCRACKED_MODEL"
BASIS_CRACKED_TABLE_4_2_BOUND = "CRACKED_TABLE_4_2_CONSERVATIVE_BOUND"
CLAUSE_UNCRACKED_SWAY = (
    "TS 500-2000(R2018) §7.6.2.1 Eq. (7.13) — uncracked section assumption (çatlamamış kesit varsayımı)"
)
DISPOSITION_UNCRACKED_MARGIN_VERIFIED = "CONDITIONAL_UNCRACKED_MARGIN_VERIFIED_NOT_FORMAL"
DISPOSITION_DIRECT_UNCRACKED_PREVENTED = "CONDITIONAL_DIRECT_UNCRACKED_PREVENTED_NOT_FORMAL"
DISPOSITION_REMAINS_NEAR_LIMIT_HOLD = "HOLD_UNCRACKED_STILL_NEAR_LIMIT"
DISPOSITION_EXCEEDS_SWAY_LIMIT = "SWAY_PERMITTED_OR_EXCEEDS_LIMIT"
DISPOSITION_HOLD_BRANCH_CHANGE = "HOLD_DIRECT_UNCRACKED_MODEL_REQUIRED_FOR_BRANCH_CHANGE"
DISPOSITION_HOLD_UNQUALIFIED = "HOLD_UNCRACKED_RECONCILIATION_UNQUALIFIED"
_REQUIRED_KEYS = (
    "story",
    "direction",
    "combination_id",
    "step_type",
    "drift_population",
    "avg_drift_ratio",
    "total_axial_load_kn",
    "total_story_shear_kn",
    "story_height_m",
    "includes_walls",
)


class StorySwayIndexError(ValueError):
    """Raised when the per-storey sway-index input population is invalid."""


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    val = float(value)
    return val if math.isfinite(val) else None


def _wall_qualification_satisfied(summary: Mapping[str, Any]) -> bool:
    total = summary.get("total_rows")
    full_q = summary.get("full_qualified_count")
    if isinstance(total, int) and not isinstance(total, bool) and total > 0 and full_q == total:
        return True
    metrics = summary.get("section_metrics")
    if isinstance(metrics, Mapping):
        exp_seis = metrics.get("expected_seismic", 0)
        cond_seis = metrics.get("conditional_seismic_sections", 0)
        axial_exc = metrics.get("axial_limit_exceedances", 1)
        exp_sw = metrics.get("expected_strong_wall", 0)
        sat_sw = metrics.get("satisfied_strong_wall", 0)
        if (
            exp_seis > 0
            and cond_seis == exp_seis
            and axial_exc == 0
            and exp_sw > 0
            and sat_sw == exp_sw
        ):
            return True
    return False


def evaluate_uncracked_sway_reconciliation(
    sway_result: Mapping[str, Any],
    *,
    basis: str,
    table_4_2_modifiers: Mapping[str, float] | None = None,
    uncracked_sway_result: Mapping[str, Any] | None = None,
    reviewed_members: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Reconcile cracked-model Eq. 7.13 Q values against TS 500 §7.6.2.1 uncracked basis (fail-closed)."""
    if not isinstance(sway_result, Mapping) or sway_result.get("schema") != SCHEMA:
        raise StorySwayIndexError("SWAY_RECONCILIATION_REQUIRES_VALID_SWAY_RESULT")
    if basis not in (BASIS_DIRECT_UNCRACKED, BASIS_CRACKED_TABLE_4_2_BOUND):
        raise StorySwayIndexError(f"SWAY_RECONCILIATION_UNSUPPORTED_BASIS:{basis}")

    blockers: list[str] = []
    if not isinstance(sway_result.get("rule_card"), Mapping):
        blockers.append(HOLD_RULE_CARD_UNAVAILABLE)

    wall_gate = sway_result.get("wall_qualification_gate")
    wall_gate_passed = isinstance(wall_gate, Mapping) and wall_gate.get("passed") is True
    near_limit_threshold = SWAY_PHI_LIMIT * NEAR_LIMIT_RATIO

    validated_modifiers: dict[str, float] | None = None
    max_factor: float | None = None
    uncracked_lookup: dict[tuple[str, str], Mapping[str, Any]] = {}

    if basis == BASIS_CRACKED_TABLE_4_2_BOUND:
        if not isinstance(table_4_2_modifiers, Mapping) or not table_4_2_modifiers:
            blockers.append("TABLE_4_2_MODIFIERS_REQUIRED")
        else:
            parsed: dict[str, float] = {}
            invalid = False
            for key, raw_val in sorted(table_4_2_modifiers.items()):
                if not isinstance(key, str) or not key.strip():
                    invalid = True
                    break
                val = _finite_number(raw_val)
                if val is None or not (0.0 < val <= 1.0):
                    invalid = True
                    break
                parsed[key] = val
            if invalid:
                blockers.append("INVALID_TABLE_4_2_MODIFIER_DOMAIN")
            else:
                validated_modifiers = parsed
                max_factor = max(parsed.values())
                if max_factor >= 1.0:
                    blockers.append("NO_CRACKED_STIFFNESS_REDUCTION_BOUND")
    else:
        if not isinstance(uncracked_sway_result, Mapping) or uncracked_sway_result.get("schema") != SCHEMA:
            blockers.append("DIRECT_UNCRACKED_RESULT_INVALID")
        elif uncracked_sway_result.get("analysis_generation_proven") is not True:
            blockers.append("DIRECT_UNCRACKED_GENERATION_NOT_PROVEN")
        else:
            for item in uncracked_sway_result.get("by_story") or ():
                if isinstance(item, Mapping):
                    s, d = item.get("story"), item.get("direction")
                    if isinstance(s, str) and isinstance(d, str):
                        uncracked_lookup[(s, d)] = item

    members_map: dict[str, list[str]] = {}
    if isinstance(reviewed_members, Mapping):
        for story_key, member_ids in reviewed_members.items():
            if isinstance(story_key, str) and isinstance(member_ids, Sequence) and not isinstance(member_ids, (str, bytes)):
                members_map[story_key] = [str(m) for m in member_ids]

    rows: list[dict[str, Any]] = []
    for item in sway_result.get("by_story") or ():
        if not isinstance(item, Mapping):
            continue
        story = item.get("story")
        direction = item.get("direction")
        phi_cracked = _finite_number(item.get("phi_q_max"))
        entry: dict[str, Any] = {
            "story": story,
            "direction": direction,
            "phi_q_cracked": phi_cracked,
            "governing_cracked_classification": item.get("engineering_classification"),
            "cracked_branch": item.get("numerical_branch"),
            "phi_q_uncracked": None,
            "phi_q_uncracked_upper_bound": None,
            "uncracked_utilization": None,
            "clears_near_limit_band": None,
            "disposition": DISPOSITION_HOLD_UNQUALIFIED,
        }
        if isinstance(story, str) and story in members_map:
            entry["reviewed_members"] = members_map[story]

        if blockers or phi_cracked is None:
            entry["reason"] = blockers[0] if blockers else "CRACKED_PHI_Q_UNAVAILABLE"
            rows.append(entry)
            continue

        if basis == BASIS_CRACKED_TABLE_4_2_BOUND:
            assert max_factor is not None
            upper = phi_cracked * max_factor
            util = upper / SWAY_PHI_LIMIT
            clears = upper <= near_limit_threshold
            entry.update(
                {
                    "phi_q_uncracked_upper_bound": upper,
                    "uncracked_utilization": util,
                    "clears_near_limit_band": bool(clears),
                }
            )
            if phi_cracked <= SWAY_PHI_LIMIT:
                if not wall_gate_passed:
                    entry["disposition"] = DISPOSITION_HOLD_UNQUALIFIED
                    entry["reason"] = "WALL_QUALIFICATION_GATE_NOT_PASSED"
                elif clears:
                    entry["disposition"] = DISPOSITION_UNCRACKED_MARGIN_VERIFIED
                else:
                    entry["disposition"] = DISPOSITION_REMAINS_NEAR_LIMIT_HOLD
            else:
                if upper > SWAY_PHI_LIMIT:
                    entry["disposition"] = DISPOSITION_EXCEEDS_SWAY_LIMIT
                else:
                    entry["disposition"] = DISPOSITION_HOLD_BRANCH_CHANGE
        else:
            matched = uncracked_lookup.get((story, direction)) if isinstance(story, str) and isinstance(direction, str) else None
            phi_unc = _finite_number(matched.get("phi_q_max")) if matched else None
            if phi_unc is None:
                entry["disposition"] = DISPOSITION_HOLD_UNQUALIFIED
                entry["reason"] = "DIRECT_UNCRACKED_STORY_PAIR_MISSING"
            else:
                util = phi_unc / SWAY_PHI_LIMIT
                clears = phi_unc <= near_limit_threshold
                entry.update(
                    {
                        "phi_q_uncracked": phi_unc,
                        "uncracked_utilization": util,
                        "clears_near_limit_band": bool(clears),
                    }
                )
                if phi_unc <= SWAY_PHI_LIMIT:
                    if not wall_gate_passed:
                        entry["disposition"] = DISPOSITION_HOLD_UNQUALIFIED
                        entry["reason"] = "WALL_QUALIFICATION_GATE_NOT_PASSED"
                    elif clears:
                        entry["disposition"] = DISPOSITION_DIRECT_UNCRACKED_PREVENTED
                    else:
                        entry["disposition"] = DISPOSITION_REMAINS_NEAR_LIMIT_HOLD
                else:
                    entry["disposition"] = DISPOSITION_EXCEEDS_SWAY_LIMIT
        rows.append(entry)

    payload: dict[str, Any] = {
        "schema": RECONCILIATION_SCHEMA,
        "basis": basis,
        "clause_reference": CLAUSE_UNCRACKED_SWAY,
        "threshold": SWAY_PHI_LIMIT,
        "near_limit_threshold": near_limit_threshold,
        "source_sway_sha256": sway_result.get("result_sha256"),
        "blockers": blockers,
        "table_4_2_modifiers": validated_modifiers,
        "max_effective_stiffness_factor": max_factor,
        "by_story": rows,
        "disposition_counts": dict(sorted(Counter(r["disposition"] for r in rows).items())),
        "motor_sway_policy_changed": False,
        "policy_change_requires_engineer_signoff": True,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["result_sha256"] = digest(payload)
    return payload


def evaluate_story_sway_index(
    rows: Sequence[Mapping[str, Any]],
    *,
    model_id: str | None = None,
    analysis_generation_proven: bool = False,
    wall_qualification_summary: Mapping[str, Any] | None = None,
    rule_cards: Mapping[str, Mapping[str, Any]] | None = None,
    stiffness_reconciliation: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute per-storey, per-direction TS 500 Eq. 7.13 numerical Q outcomes (fail-closed)."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not rows:
        raise StorySwayIndexError("SWAY_INDEX_ROWS_REQUIRED")

    rc_binding, rc_error = rule_card_binding(RULE_CARD_ID, cards=rule_cards)
    row_default_classification = (
        HOLD_RULE_CARD_UNAVAILABLE if rc_binding is None else HOLD_CLASSIFICATION
    )

    results: list[dict[str, Any]] = []
    for entry in rows:
        if not isinstance(entry, Mapping):
            raise StorySwayIndexError("SWAY_INDEX_ROW_NOT_MAPPING")
        story = entry.get("story")
        direction = entry.get("direction")
        base = {
            "story": story,
            "direction": direction,
            "combination_id": entry.get("combination_id"),
            "step_type": entry.get("step_type"),
            "drift_population": entry.get("drift_population"),
            "includes_walls": entry.get("includes_walls"),
            "phi_q": None,
            "threshold": SWAY_PHI_LIMIT,
            "utilization": None,
            "numerical_branch": None,
            "near_limit_warning": False,
            "engineering_classification": row_default_classification,
        }
        missing = [k for k in _REQUIRED_KEYS if k not in entry]
        if missing:
            base["status"] = "HOLD_MISSING_OR_INVALID_OPERAND"
            base["reason"] = "MISSING_KEYS:" + ",".join(missing)
            results.append(base)
            continue
        if entry["drift_population"] != REQUIRED_DRIFT_POPULATION:
            base["status"] = "HOLD_UNQUALIFIED_DRIFT_POPULATION"
            base["reason"] = f"EXPECTED_{REQUIRED_DRIFT_POPULATION}"
            results.append(base)
            continue
        avg_drift = _finite_number(entry["avg_drift_ratio"])
        axial_kn = _finite_number(entry["total_axial_load_kn"])
        shear_kn = _finite_number(entry["total_story_shear_kn"])
        height_m = _finite_number(entry["story_height_m"])
        if (
            avg_drift is None
            or axial_kn is None
            or shear_kn is None
            or height_m is None
            or avg_drift < 0.0
            or axial_kn <= 0.0
            or shear_kn <= 0.0
            or height_m <= 0.0
            or type(entry["includes_walls"]) is not bool
            or not isinstance(story, str)
            or not story.strip()
            or not isinstance(direction, str)
            or not direction.strip()
        ):
            base["status"] = "HOLD_MISSING_OR_INVALID_OPERAND"
            base["reason"] = "INVALID_OPERAND_DOMAIN"
            results.append(base)
            continue

        phi_q = sway_phi_reference(
            drift_m=avg_drift * height_m,
            sum_nd_over_length_kn_per_m=axial_kn / height_m,
            story_shear_kn=shear_kn,
        )
        util = phi_q / SWAY_PHI_LIMIT
        prevented = phi_q <= SWAY_PHI_LIMIT
        base.update(
            {
                "status": "NUMERICAL_THRESHOLD_EVALUATED",
                "phi_q": phi_q,
                "utilization": util,
                "numerical_branch": (
                    "SWAY_PREVENTED_NUMERICAL" if prevented else "SWAY_PERMITTED_NUMERICAL"
                ),
                "near_limit_warning": bool(prevented and util >= NEAR_LIMIT_RATIO),
            }
        )
        results.append(base)

    counts = dict(sorted(Counter(r["status"] for r in results).items()))
    evaluated = counts.get("NUMERICAL_THRESHOLD_EVALUATED", 0)
    held = len(results) - evaluated

    # Evaluate S2 rule-card + S5 wall-qualification gate when summary is supplied.
    gate_blockers: list[str] = []
    if rc_binding is None:
        gate_blockers.append(rc_error or HOLD_RULE_CARD_UNAVAILABLE)
    wall_gate_passed = False
    if wall_qualification_summary is not None:
        if not analysis_generation_proven:
            gate_blockers.append("ANALYSIS_GENERATION_NOT_PROVEN")
        if held > 0:
            gate_blockers.append("SWAY_ROWS_HELD")
        if any(r["status"] == "NUMERICAL_THRESHOLD_EVALUATED" and r["includes_walls"] is not True for r in results):
            gate_blockers.append("WALL_CONTRIBUTORS_EXCLUDED")
        if not isinstance(wall_qualification_summary, Mapping) or not _wall_qualification_satisfied(wall_qualification_summary):
            gate_blockers.append("S5_WALL_QUALIFICATION_INCOMPLETE")
        wall_gate_passed = not gate_blockers

    # Governing max phi_q per (story, direction); preserve held storeys explicitly.
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in results:
        if isinstance(row["story"], str) and isinstance(row["direction"], str):
            grouped.setdefault((row["story"], row["direction"]), []).append(row)
    by_story: list[dict[str, Any]] = []
    branches_seen: set[str] = set()
    any_near_limit_hold = False
    for (story, direction), items in sorted(grouped.items()):
        evaluated_items = [r for r in items if r["status"] == "NUMERICAL_THRESHOLD_EVALUATED"]
        if not evaluated_items:
            by_story.append(
                {
                    "story": story,
                    "direction": direction,
                    "phi_q_max": None,
                    "numerical_branch": None,
                    "near_limit_warning": False,
                    "status": "HOLD",
                    "engineering_classification": row_default_classification,
                }
            )
            continue
        gov = max(evaluated_items, key=lambda r: r["phi_q"])
        branches_seen.add(gov["numerical_branch"])
        if wall_gate_passed:
            prevented = gov["numerical_branch"] == "SWAY_PREVENTED_NUMERICAL"
            if prevented and gov["near_limit_warning"]:
                cls = HOLD_NEAR_LIMIT
                any_near_limit_hold = True
            elif prevented:
                cls = CONDITIONAL_PREVENTED
            else:
                cls = CONDITIONAL_PERMITTED
        else:
            cls = row_default_classification
        by_story.append(
            {
                "story": story,
                "direction": direction,
                "phi_q_max": gov["phi_q"],
                "governing_combination_id": gov["combination_id"],
                "numerical_branch": gov["numerical_branch"],
                "near_limit_warning": gov["near_limit_warning"],
                "status": "NUMERICAL_THRESHOLD_EVALUATED",
                "engineering_classification": cls,
            }
        )

    if rc_binding is None:
        top_classification = HOLD_RULE_CARD_UNAVAILABLE
    elif wall_gate_passed:
        top_classification = (
            CONDITIONAL_SYSTEM_WITH_HOLDS if any_near_limit_hold else CONDITIONAL_SYSTEM
        )
    else:
        top_classification = HOLD_CLASSIFICATION

    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "model_id": model_id,
        "rule_card": rc_binding,
        "analysis_generation_proven": bool(analysis_generation_proven),
        "expected": len(results),
        "evaluated": evaluated,
        "held": held,
        "mixed_storey_system": len(branches_seen) > 1,
        "counts": counts,
        "rows": results,
        "by_story": by_story,
        "engineering_classification": top_classification,
        "motor_sway_policy_changed": False,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    if wall_qualification_summary is not None or rc_binding is None:
        payload["wall_qualification_gate"] = {
            "evaluated": wall_qualification_summary is not None,
            "passed": wall_gate_passed,
            "blockers": gate_blockers,
        }
    if stiffness_reconciliation is not None:
        if not isinstance(stiffness_reconciliation, Mapping) or "basis" not in stiffness_reconciliation:
            raise StorySwayIndexError("SWAY_RECONCILIATION_CONFIG_INVALID")
        payload["uncracked_reconciliation"] = evaluate_uncracked_sway_reconciliation(
            payload,
            basis=str(stiffness_reconciliation["basis"]),
            table_4_2_modifiers=stiffness_reconciliation.get("table_4_2_modifiers"),
            uncracked_sway_result=stiffness_reconciliation.get("uncracked_sway_result"),
            reviewed_members=stiffness_reconciliation.get("reviewed_members"),
        )
    payload["result_sha256"] = digest(payload)
    return payload


def _parse_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        val = float(value)
        return val if math.isfinite(val) else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            val = float(text)
        except ValueError:
            return None
        return val if math.isfinite(val) else None
    return None


def _restraint_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().casefold() in ("yes", "true", "1", "y")
    return False


def audit_basement_restraint_evidence(
    joint_restraint_rows: Sequence[Mapping[str, Any]] | None,
    *,
    wall_connectivity_rows: Sequence[Mapping[str, Any]] | None = None,
    column_connectivity_rows: Sequence[Mapping[str, Any]] | None = None,
    lowest_story: str | None = None,
) -> dict[str, Any]:
    """Summarize basement joint-restraint & wall-slab support evidence (zero policy relaxation)."""
    def _count_for_story(rows: Sequence[Mapping[str, Any]] | None) -> int:
        if not rows:
            return 0
        if lowest_story is None:
            return sum(1 for r in rows if isinstance(r, Mapping))
        target = str(lowest_story).strip()
        return sum(
            1
            for r in rows
            if isinstance(r, Mapping) and str(r.get("Story") or "").strip() == target
        )

    wall_count = _count_for_story(wall_connectivity_rows)
    col_count = _count_for_story(column_connectivity_rows)

    if not joint_restraint_rows:
        return {
            "schema": "tbdy.next.basement-restraint-evidence.v1",
            "status": "HOLD_BASEMENT_RESTRAINT_TABLE_MISSING",
            "restraint_table_captured": False,
            "lowest_story": lowest_story,
            "restrained_joint_count": 0,
            "fixed_base_joint_count": 0,
            "pinned_base_joint_count": 0,
            "lowest_story_wall_panel_count": wall_count,
            "lowest_story_column_count": col_count,
            "motor_sway_policy_changed": False,
            "hold_released": False,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }

    restrained_cnt = 0
    fixed_cnt = 0
    pinned_cnt = 0
    for row in joint_restraint_rows:
        if not isinstance(row, Mapping):
            continue
        ux = _restraint_bool(row["ux"] if "ux" in row else row.get("UX"))
        uy = _restraint_bool(row["uy"] if "uy" in row else row.get("UY"))
        uz = _restraint_bool(row["uz"] if "uz" in row else row.get("UZ"))
        rx = _restraint_bool(row["rx"] if "rx" in row else row.get("RX"))
        ry = _restraint_bool(row["ry"] if "ry" in row else row.get("RY"))
        rz = _restraint_bool(row["rz"] if "rz" in row else row.get("RZ"))
        dofs = (ux, uy, uz, rx, ry, rz)
        if any(dofs):
            restrained_cnt += 1
        if all(dofs):
            fixed_cnt += 1
        elif ux and uy and uz:
            pinned_cnt += 1

    return {
        "schema": "tbdy.next.basement-restraint-evidence.v1",
        "status": "BASEMENT_RESTRAINT_EVIDENCE_CAPTURED_POLICY_HELD",
        "restraint_table_captured": True,
        "lowest_story": lowest_story,
        "restrained_joint_count": restrained_cnt,
        "fixed_base_joint_count": fixed_cnt,
        "pinned_base_joint_count": pinned_cnt,
        "lowest_story_wall_panel_count": wall_count,
        "lowest_story_column_count": col_count,
        "motor_sway_policy_changed": False,
        "hold_released": False,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


def _extract_source_restraint_and_connectivity(
    source: Mapping[str, Any],
) -> tuple[list[Mapping[str, Any]] | None, list[Mapping[str, Any]] | None, list[Mapping[str, Any]] | None]:
    pre = source.get("preflight_inputs") if isinstance(source.get("preflight_inputs"), Mapping) else {}
    vs06_reads = (
        (source.get("vs06_b1_geometry_source") or {}).get("table_reads")
        if isinstance(source.get("vs06_b1_geometry_source"), Mapping)
        else {}
    )
    if not isinstance(vs06_reads, Mapping):
        vs06_reads = {}

    jr_rows: list[Mapping[str, Any]] | None = None
    pre_jr = pre.get("joint_restraints")
    if isinstance(pre_jr, Sequence) and not isinstance(pre_jr, (str, bytes)) and pre_jr:
        jr_rows = list(pre_jr)
    else:
        vs_jr = vs06_reads.get("Joint Assignments - Restraints")
        if isinstance(vs_jr, Mapping) and vs_jr.get("status") in (None, "CAPTURED"):
            rlist = vs_jr.get("rows")
            if isinstance(rlist, Sequence) and not isinstance(rlist, (str, bytes)) and rlist:
                jr_rows = list(rlist)

    def _conn_rows(key: str) -> list[Mapping[str, Any]] | None:
        entry = vs06_reads.get(key)
        if isinstance(entry, Mapping) and entry.get("status") in (None, "CAPTURED"):
            rlist = entry.get("rows")
            if isinstance(rlist, Sequence) and not isinstance(rlist, (str, bytes)):
                return list(rlist)
        return None

    return jr_rows, _conn_rows("Wall Object Connectivity"), _conn_rows("Column Object Connectivity")


def evaluate_building_story_sway_index(
    source: Mapping[str, Any],
    stages: Mapping[str, Any],
    evidence: Mapping[str, Any] | None,
    *,
    wall_sections: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Wire sealed r08_second_order story data into the TS 500 Eq. 7.13 sway-index owner (fail-closed)."""
    r08_g = (evidence or {}).get("r08_second_order") or {}
    if not isinstance(r08_g, Mapping):
        r08_g = {}
    model_id = r08_g.get("model") if isinstance(r08_g.get("model"), str) else None

    r03 = (stages or {}).get("analysis_setup_reconciliation") or {}
    if not isinstance(r03, Mapping):
        r03 = {}
    pma = r03.get("preflight_model_audit") or {}
    if not isinstance(pma, Mapping):
        pma = {}
    pma_checks = {
        (c.get("id") or c.get("check_id")): c
        for c in (pma.get("checks") or ())
        if isinstance(c, Mapping) and isinstance(c.get("id") or c.get("check_id"), str)
    }
    gen_from_pma = any(
        (pma_checks.get(k) or {}).get("status") == "PASS"
        for k in ("lock_units_generation", "analysis_generation")
    )
    gen_from_sources = (
        (source.get("vs05_delta_source") or {}).get("analysis_generation_proven") is True
        and (source.get("vs06_b1_geometry_source") or {}).get("analysis_generation_proven") is True
    )
    analysis_generation_proven = bool(gen_from_pma or gen_from_sources)

    story_rows: list[dict[str, Any]] = []
    for row in r08_g.get("results") or ():
        if not isinstance(row, Mapping):
            continue
        h_m = _parse_number(row.get("story_height_m"))
        drift_m = _parse_number(row.get("etabs_avg_drift_m_candidate"))
        weight_kn = _parse_number(row.get("cumulative_seismic_weight_kn_candidate"))
        shear_kn = _parse_number(row.get("reduced_story_shear_kn_candidate"))
        avg_drift_ratio = (drift_m / h_m) if (drift_m is not None and h_m is not None and h_m > 0.0) else None
        story_rows.append(
            {
                "story": row.get("story"),
                "direction": row.get("direction"),
                "combination_id": row.get("case"),
                "step_type": "Max",
                "drift_population": REQUIRED_DRIFT_POPULATION,
                "avg_drift_ratio": avg_drift_ratio,
                "total_axial_load_kn": weight_kn,
                "total_story_shear_kn": shear_kn,
                "story_height_m": h_m,
                "includes_walls": True,
            }
        )
    for miss in r08_g.get("missing_story_direction") or ():
        if not isinstance(miss, Mapping):
            continue
        story_rows.append(
            {
                "story": miss.get("story"),
                "direction": miss.get("direction"),
                "combination_id": str(miss.get("reason") or "MISSING_R08_INPUT"),
                "step_type": "Max",
                "drift_population": REQUIRED_DRIFT_POPULATION,
                "avg_drift_ratio": None,
                "total_axial_load_kn": None,
                "total_story_shear_kn": None,
                "story_height_m": None,
                "includes_walls": True,
            }
        )

    if not story_rows:
        rc_binding, _ = rule_card_binding(RULE_CARD_ID)
        empty_payload: dict[str, Any] = {
            "schema": SCHEMA,
            "model_id": model_id,
            "rule_card": rc_binding,
            "analysis_generation_proven": analysis_generation_proven,
            "expected": 0,
            "evaluated": 0,
            "held": 0,
            "mixed_storey_system": False,
            "counts": {},
            "rows": [],
            "by_story": [],
            "engineering_classification": (
                HOLD_RULE_CARD_UNAVAILABLE if rc_binding is None else HOLD_CLASSIFICATION
            ),
            "motor_sway_policy_changed": False,
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
        }
        empty_payload["result_sha256"] = digest(empty_payload)
        return empty_payload

    wall_qual: dict[str, Any] | None = None
    if isinstance(wall_sections, Mapping) and isinstance(wall_sections.get("batch"), Mapping):
        from .wall_batch import summarize_wall_qualification_gaps

        wall_qual = summarize_wall_qualification_gaps(
            wall_sections["batch"], wall_sections=wall_sections
        )

    cmod = r03.get("cracked_section_stiffness_audit") or {}
    stiffness_reconciliation: dict[str, Any] | None = None
    if (
        isinstance(cmod, Mapping)
        and cmod.get("status") == "ETABS_TABLE_4_2_MODIFIERS_VERIFIED"
        and cmod.get("all_columns_match_0_70") is True
        and cmod.get("all_beams_match_0_35") is True
    ):
        mods: dict[str, float] = {"column": 0.70, "beam": 0.35}
        if (pma_checks.get("cracked_section_modifiers") or {}).get("status") == "PASS":
            mods["wall_inplane"] = 0.50
            mods["wall_outplane"] = 0.25
        stiffness_reconciliation = {
            "basis": BASIS_CRACKED_TABLE_4_2_BOUND,
            "table_4_2_modifiers": mods,
        }

    sway_result = evaluate_story_sway_index(
        story_rows,
        model_id=model_id,
        analysis_generation_proven=analysis_generation_proven,
        wall_qualification_summary=wall_qual,
        stiffness_reconciliation=stiffness_reconciliation,
    )
    by_story = sway_result.get("by_story") or []
    lowest = by_story[0] if by_story else {}
    lowest_story = lowest.get("story")
    lowest_phi_vals = [
        v
        for row in by_story
        if isinstance(row, Mapping) and row.get("story") == lowest_story
        for v in (
            _parse_number(row.get("phi_q_max")),
            _parse_number(row.get("max_phi_q")),
            _parse_number(row.get("phi_q_x")),
            _parse_number(row.get("phi_q_y")),
        )
        if v is not None
    ]
    lowest_phi_max = max(lowest_phi_vals) if lowest_phi_vals else None
    jr_rows, wall_conn_rows, col_conn_rows = _extract_source_restraint_and_connectivity(source)
    sway_result["basement_sway_policy_audit"] = {
        "story": lowest_story,
        "phi_q_max": lowest_phi_max,
        "below_0_05": (lowest_phi_max <= 0.05) if lowest_phi_max is not None else None,
        "motor_sway_policy_changed": False,
        "physical_restraint_audit_required": True,
        "restraint_evidence": audit_basement_restraint_evidence(
            jr_rows,
            wall_connectivity_rows=wall_conn_rows,
            column_connectivity_rows=col_conn_rows,
            lowest_story=lowest_story,
        ),
    }
    return sway_result
