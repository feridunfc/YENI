"""Project seismic basis inference hints and engineer-verified input sealer.

Separates model-extracted/inferred hints (always ``verified=False``) from
engineer-verified, SHA-256-sealed project seismic inputs required when custom
spectra or unmodeled occupancy/system parameters prevent full TBDY 2018
derivation from ETABS alone. Never auto-releases engineering approval.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import math
from typing import Any

from ..canonical import digest

SCHEMA = "tbdy.next.project-seismic-basis.v1"

BKS_TO_I: dict[int, float] = {1: 1.5, 2: 1.2, 3: 1.0}
OCCUPANCY_TO_N: dict[str, float] = {
    "residential_office": 0.30,
    "school_public": 0.60,
    "warehouse": 0.80,
}
VALID_SOIL_CLASSES = frozenset({"ZA", "ZB", "ZC", "ZD", "ZE", "ZF"})
VALID_DRIFT_LIMIT_CLASSES = frozenset({"0.008", "0.016"})
VALID_DD_LEVELS = frozenset({"DD-1", "DD-2", "DD-3", "DD-4"})
VALID_LOAD_PATTERN_ROLES = frozenset({
    "dead",
    "super_dead",
    "wall_dead",
    "live",
    "equipment_full_mass",
    "roof_live_excluded",
    "snow",
    "seismic",
    "other",
})

_FORBIDDEN_VERIFIED_BY_TOKENS = (
    "PENDING",
    "UNVERIFIED",
    "REPORT_SEED",
    "DRAFT",
    "PLACEHOLDER",
    "TODO",
)


def _check_verified_by_not_placeholder(verified_by: str) -> None:
    upper = verified_by.upper()
    for tok in _FORBIDDEN_VERIFIED_BY_TOKENS:
        if tok in upper:
            raise ValueError(f"PROJECT_BASIS_PLACEHOLDER_VERIFIED_BY_FORBIDDEN:{tok}")

_MASS_LIVE_TO_HINT: tuple[tuple[float, str, int, float], ...] = (
    (0.30, "residential_office", 3, 1.0),
    (0.60, "school_public", 2, 1.2),
    (0.80, "warehouse", 3, 1.0),
)


def _m(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _pos_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        try:
            value = float(str(value).strip().replace(",", "."))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"INVALID_PROJECT_BASIS_{name.upper()}") from exc
    f = float(value)
    if not math.isfinite(f) or f <= 0.0:
        raise ValueError(f"INVALID_PROJECT_BASIS_{name.upper()}")
    return f


def _opt_pos_float(value: Any, name: str) -> float | None:
    if value is None or value == "":
        return None
    return _pos_float(value, name)


def _opt_tri_bool(value: Any, name: str) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("true", "1", "yes", "evet"):
        return True
    if s in ("false", "0", "no", "hayir", "hayır"):
        return False
    raise ValueError(f"INVALID_PROJECT_BASIS_{name.upper()}")


def compute_dts(sds: float, bks: int) -> str:
    """TBDY 2018 Table 3.2 Earthquake Design Class (DTS)."""
    if bks not in BKS_TO_I:
        raise ValueError("INVALID_BKS")
    suffix = "a" if bks == 1 else ""
    if sds < 0.33:
        return "4" + suffix
    if sds < 0.50:
        return "3" + suffix
    if sds < 0.75:
        return "2" + suffix
    return "1" + suffix


def compute_bys(dts: str, hn_m: float) -> int:
    """TBDY 2018 Table 3.3 Building Height Class (BYS 1–8)."""
    if not math.isfinite(hn_m) or hn_m <= 0.0:
        raise ValueError("INVALID_HN_M")
    d = str(dts).strip().lower()
    if d in ("1", "1a", "2", "2a"):
        thresholds = (70.0, 56.0, 42.0, 28.0, 17.5, 10.5, 7.0)
    elif d in ("3", "3a"):
        thresholds = (91.0, 70.0, 56.0, 42.0, 28.0, 17.5, 10.5)
    elif d in ("4", "4a"):
        thresholds = (105.0, 91.0, 56.0, 42.0, 28.0, 17.5, 10.5)
    else:
        raise ValueError(f"INVALID_DTS:{dts}")
    for idx, limit in enumerate(thresholds, start=1):
        if hn_m > limit:
            return idx
    return 8


def _field_entry(value: Any, provenance: str, *, note: str = "", required: bool = True) -> dict[str, Any]:
    return {
        "value": value,
        "provenance": provenance,
        "verified": False,
        "required": required,
        "note": note,
    }


def infer_project_basis_hints(source_or_summary: Mapping[str, Any]) -> dict[str, Any]:
    """Infer unverified project seismic basis hints from a sealed summary or capture payload."""
    src = _m(source_or_summary)
    pma = _m(src.get("preflight_model_audit"))
    checks = {
        str(c.get("id") or ""): _m(c)
        for c in (pma.get("checks") or ())
        if isinstance(c, Mapping) and c.get("id")
    }
    proj = _m(src.get("project_parameters"))
    phys = _m(src.get("physical_scope"))
    gb = _m(src.get("global_behavior"))
    pre_in = _m(src.get("preflight_inputs"))

    # Inspect Mass Source live load factor
    ms_details = _m(_m(checks.get("mass_source_and_weight")).get("details"))
    live_factor = ms_details.get("live_factor")
    if live_factor is None:
        ms_pre = _m(pre_in.get("mass_source"))
        live_factor = ms_pre.get("live_factor")
    live_f: float | None = None
    if not isinstance(live_factor, bool) and isinstance(live_factor, (int, float)) and math.isfinite(float(live_factor)):
        live_f = float(live_factor)

    # Inspect spectrum curve / SDS
    spec_details = _m(_m(checks.get("spectrum_axis_and_scaling")).get("details"))
    curves = _m(spec_details.get("spectrum_curves"))
    peak_sa: float | None = None
    for cinfo in curves.values():
        cm = _m(cinfo)
        for k in ("peak_sa", "max_sa"):
            v = cm.get(k)
            if not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v)) and float(v) > 0:
                peak_sa = float(v) if peak_sa is None else max(peak_sa, float(v))
    has_custom_curve = bool(curves) and proj.get("Ss") is None and proj.get("S1") is None
    spectrum_source = "CUSTOM_USER_CURVE" if has_custom_curve else ("DECLARED_PARAMETERS" if (proj.get("Ss") is not None and proj.get("S1") is not None) else "UNKNOWN")

    # Infer occupancy / BKS / I from mass source live load factor (NEVER auto-verified!)
    occ_hint = _field_entry(None, "REQUIRED_ENGINEER_INPUT", note="Select TBDY Table 4.3 occupancy class.")
    n_hint = _field_entry(None, "REQUIRED_ENGINEER_INPUT", note="Confirm live-load mass participation n.")
    bks_hint = _field_entry(None, "REQUIRED_ENGINEER_INPUT", note="Confirm TBDY Table 3.1 Building Importance Class (BKS).")
    i_hint = _field_entry(None, "REQUIRED_ENGINEER_INPUT", note="Derived from BKS (1→1.5, 2→1.2, 3→1.0).")
    if live_f is not None:
        for ref_n, occ, bks_val, i_val in _MASS_LIVE_TO_HINT:
            if math.isclose(live_f, ref_n, abs_tol=1e-3):
                occ_hint = _field_entry(occ, "INFERRED_FROM_MASS_SOURCE", note=f"Mass Source live factor ≈ {ref_n:.2f}; confirm building purpose.")
                n_hint = _field_entry(ref_n, "INFERRED_FROM_MASS_SOURCE", note="From Mass Source live multiplier.")
                bks_hint = _field_entry(bks_val, "INFERRED_FROM_MASS_SOURCE", note=f"Suggested default for {occ}; confirm BKS.")
                i_hint = _field_entry(i_val, "INFERRED_FROM_MASS_SOURCE", note=f"Follows suggested BKS={bks_val}.")
                break

    # SDS / Ss / S1 / soil_class
    sds_val = proj.get("SDS")
    if sds_val is not None:
        sds_hint = _field_entry(float(sds_val), "MODEL_EXTRACTED", note="From project_parameters.SDS; verify against AFAD.")
    elif peak_sa is not None:
        sds_hint = _field_entry(round(peak_sa, 4), "INFERRED_FROM_SPECTRUM_CURVE", note="Peak Sa from ETABS spectrum curve; confirm SDS.")
    else:
        sds_hint = _field_entry(None, "REQUIRED_ENGINEER_INPUT", note="Custom spectrum or missing SDS — enter AFAD SDS.")

    ss_hint = _field_entry(proj.get("Ss"), "MODEL_EXTRACTED" if proj.get("Ss") is not None else "REQUIRED_ENGINEER_INPUT", note="Optional if SDS entered directly; required for AFAD traceability." if has_custom_curve else "", required=False)
    s1_hint = _field_entry(proj.get("S1"), "MODEL_EXTRACTED" if proj.get("S1") is not None else "REQUIRED_ENGINEER_INPUT", required=False)
    sd1_hint = _field_entry(proj.get("SD1"), "MODEL_EXTRACTED" if proj.get("SD1") is not None else "REQUIRED_ENGINEER_INPUT", required=False)
    tl_hint = _field_entry(proj.get("TL") or proj.get("tl_s"), "MODEL_EXTRACTED" if (proj.get("TL") or proj.get("tl_s")) is not None else "REQUIRED_ENGINEER_INPUT", note="TBDY horizontal spectrum transition period TL (s), typically 6.0 s or AFAD value.", required=False)
    dd_val = proj.get("DD") or proj.get("dd_level")
    dd_hint = _field_entry(
        str(dd_val).strip().upper() if dd_val else "DD-2",
        "MODEL_EXTRACTED" if dd_val else "DEFAULT_DGT_SCOPE_UNVERIFIED",
        note="New RC buildings under TBDY 2018 Strength-Based Design (DGT) target DD-2; confirm explicitly.",
        required=False,
    )
    soil_hint = _field_entry(proj.get("site_class") or proj.get("soil_class"), "MODEL_EXTRACTED" if (proj.get("site_class") or proj.get("soil_class")) else "REQUIRED_ENGINEER_INPUT", note="ZA..ZF per TBDY Table 2.1.")

    # HN
    hn_val = proj.get("H_N") or proj.get("hn_m")
    if hn_val is not None:
        hn_hint = _field_entry(float(hn_val), "MODEL_EXTRACTED", note="From project_parameters.H_N; verify base-to-roof height.")
    else:
        total_h = phys.get("total_height_m")
        hn_hint = (
            _field_entry(float(total_h), "INFERRED_FROM_STORIES", note="Sum of story heights; confirm basement inclusion.")
            if isinstance(total_h, (int, float)) and not isinstance(total_h, bool) and float(total_h) > 0
            else _field_entry(None, "REQUIRED_ENGINEER_INPUT", note="Enter total building height HN (m).")
        )

    # R / D / lambda / drift class
    def _opt_param(keys: tuple[str, ...], label: str) -> dict[str, Any]:
        for k in keys:
            if proj.get(k) is not None:
                return _field_entry(proj[k], "MODEL_EXTRACTED", note=f"From project_parameters.{k}.")
        return _field_entry(None, "REQUIRED_ENGINEER_INPUT", note=f"Enter verified {label}.")

    fields = {
        "ss": ss_hint,
        "s1": s1_hint,
        "sds": sds_hint,
        "sd1": sd1_hint,
        "tl_s": tl_hint,
        "dd_level": dd_hint,
        "soil_class": soil_hint,
        "bks": bks_hint,
        "i_factor": i_hint,
        "occupancy_class": occ_hint,
        "n_live": n_hint,
        "hn_m": hn_hint,
        "rx": _opt_param(("R_X", "rx"), "Rx (2.5–8.0)"),
        "ry": _opt_param(("R_Y", "ry"), "Ry (2.5–8.0)"),
        "dx": _opt_param(("D_X", "dx"), "Dx (1.5–3.0)"),
        "dy": _opt_param(("D_Y", "dy"), "Dy (1.5–3.0)"),
        "lambda_drift": _opt_param(("lambda_drift", "lambda"), "λ = Sae(DD-3)/Sae(DD-2)"),
        "drift_limit_class": _field_entry(str(proj.get("drift_limit_class") or "0.008"), "DEFAULT_UNVERIFIED", note="0.008 brittle infill, or 0.016 only with §1.4 test certificate."),
        "flexible_infill_certified": _field_entry(bool(proj.get("flexible_infill_certified", False)), "DEFAULT_UNVERIFIED", required=False, note="Required true if drift_limit_class = 0.016."),
        "bearing_limit_kpa": _field_entry(proj.get("bearing_limit_kpa"), "MODEL_EXTRACTED" if proj.get("bearing_limit_kpa") is not None else "REQUIRED_ENGINEER_INPUT", required=False, note="Soil allowable/design bearing capacity q_allow (kPa) for mat foundation V34."),
        "has_rigid_basement": _field_entry(proj.get("has_rigid_basement"), "MODEL_EXTRACTED" if proj.get("has_rigid_basement") is not None else "REQUIRED_ENGINEER_INPUT", required=False, note="Confirm whether rigid perimeter basement walls exist (TBDY §3.3.1.1 / Table 4.2)."),
        "has_coupling_beams": _field_entry(proj.get("has_coupling_beams"), "MODEL_EXTRACTED" if proj.get("has_coupling_beams") is not None else "REQUIRED_ENGINEER_INPUT", required=False, note="Confirm whether dedicated coupling beams (I=0.15) exist in this model."),
        "a2_a3_reviewed": _field_entry(bool(proj.get("a2_a3_reviewed", False)), "DEFAULT_UNVERIFIED", required=False, note="Engineer-reviewed plan opening (A2) and projection (A3) declaration."),
    }
    missing = [k for k, v in fields.items() if v["required"] and v["value"] is None]
    if gb.get("has_effective_drift") is False and "lambda_drift" not in missing:
        fields["lambda_drift"]["note"] = "Effective drift unavailable; confirm λ = Sae(DD-3)/Sae(DD-2)."
    return {
        "schema": SCHEMA,
        "basis_status": "UNVERIFIED_HINTS_ONLY",
        "spectrum_source": spectrum_source,
        "fields": fields,
        "missing_required_fields": missing,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }


def validate_and_seal_project_basis(raw_inputs: Mapping[str, Any], *, run_id: str = "") -> dict[str, Any]:
    """Validate engineer-submitted project seismic parameters and return a SHA-256-sealed record."""
    if not isinstance(raw_inputs, Mapping):
        raise ValueError("PROJECT_BASIS_MUST_BE_OBJECT")
    verified_by = str(raw_inputs.get("verified_by") or "").strip()
    if not verified_by:
        raise ValueError("VERIFIED_BY_ENGINEER_REQUIRED")
    _check_verified_by_not_placeholder(verified_by)

    sds = _pos_float(raw_inputs.get("sds"), "sds")
    ss = _opt_pos_float(raw_inputs.get("ss"), "ss")
    s1 = _opt_pos_float(raw_inputs.get("s1"), "s1")
    sd1 = _opt_pos_float(raw_inputs.get("sd1"), "sd1")
    tl_s = _opt_pos_float(raw_inputs.get("tl_s") if raw_inputs.get("tl_s") not in (None, "") else raw_inputs.get("TL"), "tl_s")
    if tl_s is not None and not (1.0 <= tl_s <= 30.0):
        raise ValueError("INVALID_PROJECT_BASIS_TL_S")

    soil_class = str(raw_inputs.get("soil_class") or "").strip().upper()
    if soil_class not in VALID_SOIL_CLASSES:
        raise ValueError(f"INVALID_SOIL_CLASS:{soil_class}")

    try:
        bks = int(raw_inputs.get("bks"))
    except (TypeError, ValueError) as exc:
        raise ValueError("INVALID_BKS") from exc
    if bks not in BKS_TO_I:
        raise ValueError(f"INVALID_BKS:{bks}")
    i_expected = BKS_TO_I[bks]
    if raw_inputs.get("i_factor") not in (None, ""):
        i_given = _pos_float(raw_inputs.get("i_factor"), "i_factor")
        if not math.isclose(i_given, i_expected, abs_tol=1e-6):
            raise ValueError(f"I_FACTOR_BKS_MISMATCH:{i_given}!={i_expected}")

    occ = str(raw_inputs.get("occupancy_class") or "").strip().casefold()
    if occ not in OCCUPANCY_TO_N:
        raise ValueError(f"INVALID_OCCUPANCY_CLASS:{occ}")
    n_live = OCCUPANCY_TO_N[occ]

    hn_m = _pos_float(raw_inputs.get("hn_m"), "hn_m")
    rx = _pos_float(raw_inputs.get("rx"), "rx")
    ry = _pos_float(raw_inputs.get("ry"), "ry")
    if not (2.5 <= rx <= 8.0 and 2.5 <= ry <= 8.0):
        raise ValueError("R_FACTOR_OUT_OF_TBDY_RANGE_2_5_TO_8_0")
    dx = _pos_float(raw_inputs.get("dx"), "dx")
    dy = _pos_float(raw_inputs.get("dy"), "dy")
    if not (1.5 <= dx <= 3.0 and 1.5 <= dy <= 3.0):
        raise ValueError("D_FACTOR_OUT_OF_TBDY_RANGE_1_5_TO_3_0")
    lambda_drift = _pos_float(raw_inputs.get("lambda_drift"), "lambda_drift")
    if lambda_drift >= 1.0:
        raise ValueError("LAMBDA_DRIFT_OUT_OF_RANGE_MUST_BE_LT_1_0")
    sae_dd2 = _opt_pos_float(raw_inputs.get("sae_dd2"), "sae_dd2")
    sae_dd3 = _opt_pos_float(raw_inputs.get("sae_dd3"), "sae_dd3")
    if sae_dd2 is not None and sae_dd3 is not None:
        if sae_dd3 >= sae_dd2:
            raise ValueError("SAE_DD3_MUST_BE_LT_SAE_DD2")
        expected_lambda = sae_dd3 / sae_dd2
        if abs(lambda_drift - expected_lambda) > 0.02:
            raise ValueError(f"LAMBDA_DRIFT_SAE_RATIO_MISMATCH:{lambda_drift:.4f}!={expected_lambda:.4f}")

    drift_limit_class = str(raw_inputs.get("drift_limit_class") or "0.008").strip()
    if drift_limit_class not in VALID_DRIFT_LIMIT_CLASSES:
        raise ValueError(f"INVALID_DRIFT_LIMIT_CLASS:{drift_limit_class}")
    flex_cert = raw_inputs.get("flexible_infill_certified") is True
    if drift_limit_class == "0.016" and not flex_cert:
        raise ValueError("DRIFT_0_016_REQUIRES_SECTION_1_4_FLEXIBLE_INFILL_CERTIFICATE")

    bearing_limit_kpa = _opt_pos_float(raw_inputs.get("bearing_limit_kpa"), "bearing_limit_kpa")
    has_rigid_basement = _opt_tri_bool(raw_inputs.get("has_rigid_basement"), "has_rigid_basement")
    has_coupling_beams = _opt_tri_bool(raw_inputs.get("has_coupling_beams"), "has_coupling_beams")
    a2_a3_reviewed = _opt_tri_bool(raw_inputs.get("a2_a3_reviewed"), "a2_a3_reviewed")
    a2_present = _opt_tri_bool(raw_inputs.get("a2_present"), "a2_present")
    a3_present = _opt_tri_bool(raw_inputs.get("a3_present"), "a3_present")
    if (a2_present is True or a3_present is True) and a2_a3_reviewed is not True:
        raise ValueError("A2_A3_PRESENT_REQUIRES_A2_A3_REVIEWED_TRUE")
    a2_a3_note = str(raw_inputs.get("a2_a3_note") or "").strip()[:240]

    raw_dd = raw_inputs.get("dd_level") if raw_inputs.get("dd_level") not in (None, "") else raw_inputs.get("DD")
    dd_level: str | None = None
    if raw_dd not in (None, ""):
        dd_level = str(raw_dd).strip().upper()
        if dd_level not in VALID_DD_LEVELS:
            raise ValueError(f"INVALID_DD_LEVEL:{dd_level}")

    raw_lpr = raw_inputs.get("load_pattern_roles")
    load_pattern_roles: dict[str, dict[str, Any]] | None = None
    if raw_lpr not in (None, "", {}):
        if not isinstance(raw_lpr, Mapping):
            raise ValueError("INVALID_PROJECT_BASIS_LOAD_PATTERN_ROLES")
        normalized_roles: dict[str, dict[str, Any]] = {}
        for pname, spec in raw_lpr.items():
            pn = str(pname or "").strip()
            if not pn:
                raise ValueError("INVALID_PROJECT_BASIS_LOAD_PATTERN_NAME")
            if isinstance(spec, str):
                role_s = spec.strip().lower()
                mult_val = None
                note_s = ""
            elif isinstance(spec, Mapping):
                role_s = str(spec.get("role") or "").strip().lower()
                raw_m = spec.get("mass_multiplier")
                if raw_m in (None, ""):
                    mult_val = None
                elif isinstance(raw_m, bool):
                    raise ValueError(f"INVALID_LOAD_PATTERN_MASS_MULTIPLIER:{pn}")
                else:
                    try:
                        mult_val = float(str(raw_m).strip().replace(",", "."))
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"INVALID_LOAD_PATTERN_MASS_MULTIPLIER:{pn}") from exc
                    if not math.isfinite(mult_val) or not (0.0 <= mult_val <= 2.0):
                        raise ValueError(f"INVALID_LOAD_PATTERN_MASS_MULTIPLIER:{pn}")
                note_s = str(spec.get("note") or "").strip()[:200]
            else:
                raise ValueError(f"INVALID_LOAD_PATTERN_ROLE_SPEC:{pn}")
            if role_s not in VALID_LOAD_PATTERN_ROLES:
                raise ValueError(f"INVALID_LOAD_PATTERN_ROLE:{pn}:{role_s}")
            entry: dict[str, Any] = {"role": role_s}
            if mult_val is not None:
                entry["mass_multiplier"] = mult_val
            if note_s:
                entry["note"] = note_s
            normalized_roles[pn] = entry
        if normalized_roles:
            load_pattern_roles = dict(sorted(normalized_roles.items()))

    dts = compute_dts(sds, bks)
    bys = compute_bys(dts, hn_m)

    optional_pp: dict[str, Any] = {}
    if dd_level is not None:
        optional_pp["DD"] = dd_level
    if tl_s is not None:
        optional_pp["TL"] = tl_s
    if load_pattern_roles is not None:
        optional_pp["load_pattern_roles"] = load_pattern_roles
    if sae_dd2 is not None:
        optional_pp["sae_dd2"] = sae_dd2
    if sae_dd3 is not None:
        optional_pp["sae_dd3"] = sae_dd3
    if bearing_limit_kpa is not None:
        optional_pp["bearing_limit_kpa"] = bearing_limit_kpa
    if has_rigid_basement is not None:
        optional_pp["has_rigid_basement"] = has_rigid_basement
    if has_coupling_beams is not None:
        optional_pp["has_coupling_beams"] = has_coupling_beams
    if a2_a3_reviewed is not None:
        optional_pp["a2_a3_reviewed"] = a2_a3_reviewed
        optional_pp["a2_present"] = bool(a2_present)
        optional_pp["a3_present"] = bool(a3_present)
        if a2_a3_note:
            optional_pp["a2_a3_note"] = a2_a3_note

    record: dict[str, Any] = {
        "schema": SCHEMA,
        "run_id": str(run_id or raw_inputs.get("run_id") or "").strip(),
        "basis_status": "ENGINEER_VERIFIED_INPUT",
        "verified_by": verified_by,
        "verified_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "derived": {
            "i_factor": i_expected,
            "n_live": n_live,
            "dts": dts,
            "bys": bys,
        },
        "project_parameters": {
            "I": i_expected,
            "H_N": hn_m,
            "SDS": sds,
            **({"SD1": sd1} if sd1 is not None else {}),
            **({"Ss": ss} if ss is not None else {}),
            **({"S1": s1} if s1 is not None else {}),
            "site_class": soil_class,
            "R_X": rx,
            "R_Y": ry,
            "D_X": dx,
            "D_Y": dy,
            "lambda_drift": lambda_drift,
            "drift_limit_class": drift_limit_class,
            "flexible_infill_certified": flex_cert,
            "BKS": bks,
            "DTS": dts,
            "BYS": bys,
            "occupancy_class": occ,
            "n_live": n_live,
            **optional_pp,
        },
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**record, "result_sha256": digest(record)}


def verify_project_basis_record(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Fail-closed verification of a SHA-256-sealed engineer-verified project basis."""
    if not isinstance(doc, Mapping):
        raise ValueError("PROJECT_BASIS_MUST_BE_OBJECT")
    if doc.get("schema") != SCHEMA:
        raise ValueError("PROJECT_BASIS_SCHEMA_INVALID")
    if doc.get("basis_status") != "ENGINEER_VERIFIED_INPUT":
        raise ValueError("PROJECT_BASIS_NOT_ENGINEER_VERIFIED")
    verified_by = str(doc.get("verified_by") or "").strip()
    if not verified_by:
        raise ValueError("PROJECT_BASIS_VERIFIED_BY_MISSING")
    _check_verified_by_not_placeholder(verified_by)
    given_sha = doc.get("result_sha256")
    if not (
        isinstance(given_sha, str)
        and len(given_sha) == 64
        and all(ch in "0123456789abcdef" for ch in given_sha)
    ):
        raise ValueError("PROJECT_BASIS_SEAL_MISMATCH")
    unsigned = {k: v for k, v in doc.items() if k != "result_sha256"}
    if digest(unsigned) != given_sha:
        raise ValueError("PROJECT_BASIS_SEAL_MISMATCH")
    if not isinstance(doc.get("project_parameters"), Mapping):
        raise ValueError("PROJECT_BASIS_PARAMETERS_MISSING")
    _recheck_sealed_engineering_fields(doc)
    return dict(doc)


