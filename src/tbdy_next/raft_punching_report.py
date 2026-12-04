"""Render each sealed raft/column row with its own plan, section and force check."""
from base64 import b64encode
from hashlib import sha256
from html import escape
from math import ceil, floor
from urllib.parse import quote

METHOD_TITLE = "Şekil 8.2 – Zımbalama Bölgesi Özellikleri ve Tasarım Zımbalama Kuvveti"
METHOD_NOTE = "Bu radye sağdaki “b. Temel” durumundadır. Fa, aynı yük adımındaki değişken zemin basıncının seçilen çevre içinde integraliyle bulunur."
HEADERS = ["N (kN)", "Mx (kN·m)", "My (kN·m)", "Fa (kN)", "d (m)", "up (m)", "Vpd (kN)", "γ", "Vpr (kN)", "Vpd/Vpr (%)"]
CSS = """
.raft-method,.raft-detail,.raft-list{margin:1.3em 0;color:#183540}
.raft-method img{display:block;width:100%;height:auto;max-height:155mm;object-fit:contain;margin:.4em auto}
.raft-detail img{display:block;width:100%;height:auto}.raft-detail h3,.raft-method h3{margin-bottom:.3em}
.raft-detail p,.raft-method p{margin:.35em 0}.raft-detail table,.raft-list table{width:100%;margin:.65em 0;border-collapse:collapse;font-size:.9em}
.raft-detail th,.raft-detail td,.raft-list th,.raft-list td{padding:.38em .44em;text-align:left;border-bottom:1px solid #c6d5d9}
.raft-detail th,.raft-list th{background:#eaf1f2}.raft-detail .scope{color:#6d4320}
@media print{.raft-method,.raft-detail{break-before:page;break-inside:avoid}.raft-detail img{max-height:84mm}
.raft-method img{max-height:151mm}.raft-list thead{display:table-header-group}.raft-list tr{break-inside:avoid}.raft-detail h3,.raft-method h3{margin-top:0}}
"""


def fmt(value, places=3):
    if value is None: return "—"
    return format(value, f",.{places}f").translate(str.maketrans({",":".",".":","}))


def _label(x,y,s,size=13,anchor="start",weight=400,fill="#173844"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" fill="{fill}">{escape(str(s))}</text>'


def _line(x1,y1,x2,y2,stroke="#3c5660",width=1.6,dash=""):
    pattern=f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{stroke}" stroke-width="{width}"{pattern}/>'


def _poly(points,fn,colour,stroke="#234852",width=1.4,dash=""):
    p=" ".join(f"{x:.2f},{y:.2f}" for x,y in map(fn,points))
    return f'<polygon points="{p}" fill="{colour}" stroke="{stroke}" stroke-width="{width}" stroke-dasharray="{dash or "none"}"/>'


def _arrow(x,y,xx,yy,col):
    dx,dy=xx-x,yy-y
    length=(dx*dx+dy*dy)**.5
    if length<1: return ""
    ux,uy=dx/length,dy/length
    pts=[(xx,yy),(xx-8*ux+3.5*uy,yy-8*uy-3.5*ux),(xx-8*ux-3.5*uy,yy-8*uy+3.5*ux)]
    return _line(x,y,xx,yy,col,2)+_poly(pts,lambda p:p,col,col,.5)


def _x_section(polygon, y):
    """Intersections of the global-X section through the selected node."""
    return sorted(a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])
                  for a,b in zip(polygon,polygon[1:]+polygon[:1]) if (a[1]>y)!=(b[1]>y))


