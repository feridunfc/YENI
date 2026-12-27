"""Project-owned ETABS 23.2 geometry source reader.

Reads the six exact source tables observed in the local live schema probe.
There are no setters, analysis runs, model writes, or unit changes.
"""
from __future__ import annotations

from collections.abc import Sequence
import logging
from math import dist, isfinite
from typing import Any

_LOGGER = logging.getLogger(__name__)

TABLES = {
    "FRAME_ASSIGNMENTS": "Frame Assignments - Summary",
    "SECTION_ASSIGNMENTS": "Frame Assignments - Section Properties",
    "RECTANGULAR_SECTIONS": "Frame Section Property Definitions - Concrete Rectangular",
    "COLUMN_CONNECTIVITY": "Column Object Connectivity",
    "BEAM_CONNECTIVITY": "Beam Object Connectivity",
    "SECTION_SUMMARY": "Frame Section Property Definitions - Summary",
}
FRAME_INSERTION = "Frame Assignments - Insertion Point"
AREA_INSERTION = "Area Assignments - Insertion Point"
SLAB_PROPERTIES = "Slab Property Definitions"
FLOOR_CONNECTIVITY = "Floor Object Connectivity"
AREA_ELEMENTS = "Objects and Elements - Areas"
PHYSICAL_FACE_TABLES = (FRAME_INSERTION, AREA_INSERTION, SLAB_PROPERTIES, FLOOR_CONNECTIVITY, AREA_ELEMENTS)
POINT_RESTRAINT_SCHEMA = "tbdy.next.etabs.point-restraints.v1"
COLUMN_FULL_PRECISION_SCHEMA = "tbdy.next.etabs.column-full-precision-geometry.v1"


def capture_column_full_precision_geometry(sap: Any, column_uids: Sequence[str]) -> dict[str, Any]:
    """Read native float64 column end coordinates, Euclidean length, and end length offsets."""
    before = sap.GetPresentUnits()
    unique_uids = sorted({str(u).strip() for u in column_uids if str(u or "").strip()})
    point_cache: dict[str, tuple[float, float, float]] = {}
    observations: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}

    def _point_xyz(pt_id: str) -> tuple[float, float, float]:
        if pt_id in point_cache:
            return point_cache[pt_id]
        raw = sap.PointObj.GetCoordCartesian(pt_id, 0.0, 0.0, 0.0, "Global")
        if not isinstance(raw, (list, tuple)) or len(raw) != 4:
            raise ValueError("GetCoordCartesian output ABI not recognized")
        x, y, z, ret = raw
        if type(ret) is not int or ret != 0:
            raise ValueError(f"GetCoordCartesian ret_code={ret!r}")
        if any(type(v) not in (int, float) or not isfinite(v) for v in (x, y, z)):
            raise ValueError("GetCoordCartesian returned non-finite coordinate")
        xyz = (float(x), float(y), float(z))
        point_cache[pt_id] = xyz
        return xyz

    for uid in unique_uids:
        try:
            pts_raw = sap.FrameObj.GetPoints(uid, "", "")
            if not isinstance(pts_raw, (list, tuple)) or len(pts_raw) != 3:
                raise ValueError("GetPoints output ABI not recognized")
            pt_i, pt_j, pts_ret = pts_raw
            if type(pts_ret) is not int or pts_ret != 0:
                raise ValueError(f"GetPoints ret_code={pts_ret!r}")
            pt_i_s = str(pt_i or "").strip()
            pt_j_s = str(pt_j or "").strip()
            if not pt_i_s or not pt_j_s:
                raise ValueError("GetPoints returned empty joint identifier")
            coord_i = _point_xyz(pt_i_s)
            coord_j = _point_xyz(pt_j_s)
            length_m = dist(coord_i, coord_j)
            dz_m = coord_j[2] - coord_i[2]

            off_raw = sap.FrameObj.GetEndLengthOffset(uid, False, 0.0, 0.0, 0.0)
            if not isinstance(off_raw, (list, tuple)) or len(off_raw) != 5:
                raise ValueError("GetEndLengthOffset output ABI not recognized")
            auto_off, len1, len2, rz, off_ret = off_raw
            if type(off_ret) is not int or off_ret != 0:
                raise ValueError(f"GetEndLengthOffset ret_code={off_ret!r}")
            if any(type(v) not in (int, float) or not isfinite(v) for v in (len1, len2, rz)):
                raise ValueError("GetEndLengthOffset returned non-finite value")
            observations[uid] = {
                "pt_i": pt_i_s,
                "pt_j": pt_j_s,
                "coord_i_m": list(coord_i),
                "coord_j_m": list(coord_j),
                "length_m": float(length_m),
                "dz_m": float(dz_m),
                "auto_offset": bool(auto_off),
                "offset_i_m": float(len1),
                "offset_j_m": float(len2),
                "rigid_zone_factor": float(rz),
            }
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"[:300]
            errors[uid] = msg
            _LOGGER.warning("Column full-precision capture failed for %s: %s", uid, msg)

    after = sap.GetPresentUnits()
    return {
        "schema": COLUMN_FULL_PRECISION_SCHEMA,
        "present_units": before if type(before) is int else None,
        "present_units_after": after if type(after) is int else None,
        "unit_state_unchanged": type(before) is int and before == after,
        "column_count": len(unique_uids),
        "captured_count": len(observations),
        "error_count": len(errors),
        "observations": observations,
        "errors": errors,
    }


