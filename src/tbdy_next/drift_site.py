"""Project site inputs for directional elastic spectra in the storey drift check."""
from decimal import Decimal, InvalidOperation
import json
import re

from .engineering.seismic_input_review import _site_factor
from .spectrum_reconstruction import elastic_spectrum
from .case_roles import resolve_case_roles

SITE_FIELDS = frozenset(("dd3_ss", "dd3_s1", "latitude", "longitude"))
PROJECT_INPUTS = SITE_FIELDS | {"material", "wall_type"}


def saved_inputs(root, source_sha):
    """Read a small project input beside the run collection; keep the sealed run immutable."""
    from .archive_blobs import _direct

    if not re.fullmatch("[0-9a-f]{64}", source_sha):
        raise ValueError("Invalid project source identity")
    directory = root / ".drift-inputs"
    path = directory / (source_sha + ".json")
    if not path.exists():
        return {}
    if not _direct(directory) or not _direct(path) or not path.is_file() or path.stat().st_size > 16384:
        raise ValueError("Invalid saved drift input file")
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        raise ValueError("Invalid saved drift input record")
    inputs = record.get("inputs")
    if (record.get("source_sha256") != source_sha or not isinstance(inputs, dict)
            or not {"dd3_ss", "dd3_s1"} <= inputs.keys() <= PROJECT_INPUTS):
        raise ValueError("Saved drift inputs do not match the project")
    return inputs


def _number(value, field):
    if len(str(value)) > 40:
        raise ValueError(f"Invalid {field}")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"Invalid {field}") from None
    if not number.is_finite() or abs(number.adjusted()) > 40:
        raise ValueError(f"Invalid {field}")
    return number


def dominant_mode(modes, modal_case, direction):
    """Select the unique maximum directional participation in one modal case."""
    rows = [r for r in modes if r.get("Case") == modal_case]
    mode_ids = {r.get("Mode") for r in rows}
    if not rows or not all(mode_ids) or len(mode_ids) != len(rows):
        raise ValueError(f"Missing or repeated modal participation for {modal_case}")
    masses = [_number(r.get("U" + direction), "modal mass ratio") for r in rows]
    if min(masses) < 0 or max(masses) > 1:
        raise ValueError(f"Invalid directional modal mass ratio for {modal_case}")
    largest = max(masses)
    if largest <= 0 or masses.count(largest) != 1:
        raise ValueError(f"No unique dominant translational mode for {modal_case}")
    row = rows[masses.index(largest)]
    period = _number(row.get("Period"), "modal period")
    if period <= 0:
        raise ValueError("A positive directional period is required")
    return row["Mode"], period, largest


def site_spectra(source, profile, inputs):
    def field(name):
        return (profile.get("fields", {}).get(name) or {}).get("value")

    if field("DD") != "DD-2":
        raise ValueError("The reference spectrum must identify DD-2")
    ss, s1 = (_number(inputs.get(k), k) for k in ("dd3_ss", "dd3_s1"))
    if min(ss, s1) <= 0:
        raise ValueError("Both DD-3 map ordinates must be positive")
    coords = {}
    if any(k in inputs for k in ("latitude", "longitude")):
        for key, maximum in (("latitude", 90), ("longitude", 180)):
            v = _number(inputs.get(key), key)
            if abs(v) > maximum:
                raise ValueError(f"Invalid {key}")
            coords[key] = str(v)
    site = field("SiteClass")
    fs, f1 = (_site_factor(k, site, float(v)) for k, v in (("Fs", ss), ("F1", s1)))
    if fs is None or f1 is None:
        raise ValueError("A supported soil class or a site-specific spectrum is required")
    dd2 = {"sds": _number(field("SDS"), "DD-2 SDS"), "sd1": _number(field("SD1"), "DD-2 SD1")}
    dd3 = {"sds": ss * Decimal(str(fs)), "sd1": s1 * Decimal(str(f1))}
    tl = _number(field("TL"), "TL")
    definitions = (source.get("vs04_basis_probe") or {}).get("table_reads", {}).get(
        "Load Case Definitions - Response Spectrum", {}).get("rows", [])
    modes = (source.get("table") or {}).get("rows", [])
    roles = resolve_case_roles(source.get("case_roles"))
    directions = {}
    for direction, case in (("X", roles["spectrum_case_x"]), ("Y", roles["spectrum_case_y"])):
        assigned = [a for a in profile.get("assignments", []) if a.get("case") == case]
        if not assigned or any(a.get("axis") != direction or not a.get("horizontal_tsc") for a in assigned):
            raise ValueError(f"Missing assigned horizontal {direction} spectrum for {case}")
        cases = {r.get("ModalCase") for r in definitions if r.get("Name") == case}
        if len(cases) != 1 or not all(cases):
            raise ValueError(f"Missing modal case for {case}")
        mode, period, largest = dominant_mode(modes, cases.pop(), direction)
        a2 = elastic_spectrum(period, **dd2, TL=tl)
        a3 = elastic_spectrum(period, **dd3, TL=tl)
        directions[direction] = {"mode": mode, "case": case, "period_s": str(period),
                                 "mass_ratio": str(largest), "dd2_sae_g": str(a2),
                                 "dd3_sae_g": str(a3), "lambda": str(a3 / a2)}
    return {**coords, "site_class": site, "dd3_ss": str(ss), "dd3_s1": str(s1),
            "dd3_fs": fs, "dd3_f1": f1, "dd3_sds": str(dd3["sds"]), "dd3_sd1": str(dd3["sd1"]),
            "dd2_sds": str(dd2["sds"]), "dd2_sd1": str(dd2["sd1"]), "directions": directions}
