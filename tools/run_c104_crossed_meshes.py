"""Solve a pair of C104 mesh variants in separate private copies with the original 15 cases."""
from __future__ import annotations

import argparse
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
from shutil import copyfile
from socket import AF_INET,SOCK_STREAM,SOL_SOCKET,socket
from tempfile import NamedTemporaryFile

from read_c104_design_interface import (DECK_ENCODING, MESH, POINTS, REFERENCE, digest, direct_model_path, editing_rows, guard_model, interface_geometry,
                                        native, point_matrices, require, save, states, text_shape)
from tbdy_next.column_engine.source_bank import native_frame_force_rows
from tbdy_next.etabs_source_gateway_windows import (model_file, read_table, selected_cases, selected_combinations,
                                                    set_cases, set_combinations)
from tbdy_next.frame_force_capture import capture_frame_forces, get_results_setup_state, restore_results_setup_state
from tbdy_next.live_etabs import _with_etabs

BASE_DIVISIONS={"436":(103,7),"437":(30,4)}
CORE=("211",)
WALLS=("436","437")

def save_readback(path,value):
    if path.exists():
        require(load(path)==json.loads(json.dumps(value,ensure_ascii=False,allow_nan=False)),
                "Recovered numerical result changed: "+path.name)
        return
    with NamedTemporaryFile(mode="w",dir=path.parent,suffix=".partial",encoding="utf-8",delete=False) as temp:
        staged=Path(temp.name)
        try:
            json.dump(value,temp,ensure_ascii=False,allow_nan=False)
        except BaseException:
            temp.close()
            staged.unlink()
            raise
    try:
        if os.name == "nt":
            staged.rename(path)  # Windows rename refuses to overwrite an existing capture.
        else:
            os.link(staged,path)
    except FileExistsError:
        require(staged.read_bytes() == path.read_bytes(), "Concurrent numerical result changed: "+path.name)
    finally:
        staged.unlink(missing_ok=True)


def selected_shell_data(sap, walls=WALLS):
    setup=sap.Results.Setup
    _,names=native(sap.LoadCases.GetNameList(0,[],0),"Cases GetNameList")
    _,combos=native(sap.RespCombo.GetNameList(0,[]),"Combinations GetNameList")
    before=get_results_setup_state(setup,cases=names,combos=combos)
    during={"cases":{n:n in REFERENCE for n in names},"combos":dict.fromkeys(combos,False)}
    try:
        native(setup.DeselectAllCasesAndCombosForOutput(),"Reset ETABS output selection")
        for n in REFERENCE:
            native(setup.SetCaseSelectedForOutput(n,True),"Select "+n)
        require(get_results_setup_state(setup,cases=names,combos=combos)==during,"Wrong private output selection")
        a={u:native(sap.Results.AreaJointForceShell(u,0,0,*([] for _ in range(12))),"Read wall shell forces "+u)
           for u in walls}
        a["base_react"]=native(sap.Results.BaseReact(0,*([] for _ in range(9)),0.,0.,0.),"BaseReact")
    finally:
        restore_results_setup_state(setup,before)
        require(get_results_setup_state(setup,cases=names,combos=combos)==before,"Output state restoration failed")
    return a


def collect_mesh(sap):
    db=sap.DatabaseTables
    af=read_table(db,"Objects and Elements - Areas")
    ff=read_table(db,"Objects and Elements - Frames")
    pt=read_table(db,"Objects and Elements - Joints")
    require(all(x["status"]=="CAPTURED" for x in (af,ff,pt)),"Missing native analysis mesh")
    walls=[r for r in af["rows"] if r["ObjType"]=="Wall" and r["ObjName"] in WALLS]
    elements=[r for r in ff["rows"] if r["ObjType"]=="Frame" and r["ObjName"] in CORE]
    wanted={r[k] for r in walls for k in ("ElmJt1","ElmJt2","ElmJt3","ElmJt4") if r.get(k) not in (None,"None","")}
    wanted|={r[k] for r in elements for k in ("ElmJtI","ElmJtJ")}
    coords={r["ElmName"]:[float(r["Global"+d]) for d in "XYZ"] for r in pt["rows"] if r["ElmName"] in wanted}
    require(wanted==set(coords),"Missing mesh joints")
    edges={u:set() for u in WALLS}
    for r in walls:
        ns=[r[k] for k in ("ElmJt1","ElmJt2","ElmJt3","ElmJt4") if r.get(k) not in (None,"None","")]
        for a,b in zip(ns,ns[1:]+ns[:1]):
            edges[r["ObjName"]].add(frozenset((a,b)))
    parts=[]
    for r in elements:
        if r["ObjName"]=="211":
            ns=(r["ElmJtI"],r["ElmJtJ"])
            parts.append({"element_id":r["ElmName"],"nodes":ns,
                          "z_m":[coords[h][2] for h in ns],
                          "exact_common_edge_walls":[u for u in WALLS if frozenset(ns) in edges[u]]})
    require(parts,"Empty C104 frame mesh")
    return {"area_elements":walls,"frame_elements":elements,"joint_coords":coords,"C104_segments":parts}



