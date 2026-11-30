"""Run with python reproduce_faz3.py /path/to/YENI (baseline 8ccd937)."""
import base64
import json
from pathlib import Path
import sys

repo = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(repo / "src"), str(repo / "tests")]
from test_faz3_beams_coupling_g6 import _synthetic_wall_beam_fixture
from tbdy_next.engineering.beam_independent_design import evaluate_beam_independent_design
from tbdy_next.engineering.c29_joint_detail import check_joint_3d_congestion
from tbdy_next.engineering.pipeline import dag_coverage, stage_registry


def beam_probe(mode):
    span_test = mode in ("span_90", "span_200")
    source, stages = _synthetic_wall_beam_fixture(v2_kn=490.0 if span_test else 120.0, t_knm=0.0 if span_test else 8.0)
    rows = source["column_axial"]["r10_source"]["beam_force_source"]["rowsets"]
    if mode == "unassigned":
        for row in rows.values():
            row["LoadCase"] = ["OTHER"] * len(row["LoadCase"])
    if mode == "no_m3":
        for row in rows.values():
            row["M3"] = []
    if mode == "jmod":
        archive = source["analysis_archive"]
        raw = base64.b64decode(archive["model_export_base64"])
        archive["model_export_base64"] = base64.b64encode(raw.replace(b"I3MOD 0.35", b"I3MOD 0.35 JMOD 0.25")).decode()
    if span_test:
        pitch = 90 if mode == "span_90" else 200
        for row in rows.values():
            row["V2"] = [490.0 if sta == 1.5 and case == "Grav_Ult" else 50.0
                         for sta, case in zip(row["ObjSta"], row["LoadCase"])]
        for beam in stages["beam_r10"]["beams"]:
            beam["engineer_stirrups"]["span"]["spacing_mm"] = pitch
    result = evaluate_beam_independent_design(source, stages)
    beam = next(b for b in result["beams"] if b["member_id"] == "767")
    audit = {k: result[k] for k in ("beam_count", "native_force_vectors_checked", "max_axial_interval_box_utilization",
                                    "uls_axial_flexure_torsion_status", "e2k_modifiers_and_releases")}
    audit["beam_767_stirrup_ratio"] = beam["concurrent_stirrup_shear_torsion_ratio"]
    if span_test:
        audit["same_equation_using_span_ratio"] = 490000 / ((500 / 1.15) * 640) / (314.159265 / pitch)
    return audit


cases = {k: beam_probe(k) for k in ("baseline", "unassigned", "no_m3", "jmod", "span_90", "span_200")}
cases["parallel_bars"] = check_joint_3d_congestion(
    (), [("A", False, (0.0, 100.0), [(0.0, 0.0, 20), (0.0, 5.0, 20), (100.0, 60.0, 20)])],
    is_roof=False, include_hoops=False,
)
cases["parallel_bars"]["analytic_pair_clearance_mm"] = 5 - (20 + 20) / 2
coverage = dag_coverage()
cases["architecture"] = {"stage_registry_count": len(stage_registry()), **{
    k: coverage[k] for k in ("catalog_node_count", "bound_node_count", "unbound_node_count", "dag_execution_authority")}}
print(json.dumps(cases, ensure_ascii=False, indent=2))