def capture_point_restraints(sap: Any, joint_ids: tuple[str, ...]) -> dict:
    """Read restraint assignments and their point-local axis definitions together."""
    result: dict[str, Any] = {"schema": POINT_RESTRAINT_SCHEMA, "point_ids": list(joint_ids),
                              "observations": {}, "errors": {}}
    for uid in joint_ids:
        try:
            point = sap.PointObj
            restraint, restraint_ret = point.GetRestraint(uid, [])
            a, b, c, advanced, axes_ret = point.GetLocalAxes(uid, 0.0, 0.0, 0.0, False)
            if (type(restraint_ret) is not int or restraint_ret != 0
                    or type(axes_ret) is not int or axes_ret != 0):
                raise ValueError("Native point restraint or axes returned an error")
            if (len(restraint) != 6 or any(type(value) is not bool for value in restraint)
                    or type(advanced) is not bool
                    or any(type(angle) not in (int, float) or not isfinite(angle) for angle in (a, b, c))):
                raise ValueError("Native point restraint or axes returned an unrecognized shape")
            result["observations"][uid] = {"local_dof": list(restraint), "axes_angles_deg": [a, b, c],
                                           "advanced_axes": advanced}
        except Exception as exc:
            result["errors"][uid] = f"{type(exc).__name__}: {exc}"[:300]
    return result


def _metadata(db: Any, key: str) -> dict:
    """Use the observed eight-return ETABS GetAllFieldsInTable ABI."""
    try:
        response = db.GetAllFieldsInTable(key)
        if not isinstance(response, (list, tuple)) or len(response) != 8:
            raise ValueError("GetAllFieldsInTable output ABI not recognized")
        version, count, field_keys, field_names, descriptions, units, importable, code = response
        if type(code) is not int or code != 0 or type(count) is not int or count < 1:
            raise ValueError(f"GetAllFieldsInTable return code={code!r}, field count={count!r}")
        if not all(isinstance(value, (list, tuple)) and len(value) == count
                   for value in (field_keys, field_names, descriptions, units, importable)):
            raise ValueError("GetAllFieldsInTable field arrays inconsistent")
        if len(set(field_keys)) != count or any(not isinstance(f, str) or not f for f in field_keys):
            raise ValueError("GetAllFieldsInTable keys absent/duplicated")
        return {"status": "OK", "table_version": version, "field_keys": list(field_keys),
                "units_by_field": dict(zip(field_keys, units))}
    except Exception as exc:
        return {"status": "METADATA_ERROR", "error": f"{type(exc).__name__}: {exc}"}


def _read_one(db: Any, name: str) -> dict:
    errors: list[str] = []
    for signature, args in (
        ("seven_list", (name, [], "", 0, [], 0, [])),
        ("seven_string", (name, "", "", 0, [], 0, [])),
    ):
        try:
            raw = db.GetTableForDisplayArray(*args)
            if not isinstance(raw, (list, tuple)) or len(raw) < 6:
                raise ValueError("Unexpected ETABS display array tuple")
            if type(raw[-1]) is not int or raw[-1] != 0:
                raise ValueError(f"ETABS ret_code={raw[-1]!r}")
            fields, count, flat = list(raw[2]), raw[3], list(raw[4])
            if not fields or any(not isinstance(f, str) or not f for f in fields) or len(set(fields)) != len(fields):
                raise ValueError("Missing or duplicate field name")
            if type(count) is not int or count < 0 or len(flat) != count * len(fields):
                raise ValueError("ETABS record count/flat data mismatch")
            n = len(fields)
            rows = [dict(zip(fields, (str(v) for v in flat[i:i+n]))) for i in range(0, len(flat), n)]
            return {"status": "CAPTURED", "table_key": name, "fields": fields,
                    "row_count": count, "rows": rows, "signature": signature}
        except (AttributeError, TypeError, ValueError, IndexError) as exc:
            errors.append(f"{signature}: {exc}")
    return {"status": "CAPTURE_ERROR", "table_key": name, "fields": [], "rows": [],
            "row_count": 0, "error": " | ".join(errors)}