def load(p):
    return json.loads(p.read_bytes())

def cross_inputs(rows,vscale,hscale):
    out={r["UniqueName"]:dict(r) for r in rows}
    for uid,(nv,nh) in BASE_DIVISIONS.items():
        out[uid].update(Nv=str(nv*vscale),Nh=str(nh*hscale))
    return out


def pristine_refinement(clone, template_sha):
    """Recognize a private D copy left before its first analysis request."""
    if not clone.is_file() or clone.stat().st_nlink != 1:
        return False
    if not direct_model_path(clone):
        return False
    allowed = {clone.name, clone.name + ".tlog", clone.with_suffix(".ico").name}
    backup = clone.with_suffix(".ebk")
    if backup.exists():
        if (not backup.is_file() or not direct_model_path(backup) or backup.stat().st_nlink != 1
                or digest(backup) != template_sha):
            return False
        allowed.add(backup.name)
    return (all(p.is_file() and not p.is_symlink() and p.name in allowed for p in clone.parent.iterdir())
            and digest(clone) == template_sha)


def verify_editable_start(sap, rows, expected):
    by_id = {str(row["UniqueName"]):row for row in rows}
    require(len(by_id) == len(rows), "Duplicate editable wall identity")
    for uid, reference in expected.items():
        row = by_id.get(uid, {})
        require(all(str(row.get(k)) == reference[k] for k in ("MeshOption", "Nv", "Nh", "Restraints")),
                f"Initial editable mesh for {uid}: {row!r}, expected {reference!r}")
        identity = native(sap.AreaObj.GetLabelFromName(uid, "", ""), "Identify starting wall " + uid)
        require(identity == [reference["Label"], reference["Story"]], "Initial wall identity differs for " + uid)


def mesh_field_changes(before, after):
    prior = {r["UniqueName"]:r for r in before}
    require(len(prior) == len(before) and prior.keys() == after.keys(), "Wall mesh identities changed")
    changes = []
    for uid, row in prior.items():
        require(row.keys() == after[uid].keys(), "Wall mesh fields changed for " + uid)
        changes.extend((uid, field) for field in row if row[field] != after[uid][field])
    return sorted(changes)


def apply_mesh_rows(db, version, fields, rows, edited, guard):
    require({"UniqueName","Nv","Nh"} <= set(fields), "Missing mesh division fields")
    mesh_field_changes(rows, edited)
    flat = [str(row[k]) if row.get(k) not in (None,"None","") else "" for row in edited.values() for k in fields]
    guard()
    native(db.SetTableForEditingArray(MESH,version,fields,len(rows),flat), "Edit mesh divisions")
    errors = native(db.ApplyEditedTables(True,0,0,0,0,""), "Apply mesh divisions")
    require(errors[:2] == [0,0], "Native import failed")


def verify_deck_divisions(deck, expected):
    lines = deck.read_text(encoding=DECK_ENCODING).splitlines()
    for row in expected.values():
        identity = r'^\s*AREAASSIGN\s+"' + re.escape(row["Label"]) + r'"\s+"' + re.escape(row["Story"]) + r'"(?:\s|$)'
        assignments = [s for s in lines if re.match(identity,s) and "MESHVERT" in s]
        require(len(assignments) == 1, "Missing or repeated deck mesh for " + row["UniqueName"])
        counts = re.findall(r'\bMESHVERT\s+(\d+)\s+MESHHORIZ\s+(\d+)\b', assignments[0])
        require(counts == [(row["Nv"],row["Nh"])], "Exported mesh differs for " + row["UniqueName"])


def vertical_export_file(active, clone):
    if (clone.parent.name != "D_vertical" or clone.name != "C104_D_vertical.EDB"
            or active.parent.parent != clone.parent.parent
            or not re.fullmatch(r"vertical-input-\d{8}T\d{12}Z",active.parent.name)
            or active.stem not in ("before","restored-D") or active.suffix.lower() not in (".e2k",".$et",".edb")):
        return None
    path = active.with_suffix(".e2k")
    if not path.is_file() or path.stat().st_nlink != 1 or not direct_model_path(path):
        return None
    if active != path and (active.exists() or active.is_symlink()):
        return None
    return path


