"""Compare a published drift table with the existing TBDY effective-drift calculation."""

from decimal import Decimal
from hashlib import sha256
import json
import re

from ..normative_basis import eq_4_34_effective_drift


def _printed(text, *, allow_zero=False):
    """Trailing decimal places specify the resolution of a printed source value."""
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,10})?", text):
        raise ValueError("Drift reference requires a printed unsigned decimal")
    value = Decimal(text)
    if value == 0 and not allow_zero:
        raise ValueError("Drift reference requires a positive value")
    return value


def _half_unit(value):
    return Decimal(5).scaleb(value.as_tuple().exponent - 1)


def _compare_row(document, row):
    direction = row["direction"]
    height = _printed(row["height_m"])
    reduced = _printed(row["reduced_mm"], allow_zero=True)
    printed_effective = _printed(row["effective_mm"], allow_zero=True)
    printed_ratio = _printed(row["ratio"], allow_zero=True)
    response = _printed(document["R"][direction])
    importance = _printed(document["I"])
    spectrum_ratio = _printed(document["lambda"][direction])
    calculation = eq_4_34_effective_drift(
        reduced_relative_displacement_m=reduced / 1000, story_height_m=height,
        R=response, importance_factor=importance, lambda_dd3_dd2=spectrum_ratio,
        material=document["material"], wall_connection=document["connection"],
        flexible_wall_capacity_documented=document.get("flexible_capacity_documented") is True,
    )
    effective = Decimal(calculation["effective_relative_displacement_m"]) * 1000
    ratio = Decimal(calculation["lambda_effective_drift_over_height"])
    limit = Decimal(calculation["limit"])

    # A single effective displacement must satisfy all three printed rounding intervals.
    half_reduced_as_effective = _half_unit(reduced) * response / importance
    ratio_to_mm = 1000 * height / spectrum_ratio
    lower = max(Decimal(0), effective - half_reduced_as_effective, printed_effective - _half_unit(printed_effective),
                (printed_ratio - _half_unit(printed_ratio)) * ratio_to_mm)
    upper = min(effective + half_reduced_as_effective, printed_effective + _half_unit(printed_effective),
                (printed_ratio + _half_unit(printed_ratio)) * ratio_to_mm)
    agrees = lower <= upper and limit == _printed(document["reported_limit"])
    return {
        "member": row["member"], "height_m": str(height), "reduced_mm": str(reduced),
        "R": str(response), "I": str(importance), "lambda_factor": str(spectrum_ratio),
        "effective_mm": str(effective), "pdf_effective_mm": str(printed_effective),
        "ratio": str(ratio), "pdf_ratio": str(printed_ratio), "difference": str(ratio - printed_ratio),
        "limit": str(limit), "within_limit": ratio <= limit,
        "status": "AGREES_AT_PRINTED_PRECISION" if agrees else "DISAGREES",
    }


def compare_drift_reports(packet):
    """The storey roster fixes the denominator independently of successfully read rows."""
    if packet.get("schema") != "tbdy.next.drift-report-input.v1" or not isinstance(packet.get("documents"), list) or not packet["documents"]:
        raise ValueError("Drift reference documents are required")
    results = []
    names = set()
    for doc in packet["documents"]:
        name = doc["report"]
        stories = doc["stories"]
        if (not isinstance(name, str) or not name.strip() or name in names or not doc["project"]
                or not re.fullmatch("[0-9a-f]{64}", doc["pdf_sha256"])
                or any(type(doc[k]) is not int or doc[k] < 1 for k in ("page", "basis_page"))
                or not isinstance(stories, list) or not stories
                or not all(isinstance(s, str) and s.strip() for s in stories) or len(set(stories)) != len(stories)):
            raise ValueError("Drift report identity, pages or storey roster is invalid")
        names.add(name)
        expected = [(story, direction, eccentricity) for story in stories
                    for direction in ("X", "Y") for eccentricity in ("+5%", "-5%")]
        available = {}
        for row in doc["rows"]:
            key = (row["story"], row["direction"], row["eccentricity"])
            if key not in expected or key in available or not row["member"]:
                raise ValueError("Drift report has an unexpected or duplicate row")
            available[key] = row
        for story, direction, eccentricity in expected:
            item = {"report": name, "project": doc["project"], "page": doc["page"], "story": story,
                    "direction": direction, "eccentricity": eccentricity, "status": "MISSING_SOURCE_ROW"}
            row = available.get((story, direction, eccentricity))
            if row is not None:
                item.update(_compare_row(doc, row))
            results.append(item)

    raw = json.dumps(packet, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    return {
        "schema": "tbdy.next.drift-report-comparison.v1", "reference_sha256": sha256(raw).hexdigest(),
        "input": packet, "expected": len(results), "compared": sum("ratio" in r for r in results),
        "agreed": sum(r["status"] == "AGREES_AT_PRINTED_PRECISION" for r in results), "rows": results,
    }