def _diagram(r, mats):
    x,y,z = r["xyz"]
    hulls = [p for m in mats.values() for hull in m["rings"] for p in hull]
    xs,ys=zip(*hulls)
    scale=min(204/max(max(xs)-min(xs),.01),132/max(max(ys)-min(ys),.01))
    def location(p):
        return 122+(p[0]-(min(xs)+max(xs))/2)*scale,152-(p[1]-(min(ys)+max(ys))/2)*scale
    axes=r["axes"]
    cut=r.get("cut") or r.get("candidate")
    box=cut["box"] if cut else [-1,1,-1,1]
    zoom=min(77,100/max(.9,*map(abs,box)))
    def detail(p):
        return 416+(p[0]-x)*zoom,164-(p[1]-y)*zoom
    def unproject(s,t):
        return [x+s*axes[0][0]+t*axes[1][0],y+s*axes[0][1]+t*axes[1][1]]
    xy=[[box[0],box[2]],[box[1],box[2]],[box[1],box[3]],[box[0],box[3]]]
    contour=[unproject(*p) for p in xy] if cut and axes else []
    contour_px=" ".join(f"{a:.2f},{b:.2f}" for a,b in map(detail,contour))
    title=f"{r['label']}/{r['column']} · {r['mat_label']}/{r['mat_id']} · {r['node']}"
    svg=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 345" width="1060" height="345" font-family="Arial, sans-serif">',
         '<title>'+escape(title)+'</title><defs><clipPath id="detail"><rect x="253" y="44" width="332" height="224"/></clipPath>',
         f'<clipPath id="cut"><polygon points="{contour_px}"/></clipPath></defs>',
         '<rect width="1060" height="345" fill="white"/>',_line(242,15,242,323,"#d0dcdf"),_line(600,15,600,323,"#d0dcdf"),
         _label(15,26,"Radyedeki konum",16,weight=700),_label(255,26,"Kritik çevre · plan",16,weight=700),
         _label(615,26,"Kesit · global X",16,weight=700)]
    for uid,m in mats.items():
        path=" ".join("M "+" L ".join(f"{a:.2f} {b:.2f}" for a,b in map(location,ring))+" Z" for ring in m["rings"])
        colour="#d6e8ea" if uid==r["mat_id"] else "#f1f4f4"
        svg.append(f'<path d="{path}" fill="{colour}" fill-rule="evenodd" stroke="#55757b" stroke-width="1.4"/>')
    ix,iy=location((x,y))
    svg.extend([f'<circle cx="{ix:.2f}" cy="{iy:.2f}" r="4.5" fill="#993d22" stroke="white" stroke-width="1"/>',
                _label(15,249,title,12,weight=700),_label(15,270,"X "+fmt(x,2)+" · Y "+fmt(y,2)+" m",13),
                _label(15,290,"Düğüm kotu "+fmt(z,2)+" m",13),_arrow(24,75,24,50,"#506972"),_label(31,56,"Y",11),
                _arrow(24,75,48,75,"#506972"),_label(53,80,"X",11),'<g clip-path="url(#detail)">'])
    if r.get("fa_kn") is not None and contour:
        svg.append(_poly(contour,detail,"#d3eee6","#8cb8ac"))
        svg.append('<g clip-path="url(#cut)">')
        for cell in r["pressure_cells"]:
            svg.append(_poly(cell["xy"],detail,"none","#89b6a9",.9))
        svg.append('</g>')
    for a,b,kind in mats[r["mat_id"]]["segments"]:
        ax,ay=detail(a); bx,by=detail(b)
        if min(ax,bx)>586 or max(ax,bx)<252 or min(ay,by)>269 or max(ay,by)<43: continue
        svg.append(_line(ax,ay,bx,by,"#be6626" if kind=="interface" else "#493b47",3.0,"5 3" if kind=="interface" else ""))
    for a,b in r.get("wall_edges",[]):
        svg.append(_line(*detail(a),*detail(b),"#8d6671",6))
    if contour:
        for a,b,side in zip(contour,contour[1:]+contour[:1],(2,1,3,0)):
            if side not in cut["open_sides"]:
                svg.append(_line(*detail(a),*detail(b),"#16795f" if r["cut"] else "#9f8568",2.4,"6 4"))
    if r.get("column_xy"):
        svg.append(_poly(r["column_xy"],detail,"#385661","#193c48",1.7))
    for i,a in enumerate(axes or []):
        ex,ey=416+45*a[0],164-45*a[1]
        svg.extend([_arrow(416,164,ex,ey,"#a73b1b"),_label(ex+4,ey-3,str(i+2),13,weight=700,fill="#8d311d")])
    svg.extend(['</g>',_label(255,287,("Kritik çevre "+fmt(cut["up_m"])+" m" if r["cut"] else "Kolon sınırı · kritik çevre doğrulanmadı"),13),
                _label(255,306,(f"Zemin alanı {fmt((box[1]-box[0])*(box[3]-box[2]),4)} m²" if r["cut"] else "Bağlantı yükleme alanı ayrıca gerekli"),13)])
    h,d,phi,spacing=r["h_m"],r["d_m"],r["phi_mm"],r["spacing_mm"]
    col=r.get("column_xy") or []
    section=_x_section(col,y)
    colw=section[-1]-section[0] if section else 0
    k=min(87,88/max(h,.1))
    top,mid,left,right=145,819,627,982
    bot=top+h*k
    svg.extend([f'<rect x="{left}" y="{top}" width="{right-left}" height="{h*k:.2f}" fill="#e3e9e8" stroke="#385661" stroke-width="1.7"/>'])
    if colw:
        svg.append(f'<path d="M {mid-colw*k/2:.2f} {top:.2f} v -55 h {colw*k:.2f} v 55" fill="#c1d1d1" stroke="#385661" stroke-width="1.7"/>')
    if d is not None:
        cover=r["cover_mm"]/1000
        for depth in (cover+phi/2000,h-cover-phi/2000):
            svg.append(_line(left+4,top+depth*k,right-4,top+depth*k,"#844f24",max(1.4,phi*k/1000)))
        for depth in (cover+1.5*phi/1000,h-cover-1.5*phi/1000):
            pitch=spacing*k/1000
            for i in range(ceil((left+4-mid)/pitch),floor((right-4-mid)/pitch)+1):
                svg.append(f'<circle cx="{mid+i*pitch:.1f}" cy="{top+depth*k:.1f}" r="{max(1.2,phi*k/2000):.1f}" fill="#844f24"/>')
        svg.append(_line(993,top,993,top+d*k,"#32778a"))
        for yy in (top,top+d*k): svg.append(_line(987,yy,999,yy,"#32778a"))
    svg.extend([_line(1024,top,1024,bot),_line(1018,top,1030,top),_line(1018,bot,1030,bot),
                _label(990,top-9,"d",12,fill="#32778a"),_label(1020,top-9,"h",12)])
    if r.get("forces"):
        n=r["forces"][0]
        svg.append(_arrow(mid,57 if n>=0 else 93,mid,93 if n>=0 else 57,"#a44227"))
    svg.append(_label(mid,50,"N = "+fmt((r.get("forces") or [None])[0])+" kN",15,"middle",700,"#873a24"))
    if r["cut"] and r.get("soil_centre_xy"):
        crossings=_x_section(contour,y)
        ax=mid+(r["soil_centre_xy"][0]-x)*k
        svg.append(_arrow(ax,bot+32,ax,bot+2,"#137760"))
        for cross in crossings:
            ax=mid+(cross-x)*k
            svg.append(_line(ax,top,ax,bot,"#16795f",1.3,"4 3"))
    svg.extend([_label(mid,bot+52,"Fa = "+fmt(r.get("fa_kn"))+" kN",15,"middle",700,"#12644f"),
                _label(615,287,"h = "+fmt(h)+" m    ·    d = "+fmt(d)+" m",13),
                _label(615,306,(f"Alt ve üst  Ø{phi:g}/{spacing:g} mm · pas payı {r['cover_mm']:g} mm" if d is not None else "Donatı yerleşimi eksik"),13),
                _label(15,332,"Plan eksenleri global X/Y · 2/3 kolonun yerel eksenleri. Yeşil alan zemin tepkisinin toplandığı bölgedir.",12,fill="#425f67"),'</svg>'])
    raw="".join(svg).encode()
    return "data:image/svg+xml;base64,"+b64encode(raw).decode(),sha256(raw).hexdigest()