def _recheck_sealed_engineering_fields(doc: Mapping[str, Any]) -> None:
    """Recompute Table 3.1/3.2/3.3/4.3 fields; a matching seal is not enough."""
    pp = doc["project_parameters"]
    derived = doc.get("derived") if isinstance(doc.get("derived"), Mapping) else {}
    try:
        bks = int(pp.get("BKS"))
    except (TypeError, ValueError) as exc:
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:BKS") from exc
    if bks not in BKS_TO_I:
        raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:BKS:{bks}")
    i_expected = BKS_TO_I[bks]
    try:
        i_obs = float(pp.get("I"))
        n_obs = float(pp.get("n_live"))
        sds = float(pp.get("SDS"))
        hn_m = float(pp.get("H_N"))
        rx = float(pp.get("R_X"))
        ry = float(pp.get("R_Y"))
        dx = float(pp.get("D_X"))
        dy = float(pp.get("D_Y"))
    except (TypeError, ValueError) as exc:
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH") from exc
    if not math.isclose(i_obs, i_expected, abs_tol=1e-6):
        raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:I:{i_obs}!={i_expected}")
    if derived.get("i_factor") is not None and not math.isclose(float(derived["i_factor"]), i_expected, abs_tol=1e-6):
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:derived.i_factor")
    occ = str(pp.get("occupancy_class") or "").strip().casefold()
    if occ not in OCCUPANCY_TO_N:
        raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:occupancy_class:{occ}")
    n_expected = OCCUPANCY_TO_N[occ]
    if not math.isclose(n_obs, n_expected, abs_tol=1e-9):
        raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:n_live:{n_obs}!={n_expected}")
    if derived.get("n_live") is not None and not math.isclose(float(derived["n_live"]), n_expected, abs_tol=1e-9):
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:derived.n_live")
    soil = str(pp.get("site_class") or "").strip().upper()
    if soil not in VALID_SOIL_CLASSES:
        raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:site_class:{soil}")
    if not (2.5 <= rx <= 8.0 and 2.5 <= ry <= 8.0):
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:R")
    if not (1.5 <= dx <= 3.0 and 1.5 <= dy <= 3.0):
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:D")
    dts = compute_dts(sds, bks)
    bys = compute_bys(dts, hn_m)
    if str(pp.get("DTS") or "") != dts or str(derived.get("dts") or dts) != dts:
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:DTS")
    if int(pp.get("BYS")) != bys or int(derived.get("bys") or bys) != bys:
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:BYS")
    lam_chk: float | None = None
    if pp.get("lambda_drift") is not None:
        lam_chk = _pos_float(pp.get("lambda_drift"), "lambda_drift")
        if lam_chk >= 1.0:
            raise ValueError("LAMBDA_DRIFT_OUT_OF_RANGE_MUST_BE_LT_1_0")
    sae_dd2_chk = _opt_pos_float(pp.get("sae_dd2"), "sae_dd2")
    sae_dd3_chk = _opt_pos_float(pp.get("sae_dd3"), "sae_dd3")
    if sae_dd2_chk is not None and sae_dd3_chk is not None:
        if sae_dd3_chk >= sae_dd2_chk:
            raise ValueError("SAE_DD3_MUST_BE_LT_SAE_DD2")
        if lam_chk is not None:
            expected_lambda = sae_dd3_chk / sae_dd2_chk
            if abs(lam_chk - expected_lambda) > 0.02:
                raise ValueError(f"LAMBDA_DRIFT_SAE_RATIO_MISMATCH:{lam_chk:.4f}!={expected_lambda:.4f}")
    if pp.get("bearing_limit_kpa") is not None:
        _pos_float(pp.get("bearing_limit_kpa"), "bearing_limit_kpa")
    if (pp.get("a2_present") is True or pp.get("a3_present") is True) and pp.get("a2_a3_reviewed") is not True:
        raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:a2_a3_reviewed")
    if pp.get("DD") not in (None, ""):
        dd_chk = str(pp.get("DD")).strip().upper()
        if dd_chk not in VALID_DD_LEVELS:
            raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:DD:{dd_chk}")
    if pp.get("TL") not in (None, ""):
        tl_chk = _pos_float(pp.get("TL"), "tl_s")
        if not (1.0 <= tl_chk <= 30.0):
            raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:TL")
    if pp.get("load_pattern_roles") is not None:
        lpr_chk = pp.get("load_pattern_roles")
        if not isinstance(lpr_chk, Mapping):
            raise ValueError("PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:load_pattern_roles")
        for pname, spec in lpr_chk.items():
            if not isinstance(spec, Mapping) or str(spec.get("role") or "") not in VALID_LOAD_PATTERN_ROLES:
                raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:load_pattern_roles:{pname}")
            if "mass_multiplier" in spec:
                mv = spec["mass_multiplier"]
                if isinstance(mv, bool) or not isinstance(mv, (int, float)) or not math.isfinite(float(mv)) or not (0.0 <= float(mv) <= 2.0):
                    raise ValueError(f"PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:load_pattern_roles:{pname}")