def previous_vertical_export(active, clone, template, template_sha):
    """Only identify a private text export for reopening the untouched binary vertical copy."""
    path = vertical_export_file(active,clone)
    if active == clone.with_suffix(".e2k") and not active.exists() and not active.is_symlink():
        for folder in sorted(clone.parent.parent.glob("vertical-input-*"),reverse=True):
            for name in ("restored-D.e2k","before.e2k"):
                path = vertical_export_file(folder/name,clone)
                if path is not None:
                    break
            if path is not None:
                break
    if path is None:
        return None
    require(pristine_refinement(clone,template_sha) and digest(template)==template_sha,
            "Vertical binary or archive changed after the private export")
    horizontal = clone.parent.parent/"D_horizontal"
    seal = load(horizontal/"finished.json")
    mesh = horizontal/"mesh_assignments.json"
    require(digest(mesh)==seal["mesh_assignment_sha256"] and seal["inputs_match_reference"] is True
            and digest(horizontal/"C104_D_horizontal.EDB")==seal["model_sha_before_final_save"],
            "Horizontal source changed after the vertical export")
    known = load(mesh)
    verify_deck_divisions(path,known if path.stem=="before" else cross_inputs(known.values(),2,2))
    require(text_shape(path)==text_shape(template.with_suffix(".$et")), "Previous export differs from physical D")
    return path


def guard_vertical_preparation(sap, clone, d_sha, exports, strict_guard):
    active = Path(model_file(sap))
    path = vertical_export_file(active,clone)
    if active == clone.with_suffix(".e2k") and exports and not active.exists() and not active.is_symlink():
        # ETABS 23.2 can report the vertical binary stem with a text extension
        # even though it wrote the deck under the explicit export filename.
        path = vertical_export_file(next(reversed(exports)),clone)
    if path is None or path not in exports:
        strict_guard()
        return
    require(pristine_refinement(clone,d_sha) and digest(path)==exports[path],
            "Private vertical input or its active text export changed")