def project_support_decisions(result):
    """Format recorded decisions once for the building summary, selected support and print."""
    def percent(ratio):
        return "—" if ratio is None else fmt(100 * ratio, 2) + "%"

    headers = ["Column / end / node / mat", "Load step", "Gravity punching force",
               "Moment-transfer corner", "Confinement available / required", "Local interface",
               "Governing disposition", "Governing reason"]
    rows = []
    for support in result["supports"]:
        layout = support["mat_layout"]
        pref = result.get("model_slab_preferences") or {}
        location = (f"{support['label']}/{support['column']} · {support['end']} · {support['node']} · "
                    f"{support['mat_label'] or '—'}/{support['mat_id']}")
        case = (f"{support['case']} / {support['step_type']} / {support['step_number']}"
                if support["case"] is not None else "—")
        cells = [location, case, percent(support["force_ratio"]), percent(support["corner_ratio"]),
                 f"{fmt(support['available_mm'], 1)} / {fmt(support['required_mm'], 1)} mm · {support['continuation_status']}",
                 support["local_status"], support["status"], " · ".join(support["reasons"]) or "Recorded checks satisfied"]
        note = (f"{support['clause']}. Proposed mat reinforcement: {fmt(layout['cover_mm'], 1)} mm clear cover, "
                f"Ø{fmt(layout['phi_mm'], 1)} at {fmt(layout['spacing_mm'], 1)} mm, "
                f"{layout['layers'] or '—'}, {layout['steel_material'] or '—'}. "
                f"General model slab preferences: top / bottom cover {fmt(pref.get('top_cover_mm'), 1)} / "
                f"{fmt(pref.get('bottom_cover_mm'), 1)} mm, bar size {pref.get('bar_size') or '—'}, "
                f"inner layer {pref.get('inner_layer') or '—'}. "
                f"Column cage / proposed mat revisions: {(support['column_revision_sha256'] or '—')[:12]} / "
                f"{(support['mat_revision_sha256'] or '—')[:12]}.")
        rows.append({"key": support["key"], "cells": cells, "note": note, "status": support["status"],
                     "reason": cells[-1], "linked_joints": support["linked_joints"]})
    joint_headers = ["Joint", "Columns", "Minimum bar clearance (mm)", "Clashes", "Joint disposition"]
    joint_rows = [[j["joint"], ", ".join(j["columns"]), fmt(j["clearance_mm"], 1), str(j["clashes"]), j["status"]]
                  for j in result["joints"]]
    end_headers = ["Reviewed joint", "Beam", "End", "End node", "Role", "End disposition", "Beam selection", "Reason"]
    end_rows = [[e["reviewed_joint"], f"{e['label']}/{e['beam']}", e["end"], e["node"], e["role"],
                 e["status"], e["beam_selection_status"], e["reason"] or "Recorded end check satisfied"]
                for e in result["beam_ends"]]
    counts = result["support_counts"]
    total = result["expected_supports"]
    summary = (f"Physical support and joint disposition — {result['status']}. "
               f"Supports: {total if total is not None else 'unknown population'}, {counts.get('FAIL', 0)} failed, "
               f"{counts.get('HOLD', 0)} held, {counts.get('SATISFIED_IN_SCOPE', 0)} satisfied within the recorded scope. "
               f"{result['scope']}. Project {result['engineering_release']}.")
    view = {"headers": headers, "rows": rows, "summary": summary,
            "joint_table": {"headers": joint_headers, "rows": joint_rows},
            "end_table": {"headers": end_headers, "rows": end_rows}}
    if result.get("column_corners"):
        view["corner_table"] = {"headers": ["Column", "Corner inset per axis (mm)", "|2| / |3| (mm)",
            "Cover to hoop (mm)", "Minimum bar gap (mm)", "As (mm²)", "Static case / step", "Element / station (m)",
            "Nd (kN)", "M2 / M3 (kN·m)", "Radial capacity (kN·m)", "PMM use (%)"], "rows": []}
        for c in result["column_corners"]:
            cut = c["static_governing_cut"]
            x, y = c["corner_centres_mm"][0]
            view["corner_table"]["rows"].append([c["member"], fmt(c["inset_per_axis_mm"]), f"{abs(x):g} / {abs(y):g}",
                fmt(c["cover_to_tie_mm"]), fmt(c["minimum_clear_spacing_mm"]), fmt(c["area_mm2"]),
                " / ".join(str(cut[k]) for k in ("combination", "step_type", "step_number")) if cut["combination"] else "—",
                f"{cut['analysis_element_id']} / {fmt(cut['element_station_m'])}" if cut["analysis_element_id"] else "—",
                fmt(cut["nd_kn"]), " / ".join(fmt(cut[k]) for k in ("magnified_m2_design_knm", "magnified_m3_design_knm")),
                fmt(cut["radial_capacity_knm"]), fmt(100*cut["utilization"] if cut["utilization"] is not None else None)])
    if result.get("beam_continuity"):
        view["continuity_table"] = {
            "headers": ["Joint", "Beam / end", "Continuous top bars", "I top (mm²)", "Span top (mm²)",
                        "J top (mm²)", "Required ¼ (mm²)", "Continuous (mm²)", "Area check"],
            "rows": [[b["joint"], b["member"] + " / " + b["end"],
                      f"{b['count']}Ø{b['selected_diameter_mm']}" if b["selected_diameter_mm"] else "—",
                      *(fmt((b.get("station_top_mm2") or {}).get(n), 2) for n in ("I", "span", "J")),
                      fmt(b["required_area_mm2"], 2), fmt(b["continuous_area_mm2"], 2), b["status"]]
                     for b in result["beam_continuity"]]}
        view["fabrication_table"] = {
            "headers": ["Joint", "Registered clashes", "Marked straight bars", "Unpaired ends",
                        "X / Y shank offset (mm)", "Trial straight clashes", "Corner bend clearance (mm)", "Detail"],
            "rows": [[j["joint"], str(j["clashes"]), str(len(t["proposed_marks"])), str(len(t["unpaired_end_segments"])),
                      " / ".join(fmt(v, 1) for v in t["shank_offsets_mm"]), str(t["straight_clash_count"]),
                      fmt(t["corner_hook"]["surface_clearance_mm"]), t["status"]]
                     for j in result["joints"] if (t := j.get("fabrication_trial"))]}
    return view


