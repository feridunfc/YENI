"""Static foundation punching for the model's column/mat interfaces."""
from collections import Counter, defaultdict
from base64 import b64encode
from hashlib import sha256
from importlib.resources import files
from math import fsum, hypot, isclose, isfinite, sqrt
from shlex import split

from ..case_roles import resolve_case_roles
from ..column_engine.source_bank import native_frame_force_rows
from ..etabs_geometry import AREA_INSERTION, FRAME_INSERTION, SLAB_PROPERTIES
from .column_clear_length import _index, _records
from .frame_geometry import build_frame_catalog
from .mixed_demands import linear_coefficients, native_graph
from .perimeter_pressure import enclosed_soil
from .raft_contact import e2k_unit_scales, mat_pressure_field
from .raft_joint_transfer import original_joint_dofs, transfer_basis
from .raft_perimeter_geometry import boundary, critical_perimeter, global_xy, local_xy, point_inside, rectangle
from .raft_punching import _original_export


def ts500_interior_force(n, mx, my, bx, by, d, up, fctd, vpd):
    """TS 500 Fig. 8.3 for a terminating column and Eqs. 8.20, 8.21 and 8.24."""
    if not all(isfinite(value) for value in (n,mx,my,bx,by,d,up,fctd,vpd)) or min(n,bx,by,d,up,fctd)<=0 or vpd<0:
        raise ValueError("Positive compression, geometry and resistance required")
    ex,ey = .40*abs(my)/n,.40*abs(mx)/n
    gamma = 1/(1+1.5*(ex+ey)/sqrt(bx*by))
    vpr = gamma*fctd*1000*up*d
    return {"ex_m":ex,"ey_m":ey,"gamma":gamma,"vpr_kn":vpr,"ratio":vpd/vpr,"within_limit":vpd<=vpr}


def _observed_cut(frame, end, elements, force_source, case):
    uid, node = frame["frame_id"],frame["point_"+end]
    key = "ElmJt"+end.upper()
    at_end = [r["ElmName"] for r in elements if r["ObjName"]==uid and r[key]==node]
    if len(at_end)!=1 or uid not in force_source["rowsets"] or force_source.get("units_code")!=6:
        return None
    records = [r for r in native_frame_force_rows(force_source["rowsets"][uid],uid)
               if r[2]==at_end[0] and r[4:7]==(case,"Single Value",0)]
    # Only the bottom I-end convention has been qualified.
    records = [r for r in records if end=="i" and r[1]==0 and r[3]==0]
    if len(records)!=1 or not frame.get("axes_global"):
        return None
    p,v2,v3,t,m2,m3 = records[0][7:]
    z,u,v = frame["axes_global"]
    if tuple(z)!=(0,0,1):
        return None
    return [-p, -m2*u[0]+m3*v[0], -m2*u[1]+m3*v[1]]


def _model_mats(source, packet, parent, factors, coords):
    tables=source["column_axial"]["r10_source"]["table_reads"]
    geom=(source.get("vs06_b1_geometry_source") or {}).get("table_reads") or tables
    assigns=_records(geom,"Area Assignments - Section Properties","UniqueName Label Story PropType SectProp")
    props=_index(_records(tables,SLAB_PROPERTIES,"Name PropType Material Thickness",("Thickness",)),"Name")
    areas=_records(tables,"Objects and Elements - Areas","ObjName ElmName ElmJt1 ElmJt2 ElmJt3 ElmJt4")
    cells=defaultdict(dict)
    for a in areas:
        cells[a["ObjName"]][a["ElmName"]]=[a["ElmJt"+str(i)] for i in range(1,5) if a["ElmJt"+str(i)] not in (None,"","None")]
    mats={}
    for a in assigns:
        prop=props.get(a["SectProp"],{})
        if prop.get("PropType")!="Mat":
            continue
        uid=a["UniqueName"]
        net=cells[uid]
        if not net:
            raise ValueError("Missing analysis mesh for mat "+uid)
        used=set(n for ns in net.values() for n in ns)
        ends,rings,holes=boundary(net,coords)
        mat={"label":a["Label"],"story":a["Story"],"prop":prop,"nodes":used,"edges":ends,"rings":rings,
             "holes":holes,"z":coords[next(iter(used))][2],"cells":net,"field":None,"joints":{}}
        observed=parent["joints"] if parent and uid==parent.get("area_id") else packet.get("mats",{}).get(uid)
        if observed:
            try:
                _,_,_,_,rows,_=mat_pressure_field(source,{"area_id":uid,"joints":observed},factors)
                mat["field"]={n:(xyz,q) for n,xyz,area,q,recorded in rows}
                mat["joints"]=observed
            except (ValueError, KeyError) as error:
                mat["field_error"]=str(error)
        mats[uid]=mat
    population=Counter(edge for m in mats.values() for edge in m["edges"])
    for m in mats.values():
        m["segments"]=[(coords[a][:2],coords[b][:2],"interface" if population[a,b]>1 else "opening" if (a,b) in m["holes"] else "free")
                       for a,b in sorted(m["edges"])]
    return mats,areas


