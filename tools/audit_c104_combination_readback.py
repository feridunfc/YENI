"""Compare the sealed C104 native outputs and audit each original opening anchorage independently."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shlex

from audit_building_scope import opening_edge
from prepare_c104_design_trace import read_deck
from prepare_c104_transition import PARENT_SHA
from read_c104_design_interface import REFERENCE, digest
from run_c104_crossed_meshes import frame_cuts, load
from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.column_engine.source_bank import native_frame_force_rows
from tbdy_next.engineering.g1_contract import export_catalog, require
from tbdy_next.engineering.mixed_demands import native_graph
from tbdy_next.engineering.pipeline_snapshot import read_snapshot
from tbdy_next.engineering.transition_design_trace import _assigned
from tbdy_next.engineering.wall_interface_transfer import GLOBAL, physical_interface


FACES = ((-1.55, 0), (-1.50, 1), (-1.50, 0), (-1.45, 1))


def combo_graph(deck, assigned):
    """Retain each direct and nested definition, including its design tags and order of terms."""
    definitions = defaultdict(list)
    for line in deck.read_text(encoding="latin-1").splitlines():
        if line.lstrip().startswith("COMBO "):
            _, name, *terms = shlex.split(line)
            definitions[name].append(terms)
    pending = list(assigned)
    graph = {}
    while pending:
        name = pending.pop()
        if name in graph:
            continue
        rows = definitions[name]
        require(sum(row[0] == "TYPE" for row in rows) == 1, "MISSING_OR_DUPLICATE_COMBO_TYPE:" + name)
        graph[name] = rows
        pending.extend(row[1] for row in rows if row[0] == "LOADCOMBO")
    return graph


def face_population(capture, mesh, assignment):
    rows = list(native_frame_force_rows(capture["rowsets"]["211"], "211"))
    by_step = Counter((r[4], r[5], r[6]) for r in rows)
    expected = {(z, side, name, step, 0) for z, side in FACES for name, item in assignment.items()
                for step in item["steps"]}
    wanted_signed = {(z, side, name, "Single Value", 0) for z, side in FACES for name in REFERENCE}
    cuts = frame_cuts(capture, mesh)
    assigned_keys = {k for k in cuts if k[2] in assignment}
    require(assigned_keys <= expected and len(expected) == 76, "UNEXPECTED_C104_DESIGN_IDENTITY")
    faces = []
    for z, side in FACES:
        segment, = (s for s in mesh["C104_segments"] if abs(s["z_m"][side] - z) < 1e-7)
        position = segment["z_m"][1] - segment["z_m"][0] if side else 0.0
        raw = [r for r in rows if r[2] == segment["element_id"] and abs(r[3] - position) < 2e-6
               and abs(r[1] - (5.15 + z)) < 2e-6]
        keys = {(r[4], r[5], r[6]) for r in raw}
        require(len(keys) == len(raw) and keys == {k[2:] for k in cuts if k[:2] == (z, side)},
                "RAW_FACE_JOIN_DISAGREES")
        faces.append({"z_m": z, "side": "IJ"[side], "element": segment["element_id"],
                      "object_station_m": round(5.15 + z, 8), "element_station_m": round(position, 8),
                      "signed": sum(n in REFERENCE for n, _, _ in keys),
                      "design": sum(n in assignment for n, _, _ in keys)})
    selected = capture["output_selection_during"]
    cases = sorted(n for n, on in selected["cases"].items() if on)
    require({n for n, on in selected["combos"].items() if on} == set(assignment)
            and capture["api"] == "Results.FrameForce"
            and capture["item_type"] == "ObjectElm" and len(cuts & wanted_signed) == 24, "FRAME_SCOPE_CHANGED")
    return {"raw_rows": len(rows), "raw_design_rows": sum(v for (n, _, _), v in by_step.items() if n in assignment),
            "design_faces": len(assigned_keys), "signed_faces": len(cuts & wanted_signed),
            "selection_restored": capture["output_selection_before"] == capture["output_selection_after"],
            "selected_cases": cases, "selected_combinations": sorted(assignment),
            "raw_by_case_step": [[*key, count] for key, count in sorted(by_step.items())],
            "faces": faces, "design_rows_by_name": {n: sum(v for (c, _, _), v in by_step.items() if n == c)
                                                   for n in sorted(assignment)}}


def anchorage_jobs(run):
    raw = archive_bytes(run / "input.source")
    input_sha = sha256(raw).hexdigest()
    snapshot = read_snapshot(run, input_sha=input_sha)
    source = json.loads(raw)
    geometry = physical_interface(source)
    tables = source["column_axial"]["r10_source"]["table_reads"]
    coords = {r["ElmName"]: float(r["GlobalZ"]) for r in tables["Objects and Elements - Joints"]["rows"]}
    piers = snapshot["results"]["building_design"]["wall_sections"]["basement_piers"]
    pier, = (p for p in piers if (p["story"], p["pier"]) == ("+0.00", "xP2"))
    jobs = {}
    for uid, side, joint in (("437", "J", "1106"), ("438", "I", "920")):
        panel, = (p for p in pier["geometry"]["panels"] if p["member"] == uid)
        edge = panel["native_support_edges"][side]
        verified = opening_edge(panel, side)
        require(verified["joint"] == joint, "ORIGINAL_ANCHORAGE_JOINT_CHANGED")
        end = panel["two_way_shell"]["proposed_detail"]["ends"][side]
        nodes = []
        for n in edge["nodes"][1:-1]:
            checks = [c for c in edge["native_joint_controls"] if c["point"] == n and c["interior"]]
            worst = max((abs(v) / limit, c["combination"], k, v, limit)
                        for c in checks for k, v, limit in zip(GLOBAL, c["all_incident_residual_kn_knm"],
                                                               c["limits_kn_knm"], strict=True))
            ratio, case, component, residual, limit = worst
            nodes.append({"point": n, "z_m": coords[n], "balanced_cases": sum(c["balanced"] for c in checks),
                          "failed_cases": sorted(c["combination"] for c in checks if not c["balanced"]),
                          "largest_residual_ratio": {"case": case, "component": component, "residual": residual,
                                                     "limit": limit, "ratio": ratio}})
        jobs[panel["wall"] + "/" + joint] = {
            "member": uid, "side": side, "bar_mm": panel["two_way_shell"]["proposed_detail"]["horizontal"]["diameter_mm"],
            "panel_z_m": [panel["bottom_m"], panel["top_m"]], "end": verified, "interior": nodes,
            "specified_receivers": end["receiving_members"], "specified_bar_paths": end["bar_paths"],
            "physical_joint_xyz_m": geometry["physical_walls"][panel["wall"]][joint]}
    return {"run": run.name, "source_sha256": input_sha, "result_sha256": snapshot["results_sha256"],
            "interface": geometry, "jobs": jobs}


def audit(base):
    parent = base / "verification/c104-transition-20261122/release-run/RUN-7dc0634b19e44a1c8286fb6368f5721d/parent.source"
    require(digest(parent) == PARENT_SHA, "DESIGN_SOURCE_CHANGED")
    source = load(parent)
    groups = source["column_axial"]["request"]["design_assignment"]["groups"]
    _, native_cases, native_combos = native_graph(source)
    names = sorted(set(groups["ductile"]) | set(groups["gravity"]))
    archive = base / "R08_C104_MESH"
    refined = base / "g6-worker-20261130/mesh-results/D-refinement"
    levels = {"D": (archive / "runs/20261121T063930812557Z/mesh-2", archive / "C104_MESH.$et")}
    for axis in ("horizontal", "vertical"):
        folder = refined / ("D_" + axis)
        levels[axis] = (folder, folder / ("C104_D_" + axis + ".$et"))
    models = {}
    graphs = {}
    assignments = {}
    books = {}
    for label, (folder, deck) in levels.items():
        seal = load(folder / "finished.json")
        hashes = {p.name: digest(p) for p in (folder / "frame_forces.json", folder / "analysis_mesh.json",
                                              folder / "case_statuses.json", folder / "finished.json", deck)}
        require(hashes["frame_forces.json"] == seal["frame_sha"], "FRAME_SEAL_CHANGED:" + label)
        if label != "D":
            require(hashes["analysis_mesh.json"] == seal["analysis_mesh_sha256"]
                    and hashes["case_statuses.json"] == seal["case_statuses_sha256"]
                    and hashes[deck.name] == seal["input_export_sha256"], "REFINEMENT_SEAL_CHANGED:" + label)
        graphs[label] = combo_graph(deck, names)
        books[label] = export_catalog(deck.read_text(encoding="latin-1"), native_combos, native_cases)
        assignments[label] = _assigned(source, read_deck(deck, names))
        frame = load(folder / "frame_forces.json")
        models[label] = face_population(frame, load(folder / "analysis_mesh.json"), assignments[label])
        status = load(folder / "case_statuses.json")
        require(status["return"] == 0 and all(s == 4 for s in status["statuses"].values()), "UNSOLVED_SEALED_CASE")
        models[label].update(physical_solved=sorted(n for n in status["statuses"] if not n.startswith("~")),
                             internal_solved=sorted(n for n in status["statuses"] if n.startswith("~")), hashes=hashes)
        if label != "D":
            log = deck.with_suffix(".LOG")
            tags = [line.split("CASE:", 1)[1].strip() for line in log.read_text("latin-1").splitlines()
                    if line.strip().startswith("CASE:")]
            models[label].update(solver_log_sha256=digest(log), solver_log_case_sequence=tags)
    require(graphs["D"] == graphs["horizontal"] == graphs["vertical"], "NESTED_DECK_DEFINITIONS_DIFFER")
    require(assignments["D"] == assignments["horizontal"] == assignments["vertical"], "ASSIGNMENT_FACTORS_DIFFER")
    require(books["D"] == books["horizontal"] == books["vertical"], "COMBINATION_BOOK_OR_DESIGN_TAGS_DIFFER")
    selected = set(models["horizontal"]["selected_cases"])
    missing = {n: sorted(set(info["terms"]) - selected) for n, info in assignments["horizontal"].items()}
    return {"schema": "c104.opening-combination-audit.v1", "assigned_source_sha256": PARENT_SHA,
            "requested_assignment": source["column_axial"]["request"]["design_assignment"],
            "full_book_count": len(books["D"][0]), "deck_design_tags": books["D"][1],
            "assigned": assignments["horizontal"], "direct_and_nested_graph": graphs["horizontal"],
            "horizontal_leaves_missing_from_six_case_archive": missing, "models": models,
            "original_building": anchorage_jobs(base / "RUN-874ab1d306634dde81a11c3ae1434341")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = audit(args.receipts)
    with args.output.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