def _support_table(headers, rows, css):
    def line(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{escape(str(c), quote=True)}</{tag}>" for c in cells) + "</tr>"
    return (f'<table class="{css}"><thead>' + line(headers, "th") + "</thead><tbody>" +
            "".join(line(row, "td") for row in rows) + "</tbody></table>")


def printable_support_summary(view):
    body = ['<section id="support-disposition-summary"><h3>Physical supports and joint dependencies</h3>',
            '<p>' + escape(view["summary"]) + '</p>',
            _support_table(view["headers"], [r["cells"] for r in view["rows"]], "support-summary-rows")]
    for key, title in (("joint_table", "Reviewed joint clearances"), ("end_table", "Incident and remote beam ends"),
                       ("continuity_table", "Continuous upper beam steel · TBDY 7.4.3.1(a)"),
                       ("fabrication_table", "C29 fabrication trial · bends and straight bars"),
                       ("corner_table", "Selected column corner coordinates and governing static PMM cut")):
        table = view.get(key)
        if table and table["rows"]:
            body.extend(["<h4>" + title + "</h4>", _support_table(table["headers"], table["rows"], key)])
    return "".join(body) + "</section>"


def project_raft_columns(inv, physical=None):
    support_rows = {r["key"]: r for r in physical["rows"]} if physical else {}
    figure=inv["method_figure"]
    projected=[]
    for row in inv["rows"]:
        r=row
        member=f"Kolon {r['label']}/{r['column']} · Düğüm {r['node']} · Radye {r['mat_label']}/{r['mat_id']} · {r['case']}/{r['step_type']}/{r['step_number']}"
        n,mx,my=r["forces"] or (None,None,None)
        cut=r['cut'] or {}
        up=cut.get("up_m")
        check=r["force_check"] or {}
        gamma,vpr,ratio=check.get("gamma"),check.get("vpr_kn"),check.get("ratio")
        formulas=[]
        if r['d_m'] is not None:
            h, cover, diameter = 1000*r['h_m'], r['cover_mm'], r['phi_mm']
            formulas.append(f"Önerilen donatı · dX = {fmt(h,0)} − {fmt(cover,1)} − {fmt(diameter/2,1)} = {fmt(h-cover-diameter/2,1)} mm. "
                            f"dY = {fmt(h,0)} − {fmt(cover,1)} − {fmt(1.5*diameter,1)} = {fmt(h-cover-1.5*diameter,1)} mm. "
                            f"d = (dX + dY)/2 = {fmt(r['d_m'])} m.")
        if r["pressure_cells"]:
            terms=" + ".join(f"{p['id']} ({fmt(p['fz_kn'])})" for p in r["pressure_cells"])
            formulas.append(f"Fa = Σ∫ q(x,y) dA · kesilen hücre katkıları (kN) · {terms} = {fmt(r['fa_kn'])} kN.")
        formulas.append(f"Vpd = N − Fa = {fmt(n)} − {fmt(r['fa_kn'])} = {fmt(r['vpd_kn'])} kN")
        if gamma is not None:
            e1,e2=check['ex_m'],check['ey_m']
            a,b,c,d=cut['box']
            m2,m3=r['moment_local_knm']
            formulas.extend(["Şekil 8.3 · Alt kolon yok. Düğümün serbest dönmeleri ve sıfır ek momentleri doğrulandı. Kolon uç momenti, iki taraftaki plak momentlerinin toplamını verir.",
                             f"|N₂ − N₁| = {fmt(n)} kN. e₂ = 0,40 × |{fmt(m3)}| kN·m / {fmt(n)} kN = {fmt(1000*e1)} mm, "
                             f"e₃ = 0,40 × |{fmt(m2)}| kN·m / {fmt(n)} kN = {fmt(1000*e2)} mm.",
                             f"Denk. 8.24 · γ = 1 / [1 + 1,5 × ({fmt(e1,8)} + {fmt(e2,8)}) / √({fmt(b-a)} × {fmt(d-c)})] = {fmt(gamma,6)}."])
        else:
            formulas.append("γ = — · "+" · ".join(r['missing']))
        formulas.extend([f"Vpr = γ × fctd × up × d = {fmt(gamma,6)} × {fmt(r['fctd_mpa'],6)} MPa × 1000 kN/m²/MPa × {fmt(up)} m × {fmt(r['d_m'])} m = {fmt(vpr)} kN",
                         f"Vpd/Vpr = {fmt(r['vpd_kn'])} kN / {fmt(vpr)} kN = {fmt(ratio*100 if ratio is not None else None,2)} %"])
        if r["corner_ratio"] is not None:
            stress=r.get("corner_stress_mpa",r["corner_ratio"]*r["fctd_mpa"])
            formulas.append(f"V35 · Moment aktarımıyla kritik köşe gerilmesi · {fmt(stress,6)} MPa / "
                            f"{fmt(r['fctd_mpa'],6)} MPa · kullanım %{fmt(100*r['corner_ratio'],2)}")
        svg,digest=_diagram(r,inv["mats"])
        cellvals=[fmt(n),fmt(mx),fmt(my),fmt(r["fa_kn"]),fmt(r["d_m"]),fmt(up),fmt(r["vpd_kn"]),fmt(gamma,6),fmt(vpr),fmt(100*ratio if ratio is not None else None,2)]
        projected.append({"key":r["key"],"anchor":"raft-col-"+quote(r["key"],safe="").replace("%","_"),"title":member,
            "member":r["label"]+"/"+r["column"],"joint":r["node"],"mat":r["mat_label"]+"/"+r["mat_id"],
            "image":svg,"image_sha256":digest,"cells":cellvals,"formulas":formulas,"missing":r['missing'],"v35":r["corner_ratio"] is not None,
            "status":"Eksik" if ratio is None else ("Sağlıyor" if check["within_limit"] else "Aşıyor"),
            "source_note":f"Kolon alt kesiti {r['end']} · global Mx/My · özgün çözüm {r['solved_sha256'][:12]}."+
             (f" {len(r['pressure_cells'])} kesilmiş hücrede aynı adımın değişken zemin basıncı." if r['pressure_cells'] else "")+
             (f" Ortak düğümde bağlı alanlar: {', '.join(r['adjacent_areas'])}." if r.get('adjacent_areas') else "")})
        if r["key"] in support_rows:
            item = support_rows[r["key"]]
            projected[-1]["physical"] = {"headers": physical["headers"], "rows": [item["cells"]],
                                         "note": item["note"], "status": item["status"], "reason": item["reason"]}
            if item["linked_joints"]:
                projected[-1]["physical"]["dependencies"] = {
                    "headers": physical["end_table"]["headers"],
                    "rows": [e for e in physical["end_table"]["rows"] if e[0] in item["linked_joints"]]}
    return {"headers":HEADERS,"rows":projected,"total":inv["total"],"calculated":inv["calculated"],"missing":inv["missing"],
            "method_title":METHOD_TITLE,"method_note":METHOD_NOTE,"method_image":"data:image/png;base64,"+figure["png"]}


def printable_raft_columns(view):
    def h(s): return escape(str(s),quote=True)
    def tr(cells,tag="td"):
        return "<tr>"+"".join(f"<{tag}>{h(c)}</{tag}>" for c in cells)+"</tr>"
    def table(head,body):
        return '<table><thead>'+tr(head,"th")+'</thead><tbody>'+body+'</tbody></table>'
    parts=['<section class="raft-list" id="raft-column-inventory"><h2>V36 · Radye–kolon zımbalama envanteri</h2>',
           f'<p>Toplam {view["total"]} · Hesaplanan {view["calculated"]} · Eksik girdili {view["missing"]}</p>',
           '<table><thead>'+tr(["Kolon","Düğüm","Radye","Vpd (kN)","Vpr (kN)","Kullanım (%)","Durum / eksik alan"],"th")+'</thead><tbody>']
    for r in view["rows"]:
        parts.append(f'<tr><td><a href="#{h(r["anchor"])}">{h(r["member"])}</a></td>'+
                     "".join("<td>"+h(c)+"</td>" for c in (r["joint"],r["mat"],r["cells"][6],r["cells"][8],r["cells"][9],(r["physical"]["status"] + " · " + r["physical"]["reason"]) if r.get("physical") else (" · ".join(r["missing"]) or r["status"])))+'</tr>')
    parts.extend(['</tbody></table></section>','<section class="raft-method" id="raft-column-method"><h3>'+h(view["method_title"])+'</h3>',
                  '<p>'+h(view["method_note"])+'</p><img alt="'+h(view["method_title"])+'" src="'+view["method_image"]+'"></section>'])
    for r in view["rows"]:
        physical = r.get("physical")
        decision = ""
        if physical:
            decision = ('<section class="support-decision"><h4>Physical support disposition</h4>' +
                        _support_table(physical["headers"], physical["rows"], "support-checks") +
                        '<p class="support-layout">' + h(physical["note"]) + '</p>')
            if physical.get("dependencies"):
                ends = physical["dependencies"]
                decision += _support_table(ends["headers"], ends["rows"], "support-ends")
            decision += '</section>'
        parts.extend([f'<section class="raft-detail" id="{h(r["anchor"])}"><h3>{h(r["title"])}</h3>',
                      '<p>'+h(r["source_note"])+'</p><img alt="'+h(r["title"]+" · plan ve kesit")+'" src="'+r["image"]+'">',
                      table(view["headers"],tr(r["cells"])), decision,
                      "".join('<p class="equation">'+h(line)+'</p>' for line in r["formulas"]),
                      '<p class="scope">'+h(("Gravity punching · " if physical else "") + (" · ".join(r["missing"]) or r["status"]))+'</p></section>'])
    return "".join(parts)
