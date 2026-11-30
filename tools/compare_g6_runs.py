"""Compare two sealed whole-building runs on identical input. Emit per-member audit data locally."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import dist, isclose, sqrt
from pathlib import Path

from tbdy_next.archive_blobs import archive_bytes
from tbdy_next.column_engine.source_bank import native_frame_force_rows
from tbdy_next.engineering.cli_adapter import _write_new
from tbdy_next.engineering.g1_contract import require
from tbdy_next.engineering.g6_contract import _critical_joint_clearances
from tbdy_next.engineering.pipeline_snapshot import read_receipts, read_snapshot


RATIOS = ("web_crushing_shear_torsion_ratio", "concurrent_stirrup_shear_torsion_ratio",
          "concurrent_longitudinal_flexure_torsion_ratio")


def indexed(rows, key="member_id"):
    by_id = {row[key]: row for row in rows}
    require(len(rows) == len(by_id), "DUPLICATE_COMPARISON_ID")
    return by_id


def witnesses(beam, raw_rows, scenarios, lengths):
    """Independently reconstruct the two accounting methods on full-precision native rows."""
    width, height = beam["width_mm"], beam["height_mm"]
    ties = beam["engineer_stirrups"]
    depth, fyw, fy = ties["effective_depth_mm"], ties["fywd_mpa"], beam["fyk_mpa"]/1.15
    start, end = beam["end_offsets_mm"]["I"]/1000, (beam["length_mm"]-beam["end_offsets_mm"]["J"])/1000
    st = min(width,height)**2 * max(width,height)/3
    fcd = 35/1.5
    cracking = 0.65*(0.35*sqrt(35)/1.5)*st/1e6
    def steel(moment, d):
        # Rationalized rectangular stress-block equation, working in N and mm.
        disc = d*d - 2*moment*1e6/(0.85*fcd*width)
        return 1e9 if disc <= 0 else 2*moment*1e6/(fy*(d+sqrt(disc)))
    cuts = defaultdict(list)
    for r in raw_rows:
        if r[4] in scenarios:
            cuts[r[:5]].append(r)
    winners = {"old": {}, "new": {}}
    for (_,station,elm,local,case), rows in cuts.items():
        require(start-1e-4 <= station <= end+1e-4, "COMPARISON_CUT_OUTSIDE_CLEAR_SPAN")
        element_length = lengths[beam["member_id"],elm]
        element_side = ("I" if abs(local) <= 2e-5 else "J" if abs(local-element_length) <= 2e-5 else "INTERIOR")
        face = "I" if abs(station-start)<=1e-4 else "J" if abs(station-end)<=1e-4 else None
        sel = beam["ends"][face]["engineer_selection"] if face else beam["engineer_midspan"]
        for method, groups in (("old", ([r] for r in rows)), ("new", (rows,))):
            confined = method == "old" or min(station-start,end-station)*1000 <= ties["confinement"]["zone_length_mm"]+1e-8
            tie = ties["confinement" if confined else "span"]
            b, h = width-60-tie["diameter_mm"], height-60-tie["diameter_mm"]
            for group in groups:
                v = max(group,key=lambda r:abs(r[8]))
                t = max(group,key=lambda r:abs(r[10]))
                a = abs(t[10])*1e6/(2*b*h*fyw) if abs(t[10])>cracking else 0.0
                top, bottom = min(group,key=lambda r:r[12]), max(group,key=lambda r:r[12])
                u_top = (steel(max(0,-top[12]),height-sel["effective_top_centroid_mm"])+b*a)/sel["area_top_mm2"]
                u_bottom = (steel(max(0,bottom[12]),height-sel["effective_bottom_centroid_mm"])+b*a)/sel["area_bottom_mm2"]
                m = top if u_top >= u_bottom else bottom
                values = ((abs(v[8])*1000/(width*depth)+abs(t[10])*1e6/st)/(0.22*fcd),
                          (abs(v[8])*1000/(fyw*depth)+2*a)*tie["spacing_mm"]/tie["asw_mm2"],
                          max(u_top,u_bottom))
                for key, ratio in zip(RATIOS,values):
                    if key not in winners[method] or ratio > winners[method][key]["ratio"]:
                        winners[method][key] = {"ratio":ratio,"case":case,"force_basis":scenarios[case],
                            "elm":elm,"obj_sta_m":station,"elm_sta_m":local,"element_side":element_side,
                            "physical_face":face,"v2_kn":v[8],"t_knm":t[10],
                            "m3_knm":m[12],"v2_step":v[5:7],"torsion_step":t[5:7],"m3_step":m[5:7],
                            "tie_zone":"confinement" if confined else "span","pitch_mm":tie["spacing_mm"]}
    return winners


def compare(old_dir, new_dir):
    raw = archive_bytes(old_dir/"input.source")
    digest = sha256(raw).hexdigest()
    require(sha256(archive_bytes(new_dir/"input.source")).hexdigest()==digest,"DIFFERENT_INPUT_OR_SELECTION")
    old_snap, new_snap = (read_snapshot(p,input_sha=digest) for p in (old_dir,new_dir))
    old, new = (s["results"]["building_design"] for s in (old_snap,new_snap))
    source = json.loads(raw)
    stage = new_snap["results"]
    selections = indexed(stage["beam_r10"]["beams"])
    force = source["column_axial"]["r10_source"]["beam_force_source"]["rowsets"]
    tables = source["column_axial"]["r10_source"]["table_reads"]
    coords = {r["ElmName"]:tuple(float(r["Global"+d]) for d in "XYZ") for r in tables["Objects and Elements - Joints"]["rows"]}
    lengths = {(r["ObjName"],r["ElmName"]):dist(coords[r["ElmJtI"]],coords[r["ElmJtJ"]])
               for r in tables["Objects and Elements - Frames"]["rows"] if r["ObjName"] in selections}
    semantics = {c["name"]:c["force_semantics"] for c in stage["column_axial"]["combination_plan"]["combinations"]}
    a, b = (indexed(x["beam_independent_design"]["beams"]) for x in (old,new))
    require(a.keys()==b.keys()==selections.keys()==force.keys() and len(b)==180, "G6_BEAM_ROSTER_DIFFERS")
    beams, ends, special = [], [], []
    changes = Counter()
    for uid in sorted(b):
        before, after = a[uid], b[uid]
        wr = witnesses(selections[uid], native_frame_force_rows(force[uid],uid),semantics,lengths)
        for key in RATIOS:
            for method,row in (("old",before),("new",after)):
                require(isclose(wr[method][key]["ratio"],row[key],abs_tol=1e-9),f"G6_RATIO_REPLAY:{uid}:{key}:{method}")
            changes[key] += int(not isclose(before[key],after[key],abs_tol=1e-9,rel_tol=1e-9))
        for side in ("I","J"):
            entry = {"member_id":uid,"end":side,"old":before["ends"][side],"new":after["ends"][side]}
            ends.append(entry)
            if "HEADED_OR_U_HAIRPIN_REQUIRED" in entry["new"]["anchorage_status"]:
                special.append([uid,side,entry["new"]["joint_id"]])
        beams.append({"member_id":uid,"label":after["label"],"story":after["story"],
                      "torsion_class":[r["torsion_classification"] for r in (before,after)],
                      "new_uls_status":after["uls_status"],"coverage":after["demand_coverage"],
                      "axial_box":[r["max_axial_interval_box_utilization"] for r in (before,after)],"governing":wr})
    joints = [indexed(x["c29_joint_detail"]["joints"],"joint_id") for x in (old,new)]
    independent = _critical_joint_clearances(new["c29_joint_detail"])
    require(joints[0].keys()==joints[1].keys()==independent.keys()=={"40","6","25"}, "C29_JOINT_POPULATION")
    couplers = [indexed([r for r in x["coupling_beams"]["beams"] if r["applicability"]=="WALL_TO_WALL_ROLE_REVIEW"])
                for x in (old,new)]
    require(couplers[0].keys()==couplers[1].keys()=={"510","767","815","980"},"COUPLING_POPULATION")
    c29_beams = [indexed(x["c29_joint_detail"]["connected_beams"]) for x in (old,new)]
    require(c29_beams[0].keys()==c29_beams[1].keys() and len(c29_beams[1])==12,"C29_END_POPULATION")
    columns = [indexed(x["columns"]) for x in (old,new)]
    require(columns[0].keys()==columns[1].keys() and all(columns[0][k]["status"]==v["status"]
            for k,v in columns[1].items()),"COLUMN_STATUS_CHANGED")
    failed = [v for v in columns[1].values() if v["status"]=="failed"]
    require({r["label"] for r in failed}=={"C21","C22","C23","C24"} and len(special)==10,"FAILURE_OR_ANCHORAGE_SCOPE")
    return {"source_sha256":digest,"runs":[p.name for p in (old_dir,new_dir)],
            "results_sha256":[v["results_sha256"] for v in (old_snap,new_snap)],
            "report_sha256":[sha256((p/"report.html").read_bytes()).hexdigest() for p in (old_dir,new_dir)],
            "beam_count":len(beams),"end_count":len(ends),
            "end_classifications_changed":sum(any(r["old"][k]!=r["new"][k] for k in ("support_kind","anchorage_status")) for r in ends),
            "torsion_classifications_changed":sum(x["torsion_class"][0]!=x["torsion_class"][1] for x in beams),
            "changed_ratios":dict(changes),"legacy_uls":old["beam_independent_design"]["uls_axial_flexure_torsion_status"],
            "new_uls":new["beam_independent_design"]["uls_axial_flexure_torsion_status"],
            "legacy_archived_vectors":old["beam_independent_design"]["native_force_vectors_checked"],
            "new_coverage":new["beam_independent_design"]["demand_coverage"], "special_anchorages":special,
            "beams":beams,"ends":ends,"coupling":{k:[c[k] for c in couplers] for k in couplers[0]},
            "joints":{k:{"old":joints[0][k]["registered_3d_governing_pair"],"new":independent[k]} for k in independent},
            "c29_ends":{k:[c[k] for c in c29_beams] for k in sorted(c29_beams[1])},
            "column_status":new["column_status_counts"],"failed_columns":failed,"engineering_release":"NOT_READY"}


def wheel_equivalence(editable, wheel):
    provenance=[]
    normalized_reports=[]
    projections=[]
    for directory in (editable,wheel):
        digest=sha256(archive_bytes(directory/"input.source")).hexdigest()
        receipts=read_receipts(directory,input_sha=digest)
        snapshot=read_snapshot(directory,input_sha=digest,receipts=receipts)
        html=(directory/"report.html").read_bytes()
        canonical=html.replace(directory.name.encode(),b"<run-id>")
        for stage,record in receipts.items():
            for key in ("receipt_sha256","captured_at_utc"):
                value=record[key].encode()
                canonical=canonical.replace(value,("<"+stage+"/"+key+">").encode())
        projection=json.loads((directory/"cli-stage-projection.json").read_bytes())
        snap_digest=receipts["live-capture"]["payload"]["engine_snapshot"]["snapshot_sha256"]
        require(projection["stages"]["engine-results"]==snap_digest,"CLI_SNAPSHOT_BINDING")
        projection["stages"]["engine-results"]=snapshot["results_sha256"]
        normalized_reports.append(sha256(canonical).hexdigest())
        projections.append(projection)
        provenance.append({"run":directory.name,"source_sha256":digest,"result_sha256":snapshot["results_sha256"],
                           "snapshot_sha256":snap_digest,"report_sha256":sha256(html).hexdigest()})
    require(all(provenance[0][k]==provenance[1][k] for k in ("source_sha256","result_sha256"))
            and normalized_reports[0]==normalized_reports[1] and projections[0]==projections[1],"WHEEL_REPLAY_DIFFERENCE")
    return {"runs":provenance,"normalized_report_sha256":normalized_reports[0],"stage_projection_equivalent":True,
            "normalization":"Run ID, archived stage receipt timestamps and hashes, and CLI outer snapshot identity"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old_run","new_run","output"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--wheel-run",type=Path,help="Check an independently installed wheel with matching project extras")
    args = parser.parse_args()
    result=compare(args.old_run,args.new_run)
    if args.wheel_run:
        result["wheel_equivalence"]=wheel_equivalence(args.new_run,args.wheel_run)
    _write_new(args.output,result)