def _model_slab_preferences(deck, tokens):
    """Read general slab design settings from the verified text export in its declared length unit."""
    units = next((split(line.strip()) for line in deck.splitlines() if line.lstrip().startswith("UNITS ")), [])
    factor = {"M": 1000., "CM": 10., "MM": 1., "FT": 304.8, "IN": 25.4}.get(units[2].upper()) if len(units) > 2 else None
    records = [row for row in tokens if row[:2] == ["CONCRETESLABPREFERENCE", "COVERTOP"]]
    result = {"source": "CONCRETESLABPREFERENCE", "top_cover_mm": None, "bottom_cover_mm": None,
              "bar_size": None, "inner_layer": None}
    if len(records) == 1:
        row = records[0]
        fields = dict(zip(row[1::2], row[2::2]))
        for label, field in (("COVERTOP", "top_cover_mm"), ("COVERBOT", "bottom_cover_mm")):
            if factor and fields.get(label):
                result[field] = float(fields[label]) * factor
        result.update(bar_size=fields.get("BARSIZE"), inner_layer=fields.get("INNERLAYER"))
    return result


def raft_column_inventory(source, packet, parent, single, input_sha):
    keys=("input_sha256","solved_sha256","case","step_type","step_number","axes","units")
    if (packet["schema"]!="tbdy.next.raft-column-inventory.v1" or type(packet["step_number"]) is not int
            or (parent and any(packet[k]!=parent[k] for k in keys))):
        raise ValueError("The inventory must join the same signed original step as the mat pressure")
    basis=parent or packet
    deck=_original_export(source,basis,input_sha,schema=("tbdy.next.raft-punching-source.v1" if parent else packet["schema"]))
    _,cases,graph=native_graph(source)
    case=packet["case"]
    factors=linear_coefficients(case,graph,cases)
    if not factors or any(cases[k]["type"]!="Linear Static" for k in factors):
        raise ValueError("The inventory requires one concurrent static strength step")
    scales = e2k_unit_scales(deck)
    stress_to_mpa = float(scales["stress_to_mpa"])
    tokens=[split(line.strip()) for line in deck.splitlines() if line.lstrip().startswith(
        ("COMBO ","MATERIAL ","CONCRETESLABPREFERENCE ","POINTLOAD ","LINELOAD ","AREALOAD "))]
    roles = resolve_case_roles(source.get("case_roles"))
    is_strength_assigned = ["COMBO",case,"DESIGN","Concrete","COMBOTYPE","Strength"] in tokens
    is_role_linear_add = (
        case == roles.get("gravity_ultimate_combination")
        and ["COMBO",case,"TYPE","Linear Add"] in tokens
    )
    if not (is_strength_assigned or is_role_linear_add):
        raise ValueError("The original model must assign the chosen concrete strength combination")
    ts500_prefs = [t for t in tokens if t[:3]==["CONCRETESLABPREFERENCE","CODE","TS 500-2000"]]
    if len(ts500_prefs) == 1:
        gc=float(ts500_prefs[0][ts500_prefs[0].index("GAMMACONCTS")+1])
    elif any(t[:2]==["CONCRETESLABPREFERENCE","CODE"] for t in tokens):
        # Non-TS500 slab design preference in model; adopt statutory TS 500-2000 Table 6.1 gamma_c.
        gc=1.50
    else:
        raise ValueError("Missing CONCRETESLABPREFERENCE CODE declaration")
    if gc <= 0:
        raise ValueError("Positive concrete partial safety factor required")
    tables=source["column_axial"]["r10_source"]["table_reads"]
    coords={j["ElmName"]:[float(j["Global"+v]) for v in "XYZ"] for j in
            _records(tables,"Objects and Elements - Joints","ElmName GlobalX GlobalY GlobalZ")}
    mats,areas=_model_mats(source,packet,parent,factors,coords)
    frames=build_frame_catalog(source)[0]
    elms=_records(tables,"Objects and Elements - Frames","ObjName ElmName ElmJtI ElmJtJ")
    connected=defaultdict(list)
    attached_areas=defaultdict(set)
    areas_at_node=defaultdict(list)
    for e in elms:
        for k in ("ElmJtI","ElmJtJ"):
            connected[e[k]].append(e)
    for a in areas:
        for k in range(1,5):
            attached_areas[a["ElmJt"+str(k)]].add(a["ObjName"])
            areas_at_node[a["ElmJt"+str(k)]].append(a)
    inserts=_index(_records(tables,FRAME_INSERTION,"UniqueName CardinalPt"),"UniqueName")
    offsets=_index(_records(tables,"Frame Assignments - End Length Offsets","UniqueName OffsetI OffsetJ"),"UniqueName")
    mat_inserts=_index(_records(tables,AREA_INSERTION,"UniqueName CardinalPt Transform"),"UniqueName")
    native=original_joint_dofs(packet,basis["original_files"]) if {"OUT","Y_","K_E","K_G"}<=packet.get("files",{}).keys() else None
    items=[]
    for mat_id,mat in mats.items():
        support_nodes={n:coords[n] for n in mat["nodes"]
                       if connected.get(n) or attached_areas[n]-set(mats)}
        material=[t for t in tokens if t[:2]==["MATERIAL",mat["prop"]["Material"]]]
        fc=next((float(t[t.index("FC")+1])*stress_to_mpa for t in material if "FC" in t),None)
        wt=next((float(t[t.index("WEIGHTPERVOLUME")+1]) for t in material if "WEIGHTPERVOLUME" in t),None)
        direct=wt!=0 or any(t[0] in ("POINTLOAD","LINELOAD","AREALOAD") and mat["story"] in t[1:3] for t in tokens)
        for uid,frame in frames.items():
            if frame["type"]!="Column":
                continue
            for end in ("i","j"):
                node=frame["point_"+end]
                xyz=coords.get(node)
                if not xyz or abs(xyz[2]-mat["z"])>.0001:
                    continue
                if node not in mat["nodes"] and not sum(point_inside(xyz[:2],ring) for ring in mat["rings"])%2:
                    continue
                key=f"{uid}/{end}/{node}/{mat_id}"
                axes=[axis[:2] for axis in (frame.get("axes_global") or ())[1:]]
                row={"key":key,"column":uid,"label":frame["label"],"node":node,"mat_id":mat_id,"mat_label":mat["label"],
                     "case":case,"step_type":packet["step_type"],"step_number":packet["step_number"],"solved_sha256":packet["solved_sha256"],
                     "xyz":xyz,"end":end.upper(),"axes":axes,"missing":[],
                     "fctd_mpa":.35*sqrt(fc)/gc if fc and gc>0 else None,"forces":None,"cut":None,"fa_kn":None,
                     "vpd_kn":None,"force_check":None,"corner_ratio":None,"pressure_cells":[]}
                items.append(row)
                missing=row["missing"]
                if node not in mat["nodes"]:
                    missing.append("Radye ağına bağlı ortak analiz düğümü")
                dimensions=frame.get("dims")
                if dimensions and len(axes)==2:
                    bx,by=dimensions.local2_extent_mm/1000,dimensions.local3_extent_mm/1000
                    row["column_xy"]=[global_xy(x,y,xyz,axes) for x,y in rectangle([-bx/2,bx/2,-by/2,by/2])]
                    row["dimensions_m"]=[bx,by]
                else:
                    missing.append("Kolonun gerçek kesit sınırı ve yerel 2/3 eksenleri")
                layout={**{k:packet.get(k) for k in ("clear_cover_mm","diameter_mm","spacing_mm","layers")},
                        **packet.get("layouts",{}).get(key,{})}
                h=float(mat["prop"]["Thickness"])
                cover,phi,spacing=(layout[k] for k in ("clear_cover_mm","diameter_mm","spacing_mm"))
                cage=(all(type(k) in (int,float) and k>0 for k in (cover,phi,spacing))
                      and spacing>phi and layout["layers"]=="X_OUTER_Y_INNER_TOUCHING_BOTH_FACES"
                      and h*1000>2*(cover+2*phi))
                d=h-(cover+phi)/1000 if cage else None
                row.update(h_m=h,d_m=d,cover_mm=cover,phi_mm=phi,spacing_mm=spacing,
                           layers=layout.get("layers"), steel_material=packet.get("steel_material"))
                if not cage:
                    missing.append("Yerel pas payı, çubuk çapı, aralığı ve katman sırası")
                forces=_observed_cut(frame,end,connected[node],source["column_axial"]["force_source"],case)
                row["forces"]=forces
                col_insert=inserts.get(uid,{})
                mat_insert=mat_inserts.get(mat_id,{})
                if (col_insert.get("CardinalPt") not in ("10 (Centroid)","5 (Middle Center)")
                        or any(float(0 if col_insert.get(k) in (None, "", "None") else col_insert.get(k)) for k in ("XI","YI","ZI"))
                        or float(offsets.get(uid,{}).get("Offset"+end.upper(),-1))!=0
                        or mat_insert.get("CardinalPt")!="Top" or mat_insert.get("Transform")!="No"
                        or any(float(0 if mat_insert.get(k) in (None, "", "None") else mat_insert.get(k)) for k in ("Offset1","Offset2","Offset3"))
                        or not all(isclose(hypot(*a),1.,abs_tol=1e-8) for a in axes)):
                    missing.append("Kolon yükleme alanının gerçek yüzleri ve radye üst düzlemi")
                neighbors=sorted(attached_areas[node]-{mat_id})
                row["adjacent_areas"]=neighbors
                row["wall_edges"]=[]
                for side in areas_at_node[node]:
                    if side["ObjName"] not in neighbors or side["ObjName"] in mats:
                        continue
                    base=[coords[n][:2] for n in (side["ElmJt"+str(i)] for i in range(1,5))
                          if n in coords and abs(coords[n][2]-xyz[2])<.0001]
                    if len(base)==2: row["wall_edges"].append(base)
                coupled=bool(neighbors or len(connected[node])!=1)
                if coupled:
                    missing.append("Birleşik yükleme alanı ve bağlı perde/çizgi elemanlarının aynı adımdaki N, Mx, My katkıları")
                geometry_complete=not missing
                if forces is None:
                    missing.append("Aynı adımın kolon alt kesitindeki işaretli N, Mx ve My")
                if not row.get("dimensions_m") or d is None:
                    continue
                u,v=axes
                segments=[(local_xy(a,xyz,axes),local_xy(b,xyz,axes),kind) for a,b,kind in mat["segments"]]
                candidate,error=critical_perimeter(bx,by,d,segments)
                row["candidate"]=candidate
                if error: missing.append(error)
                if candidate is None or error or not geometry_complete:
                    continue
                row["cut"]=candidate
                if mat["field"] is None:
                    missing.append("Aynı dayanım adımının doğrulanmış radye basınç alanı")
                    continue
                x0,x1,y0,y1=candidate["box"]
                row["cut_xy"]=[global_xy(x,y,xyz,(u,v)) for x,y in rectangle(candidate["box"])]
                same=(single is not None and uid==single["column_id"] and node==single["node"] and mat_id==single["area_id"] and end=="i"
                      and single["case"]==case and single["solved_sha256"]==packet["solved_sha256"]
                      and isclose(d,single["depth_m"],abs_tol=1e-10) and isclose(candidate["up_m"],single["perimeter_m"],abs_tol=1e-10)
                      and not candidate["open_sides"] and isclose(bx,by) and isclose(x1-x0,single["width_m"]))
                if same:
                    pieces=single["soil_pieces"]
                    row["fa_kn"]=single["soil_fz_mx_my"][0]
                    if (cover,phi,spacing)==(single["cover_mm"],single["diameter_mm"],single["spacing_mm"]):
                        row["corner_ratio"]=single["utilization"]
                        row["corner_stress_mpa"]=single["governing"]["stress_mpa"]
                else:
                    ox,oy=(x0+x1)/2,(y0+y1)/2
                    local={}
                    for name,nodes in mat["cells"].items():
                        points=[local_xy(mat["field"][n][0],xyz,(u,v)) for n in nodes]
                        if max(p[0] for p in points)<=x0 or min(p[0] for p in points)>=x1 or max(p[1] for p in points)<=y0 or min(p[1] for p in points)>=y1: continue
                        local[name]=[(x-ox,y-oy,mat["field"][n][1]) for (x,y),n in zip(points,nodes)]
                    try:
                        pieces,soil=enclosed_soil(local,(x1-x0)/2,(y1-y0)/2)
                    except ValueError as exc:
                        missing.append("Kritik çevrenin tümünde geçerli basınç alanı · "+str(exc))
                        continue
                    row["fa_kn"]=soil[0]
                if row["fa_kn"]>0:
                    # The cell integrator reports moments about the centre of the clipping rectangle.
                    sx=(x0+x1)/2-fsum(piece["my_knm"] for piece in pieces)/row["fa_kn"]
                    sy=(y0+y1)/2+fsum(piece["mx_knm"] for piece in pieces)/row["fa_kn"]
                    row["soil_centre_xy"]=global_xy(sx,sy,xyz,axes)
                row["pressure_cells"]=[{"id":z["cell"],"area_m2":z["area_m2"],"fz_kn":z["fz_kn"],
                                        "xy":[mat["field"][n][0][:2] for n in mat["cells"][z["cell"]]]} for z in pieces]
                if direct:
                    missing.append("Çevrenin içindeki ek tasarım yüklerinin düşey bileşkesi")
                other_supports=[]
                for support,point in support_nodes.items():
                    if support!=node:
                        sx,sy=local_xy(point,xyz,axes)
                        if x0-1e-7<=sx<=x1+1e-7 and y0-1e-7<=sy<=y1+1e-7:
                            other_supports.append(support)
                if other_supports:
                    missing.append("Kritik çevredeki diğer taşıyıcı düğümlerin aynı adımda etkileri · "+", ".join(sorted(other_supports)))
                if forces is None or direct or other_supports:
                    continue
                n,mx,my=forces
                row["vpd_kn"]=single["vnet_kn"] if same else n-row["fa_kn"]
                if not isclose(row["vpd_kn"],n-row["fa_kn"],abs_tol=1e-7):
                    raise ValueError("The original gross and enclosed support forces differ from the sealed cut")
                if n<=0 or row["vpd_kn"]<0:
                    missing.append("Yukarı yönlü yükleme için geçerli zımbalama dalı")
                    continue
                if candidate["open_sides"]:
                    missing.append("Açık çevrede dışmerkezlik doğrultusuna ait doğrulanmış Wm ve moment referansı (TS 500 8.22–23)")
                if row["fctd_mpa"] is None: missing.append("Radye betonunun tasarım çekme dayanımı")
                problem=transfer_basis(node,xyz,packet.get("joints",{}).get(node),native,mat["joints"][node])
                if problem: missing.append(problem)
                if not missing:
                    ml2=mx*u[0]+my*u[1]
                    ml3=mx*v[0]+my*v[1]
                    row["moment_local_knm"]=[ml2,ml3]
                    row["force_check"]=ts500_interior_force(n,ml2,ml3,x1-x0,y1-y0,d,candidate["up_m"],row["fctd_mpa"],row["vpd_kn"])
    items.sort(key=lambda r:(r["mat_label"],r["label"],r["column"],r["node"]))
    done=sum(r["force_check"] is not None for r in items)
    figure=files("tbdy_next").joinpath("static","ts500-fig-8-2.png").read_bytes()
    return {"input_sha256":input_sha, "step_type":packet["step_type"], "step_number":packet["step_number"],
            "model_slab_preferences":{**_model_slab_preferences(deck, tokens), "export_sha256":basis["export_sha256"]},
            "rows":items,"total":len(items),"calculated":done,"missing":len(items)-done,
            "method_figure":{"sha256":sha256(figure).hexdigest(),"png":b64encode(figure).decode("ascii")},
            "mats":{k:{"label":m["label"],"rings":m["rings"],"segments":m["segments"]} for k,m in mats.items()},
            "solved_sha256":packet["solved_sha256"],"case":case,"engineering_release":"NOT_READY"}
