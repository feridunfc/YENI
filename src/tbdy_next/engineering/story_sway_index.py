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


def evaluate_story_sway_index(
    rows: Sequence[Mapping[str, Any]],
    *,
    model_id: str | None = None,
    analysis_generation_proven: bool = False,
    wall_qualification_summary: Mapping[str, Any] | None = None,
    rule_cards: Mapping[str, Mapping[str, Any]] | None = None,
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
    payload["result_sha256"] = digest(payload)
    return payload
