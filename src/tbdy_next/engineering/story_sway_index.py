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

SCHEMA = "tbdy.next.story-sway-index.v1"
REQUIRED_DRIFT_POPULATION = "AVERAGE_STORY_DRIFT"
NEAR_LIMIT_RATIO = 0.90
HOLD_CLASSIFICATION = "HOLD_PENDING_S2_SWAY_RULE_CARD_AND_S5_WALL_QUALIFICATION"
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


def evaluate_story_sway_index(
    rows: Sequence[Mapping[str, Any]],
    *,
    model_id: str | None = None,
    analysis_generation_proven: bool = False,
) -> dict[str, Any]:
    """Compute per-storey, per-direction TS 500 Eq. 7.13 numerical Q outcomes (fail-closed)."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not rows:
        raise StorySwayIndexError("SWAY_INDEX_ROWS_REQUIRED")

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
            "engineering_classification": HOLD_CLASSIFICATION,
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

    # Governing max phi_q per (story, direction); preserve held storeys explicitly.
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in results:
        if isinstance(row["story"], str) and isinstance(row["direction"], str):
            grouped.setdefault((row["story"], row["direction"]), []).append(row)
    by_story: list[dict[str, Any]] = []
    branches_seen: set[str] = set()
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
                    "engineering_classification": HOLD_CLASSIFICATION,
                }
            )
            continue
        gov = max(evaluated_items, key=lambda r: r["phi_q"])
        branches_seen.add(gov["numerical_branch"])
        by_story.append(
            {
                "story": story,
                "direction": direction,
                "phi_q_max": gov["phi_q"],
                "governing_combination_id": gov["combination_id"],
                "numerical_branch": gov["numerical_branch"],
                "near_limit_warning": gov["near_limit_warning"],
                "status": "NUMERICAL_THRESHOLD_EVALUATED",
                "engineering_classification": HOLD_CLASSIFICATION,
            }
        )

    counts = dict(sorted(Counter(r["status"] for r in results).items()))
    evaluated = counts.get("NUMERICAL_THRESHOLD_EVALUATED", 0)
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "model_id": model_id,
        "analysis_generation_proven": bool(analysis_generation_proven),
        "expected": len(results),
        "evaluated": evaluated,
        "held": len(results) - evaluated,
        "mixed_storey_system": len(branches_seen) > 1,
        "counts": counts,
        "rows": results,
        "by_story": by_story,
        "engineering_classification": HOLD_CLASSIFICATION,
        "motor_sway_policy_changed": False,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    payload["result_sha256"] = digest(payload)
    return payload
