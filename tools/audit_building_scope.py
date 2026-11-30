"""Reopen an original building replay and audit the source population of the outstanding scopes."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.engineering.cli_adapter import _write_new
from tbdy_next.engineering.g1_contract import require
from tbdy_next.engineering.pipeline_snapshot import read_snapshot


def coupled_columns(tables, stages):
    edges = defaultdict(set)
    for cell in tables["Objects and Elements - Areas"]["rows"]:
        if cell["ObjType"] == "Wall":
            ring = [n for i in range(1,5) if (n:=cell.get("ElmJt"+str(i))) not in (None,"","None")]
            for first,second in zip(ring,ring[1:]+ring[:1]):
                edges[frozenset((first,second))].add(cell["ObjName"])
    segments = defaultdict(list)
    for row in tables["Objects and Elements - Frames"]["rows"]:
        if row["ObjType"] == "Frame":
            shared = edges.get(frozenset((row["ElmJtI"],row["ElmJtJ"])),set())
            segments[row["ObjName"]].append((row["ElmName"],sorted(shared)))
    building = stages["building_design"]
    r08 = stages["r08_local_slenderness"]
    out = []
    for col in building["columns"]:
        uid = col["member_id"]
        if col["status"] != "hold":
            continue
        local = r08["per_member"][uid]["physical_clear_length"]
        by_storey = r08["building_frame_design"]["storeys"][col["story"]]["columns"][uid]
        require(local["status"]==by_storey["reason"]=="ETABS_WALL_COUPLED_COLUMN_MESH","COUPLED_OWNER_MISMATCH:"+uid)
        rows = segments[uid]
        out.append({"member":uid,"label":col["label"],"story":col["story"],"mesh_segments":len(rows),
                    "shared_wall_edges":sum(bool(w) for _,w in rows),"incident_walls":sorted({w for _,walls in rows for w in walls}),
                    "axes":dict.fromkeys(("X","Y"),by_storey["reason"]),"open_gates":col["open_gates"]})
    require(len(out)==14,"COUPLED_EXPECTED_14")
    return {"columns":out,"compression":building["frame_wall_compression_scope"],
            "failed_confinement":[c for c in building["columns"] if c["status"]=="failed"]}


def inventory(source, stages, grains):
    tables=source["column_axial"]["r10_source"]["table_reads"]
    floors={r["UniqueName"]:r for r in tables["Floor Object Connectivity"]["rows"]}
    probes=source["vs04_diaphragm_probe"]
    joint_diaphragm={r["UniqueName"]:(r["Story"],r["Diaphragm"])
                     for r in probes["diaphragm_tables"]["Joint Assignments - Diaphragms"]["rows"]}
    force=probes["diaphragm_forces_selected_cases"]
    require(all(force["field_metadata"]["units_by_field"][k]=="kN" for k in ("FXDia","FYDia")),"DIAPHRAGM_FORCE_UNITS")
    diagnostics=[]
    diaphragms={tuple(v) for v in grains["diaphragms"]}
    unbound=[{k:r[k] for k in ("Story","UniqueName","OutputCase","StepType")} for r in force["rows"]
             if joint_diaphragm.get(r["UniqueName"]) not in diaphragms or joint_diaphragm[r["UniqueName"]][0]!=r["Story"]]
    for story,name in grains["diaphragms"]:
        rows=[r for r in force["rows"] if r["Story"]==story and joint_diaphragm.get(r["UniqueName"])==(story,name)]
        cases={}
        for case in sorted({r["OutputCase"] for r in rows}):
            directions={}
            for key in ("FXDia","FYDia"):
                row=max((r for r in rows if r["OutputCase"]==case),key=lambda v:abs(float(v[key])))
                directions[key]={"joint":row["UniqueName"],"step":row["StepType"],"kN":float(row[key])}
            cases[case]=directions
        diagnostics.append({"story":story,"diaphragm":name,"bound_joint_rows":len(rows),"nodal_extremes":cases})
    scopes={k:[a[0] for a in grains[k]] for k in ("slabs","mats","beams")}
    require(set(scopes["slabs"]+scopes["mats"])==set(floors),"FLOOR_POPULATION_CHANGED")
    checks=stages["building_design"]["checks"]
    require(sum(r["bound_joint_rows"] for r in diagnostics)+len(unbound)==len(force["rows"])==force["row_count"],
            "DIAPHRAGM_FORCE_DENOMINATOR")
    return {"diaphragms":diagnostics,"diaphragm_force_rows":force["row_count"],
            "directly_assigned_joint_rows":sum(r["bound_joint_rows"] for r in diagnostics),
            "joint_rows_without_matching_named_diaphragm":unbound,
            "diaphragm_generation_proven":probes["analysis_generation_proven"],"frozen_ids":scopes,
            "named_floor_examples":{k:floors[v[0]] for k,v in scopes.items() if k!="beams"},
            "coverage":[r for r in checks if r["name"] in ("Diaphragm collectors and chords","Slab flexure and punching",
                         "Mat contact and reinforced concrete design","Beam torsion and serviceability","B2 soft-storey comparisons")]}


def spectrum(stages, audit_dir):
    meta=json.loads((audit_dir/"manual-native-audit.json").read_bytes())
    exceptions=(audit_dir/"original-control-exceptions.json").read_bytes()
    require(sha256(exceptions).hexdigest()==meta["original_control_exceptions_sha256"],"SPECTRAL_EXCEPTIONS_DIGEST")
    residuals=json.loads(exceptions)
    bins=Counter()
    for row in residuals:
        a,b=row["original"],row["private"]
        require(abs(a-b)==row["absolute_difference"] and abs(a-b)>1e-8+1e-8*max(abs(a),abs(b)),"SPECTRAL_RESIDUAL_TOLERANCE")
        bins[row["case"]+"/"+row["component"]]+=1
    require(len(residuals)==138 and bins==meta["failures_by_case_component"],"SPECTRAL_RESIDUAL_SCOPE")
    alpha=stages["r14_closure"]["alpha_iteration"]
    pmm=stages["column_pmm"]
    scwb=Counter(j["status"] for m in stages["r10_live"]["per_member"].values() for j in m["scwb_joints"])
    return {"checks":meta["checks"],"source_sha256":meta["input_sha256"],"exceptions_sha256":sha256(exceptions).hexdigest(),
            "exceptions":residuals,"scwb_joint_end_direction_counts":dict(scwb),"alpha_method":alpha["method"],
            "alpha_authority":alpha["engineering_authority"],"pmm_population":[pmm["evaluated_station_count"],pmm["expected_station_count"]],
            "pmm_approval":pmm["formal_compliance"]}


def audit(run, spectrum_dir):
    raw=archive_bytes(run/"input.source");source=json.loads(raw)
    digest=sha256(raw).hexdigest()
    snapshot=read_snapshot(run,input_sha=digest)
    expected=json.loads((run/"g4-expected.json").read_bytes())
    require(expected["input_sha256"]==digest and snapshot["results"]["building_design"]["g4_contract"]["expected_population_sha256"]
            ==expected["population_sha256"],"ARCHIVED_G4_POPULATION")
    stages=snapshot["results"]
    return {"source_sha256":digest,"result_sha256":snapshot["results_sha256"],
            "coupled":coupled_columns(source["column_axial"]["r10_source"]["table_reads"],stages),
            "spectrum":spectrum(stages,spectrum_dir),"building":inventory(source,stages,expected["grains"])}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("run","spectrum_dir","output"):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    _write_new(args.output,audit(args.run,args.spectrum_dir))
