"""Replay the C104 refinement comparison directly from native corners, frame arrays and physical loads."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import fsum, isclose
from pathlib import Path

from tbdy_next.engineering.cli_adapter import _write_new
from tbdy_next.engineering.g1_contract import require
from tbdy_next.engineering.pipeline_snapshot import read_snapshot
from tbdy_next.archive_blobs import archive_bytes


FACES={"lower":(-1.55,0),"below_transition":(-1.50,1),"above_transition":(-1.50,0),"upper":(-1.45,1)}
FIELDS=("P","V2","V3","T","M2","M3")
SECTION=("N",*FIELDS[1:])
SIGNED=("LC_DL","LC_T","LC_H","LC_HE","LC_EQX","LC_EQY")


def read(path):
    return json.loads(path.read_bytes())


def signed_native_controls(path):
    capture=read(path)
    require(capture["units_code"]==6 and not capture["errors"] and
            capture["output_selection_after"]==capture["output_selection_before"], "C104_FRAME_CAPTURE_STATE")
    rows=capture["rowsets"]["211"]
    keys=("Obj","ObjSta","Elm","ElmSta","LoadCase","StepType","StepNum")
    controls={}
    for values in zip(*(rows[k] for k in (*keys,*FIELDS)),strict=True):
        if values[4] in SIGNED:
            key=values[:len(keys)]
            require(key not in controls,"C104_DUPLICATE_SIGNED_FRAME_CONTROL")
            controls[key]=values[len(keys):]
    require(bool(controls),"C104_NO_SIGNED_FRAME_CONTROLS")
    return controls


def native_cut_vectors(folder, combinations, assigned_file=None):
    """Read physical cuts with all six signed cases, retaining only returned design rows."""
    mesh=read(folder/"analysis_mesh.json")
    ff=read(folder/"frame_forces.json")["rowsets"]["211"]
    assigned=read(assigned_file)["rowsets"]["211"] if assigned_file else ff
    sf=read(folder/"static_shell_forces.json")
    frames,sections={},{}
    for face,(z,end) in FACES.items():
        cell,=(e for e in mesh["C104_segments"] if abs(e["z_m"][end]-z)<1e-7)
        endpoint=cell["z_m"][1]-cell["z_m"][0] if end else 0.
        def at_cut(raw):
            return [i for i,(el,station,es) in enumerate(zip(raw["Elm"],raw["ObjSta"],raw["ElmSta"],strict=True))
                    if el==cell["element_id"] and abs(station-5.15-z)<2e-6 and abs(es-endpoint)<2e-6]
        ids=at_cut(ff)
        for i in at_cut(assigned):
            case,step=assigned["LoadCase"][i],assigned["StepType"][i]
            if case in combinations:
                for field in FIELDS:
                    key=(face,case,step,field)
                    require(key not in frames and assigned["StepNum"][i]==0,"DUPLICATE_OR_OTHER_ASSIGNED_STEP")
                    frames[key]=assigned[field][i]
        corners=set()
        for shell in mesh["area_elements"]:
            points=[(n,mesh["joint_coords"][n][2]) for j in range(1,5) if (n:=shell.get("ElmJt"+str(j))) in mesh["joint_coords"]]
            inside=any(elevation<z-1e-7 if end else elevation>z+1e-7 for _,elevation in points)
            if inside:
                corners.update((shell["ObjName"],shell["ElmName"],n) for n,h in points if abs(h-z)<1e-7)
        sign=1 if end else -1
        solids,seen=defaultdict(list),set()
        for owner in {u for u,_,_ in corners}:
            for u,e,n,c,s,num,fx,fy,fz,mx,my,mz in zip(*sf[owner][1:],strict=True):
                if (u,e,n) not in corners or c not in SIGNED:
                    continue
                require((u,e,n,c) not in seen and s=="Single Value" and num==0,"SIGNED_SHELL_KEY")
                seen.add((u,e,n,c))
                x,y,h=mesh["joint_coords"][n];dx=x-74;dz=h+1.5
                require(abs(y-.4)<1e-7,"SHELL_PLANE")
                solids[c].append([sign*v for v in (fz,fx,fy,mz+dx*fy,mx-dz*fy,my+dz*fx-dx*fz)])
        require(len(seen)==len(corners)*len(SIGNED),"MISSING_SIGNED_CUT_CORNERS")
        for c in SIGNED:
            i,=(i for i in ids if ff["LoadCase"][i]==c and ff["StepType"][i]=="Single Value" and ff["StepNum"][i]==0)
            p,v2,v3,tor,m2,m3=(ff[k][i] for k in FIELDS)
            solids[c].append([p,v2,v3,tor,-m2-(z+1.5)*v3,m3+(z+1.5)*v2])
            for k,col in zip(SECTION,zip(*solids[c],strict=True),strict=True):
                sections[face,c,k]=fsum(col)
    require(len(sections)==144,"C104_SIGNED_SECTION_POPULATION")
    return frames,sections


def vectors(folder, combinations, assigned_file=None):
    frames,sections=native_cut_vectors(folder,combinations,assigned_file)
    require(len(frames)==456,"C104_FIXED_POPULATION")
    return frames,sections


def check_bodies(folder, records):
    mesh=read(folder/"interface-mesh.json")
    axes=read(folder/"point-matrices.json")
    forces=read(folder/"static_shell_forces.json");edge=set(mesh["edge_points"])
    require(all(mat==[1,0,0,0,1,0,0,0,1] for mat in axes.values()),"INDEPENDENT_REPLAY_REQUIRES_GLOBAL_POINT_AXES")
    expected={(r["case"],r["owner"]):r for r in records}
    totals=defaultdict(list)
    for uid,area,cx,cz in (("437",5.10,75.7,-.75),("438",18.54,79.2,-2.575)):
        own=defaultdict(list)
        for u,e,n,c,s,num,fx,fy,fz,mx,my,mz in zip(*forces[uid][1:],strict=True):
            require(u==uid and n in axes and c in SIGNED and s=="Single Value" and num==0,"WHOLE_WALL_STEP_OR_ID")
            x,y,z=mesh["coordinates"][n]
            own[c,n in edge].append((fx,fy,fz,mx-(z+1.5)*fy,my+(z+1.5)*fx-(x-74)*fz,mz+(x-74)*fy))
        for c in SIGNED:
            edge_force=[fsum(col) for col in zip(*own[c,True],strict=True)]
            other=[fsum(col) for col in zip(*own[c,False],strict=True)]
            row=expected[c,uid]
            py=area*{"LC_H":33.9,"LC_HE":21.66}.get(c,0.)
            wt=-area*.4*24.992619 if c=="LC_DL" else 0.
            ext=[0,py,wt,-(cz+1.5)*py,-(cx-74)*wt,(cx-74)*py]
            residual=list(map(fsum,zip(edge_force,other,ext,strict=True)))
            for values,field in ((edge_force,"native_interface"),(ext,"independent_applied_body_load"),(residual,"residual")):
                require(all(abs(a-b)<1e-8 for a,b in zip(values,row[field],strict=True)),"WALL_BALANCE_REPLAY:"+field)
            totals[c].append(residual)
    for c,values in totals.items():
        require(all(abs(fsum(col)-v)<1e-8 for col,v in zip(zip(*values,strict=True),expected[c,"W22+W23"]["residual"],strict=True)),
                "JOINT_ENCLOSURE_RESIDUAL")
    require(len(expected)==18,"BODY_POPULATION")
    return sum(row["balanced"] for row in records)


def verify(run, original_d, refined):
    digest=sha256(archive_bytes(run/"input.source")).hexdigest()
    snap=read_snapshot(run,input_sha=digest)
    trace=snap["results"]["r08_local_slenderness"]["per_member"]["211"]["coupled_wall_transition"]["design_trace"]
    study=trace["d_refinement"]
    require(study["study_sha256"]==sha256((refined/"both-complete.json").read_bytes()).hexdigest(),"C104_SOURCE_SEAL")
    pair=read(refined/"both-complete.json")
    supplements=pair.get("supplemental_frame_sha256",{})
    controls=pair.get("supplemental_control_sha256",{})
    require(controls.keys()<=supplements.keys(),"C104_SUPPLEMENTAL_CONTROL_MODEL")
    old=vectors(original_d,trace["combinations"])
    results={}
    for name in ("D_horizontal","D_vertical"):
        model=study["models"][name]
        assigned_file=None
        if name in supplements:
            assigned_file=refined/name/"assigned-frame-forces.json"
            require(sha256(assigned_file.read_bytes()).hexdigest()==supplements[name],"C104_SUPPLEMENTAL_FRAME_SEAL")
            control_file=assigned_file
            if name in controls:
                control_file=refined/name/"assigned-frame-controls.json"
                require(sha256(control_file.read_bytes()).hexdigest()==controls[name],"C104_SUPPLEMENTAL_CONTROL_SEAL")
            require(signed_native_controls(control_file)==signed_native_controls(refined/name/"frame_forces.json"),
                    "C104_SUPPLEMENTAL_SIGNED_FRAME_MISMATCH")
        new=vectors(refined/name,trace["combinations"],assigned_file)
        counts={}
        for index,(field,keys) in enumerate((("assigned_frame_components",("face","case","step","component")),
                                             ("signed_sections",("face","case","component")))):
            rows={tuple(r[k] for k in keys):r for r in model[field]}
            require(rows.keys()==old[index].keys()==new[index].keys(),"C104_REPLAY_KEYSET")
            within=Counter()
            for k,r in rows.items():
                a,b=old[index][k],new[index][k]; limit=max(.05,.01*max(abs(a),abs(b)))
                ok=abs(b-a)<=limit
                require(abs(r["a"]-a)<1e-8 and abs(r["d"]-b)<1e-8 and isclose(r["limit"],limit,abs_tol=1e-9)
                        and ok==r["within_budget"],"C104_NATIVE_COMPARISON:"+str(k))
                within[k[-1]]+=int(ok)
            counts[field]={"total":len(rows),"within":sum(within.values()),"by_component":dict(within)}
        counts["balanced_of_18"]=check_bodies(refined/name,model["whole_wall_balance"]["cases"])
        results[name]=counts
    return {"source_sha256":digest,"results_sha256":snap["results_sha256"],"models":results}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("run","original_d","refined","output"):
        p.add_argument(name,type=Path)
    args=p.parse_args();_write_new(args.output,verify(args.run,args.original_d,args.refined))