def extract_runner_inputs_from_project_basis(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Map a verified project basis record to primary seismic_profile.FIELDS and runner inputs."""
    verified = verify_project_basis_record(doc)
    pp = verified["project_parameters"]
    seismic_params: dict[str, Any] = {}
    key_map = (
        ("DD", ("DD", "dd_level")),
        ("I", ("I",)),
        ("HN", ("H_N", "HN")),
        ("SDS", ("SDS",)),
        ("SD1", ("SD1",)),
        ("Ss", ("Ss",)),
        ("S1", ("S1",)),
        ("SiteClass", ("site_class", "SiteClass")),
        ("Rx", ("R_X", "Rx")),
        ("Ry", ("R_Y", "Ry")),
        ("Dx", ("D_X", "Dx")),
        ("Dy", ("D_Y", "Dy")),
    )
    for target, candidates in key_map:
        for cand in candidates:
            if pp.get(cand) is not None:
                seismic_params[target] = pp[cand]
                break
    rx = seismic_params.get("Rx")
    dx = seismic_params.get("Dx")
    r08_params = {k: v for k, v in (("R", rx), ("D", dx)) if v is not None}
    drift_basis: dict[str, Any] = {
        "lambda_drift": pp.get("lambda_drift"),
        "drift_limit_class": pp.get("drift_limit_class"),
        "flexible_infill_certified": bool(pp.get("flexible_infill_certified", False)),
        "verified_by": verified.get("verified_by"),
        "verified_at_utc": verified.get("verified_at_utc"),
        "result_sha256": verified.get("result_sha256"),
    }
    for opt_k in ("TL", "load_pattern_roles", "sae_dd2", "sae_dd3", "bearing_limit_kpa", "has_rigid_basement", "has_coupling_beams", "a2_a3_reviewed", "a2_present", "a3_present", "a2_a3_note"):
        if opt_k in pp:
            drift_basis[opt_k] = pp[opt_k]
    return {
        "seismic_parameters": seismic_params,
        "r08_parameters": r08_params,
        "occupancy_class": pp.get("occupancy_class"),
        "occupancy_min_n": pp.get("n_live"),
        "bearing_limit_kpa": pp.get("bearing_limit_kpa"),
        "drift_basis": drift_basis,
    }


def build_report_seed_project_basis(
    raw_inputs: Mapping[str, Any],
    *,
    source_report: str,
    run_id: str = "",
) -> dict[str, Any]:
    """Create an explicitly UNVERIFIED report-derived seed basis for UI prefill.

    Never passes ``verify_project_basis_record`` and never unlocks Phase 2
    remediation until a responsible engineer confirms and seals it.
    """
    src_note = str(source_report or "").strip()
    if not src_note:
        raise ValueError("SOURCE_REPORT_LABEL_REQUIRED")
    # Reuse engineering range/table validation via a temporary internal token,
    # then downgrade status to REPORT_SEED_UNVERIFIED so verify_project_basis_record rejects it.
    validated = validate_and_seal_project_basis(
        {**dict(raw_inputs), "verified_by": "INTERNAL_SEED_VALIDATION"},
        run_id=run_id,
    )
    seed: dict[str, Any] = {
        "schema": SCHEMA,
        "run_id": validated["run_id"],
        "basis_status": "REPORT_SEED_UNVERIFIED",
        "source_report": src_note,
        "verified": False,
        "verified_by": None,
        "seeded_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "derived": validated["derived"],
        "project_parameters": validated["project_parameters"],
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
    }
    return {**seed, "result_sha256": digest(seed)}
