"""Inspect a C104 generation in its current ETABS window without opening, saving or solving it."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from audit_c104_combination_readback import combo_graph
from read_c104_design_interface import REFERENCE, digest, native, save, states
from run_c104_crossed_meshes import frame_cuts, load, signed_witnesses
from tbdy_next.column_engine.source_bank import native_frame_force_rows
from tbdy_next.etabs_source_gateway_windows import (
    available_tables, model_file, selected_cases, selected_combinations,
)
from tbdy_next.frame_force_capture import capture_frame_forces, get_results_setup_state
from tbdy_next.live_etabs import _with_etabs


def read_definitions(sap, names):
    definitions = {}
    for name in names:
        kind, = native(sap.RespCombo.GetTypeCombo(name, 0), "Read combination type " + name)
        count, types, references, factors = native(
            sap.RespCombo.GetCaseList(name, 0, [], [], []), "Read combination terms " + name)
        if count != len(types) or count != len(references) or count != len(factors):
            raise ValueError("Incomplete native combination definition for " + name)
        definitions[name] = {"type": kind, "terms": list(zip(types, references, factors, strict=True))}
    return definitions


def matches_deck(definition, rows):
    kind, = (row[1] for row in rows if row[0] == "TYPE")
    expected = sorted((int(row[0] == "LOADCOMBO"), row[1], float(row[row.index("SF") + 1]))
                      for row in rows if row[0] in ("LOADCASE", "LOADCOMBO"))
    return (kind == "Linear Add" and definition["type"] == 0
            and sorted(tuple(term) for term in definition["terms"]) == expected)


def observation(getter):
    try:
        return getter()
    except Exception as exc:
        return {"read_error": f"{type(exc).__name__}: {exc}"}


def attempt(sap, folder, reference_folder, out):
    name = "C104_" + folder.name + ".EDB"
    model = folder / name
    seal = load(folder / "finished.json")
    frame = load(folder / "frame_forces.json")
    mesh = load(folder / "analysis_mesh.json")
    ref_frame = load(reference_folder / "frame_forces.json")
    ref_mesh = load(reference_folder / "analysis_mesh.json")
    request = load(folder / "analysis-requested.json")
    if (folder.name not in ("D_horizontal", "D_vertical")
            or Path(model_file(sap)) not in (model, model.with_suffix(".$et"))
            or digest(model) != seal["model_sha_before_final_save"]
            or digest(model.with_suffix(".$et")) != seal["input_export_sha256"]
            or digest(folder/"frame_forces.json") != seal["frame_sha"]
            or digest(folder/"analysis_mesh.json") != seal["analysis_mesh_sha256"]):
        raise ValueError("Active model or sealed evidence differs from the named private generation")
    combos = sorted(n for n,on in ref_frame["output_selection_during"]["combos"].items() if on)
    expected = {k for k in frame_cuts(ref_frame, ref_mesh) if k[2] in combos}
    if len(combos) != 11 or len(expected) != 76:
        raise ValueError("Unexpected D design denominator")
    _, case_catalog = native(sap.LoadCases.GetNameList(0, [], 0), "Load cases")
    _, combo_catalog = native(sap.RespCombo.GetNameList(0, []), "Combinations")
    db = sap.DatabaseTables
    setup = sap.Results.Setup

    def selections():
        return {"results": observation(lambda: get_results_setup_state(setup, cases=case_catalog, combos=combo_catalog)),
                "display_cases": observation(lambda: sorted(selected_cases(db))),
                "display_combos": observation(lambda: sorted(selected_combinations(db)))}

    def current_status():
        return observation(lambda: states(sap.Analyze.GetCaseStatus(0, [], []), "Existing generation status"))

    initial = selections()
    locked = sap.GetModelIsLocked()
    units = sap.GetPresentUnits()
    case_status = current_status()
    complete = locked is True and units == 6 and all(case_status.get(c) == 4 for c in request["cases"])
    record = {"model":str(model), "model_sha256":digest(model), "seal_sha256":digest(folder/"finished.json"),
              "locked":locked, "units":units, "case_status":case_status, "initial_selections":initial,
              "combo_catalog":list(combo_catalog), "required_combos":combos, "required_design_faces":len(expected),
              "before_filter_counter_basis":"All native rows for object 211", "attempts":[]}
    try:
        available = {entry["table_key"] for entry in available_tables(db)}
        record["relevant_table_keys"] = sorted(k for k in available if k in ("Load Combination Definitions","Element Forces - Columns"))
    except Exception as e:
        record["table_inventory_error"] = f"{type(e).__name__}: {e}"
    graph = combo_graph(model.with_suffix(".$et"), combos)
    definitions = {name: observation(lambda: read_definitions(sap, [name])[name]) for name in combos}
    record["native_definitions"] = definitions
    record["definitions_match_sealed_export"] = {
        name: matches_deck(value, graph[name]) if "read_error" not in value else None
        for name, value in definitions.items()}
    physical = tuple(c for c in request["cases"] if c != "Modal")
    old_signed_cases = tuple(c for c,on in frame["output_selection_during"]["cases"].items() if on)
    probes = [("combinations_only", (), combos)]
    if complete:
        probes.extend([("historical_horizontal_selection", tuple(REFERENCE), combos),
                       ("all_physical_force_cases", physical, combos), ("signed_controls", tuple(REFERENCE), ())])
    record["archived_selected_cases"] = old_signed_cases
    selections_readable = all("read_error" not in value for value in initial.values())
    for label, cases, combinations in probes:
        test = {"selection":label, "cases":cases, "combinations":combinations}
        try:
            if locked and not selections_readable:
                raise ValueError("Pre-read output selections are unavailable")
            data = capture_frame_forces(sap, members=("211",), cases=cases, combinations=combinations)
        except Exception as e:
            test["error"] = f"{type(e).__name__}: {e}"
        else:
            path = out/(label+".json")
            save(path,data)
            test.update(file=path.name, sha256=digest(path), errors=data["errors"])
            if not data["errors"]:
                rows = list(native_frame_force_rows(data["rowsets"]["211"],"211"))
                cuts = frame_cuts(data,mesh)
                test.update(rows=len(rows), combo_rows=sum(r[4] in combos for r in rows),
                            rows_by_output=dict(Counter(r[4] for r in rows)),
                            matched_design_faces=len(cuts & expected),
                            matched_signed_faces=sum(k[2] in REFERENCE for k in cuts))
                if label=="signed_controls":
                    test["sealed_signed_witnesses_equal"] = signed_witnesses(data)==signed_witnesses(frame)
        record["attempts"].append(test)
        if selections() != initial:
            raise ValueError("Native output or table selections differ after " + label)
    record["final_selections"]=selections()
    record["final_locked"]=sap.GetModelIsLocked()
    record["final_case_status"] = current_status()
    record["selections_verified"] = selections_readable and record["final_selections"] == initial
    if (record["final_case_status"]!=case_status or record["final_locked"]!=locked
            or sap.GetPresentUnits()!=units or digest(model)!=record["model_sha256"]
            or Path(model_file(sap)) not in (model,model.with_suffix(".$et"))):
        raise ValueError("The private model or case generation changed during inspection")
    record["same_generation_design_recovered"] = (
        complete and record["selections_verified"] and all(v is True for v in record["definitions_match_sealed_export"].values())
        and any(t.get("matched_design_faces") == len(expected) for t in record["attempts"])
        and any(t.get("sealed_signed_witnesses_equal") is True for t in record["attempts"]))
    save(out/"receipt.json",record)
    print("Read-only C104 receipt",out/"receipt.json",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid",required=True,type=int)
    parser.add_argument("--model-folder",required=True,type=Path)
    parser.add_argument("--reference-folder",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args=parser.parse_args()
    folder=args.model_folder.resolve(strict=True)
    reference=args.reference_folder.resolve(strict=True)
    out=args.out.resolve(strict=True)/("combination-read-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    out.mkdir()
    _with_etabs(args.pid,lambda sap:attempt(sap,folder,reference,out))


if __name__=="__main__":
    main()
