"""Resolve mandatory physical checks at a named column end without promoting a partial design."""
from collections import Counter, defaultdict
from math import isclose

from .design_scenario import _digest

PASS = "SATISFIED_IN_SCOPE"
HOLD = "HOLD"
FAIL = "FAIL"
CONTINUATION = "TBDY 2018 §7.3.4.1"


def _outcome(failures, missing):
    if failures:
        return FAIL
    return HOLD if missing else PASS


def _joint_dependencies(detail, columns, revisions):
    """Keep a measured joint collision, a dependent end and the opposite end distinct."""
    artifacts = revisions.get("artifacts", {})
    candidates = revisions.get("columns", {})
    adjacent = defaultdict(list)
    column_faces = {c["member_id"]: c["face_joints"] for c in columns if c.get("face_joints")}
    for column in columns:
        for joint_id in column.get("face_joints", ()):
            adjacent[joint_id].append(column["member_id"])
    joints = {}
    for joint in detail.get("joints", ()):
        jid = joint["joint_id"]
        if jid in joints:
            raise ValueError("Duplicate physical joint detail: " + jid)
        if joint["column_id"] in column_faces and jid not in column_faces[joint["column_id"]]:
            raise ValueError("Joint detail does not belong to its recorded column end")
        clearance = joint.get("registered_3d_min_clearance_mm")
        clash = joint.get("registered_3d_clash_count")
        collision_free = joint.get("registered_3d_collision_free")
        failed = (clearance is not None and clearance < 0) or (clash is not None and clash > 0)
        ids = sorted(set(adjacent[jid]) | {joint["column_id"]})
        cages = {uid: (candidates.get(uid) or {}).get("candidate_revision_sha256") for uid in ids}
        trial = joint.get("fabrication_trial") or {}
        proved = (collision_free is True and clearance is not None and clash == 0 and all(cages.values())
                  and not trial.get("outstanding"))
        joints[jid] = {"joint": jid, "columns": ids, "status": _outcome(failed, not proved),
                       "reason": "JOINT_BAR_CLASH" if failed else None if proved else "JOINT_DETAIL_OR_REVISION_MISSING",
                       "clearance_mm": clearance, "clashes": clash, "column_revisions": cages,
                       **({"fabrication_trial": trial} if trial else {}),
                       "revision_sha256": _digest({"geometry": joint, "cages": cages})}
    ends = []
    for beam in detail.get("connected_beams", ()):
        uid, near, jid = beam["member_id"], beam["c29_end"], beam["c29_joint_id"]
        if near not in ("I", "J"):
            raise ValueError("Unidentified incident beam end: " + uid)
        far = "J" if near == "I" else "I"
        joint = joints.get(jid) or {}
        pair = []
        for end, location, node, fit in (
                (near, "INCIDENT", jid, beam.get("c29_pass_through_or_hook_ok")),
                (far, "REMOTE", beam.get("far_end_joint_id"), beam.get("far_end_anchorage_ok"))):
            reviewed = (beam.get("reviewed_ends") or {}).get(end) or {}
            if reviewed and reviewed.get("node") != node:
                raise ValueError("Beam reinforcement revision belongs to a different end node")
            graph_revision = (artifacts.get(f"beam-end:{uid}:{end}") or {}).get("revision_sha256")
            revision = reviewed.get("revision_sha256") or graph_revision
            if location == "REMOTE" and beam.get("far_end_support") == "UNRESOLVED":
                fit = None
            if location == "INCIDENT" and joint.get("status") != PASS:
                status, reason = HOLD, joint.get("reason") or "JOINT_DETAIL_MISSING"
            else:
                status = _outcome(fit is False, fit is not True or not node or not revision)
                reason = {FAIL: "END_ANCHORAGE_FAILED", HOLD: "END_ANCHORAGE_OR_REVISION_MISSING"}.get(status)
            pair.append({"beam": uid, "label": beam.get("label"), "end": end, "node": node, "role": location,
                         "reviewed_joint": jid, "status": status, "reason": reason,
                         "end_revision_sha256": revision, "graph_revision_sha256": graph_revision,
                         "selected_bars": {"top": reviewed.get("top"), "bottom": reviewed.get("bottom")},
                         "dependency_revision_sha256": joint.get("revision_sha256") if location == "INCIDENT" else None})
        states = {end["status"] for end in pair}
        selection_status = _outcome(FAIL in states, HOLD in states)
        ends.extend({**end, "beam_selection_status": selection_status} for end in pair)
    if len({(e["beam"], e["end"]) for e in ends}) != len(ends):
        raise ValueError("Duplicate reviewed beam end")
    blocked_joints = {e["reviewed_joint"] for e in ends if e["beam_selection_status"] != PASS}
    for jid, joint in joints.items():
        joint["connected_selection_status"] = HOLD if joint["status"] != PASS or jid in blocked_joints else PASS
    return joints, ends