def _capture_used_material_types(
    sap: Any,
    tables: dict[str, Any],
    *,
    extra_material_names: tuple[str, ...] | list[str] | set[str] = (),
) -> dict[str, Any]:
    """Read exact, USED material classifications, not section-name heuristics.

    ETABS PropMaterial.GetTypeOAPI: known material enums 1..8, concrete = 2.
    Every failed call stays UNRESOLVED; no alternative/material-name fallback.
    The joined frame inventory is kept separate from engineering applicability.
    """
    assignments = tables.get("SECTION_ASSIGNMENTS", {})
    summaries = tables.get("SECTION_SUMMARY", {})
    if assignments.get("status") != "CAPTURED" or summaries.get("status") != "CAPTURED":
        return {"status": "SOURCE_UNAVAILABLE", "source_api": "PropMaterial.GetTypeOAPI", "facts": {}}
    required = {"SectProp"}
    if not required.issubset(set(assignments.get("fields") or ())) or not {"Name", "Material"}.issubset(set(summaries.get("fields") or ())):
        return {"status": "SOURCE_FIELDS_MISSING", "source_api": "PropMaterial.GetTypeOAPI", "facts": {}}
    section_rows: dict[str, list[dict]] = {}
    for row in summaries["rows"]:
        name = str(row.get("Name", "")).strip()
        if name:
            section_rows.setdefault(name, []).append(row)
    names: set[str] = set()
    for assignment in assignments["rows"]:
        section = str(assignment.get("SectProp", "")).strip()
        exact = section_rows.get(section, [])
        if len(exact) == 1:
            material = str(exact[0].get("Material", "")).strip()
            if material:
                names.add(material)
    for extra in extra_material_names:
        mat = str(extra or "").strip()
        if mat:
            names.add(mat)
    facts: dict[str, dict] = {}
    for name in sorted(names):
        try:
            raw = sap.PropMaterial.GetTypeOAPI(name)
            if not isinstance(raw, (tuple, list)) or len(raw) != 3:
                raise ValueError(f"unrecognized API output shape {type(raw).__name__}")
            code, symmetry, ret = raw
            if type(ret) is not int or ret != 0 or type(code) is not int or code not in range(1, 9):
                raise ValueError(f"invalid material API result: type={code!r}, ret={ret!r}")
            facts[name] = {"status": "TYPE_RESOLVED", "material_type_code": code,
                           "symmetry_type_code": symmetry, "is_concrete": code == 2}
        except Exception as exc:
            facts[name] = {"status": "TYPE_UNRESOLVED", "material_type_code": None,
                           "error": f"{type(exc).__name__}: {exc}"}
    return {"status": "CAPTURED" if all(v["status"] == "TYPE_RESOLVED" for v in facts.values()) else "PARTIAL",
            "source_api": "PropMaterial.GetTypeOAPI", "facts": facts,
            "used_material_count": len(names)}

def capture_geometry(
    sap: Any,
    *,
    include_wall_materials: bool = False,
    include_column_full_precision: bool = False,
) -> dict:
    """Snapshot all relevant structural-frame geometry once, within one COM session."""
    before = sap.GetPresentUnits()
    db = sap.DatabaseTables
    tables = {}
    for logical, name in TABLES.items():
        record = _read_one(db, name)
        record["field_metadata"] = _metadata(db, name)
        tables[logical] = record
    extra_materials: set[str] = set()
    wall_material_capture_error: str | None = None
    if include_wall_materials:
        try:
            wall_props = _read_one(db, "Wall Property Definitions - Specified")
            if wall_props.get("status") == "CAPTURED":
                for row in wall_props.get("rows") or ():
                    mat = str(row.get("Material", "")).strip()
                    if mat:
                        extra_materials.add(mat)
        except Exception as exc:
            wall_material_capture_error = f"{type(exc).__name__}: {exc}"[:300]
            _LOGGER.warning("Wall material capture failed: %s", wall_material_capture_error)
    material_types = _capture_used_material_types(sap, tables, extra_material_names=extra_materials)
    after = sap.GetPresentUnits()
    result = {"schema": "tbdy.next.geometry.capture.v2",
              "present_units": before if type(before) is int else None,
              "present_units_after": after if type(after) is int else None,
              "unit_state_unchanged": type(before) is int and before == after,
              "tables": tables, "material_types": material_types}
    if wall_material_capture_error is not None:
        result["wall_material_capture_error"] = wall_material_capture_error
    if include_column_full_precision:
        col_rows = (tables.get("COLUMN_CONNECTIVITY") or {}).get("rows") or ()
        col_uids = [
            str(r.get("UniqueName") or "").strip()
            for r in col_rows
            if isinstance(r, dict) and str(r.get("UniqueName") or "").strip()
        ]
        result["column_full_precision_geometry"] = capture_column_full_precision_geometry(sap, col_uids)
    return result
