"""Independent read-only check of both opening details from a sealed whole-building replay."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from math import dist, isclose, pi, sqrt
from pathlib import Path

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.engineering.pipeline_snapshot import read_snapshot

CASES = ("Grav_Service","Grav_TempNeg","Grav_TempPos","Grav_Ult","Soil_Ult","Soil_Up","WGHT")
WALLS = (("437","J","1106"),("438","I","920"))
AXES = [1,0,0,0,0,-1,0,1,0]
IDENTITY = [1,0,0,0,1,0,0,0,1]
SOURCE = "10b2a06edbc656bc6e8972ec542209f8dd904cc9ee088165ab3c92f87a043033"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def close(a, b):
    return isclose(a,b,abs_tol=1e-7,rel_tol=1e-10)


def vector(a, b):
    check(len(a)==len(b)==6 and all(close(v,w) for v,w in zip(a,b)), "Six-component readback differs")


def source_arrays(captured):
    edge = captured["edge_actions"]
    interface = {n for uid,_,_ in WALLS for segment in edge["boundaries"][uid] for n in segment
                 if dist(edge["point_bases"][n][0][:2],(77.4,.4)) < 1e-7}
    sections, point_actions = {}, defaultdict(list)
    for uid,side,_ in WALLS:
        item = captured["members"][uid]
        check(all(list(a)==AXES for a in item["axes"].values()), "Unverified local shell axes")
        sign = 1 if side=="J" else -1
        for case in CASES:
            ends = defaultdict(list)
            for (elm,pt), values in zip(item["corners"],item["cases"][case]["Single Value"],strict=True):
                if pt in interface:
                    xyz = edge["point_bases"][pt][0]
                    f11,_,f12,m11,_,m12,q13,_ = values
                    ends[elm].append((xyz[2],[sign*v for v in (f11,-q13,f12,m12,0.,-m11)]))
            sections[uid,case] = {elm:sorted(pair) for elm,pair in ends.items() if len(pair)==2}
    for family in ("areas","frames"):
        for uid,item in edge[family].items():
            for i,(elm,pt) in enumerate(item["corners"]):
                if pt not in interface:
                    continue
                xyz,matrix = edge["point_bases"][pt]
                check(matrix==IDENTITY,"Unverified point axes")
                for case in CASES:
                    steps = item["cases"][case]
                    values = next(iter(steps.values()))[i]
                    for array in steps.values():
                        vector(values,array[i])
                    point_actions[pt,case].append((family,uid,values))
    return sections,point_actions


def density(pair, z):
    (lo,a),(hi,b) = pair
    return [((hi-z)*v+(z-lo)*w)/(hi-lo) for v,w in zip(a,b,strict=True)]


def simpson(sections, bounds, origin_z):
    total = [0.]*6
    covered = 0.
    for pair in sections.values():
        lo, hi = max(pair[0][0],bounds[0]), min(pair[1][0],bounds[1])
        if lo >= hi:
            continue
        covered += hi-lo
        for z,weight in ((lo,1),((lo+hi)/2,4),(hi,1)):
            v = density(pair,z)
            v[3] -= (z-origin_z)*v[1]
            v[4] += (z-origin_z)*v[0]
            for i,value in enumerate(v):
                total[i] += (hi-lo)*weight*value/6
    check(close(covered,bounds[1]-bounds[0]),"Incomplete original strip")
    return total


def validate(run):
    raw = archive_bytes(run/"input.source")
    check(sha256(raw).hexdigest()==SOURCE,"Original-building source differs")
    captured = json.loads(raw)["pier_section_forces"]["read"]["pressure_shells"]
    snapshot = read_snapshot(run,input_sha=SOURCE)
    pier, = (p for p in snapshot["results"]["building_design"]["wall_sections"]["basement_piers"]
             if (p["story"],p["pier"])==("+0.00","xP2"))
    panels = {p["member"]: p for p in pier["geometry"]["panels"]}
    fields, forces = source_arrays(captured)
    counts = defaultdict(int)
    examples = {}
    for uid,side,joint in WALLS:
        project = panels[uid]["opening_anchorage"]
        check((project["joint"],project["side"],project["status"])==(joint,side,"HOLD")
              and project["signed_cases"]==list(CASES) and not project.get("open_input")
              and project["solved_sha256"]==captured["solved_sha256"],"Wrong job, case roster or solution")
        check(panels[uid]["schedule_status"]=="PRESSURE_PANEL_DETAIL_OPEN","Unverified schedule promotion")
        nodes = panels[uid]["native_support_edges"][side]["nodes"]
        z = {n:captured["edge_actions"]["point_bases"][n][0][2] for n in nodes}
        rows = {(r["point"],r["case"]):r for r in project["local_controls"]}
        check(len(rows)==len(project["local_controls"])==(len(nodes)-2)*7,"Missing or duplicate control")
        other = "438" if uid=="437" else "437"
        for prev,n,nxt in zip(nodes,nodes[1:],nodes[2:]):
            lower,upper = max(-1.5,(z[prev]+z[n])/2), min(0.,(z[n]+z[nxt])/2)
            for case in CASES:
                row = rows[n,case]
                actions = forces[n,case]
                total = [sum(values[i] for _,_,values in actions) for i in range(6)]
                vector(total,row["native_residual_kn_knm"])
                vector([sum(v[i] for family,owner,v in actions if (family,owner)==("areas",uid))
                        for i in range(6)],row["own_native_kn_knm"])
                opposite = [v for role,owner,v in actions if (role,owner)==("areas",other)]
                check(len(opposite)==row["opposite_corner_count"],"Invalid opposite-side population")
                if opposite:
                    vector([sum(c) for c in zip(*opposite,strict=True)],row["opposite_native_kn_knm"])
                else:
                    check(row["opposite_native_kn_knm"] is None,"Missing native action was converted to zero")
                limits = [max(.02,1e-6*sum(abs(v[i]) for _,_,v in actions)) for i in range(6)]
                vector(limits,row["limits_kn_knm"])
                passed = all(abs(v)<=lim for v,lim in zip(total,limits))
                check(passed==row["native_balanced"],"Native equilibrium changed")
                counts[uid+"_native_passed"] += passed
                counts["node_cases"] += 1
                for interval in ("below","above"):
                    for owner in (uid,other):
                        sample = row[interval][owner]
                        segments = fields[owner,case]
                        at = [(elm,p) for elm,p in segments.items() if
                              (p[0][0] < z[n] <= p[1][0] if interval=="below" else p[0][0]<=z[n]<p[1][0])]
                        if at:
                            (elm,pair), = at
                            check(sample["element"]==elm,"Unaveraged shell ID changed")
                            vector(sample["outward_density"],density(pair,z[n]))
                            counts["point_side_traces"] += 1
                        else:
                            check(sample is None,"Extrapolated a wall into the opening")
                strip = row["overlap_strip"]
                if upper <= lower:
                    check(strip is None,"Extrapolated a strip into the opening")
                    continue
                check(all(close(a,b) for a,b in zip(strip["bounds_m"],(lower,upper),strict=True))
                      and dist(strip["origin_m"],[77.4,.4,z[n]])<1e-8,"Mismatched physical cut or origin")
                sides = {}
                for owner in ("437","438"):
                    sides[owner] = simpson(fields[owner,case],(lower,upper),z[n])
                    vector(sides[owner],strip["sides"][owner]["global_kn_knm"])
                jumps = [sum(pair) for pair in zip(sides["437"],sides["438"],strict=True)]
                vector(jumps,strip["jump_kn_knm"])
                counts["paired_strips"] += 1
                examples.setdefault(n,[]).append([case,total[0],sides["437"][0],sides["438"][0],jumps[0]])
    check(dict(counts)=={"node_cases":42,"point_side_traces":112,"paired_strips":21,
                        "437_native_passed":0,"438_native_passed":21},"Original expected population changed")
    u = panels["437"]["opening_anchorage"]["upper_detail"]
    l = panels["438"]["opening_anchorage"]["lower_detail"]
    d = u["dowelling"]; m = l["trim_bars"]["foundation_hook"]
    web = u["receiving_web_check"]
    check(u==panels["438"]["opening_anchorage"]["upper_detail"] and web["member"]=="438"
          and web["checks"]==60 and web["cases"]==15 and web["satisfied"]
          and web["governing"]["combination"]=="Crack_SeisX_Soil"
          and close(web["steel_max"],.8323638161658354)
          and close(web["governing"]["utilization"],.9539002862714933),
          "Receiving reinforcement or corner population differs")
    check(d["crossing_steel_geometry_fits"] and d["envelope_fits"]
          and d["governing_member"]=="438" and d["governing_combination"]=="Crack_SeisX_Soil"
          and close(d["demand_kn_m"],941.4131227678777) and close(d["shear_kn_m"],520.6773794502103),
          "Governing transfer or clear crossing differs")
    fyd, fctd = 500/1.15,.35*sqrt(35)/1.5
    lb = lambda diameter: 1.4*max(20*diameter,.12*diameter*fyd/fctd)
    for diameter, actual in ((14,u["required_full_yield_mm"]),(12,l["required_full_yield_mm"]),(25,d["ld_mm"])):
        check(close(actual,lb(diameter)),"Independent full-yield development differs")
    check(close(d["steel_capacity_kn_m"],.6*2*5*pi*25**2/4*fyd/1000)
          and close(d["concrete_cap_kn_m"],.2*(35/1.5)*400)
          and close(u["transverse_links"]["clear_to_dowel_mm"],u["pitch_mm"]-(14+25)/2)
          and len(u["levels_m"])==28 and len(d["levels_m"])==7 and u["transverse_links"]["original_straight_stem_crossings"]==364,
          "Common upper cage differs")
    check(l["free_edge_levels"]==73 and len(l["shoulder_levels_m"])==1 and len(l["levels_m"])==74
          and close(l["soffit_clear_if_crossed_mm"][0],34.294117647059)
          and close(l["outside_nose_cover_mm"],250-130.33333333-6)
          and close(l["inside_bend_diameter_mm"],2*130.33333333-12) and l["transverse_link_crossing_stations_mm"]
          and close(m["required_hook_projection_mm"],.75*lb(16)/1.4) and m["object"]=="9A"
          and close(m["available_bottom_cover_mm"],600-455) and m["envelope_fits"],"Return/trim geometry differs")
    for uid in ("439","440","441"):
        check(panels[uid]["schedule_status"]=="PRESSURE_PANEL_SCHEDULE_QUALIFIED","Neighbouring panel changed")
    return {"run":run.name,"source_sha256":SOURCE,"results_sha256":snapshot["results_sha256"],
            "solved_sha256":captured["solved_sha256"],"counts":counts,"fx_audit_kn":examples}


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    print(json.dumps(validate(parser.parse_args().run),indent=2))