def support_dispositions(inventory, detailing, detail, revisions):
    """Combine same-run results. An absent inventory has an unknown expected population."""
    revisions = revisions or {}
    inv = inventory or {}
    input_sha = inv.get("input_sha256") or revisions.get("input_sha256")
    if inv and revisions and inv["input_sha256"] != revisions.get("input_sha256"):
        raise ValueError("Support and column revisions belong to different inputs")
    confinement = {}
    columns = detailing.get("columns", ())
    for col in columns:
        for face in (col.get("foundation_continuation") or {}).get("interfaces", ()):
            key = (col["member_id"], face["end"], face["joint"], face["mat_id"])
            if key in confinement:
                raise ValueError("Duplicate confinement interface")
            confinement[key] = (col, face)
    invalid_rows = False
    valid_joints = []
    for joint in detail.get("joints", ()):
        if "joint_id" in joint and "column_id" in joint:
            valid_joints.append(joint)
        else:
            invalid_rows = True
    valid_beams = []
    for beam in detail.get("connected_beams", ()):
        if "member_id" in beam and "c29_end" in beam and "c29_joint_id" in beam:
            valid_beams.append(beam)
        else:
            invalid_rows = True
    filtered_detail = {**detail, "joints": valid_joints, "connected_beams": valid_beams}
    joints, beam_ends = _joint_dependencies(filtered_detail, columns, revisions)
    by_member = defaultdict(list)
    for joint in joints.values():
        for uid in joint["columns"]:
            by_member[uid].append(joint)
    observed = {}
    for row in inv.get("rows", ()):
        key = (row["column"], row["end"], row["node"], row["mat_id"])
        expected_key = "/".join((row["column"], row["end"].lower(), row["node"], row["mat_id"]))
        if (key in observed or row["key"] != expected_key or row["solved_sha256"] != inv["solved_sha256"]
                or row["case"] != inv["case"] or row["step_type"] != inv["step_type"] or row["step_number"] != inv["step_number"]):
            raise ValueError("Punching interface or load step differs from the sealed inventory")
        observed[key] = row
    if inventory is not None and len(observed) != inv["total"]:
        raise ValueError("Incomplete source interface census")
    supports = []
    for key in sorted(observed.keys() | confinement.keys()):
        uid, end, node, mat = key
        row = observed.get(key, {})
        column, face = confinement.get(key, ({}, {}))
        failures, missing = [], []
        check = row.get("force_check") or {}
        ratio, corner = check.get("ratio"), row.get("corner_ratio")
        punch = _outcome(check.get("within_limit") is False or (ratio is not None and ratio > 1),
                         ratio is None or check.get("within_limit") is None)
        if punch == FAIL:
            failures.append("GRAVITY_PUNCHING_FORCE_EXCEEDED")
        elif punch == HOLD:
            missing.append("GRAVITY_PUNCHING_FORCE_REQUIRED")
        if corner is None:
            missing.append("GRAVITY_PUNCHING_CORNER_STRESS_REQUIRED")
        elif corner > 1:
            failures.append("GRAVITY_PUNCHING_CORNER_STRESS_EXCEEDED")
        available, required = face.get("available_mm"), face.get("required_mm")
        if face and (available is None or required is None or min(available, required) <= 0
                     or face.get("sufficient") is not (available >= required)):
            raise ValueError("Invalid foundation continuation dimensions or disposition")
        if row and face and (row.get("h_m") is None or not isclose(1000 * row["h_m"], available, abs_tol=1e-6)):
            raise ValueError("Mat thickness differs between the physical support and punching cut")
        continuation = _outcome(face.get("sufficient") is False, face.get("sufficient") is None)
        if continuation == FAIL:
            failures.append("FOUNDATION_DEPTH_BELOW_CONTINUATION")
        elif continuation == HOLD:
            missing.append("FOUNDATION_CONTINUATION_AT_THIS_END_REQUIRED")
        candidate = (revisions.get("columns", {}).get(uid) or {}).get("candidate_revision_sha256")
        if not candidate:
            missing.append("COLUMN_CAGE_REVISION_REQUIRED")
        layout = {k: row.get(k) for k in ("cover_mm", "phi_mm", "spacing_mm", "layers", "steel_material")}
        mat_revision = None
        if all(v is not None for v in layout.values()):
            mat_revision = _digest({"interface": key, "layout": layout, "input_sha256": input_sha})
        else:
            missing.append("MAT_REINFORCEMENT_REVISION_REQUIRED")
        local_status = _outcome(failures, missing)
        related = [j["joint"] for j in by_member.get(uid, ()) if j["connected_selection_status"] != PASS]
        reasons = failures + missing + ["CONNECTED_JOINT_DETAIL:" + jid for jid in related]
        status = _outcome(failures, missing or related)
        supports.append({"key": "/".join((uid, end.lower(), node, mat)), "column": uid, "end": end, "node": node,
                         "mat_id": mat, "label": row.get("label", column.get("label")),
                         "mat_label": row.get("mat_label", face.get("mat_label")), "case": row.get("case"),
                         "step_type": row.get("step_type"), "step_number": row.get("step_number"),
                         "solved_sha256": row.get("solved_sha256"), "gravity_punching_status": punch,
                         "force_ratio": ratio, "corner_ratio": corner, "continuation_status": continuation,
                         "available_mm": available, "required_mm": required, "clause": CONTINUATION,
                         "local_status": local_status, "status": status, "reasons": reasons, "linked_joints": related,
                         "missing_punching_inputs": row.get("missing", []), "column_revision_sha256": candidate,
                         "mat_layout": layout, "mat_layout_role": "PROPOSED", "mat_revision_sha256": mat_revision})
    counts = dict(Counter(s["status"] for s in supports))
    joint_counts = dict(Counter(s["status"] for s in joints.values()))
    end_counts = dict(Counter(s["status"] for s in beam_ends))
    unseen = inventory is None or len(supports) != len(observed)
    states = set(counts) | set(joint_counts) | set(end_counts)
    detail_status = detail.get("status") or ""
    unresolved_detail = bool(
        invalid_rows
        or not detail_status
        or (
            detail_status.startswith("NOT_APPLICABLE")
            and detail.get("applicability_proven") is not True
        )
        or (
            not detail_status.startswith("NOT_APPLICABLE")
            and (not joints or not beam_ends)
        )
    )
    return {"schema": "tbdy.next.support-dispositions.v1", "input_sha256": input_sha,
            "status": _outcome(FAIL in states, HOLD in states or unseen or unresolved_detail or not supports),
            "joint_review_status": detail.get("status"),
            "scope": "Recorded gravity punching, foundation confinement and reviewed joint/end details",
            "expected_supports": None if unseen else inv["total"], "support_counts": counts,
            "joint_counts": joint_counts, "end_counts": end_counts, "supports": supports,
            "joints": list(joints.values()), "beam_ends": beam_ends,
            **({"column_corners": [{"member": c["member_id"], **c["corner_layout"]} for c in detail["columns"]
                                   if "corner_layout" in c]} if any("corner_layout" in c for c in detail.get("columns", ())) else {}),
            **({"beam_continuity": [{"joint": b["c29_joint_id"], "member": b["member_id"], "end": b["c29_end"],
                 **b["continuous_top_review"]} for b in detail.get("connected_beams", ()) if "continuous_top_review" in b]}
               if any("continuous_top_review" in b for b in detail.get("connected_beams", ())) else {}),
            "model_slab_preferences": inv.get("model_slab_preferences"),
            "engineering_release": "NOT_READY", "original_project_approval": "NOT_GRANTED"}
