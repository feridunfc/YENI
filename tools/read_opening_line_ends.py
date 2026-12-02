"""Read the original W22/W23 two-joint body in a private, already solved ETABS copy."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import dist, isclose, isfinite
from pathlib import Path

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.engineering.basement_pier_geometry import required
from tbdy_next.engineering.mixed_demands import linear_coefficients, native_graph
from tbdy_next.engineering.opening_joint_balance import COMPONENTS, STEP, archived_actions, end_plan
from tbdy_next.etabs_source_gateway_windows import (
    available_tables, field_schema, get_results_setup_state, model_file, read_table,
    restore_results_setup_state, seal, selected_cases, selected_combinations, set_cases,
    set_combinations, verify,
)
from tbdy_next.frame_force_capture import _catalog_names
from tbdy_next.live_etabs import _with_etabs
from tbdy_next.wall_modal_capture import _native, _point_basis

CASE = "Soil_Ult"
OWNERS = {"~5163":"437", "~5174":"438"}
FRAME_TABLE = "Element Joint Forces - Frame"
SHELL_TABLE = "Element Joint Forces - Shells"


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def signed_rows(raw, roster, method):
    count,*cols = _native(raw, method)
    required(type(count) is int and count >= 0 and len(cols) == 12, "Invalid result arrays: " + method)
    if count == 0 and all(c is None or c == () or c == [] for c in cols):
        return 0, {}
    required(all(isinstance(c,(tuple,list)) and len(c) == count for c in cols), "Invalid result arrays: " + method)
    expected = {(r["element"],r["point"]):k for k,r in roster.items()}
    found = {}
    for obj,elm,node,case,step,number,*v in zip(*cols, strict=True):
        key = expected.get((elm,node))
        if key is None:
            continue
        # Generated lines have no physical frame object. The live mesh binds their shell owner.
        allowed = (key[0], "", None, elm) if method == "FrameJointForce" else (key[0],)
        required(obj in allowed and (case,step,number) == (CASE,STEP,0) and key not in found
                 and all(isfinite(x) for x in v), "Result identity, step or value differs: " + elm)
        found[key] = v
    return count, found


def same_mesh(sap, source, edge):
    names = ["Objects and Elements - " + g for g in ("Areas","Frames","Joints")]
    mesh = source["column_axial"]["r10_source"]["table_reads"]
    expected = end_plan(mesh,OWNERS,edge["point_bases"])
    live = {k:read_table(sap.DatabaseTables,k) for k in names}
    required(end_plan(live,OWNERS,edge["point_bases"]) == expected, "Live joint incidence differs")
    # Compare both endpoints including the endpoint outside the body.
    lines = {r["element"] for r in expected.values() if r["group"] != "shell"}
    def connectivity(t):
        return sorted((r["ObjName"], r["ElmName"], r["ElmJtI"], r["ElmJtJ"])
                      for r in t[names[1]]["rows"] if r["ElmName"] in lines)
    required(connectivity(live) == connectivity(mesh), "Live I/J endpoints differ")
    for node in OWNERS:
        xyz,matrix = edge["point_bases"][node]
        pos,basis = _point_basis(sap,node,xyz)
        required(dist(xyz,pos) < 1e-7 and dist(matrix,basis) < 1e-8, "Live point basis differs")
    return expected


def display_ends(db, catalog, lines, out, table_key, element_field):
    lookup = {(r["element"],r["point"]):k for k,r in lines.items()}
    receipt = out / (element_field + "-display.json")
    if table_key not in catalog:
        save(receipt, {"status":"TABLE_NOT_LISTED"})
        return {}
    table = read_table(db,table_key)
    raw = [r for r in table["rows"] if (r.get(element_field),r.get("Joint")) in lookup]
    schema = field_schema(db,table_key)
    save(receipt, {**{k:v for k,v in table.items() if k != "rows"},
                                    "rows_at_target":raw, "field_schema":schema})
    if not raw:
        return {}
    units = schema.get("units_by_field",{})
    required(all(str(units.get(c)).replace(" ","").replace("·","-").lower()
                 in (("kn",) if c.startswith("F") else ("kn-m","kn*m")) for c in COMPONENTS),
             "Frame display table has unresolved force or moment units")
    found = {}
    for r in raw:
        key = lookup[r[element_field],r["Joint"]]
        required(r["UniqueName"] in (key[0],"","None",key[1]) and r["OutputCase"] == CASE
                 and r["StepType"] == STEP and str(r.get("StepNumber","")) in ("", "None","0","0.0")
                 and key not in found, "Frame display identity or step differs")
        v = [float(r[c]) for c in COMPONENTS]
        required(all(isfinite(x) for x in v), "Nonfinite frame display result")
        found[key] = v
    return found


def capture(sap, model, source, out, pid):
    pressure = source["pier_section_forces"]["read"]["pressure_shells"]
    verify(pressure)
    solved = pressure["solved_sha256"]
    def guard():
        required(Path(model_file(sap)).resolve() == model and sha256(model.read_bytes()).hexdigest() == solved,
                 "Active model is not the hash-matched private solution")
    guard()
    db,setup = sap.DatabaseTables,sap.Results.Setup
    _,cases,graph = native_graph(source)
    leaves = linear_coefficients(CASE,graph,cases)
    count,names,flags = _native(sap.Analyze.GetCaseStatus(0,[],[]),"GetCaseStatus")
    required(len(names) == len(flags) == count, "Invalid case status array")
    states = dict(zip(names,flags,strict=True))
    locked = sap.GetModelIsLocked()
    save(out/"solution.json", {"solved_sha256":solved,"pid":pid,"locked":locked,"case_status":states})
    required(locked is True and all(states.get(c) == 4 for c in leaves), "Locked results for all Soil_Ult leaves required")
    keys = ("Name","Type","LoadName","SF","GUID")
    key = "Load Combination Definitions"
    def definition(table):
        required(table["status"] == "CAPTURED","Combination definitions unavailable")
        return sorted(tuple(r[k] for k in keys) for r in table["rows"] if r["Name"] == CASE)
    required(definition(read_table(db,key)) == definition(source["vs04_basis_probe"]["table_reads"][key]),
             "Soil_Ult definition differs")
    case_names = _catalog_names(sap.LoadCases.GetNameList(0,[],0))
    combos = _catalog_names(sap.RespCombo.GetNameList(0,[]))
    required(CASE in combos, "Missing Soil_Ult combination")
    before = get_results_setup_state(setup,cases=case_names,combos=combos)
    display,display_combos = selected_cases(db),selected_combinations(db)
    units = sap.GetPresentUnits()
    rows = []
    try:
        guard()
        if units != 6:
            _native(sap.SetPresentUnits(6), "Set kN/m/C")
        required(sap.GetPresentUnits() == 6, "Unverified capture units")
        edge = pressure["edge_actions"]
        roster = same_mesh(sap,source,edge)
        guard()
        set_cases(db,())
        set_combinations(db,(CASE,))
        _native(setup.DeselectAllCasesAndCombosForOutput(),"Clear output")
        _native(setup.SetComboSelectedForOutput(CASE,True),"Select Soil_Ult")
        required(selected_cases(db) == () and selected_combinations(db) == (CASE,)
                 and get_results_setup_state(setup,cases=case_names,combos=combos) ==
                 {"cases":dict.fromkeys(case_names,False),"combos":{c:c == CASE for c in combos}},
                 "Native or display output selections differ")
        archived = archived_actions(edge,roster,CASE)
        shells = {k:r for k,r in roster.items() if r["group"] == "shell"}
        witness, measured = {}, {}
        lines = {k:r for k,r in roster.items() if r["group"] != "shell"}
        for uid in sorted(set(OWNERS.values())):
            part = {k:r for k,r in shells.items() if k[0] == uid}
            raw = sap.Results.AreaJointForceShell(uid,0,0,*([] for _ in range(12)))
            _,found = signed_rows(raw,part,"AreaJointForceShell")
            witness.update(found)
            _,generated = signed_rows(raw,{k:r for k,r in lines.items() if k[0] == uid},"AreaJointForceShell")
            measured.update({k:("AreaJointForceShell",v) for k,v in generated.items()})
        required(set(witness) == set(shells) and all(k in archived and all(isclose(x,y,abs_tol=1e-7,rel_tol=1e-10)
                 for x,y in zip(archived[k],v,strict=True)) for k,v in witness.items()), "Archived shell forces differ")
        witnesses = [{"owner":k[0],"element":k[1],"point":k[2],"case":CASE,"step":STEP,"step_number":0,
                      "local_kn_knm":v} for k,v in sorted(witness.items())]
        save(out/"shell-witness.json",witnesses)
        api,diagnostics = {},{}
        for elm in sorted({k[1] for k in lines}):
            part = {k:r for k,r in lines.items() if k[1] == elm}
            try:
                raw = sap.Results.FrameJointForce(elm,1,0,*([] for _ in range(12)))
                n,found = signed_rows(raw,part,"FrameJointForce")
            except Exception as exc:
                diagnostics[elm] = {"native_rows":None,"error":str(exc)}
            else:
                api.update(found)
                diagnostics[elm] = {"native_rows":n,"matching_ends":len(found)}
        save(out/"frame-requests.json",diagnostics)
        catalog = {t["table_key"] for t in available_tables(db)}
        constraints = {}
        for k in sorted(k for k in catalog if "constraint" in k.lower()):
            t = read_table(db,k)
            constraints[k] = {**{i:v for i,v in t.items() if i != "rows"},
                              "rows": [r for r in t["rows"] if any(v in set(OWNERS)|{x[1] for x in lines} for v in r.values())]}
        save(out/"constraint-tables.json",constraints)
        channels = [("FrameJointForce",api,1e-7)]
        for method,field in ((FRAME_TABLE,"FrameElm"),(SHELL_TABLE,"ShellElm")):
            channels.append((method,display_ends(db,catalog,lines,out,method,field),.001))
        for method,found,tolerance in channels:
            for k,v in found.items():
                if k in measured:
                    required(all(isclose(a,b,abs_tol=tolerance,rel_tol=1e-8)
                                 for a,b in zip(measured[k][1],v,strict=True)), "Signed native channels disagree")
                else:
                    measured[k] = (method,v)
        for k,(method,v) in sorted(measured.items()):
            rows.append({**lines[k],"case":CASE,"step":STEP,"step_number":0,"local_kn_knm":v,"method":method})
    finally:
        # In a single window the operator can switch models. Never restore the old filters onto another file.
        guard()
        try:
            try:
                set_cases(db,display)
            finally:
                set_combinations(db,display_combos)
        finally:
            try:
                restore_results_setup_state(setup,before)
            finally:
                if units != 6:
                    _native(sap.SetPresentUnits(units), "Restore display units")
        required(sap.GetPresentUnits() == units and selected_cases(db) == display
                 and selected_combinations(db) == display_combos, "Display state restoration failed")
    guard()
    required(sap.GetModelIsLocked() is True,"Lock changed while reading")
    return seal({"schema":"tbdy.next.opening-line-ends.v1","units":6,"components":COMPONENTS,
                 "solved_sha256":solved,"pressure_payload_sha256":pressure["payload_sha256"],
                 "point_bases":{n:edge["point_bases"][n] for n in OWNERS},
                 "shell_witness":witnesses,"expected_line_ends":list(lines.values()),
                 "shell_witness_verified":True,"selection_restored":True,"rows":rows})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source","model","out"):
        parser.add_argument("--"+key,type=Path,required=True)
    parser.add_argument("--enrich", action="store_true", help="Write a new building input beside a verified, nonempty read")
    parser.add_argument("--pid",type=int, help="Existing ETABS process, defaults to the active instance")
    args = parser.parse_args()
    model = args.model.resolve(strict=True)
    out = args.out / datetime.now(timezone.utc).strftime("read-%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    try:
        source = json.loads(archive_bytes(args.source))
        original = Path(source["capture_metadata"]["model_filename"]).with_suffix(".EDB").resolve()
        required(model != original and model.parent.name == "native-copy" and model.suffix.upper() == ".EDB",
                 "A separate native-copy directory is required")
        manifest = json.loads((model.parent.parent/"isolated-input.json").read_bytes())
        expected = source["pier_section_forces"]["read"]["pressure_shells"]["solved_sha256"]
        required(manifest.get(model.name) == expected and all(Path(name).name == name
                 and sha256((model.parent/name).read_bytes()).hexdigest() == digest for name,digest in manifest.items()),
                 "Private backup or companion files differ")
        pid = args.pid
        result = _with_etabs(pid,lambda sap:capture(sap,model,source,out,pid))
        save(out/"line-ends.json",result)
        if args.enrich and result["rows"]:
            from tbdy_next.engineering.opening_joint_balance import SOURCE_KEY
            required(SOURCE_KEY not in source, "A supplemental opening read already exists on this input")
            with (out/"building-with-line-ends.source").open("x", encoding="utf-8") as fp:
                json.dump({**source,SOURCE_KEY:result},fp,ensure_ascii=False,separators=(",",":"),allow_nan=False)
        print(f"Sealed {len(result['rows'])} signed end records. {out}",flush=True)
    except Exception as exc:
        save(out/"blocked.json",{"status":"HOLD","error":str(exc),"exception":type(exc).__name__})
        raise


if __name__ == "__main__":
    main()