def restore_vertical_d_start(sap, clone, d_sha, d_deck, expected, display, policies, guard, exports):
    """Restore only the two sealed H counts in an unsubmitted, byte-verified vertical D copy."""
    horizontal = cross_inputs(expected.values(),2,4)
    observed = {r["UniqueName"]:r for r in display["rows"] if r["UniqueName"] in expected}
    if display["status"] != "CAPTURED" or observed != horizontal:
        return display, None
    require(clone.parent.name == "D_vertical" and clone.name == "C104_D_vertical.EDB"
            and pristine_refinement(clone,d_sha) and not sap.GetModelIsLocked(),
            "Unverified or locked vertical input for D restoration")
    guard()
    h_folder = clone.parent.parent/"D_horizontal"
    seal_file = h_folder/"finished.json"
    seal = load(seal_file)
    h_model = h_folder/"C104_D_horizontal.EDB"
    h_deck = h_model.with_suffix(".$et")
    h_mesh = h_folder/"mesh_assignments.json"
    h_policy = h_folder/"wall-policies.json"
    require(seal["inputs_match_reference"] is True and (seal["vertical"],seal["horizontal"]) == (2,4)
            and not clone.samefile(h_model) and digest(h_model) == seal["model_sha_before_final_save"]
            and digest(h_deck) == seal["input_export_sha256"] and digest(h_mesh) == seal["mesh_assignment_sha256"]
            and load(h_mesh) == observed and digest(h_policy) == seal["wall_policy_sha256"] and load(h_policy) == policies,
            "Resident mesh does not match the sealed horizontal source")
    reference = text_shape(d_deck)
    require(text_shape(h_deck) == reference, "Horizontal physical inputs differ from D")
    verify_deck_divisions(d_deck,expected)
    verify_deck_divisions(h_deck,horizontal)
    actual_policies = {u:native(sap.AreaObj.GetEdgeConstraint(u,False),"Read edge policy "+u) for u in (*WALLS,"438")}
    require(actual_policies == policies, "Resident edge constraints differ from D")
    proof = clone.parent.parent/("vertical-input-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    proof.mkdir()
    def export_deck(name, divisions):
        guard()
        path = proof/(name+".e2k")
        native(sap.File.ExportFile(str(path),1),"Export private text input "+name)
        require(path.is_file() and text_shape(path)==reference,"Live physical deck differs from D at "+name)
        verify_deck_divisions(path,divisions)
        checksum = digest(path)
        exports[path] = checksum
        guard()
        print("Verified native text export",name,"active path",model_file(sap),flush=True)
        return checksum
    before_sha = export_deck("before",horizontal)
    db = sap.DatabaseTables
    target = cross_inputs(display["rows"],2,2)
    required_changes = [("436","Nh"),("437","Nh")]
    require(mesh_field_changes(display["rows"],target)==required_changes,"Unexpected D restoration fields")
    try:
        ver,cols,rows = editing_rows(db)
        verify_editable_start(sap,rows,horizontal)
        edited = cross_inputs(rows,2,2)
        require(mesh_field_changes(rows,edited)==required_changes,"D restoration changed another editable field")
        apply_mesh_rows(db,ver,cols,rows,edited,guard)
    finally:
        db.CancelTableEditing()
    after = read_table(db,MESH)
    require(after["status"]=="CAPTURED" and not mesh_field_changes(after["rows"],target),
            "Restored full display table differs from D")
    try:
        _,after_cols,after_rows = editing_rows(db)
        require(after_cols==cols and not mesh_field_changes(after_rows,edited),"Restored full editable table differs from D")
        verify_editable_start(sap,after_rows,expected)
    finally:
        db.CancelTableEditing()
    after_sha = export_deck("restored-D",expected)
    require({u:native(sap.AreaObj.GetEdgeConstraint(u,False),"Check restored edge "+u) for u in (*WALLS,"438")} == policies,
            "Restored edge constraints differ from D")
    require(digest(h_model)==seal["model_sha_before_final_save"], "Protected horizontal EDB changed")
    marker = proof/"restored.json"
    save_readback(marker,{"vertical_disk_D_sha256":d_sha,"horizontal_seal_sha256":digest(seal_file),
                          "before_e2k_sha256":before_sha,"restored_D_e2k_sha256":after_sha,
                          "display_rows":len(after["rows"]),"editable_rows":len(after_rows),
                          "changed_fields":required_changes,"before":observed,"restored":expected,"edge_policies":policies})
    print("Verified D input restored in the private vertical copy",marker,flush=True)
    return after, {"file":marker.relative_to(clone.parent.parent).as_posix(),"sha256":digest(marker)}


def set_clone_units(sap):
    if sap.GetPresentUnits() != 6:
        native(sap.SetPresentUnits(6), "Set kN, m, C on private model")
    require(sap.GetPresentUnits() == 6, "Private model units must be kN, m, C")


def frame_cuts(capture, mesh):
    require(not capture["errors"] and capture["units_code"]==6 and
            capture["output_selection_before"]==capture["output_selection_after"], "Invalid frame capture or restoration")
    ends={}
    for z,side in ((-1.55,0),(-1.50,1),(-1.50,0),(-1.45,1)):
        segment,=(s for s in mesh["C104_segments"] if abs(s["z_m"][side]-z)<1e-7)
        ends.setdefault(segment["element_id"],[]).append((z,side,segment["z_m"][1]-segment["z_m"][0] if side else 0.))
    cuts=set()
    for _,station,element,es,case,step,num,*_ in native_frame_force_rows(capture["rowsets"]["211"],"211"):
        for z,side,pos in ends.get(element,()):
            if abs(es-pos)<2e-6 and abs(station-5.15-z)<2e-6:
                key=(z,side,case,step,num)
                require(key not in cuts,"Duplicate C104 face/case/step")
                cuts.add(key)
    return cuts


def signed_witnesses(capture):
    return {row[:7]:row[7:] for row in native_frame_force_rows(capture["rowsets"]["211"],"211")
            if row[4] in REFERENCE}


def read_assigned_again(sap, directory, combos, physical, required):
    """Supplement a sealed capture using only the same solved private generation."""
    seal=load(directory/"finished.json")
    primary=load(directory/"frame_forces.json")
    mesh=load(directory/"analysis_mesh.json")
    supplemental=directory/"assigned-frame-forces.json"
    if required<=frame_cuts(primary,mesh):
        return True
    witness=signed_witnesses(primary)
    required_signed={key for key in required if key[2] in REFERENCE}
    required_design=required-required_signed
    require(bool(witness) and required_signed<=frame_cuts(primary,mesh),"Missing signed source witnesses")
    controls_file=directory/"assigned-frame-controls.json"
    if supplemental.is_file():
        existing=load(supplemental)
        controls=existing if signed_witnesses(existing) else load(controls_file)
        require(required_design<=frame_cuts(existing,mesh) and required_signed<=frame_cuts(controls,mesh)
                and signed_witnesses(controls)==witness,
                "Existing supplemental frame does not reproduce the sealed forces")
        return True
    locked=sap.GetModelIsLocked()
    if not locked:
        print("Read-only supplemental frame unavailable on unlocked",directory.name,flush=True)
        return False
    status=states(sap.Analyze.GetCaseStatus(0,[],[]),"Read previously solved status")
    print("Supplemental frame read",directory.name,"locked",locked,"cases",status,flush=True)
    if any(status.get(c)!=4 for c in physical):
        return False
    clone=directory/("C104_"+directory.name+".EDB")
    require(Path(model_file(sap)) in (clone,clone.with_suffix(".$et")) and digest(clone)==seal["model_sha_before_final_save"],
            "Solved EDB generation changed before supplemental read")
    db=sap.DatabaseTables
    case_before,combo_before=selected_cases(db),selected_combinations(db)
    setup=sap.Results.Setup
    case_names=tuple(primary["output_selection_before"]["cases"])
    combo_names=tuple(primary["output_selection_before"]["combos"])
    setup_before=get_results_setup_state(setup,cases=case_names,combos=combo_names)
    only=None
    controls=None
    try:
        force_cases=tuple(c for c in physical if c!="Modal")
        set_cases(db,force_cases)
        set_combinations(db,combos)
        require(set(selected_cases(db))==set(force_cases) and set(selected_combinations(db))==set(combos),
                "Supplemental database selection differs")
        table=read_table(db,"Element Forces - Columns")
        print("Native column table",table["status"],table.get("row_count"),table.get("fields"),flush=True)
        extra=capture_frame_forces(sap,members=("211",),cases=force_cases,combinations=combos)
        if extra["errors"] or not required<=frame_cuts(extra,mesh):
            only=capture_frame_forces(sap,members=("211",),combinations=combos)
            controls=capture_frame_forces(sap,members=("211",),cases=REFERENCE)
    finally:
        try:
            try:
                set_cases(db,case_before)
            finally:
                set_combinations(db,combo_before)
        finally:
            if get_results_setup_state(setup,cases=case_names,combos=combo_names)!=setup_before:
                restore_results_setup_state(setup,setup_before)
        require(set(selected_cases(db))==set(case_before) and set(selected_combinations(db))==set(combo_before),
                "Supplemental database selections were not restored")
        require(get_results_setup_state(setup,cases=case_names,combos=combo_names)==setup_before,
                "Supplemental output selections were not restored")
    require(sap.GetModelIsLocked() and Path(model_file(sap)) in (clone,clone.with_suffix(".$et"))
            and digest(clone)==seal["model_sha_before_final_save"],
            "Solved model changed during supplemental read")
    if only is not None:
        require(required_signed<=frame_cuts(controls,mesh) and signed_witnesses(controls)==witness,
                "Adjacent signed controls differ from the sealed frame")
        if not only["errors"] and required_design<=frame_cuts(only,mesh):
            save_readback(controls_file,controls)
            save_readback(supplemental,only)
            print("Recovered all assigned cuts from the combination-only native selection",flush=True)
            return True
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        save_readback(directory/("combination-only-partial-"+stamp+".json"),only)
        table_rows=[r for r in table.get("rows",[]) if r.get("UniqueName")=="211" or r.get("ObjName")=="211"]
        save_readback(directory/("column-table-read-"+stamp+".json"),
                      {**{k:v for k,v in table.items() if k!="rows"},"c104_rows":table_rows})
    actual=set() if extra["errors"] else frame_cuts(extra,mesh)
    if actual:
        require(signed_witnesses(extra)==witness,"Supplemental signed frame witnesses differ")
    missing=required-actual
    print("Supplemental C104 face/steps",len(required)-len(missing),"of",len(required),
          "missing cases",sorted({key[2] for key in missing}),flush=True)
    if missing:
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        save_readback(directory/("supplemental-frame-partial-"+stamp+".json"),extra)
        return False
    save_readback(supplemental,extra)
    return True


def solve(sap,root,model,original,reference_export,archive_root,pair, *, refine_from_d=False,template=None):
    def exact_copy(active):
        guard_model(active,model,original)
    levels = (("D_horizontal",2,4),("D_vertical",4,2)) if refine_from_d else (("B",2,1),("C",1,2))
    active=Path(model_file(sap))
    base=load(pair/"both-complete.json")
    template=model if template is None else template
    initial_exports = {}
    if refine_from_d:
        vertical = root/"D_vertical"/"C104_D_vertical.EDB"
        prior_export = previous_vertical_export(active,vertical,template,base["fine_edb_sha256"])
        if prior_export is not None:
            print("Reopening the private vertical EDB from its verified text export",active,flush=True)
            native(sap.File.OpenFile(str(vertical)),"Return to private vertical binary")
            active=Path(model_file(sap))
            print("Native filename after private binary reopen",active,flush=True)
            if active == vertical.with_suffix(".e2k"):
                initial_exports[prior_export] = digest(prior_export)
            guard_vertical_preparation(sap,vertical,base["fine_edb_sha256"],initial_exports,
                                       lambda:guard_model(sap,vertical,original))
    recoverable=[]
    if refine_from_d:
        for n,_,_ in levels:
            copy=root/n/("C104_"+n+".EDB")
            if (copy.parent/"analysis-requested.json").is_file() or pristine_refinement(copy,base["fine_edb_sha256"]):
                recoverable.append(copy)
    if initial_exports:
        require(vertical in recoverable,"Vertical copy is no longer pristine after the private reopen")
    elif any(active in (c,c.with_suffix(".$et")) for c in recoverable):
        guard_model(sap,next(c for c in recoverable if active in (c,c.with_suffix(".$et"))),original)
    else:
        exact_copy(sap)
    set_clone_units(sap)
    fine=load(pair/"fine/complete.json")
    active_hash=digest(model)
    require(not template.samefile(original) and digest(template)==base["fine_edb_sha256"] and digest(original)==base["original_edb_sha256"]
            and digest(pair/"fine/complete.json")==base["fine_capture"] and fine["archived_controls_match"],
            "Original or approved D generation changed")
    reference_frame=load(pair/"fine/design-frame-forces.json")
    combos=reference_frame["output_selection_during"]["combos"]
    combos=tuple(n for n,on in combos.items() if on)
    require(len(combos)==11,"Unexpected assigned design population")
    expected=load(archive_root/"mesh-2/mesh_assignments.json")
    physical=[n for n,s in load(archive_root/"mesh-2/case_statuses.json")["statuses"].items() if not n.startswith("~") and s==4]
    require(len(physical)==15,"Unexpected existing load population")
    supplemental_hashes={}
    supplemental_controls={}
    attempted_before_switch=set()
    if refine_from_d:
        reference_cuts=frame_cuts(reference_frame,load(archive_root/"mesh-2/analysis_mesh.json"))
        require(len(reference_cuts)==100 and {k[2] for k in reference_cuts}==set(REFERENCE)|set(combos),
                "Unexpected D reference face/case population")
    switched=False
    finished=False
    try:
        for name,vscale,hscale in levels:
            directory=root/name
            clone=directory/("C104_"+name+".EDB")
            requested=directory/"analysis-requested.json"
            sealed=directory/"finished.json"
            if refine_from_d and sealed.is_file():
                seal=load(sealed)
                require(seal["vertical"]==vscale and seal["horizontal"]==hscale and seal["case_count"]==15
                        and seal["frame_sha"]==digest(directory/"frame_forces.json")
                        and seal["shear_shell_sha"]==digest(directory/"static_shell_forces.json")
                        and seal["analysis_mesh_sha256"]==digest(directory/"analysis_mesh.json")
                        and seal["case_statuses_sha256"]==digest(directory/"case_statuses.json")
                        and seal["point_matrices_sha256"]==digest(directory/"point-matrices.json"),
                        "Existing completed refinement changed")
                if name=="D_horizontal" and Path(model_file(sap)) in (clone,clone.with_suffix(".$et")):
                    guard_model(sap,clone,original)
                    if not read_assigned_again(sap,directory,combos,physical,reference_cuts):
                        attempted_before_switch.add(name)
                continue
            recovering=refine_from_d and requested.is_file()
            if recovering:
                mark=load(requested)
                require(mark["level"]==name and mark["cases"]==physical and
                        "A N A L Y S I S   C O M P L E T E" in clone.with_suffix(".LOG").read_text(errors="replace"),
                        "Existing analysis is incomplete; no second submission")
            elif refine_from_d and directory.exists():
                require(pristine_refinement(clone,base["fine_edb_sha256"]),
                        "Unsubmitted refinement is not a pristine private D copy")
                print("Resuming verified D copy before its first request",name,flush=True)
            else:
                directory.mkdir(exist_ok=False)
                copyfile(template,clone)
                require(digest(clone)==base["fine_edb_sha256"],"Clone fingerprint differs")
            def guard():
                current=Path(model_file(sap))
                require(current in (clone,clone.with_suffix(".$et")) and not clone.samefile(model)
                        and not clone.samefile(original) and clone.stat().st_nlink==1
                        and direct_model_path(clone),
                        "Operation outside the new private clone: "+str(current))
            preparing=guard
            exports={}
            if refine_from_d and name=="D_vertical" and not recovering:
                exports.update(initial_exports)
                def preparing():
                    guard_vertical_preparation(sap,clone,base["fine_edb_sha256"],exports,guard)
            if not exports and Path(model_file(sap)) not in (clone,clone.with_suffix(".$et")):
                native(sap.File.OpenFile(str(clone)),"Open "+name)
            switched=True
            preparing()
            set_clone_units(sap)
            if recovering:
                print("Reading completed solve without resubmission",name,flush=True)
                db=sap.DatabaseTables
                actual=read_table(db,MESH)
                target=cross_inputs(list(expected.values()),vscale,hscale)
                require(actual["status"]=="CAPTURED" and {r["UniqueName"]:r for r in actual["rows"] if r["UniqueName"] in target}==target
                        and text_shape(clone.with_suffix(".$et"))==text_shape(reference_export),"Recovered clone differs from requested mesh")
                policies={u:native(sap.AreaObj.GetEdgeConstraint(u,False),"Read "+u) for u in ("436","437","438")}
                require(policies==load(pair/"fine/wall-policies.json"),"Recovered constraint policy differs")
            else:
                if sap.GetModelIsLocked():native(sap.SetModelIsLocked(False),"Unlock only "+name)
                db=sap.DatabaseTables
                before=read_table(db,MESH)
                restoration=None
                if refine_from_d and name=="D_vertical":
                    before,restoration=restore_vertical_d_start(sap,clone,base["fine_edb_sha256"],
                        template.with_suffix(".$et"),expected,before,load(pair/"fine/wall-policies.json"),preparing,exports)
                observed={r["UniqueName"]:r for r in before["rows"] if r["UniqueName"] in expected}
                display_matches=before["status"]=="CAPTURED" and observed==expected
                if not display_matches:
                    print("Initial mesh display",before["status"],observed,before.get("error",""),flush=True)
                target=cross_inputs(expected.values(),vscale,hscale)
                try:
                    ver,cols,rows=editing_rows(db)
                    require({"UniqueName","Nv","Nh"}<=set(cols),"Missing mesh division fields")
                    if not display_matches:
                        verify_editable_start(sap,rows,expected)
                    edited=cross_inputs(rows,vscale,hscale)
                    apply_mesh_rows(db,ver,cols,rows,edited,preparing)
                finally:
                    db.CancelTableEditing()
                actual=read_table(db,MESH)
                if display_matches:
                    require(actual["status"]=="CAPTURED" and {r["UniqueName"]:r for r in actual["rows"]}==
                            cross_inputs(before["rows"],vscale,hscale),"Mesh readback differs")
                else:
                    try:
                        _,after_cols,after_rows=editing_rows(db)
                        require(after_cols==cols and {r["UniqueName"]:r for r in after_rows}==edited,
                                "Editable mesh readback differs")
                        verify_editable_start(sap,after_rows,target)
                    finally:
                        db.CancelTableEditing()
                policies={u:native(sap.AreaObj.GetEdgeConstraint(u,False),"Read "+u) for u in ("436","437","438")}
                require(policies==load(pair/"fine/wall-policies.json"),"W23 or adjoining edge policy differs")
                preparing()
                for case in physical:native(sap.Analyze.SetRunCaseFlag(case,True,False),"Arm "+case)
                preparing()
                native(sap.File.Save(str(clone)),"Save "+name+" private input")
                if refine_from_d and name=="D_vertical" and Path(model_file(sap))==clone.with_suffix(".e2k"):
                    require(not clone.with_suffix(".e2k").exists() and direct_model_path(clone)
                            and text_shape(clone.with_suffix(".$et"))==text_shape(reference_export),
                            "Cannot identify the saved private vertical input")
                    verify_deck_divisions(clone.with_suffix(".$et"),target)
                    native(sap.File.OpenFile(str(clone)),"Open saved private vertical binary before analysis")
                    guard()
                    set_clone_units(sap)
                    reopened=read_table(db,MESH)
                    require(reopened["status"]=="CAPTURED" and
                            {r["UniqueName"]:r for r in reopened["rows"] if r["UniqueName"] in target}==target,
                            "Saved vertical mesh changed on reopen")
                guard()
                require(text_shape(clone.with_suffix(".$et"))==text_shape(reference_export) and sap.GetPresentUnits()==6,
                        "Physical inputs or units differ")
                if refine_from_d:
                    verify_deck_divisions(clone.with_suffix(".$et"),target)
                print("Solving",name, "vertical subdivision multiplier",vscale,"horizontal",hscale,flush=True)
                if refine_from_d:
                    save(directory/"analysis-requested.json",{"level":name,"model_sha256":digest(clone),"cases":physical,
                         **({"restored_D_input":restoration} if restoration else {})})
                native(sap.Analyze.RunAnalysis(),"RunAnalysis "+name)
            guard()
            status=states(sap.Analyze.GetCaseStatus(0,[],[]),"Solved status")
            require(sap.GetModelIsLocked() and all(status[n]==4 for n in physical),"Incomplete crossed solve")
            save_readback(directory/"case_statuses.json",{"return":0,"statuses":status})
            save_readback(directory/"mesh_assignments.json",{u:target[u] for u in expected})
            mesh=collect_mesh(sap)
            parts=mesh["C104_segments"]
            require(len(parts)==103*vscale and all(c["exact_common_edge_walls"] for c in parts),"Disconnected C104 mesh")
            save_readback(directory/"analysis_mesh.json",mesh)
            frame_cases=tuple(c for c in physical if c!="Modal") if refine_from_d else REFERENCE
            fs=capture_frame_forces(sap,members=("211",),cases=frame_cases,combinations=combos)
            require(not fs["errors"] and fs["units_code"]==6,"Frame forces incomplete")
            primary_path=directory/"frame_forces.json"
            if refine_from_d and primary_path.exists():
                earlier=load(primary_path)
                require(bool(signed_witnesses(earlier)) and signed_witnesses(fs)==signed_witnesses(earlier),
                        "Resumed C104 signed frame rows differ")
                if not reference_cuts<=frame_cuts(earlier,mesh) and reference_cuts<=frame_cuts(fs,mesh):
                    save_readback(directory/"assigned-frame-forces.json",fs)
            else:
                save_readback(primary_path,fs)
            save_readback(directory/"static_shell_forces.json",selected_shell_data(sap,(*WALLS,"438") if refine_from_d else WALLS))
            dims=[read_table(db,"Objects and Elements - "+k) for k in ("Areas","Joints","Frames")]
            require(all(t["status"]=="CAPTURED" for t in dims),"Missing W23 analysis geometry")
            physical_mesh,owners=interface_geometry(*(t["rows"] for t in dims))
            save_readback(directory/"interface-mesh.json",physical_mesh)
            save_readback(directory/"wall-policies.json",policies)
            refinement_files={}
            if refine_from_d:
                coords=physical_mesh["coordinates"]
                nodes={r[k] for r in physical_mesh["area_cells"] if r["ObjType"]=="Wall" and r["ObjName"] in ("437","438")
                       for k in POINTS if r.get(k) in coords}
                save_readback(directory/"point-matrices.json",point_matrices(sap,coords,nodes))
                refinement_files["point_matrices_sha256"]=digest(directory/"point-matrices.json")
                refinement_files["analysis_mesh_sha256"]=digest(directory/"analysis_mesh.json")
                refinement_files["case_statuses_sha256"]=digest(directory/"case_statuses.json")
            save(directory/"finished.json",{"case_count":len(physical),"model_sha_before_final_save":digest(clone),
                 **refinement_files,
                 "column_segments":len(parts),"wall_common_segments":len(parts),
                 "frame_sha":digest(directory/"frame_forces.json"),"shear_shell_sha":digest(directory/"static_shell_forces.json"),
                 "inputs_match_reference":True,"vertical":vscale,"horizontal":hscale,
                 "edge_mesh_sha256":digest(directory/"interface-mesh.json"),"wall_policy_sha256":digest(directory/"wall-policies.json"),
                 "mesh_assignment_sha256":digest(directory/"mesh_assignments.json"),"input_export_sha256":digest(clone.with_suffix(".$et"))})
            print("Recorded",name,len(parts),"connected C104 segments.",flush=True)
        if refine_from_d:
            unavailable=[]
            for name,_,_ in reversed(levels):
                directory=root/name
                mesh=load(directory/"analysis_mesh.json")
                if reference_cuts<=frame_cuts(load(directory/"frame_forces.json"),mesh):
                    continue
                if name in attempted_before_switch:
                    unavailable.append(name)
                    continue
                clone=directory/("C104_"+name+".EDB")
                if not (directory/"assigned-frame-forces.json").is_file():
                    require(digest(clone)==load(directory/"finished.json")["model_sha_before_final_save"],
                            "Solved EDB differs before read-only reopen")
                    if Path(model_file(sap)) not in (clone,clone.with_suffix(".$et")):
                        native(sap.File.OpenFile(str(clone)),"Reopen solved "+name+" for reading")
                    guard_model(sap,clone,original)
                    switched=True
                    set_clone_units(sap)
                if read_assigned_again(sap,directory,combos,physical,reference_cuts):
                    supplemental_hashes[name]=digest(directory/"assigned-frame-forces.json")
                    if (directory/"assigned-frame-controls.json").is_file():
                        supplemental_controls[name]=digest(directory/"assigned-frame-controls.json")
                else:
                    unavailable.append(name)
            require(not unavailable,"Native assigned frame population unavailable: "+", ".join(unavailable))
        finished=True
    finally:
        if switched and (finished or not refine_from_d):
            native(sap.File.OpenFile(str(model)),"Return to D")
            exact_copy(sap)
        require(digest(model)==active_hash and digest(template)==base["fine_edb_sha256"]
                and digest(original)==base["original_edb_sha256"],"Protected EDB changed")
    save(root/"both-complete.json",{"a_d_capture":digest(pair/"both-complete.json"),"original_sha":base["original_edb_sha256"],
         **({"supplemental_frame_sha256":supplemental_hashes} if supplemental_hashes else {}),
         **({"supplemental_control_sha256":supplemental_controls} if supplemental_controls else {}),
         "levels":{n:digest(root/n/"finished.json") for n,_,_ in levels}})
    print("Crossed meshes complete:",root,flush=True)



def main():
    from socket import SO_EXCLUSIVEADDRUSE
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pid",type=int,required=True)
    p.add_argument("--refine-from-d", action="store_true", help="Run separate horizontal and vertical refinements from D")
    p.add_argument("--template",type=Path,help="Use the byte-verified D archive as the clone source if the private seed was re-saved")
    for arg in ("model","original","original-export","mesh-run","ad-run","out"):
        p.add_argument("--"+arg,type=Path,required=True)
    a=p.parse_args()
    model,original=a.model.resolve(strict=True),a.original.resolve(strict=True)
    require(not model.samefile(original),"Open the private D model")
    # The two authorized D refinements share a fixed destination. A repeated launch
    # cannot silently submit either analysis a second time.
    root=a.out.resolve()/("D-refinement" if a.refine_from_d else datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    with socket(AF_INET,SOCK_STREAM) as slot:
        slot.setsockopt(SOL_SOCKET,SO_EXCLUSIVEADDRUSE,1)
        slot.bind(("127.0.0.1",8876))
        root.mkdir(parents=True,exist_ok=a.refine_from_d)
        require(not (root/"both-complete.json").exists(),"Study already complete")
        print("Crossed C104 study:",root,flush=True)
        _with_etabs(a.pid,lambda sap:solve(sap,root,model,original,a.original_export.resolve(strict=True),
                                           a.mesh_run.resolve(strict=True),a.ad_run.resolve(strict=True),
                                           refine_from_d=a.refine_from_d,template=a.template.resolve(strict=True) if a.template else None))
if __name__=="__main__":
    main()
