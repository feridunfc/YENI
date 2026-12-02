"""Signed local opening transfers use a connectivity roster and a common moment datum."""
import unittest
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from tbdy_next.engineering.opening_joint_balance import (
    COMPONENTS, STEP, archived_actions, balance, end_plan, evaluate, supplemental_actions,
)
from tbdy_next.etabs_source_gateway_windows import seal
from tbdy_next.wall_transition_report import transition_tables


def project():
    def table(rows):
        return {"status":"CAPTURED","rows":rows,"row_count":len(rows)}
    def line(owner, name, i, j):
        return {"ObjType":"Shell","ObjName":owner,"ElmName":"@LC-"+name,"ElmJtI":i,"ElmJtJ":j}
    basis = [1.,0.,0.,0.,1.,0.,0.,0.,1.]
    owners = {"p":"left","q":"right"}
    bases = {p:([0.,0.,float(i)],basis) for i,p in enumerate(owners)}
    mesh = {
        "Objects and Elements - Joints": table([
            {"ObjType":"Shell","ObjName":u,"ElmName":p,"GlobalX":"0","GlobalY":"0","GlobalZ":str(i)}
            for i,(p,u) in enumerate(owners.items())]),
        "Objects and Elements - Areas": table([
            {"ObjType":"Wall","ObjName":u,"ElmName":u+"-cell","ElmJt1":p} for p,u in owners.items()]),
        "Objects and Elements - Frames": table([
            line("left","in","p","q"),line("left","bot","bottom","p"),line("right","top","q","top")])}
    return mesh,owners,bases


def native_reader():
    spec = spec_from_file_location("opening_end_reader",Path(__file__).resolve().parents[1]/"tools/read_opening_line_ends.py")
    reader = module_from_spec(spec)
    spec.loader.exec_module(reader)
    return reader


class OpeningJointBalanceTests(unittest.TestCase):
    def setUp(self):
        mesh,owners,self.bases = project()
        self.plan = end_plan(mesh,owners,self.bases)
        self.origin = self.bases["p"][0]
        self.actions = {
            ("left","left-cell","p"):[-1,2,3,4,3,6], ("right","right-cell","q"):[2,0,0,0,0,0],
            ("left","@LC-bot","p"):[-1,-2,-3,-4,-5,-6], ("right","@LC-top","q"):[0]*6,
            ("left","@LC-in","p"):[2,0,0,0,2,0], ("left","@LC-in","q"):[-2,0,0,0,0,0]}

    def check(self, actions):
        return evaluate(self.plan,actions,self.bases,self.origin)

    def test_all_six_components_and_internal_pair_share_one_origin(self):
        result = self.check(self.actions)
        self.assertEqual(result["status"],"BALANCED")
        self.assertEqual(result["body"]["residual_kn_knm"],[0]*6)
        self.assertEqual(result["nodes"]["q"]["residual_kn_knm"],[0]*6)
        self.assertEqual(result["internal_lines"]["@LC-in"]["residual_kn_knm"],[0]*6)
        q = next(t for t in result["terms"] if t["point"] == "q" and t["group"] == "internal")
        self.assertEqual(q["global_kn_knm"][4],-2)
        self.assertEqual(result["coverage"],{"shell":[2,2],"crossing":[2,2],"internal":[2,2]})

    def test_known_sum_is_not_an_unread_residual_and_expected_zeros_count(self):
        del self.actions["left","@LC-bot","p"]
        r = self.check(self.actions)
        self.assertEqual(r["status"],"HOLD")
        self.assertIsNone(r["body"]["residual_kn_knm"])
        self.assertIsNone(r["body"]["balanced"])
        self.assertEqual(r["coverage"]["crossing"],[1,2])
        self.assertEqual(r["shell_subtotal_kn_knm"],[1,2,3,4,5,6])
        self.assertIs(r["nodes"]["q"]["balanced"],True)

    def test_wrong_internal_end_fails_even_when_external_boundary_closes(self):
        self.actions["left","@LC-in","q"][-1] = .021
        r = self.check(self.actions)
        self.assertIs(r["body"]["balanced"],True)
        self.assertIs(r["internal_lines"]["@LC-in"]["balanced"],False)
        self.assertEqual(r["status"],"FAIL")
        self.assertEqual(r["nodes"]["q"]["residual_kn_knm"][-1],.021)

    def test_limits_are_componentwise_and_include_the_boundary(self):
        b = balance([[1e6,.02,0,0,0,0],[-999999,0,0,0,0,0]])
        self.assertIs(b["balanced"],True)
        self.assertAlmostEqual(b["limits_kn_knm"][0],1.999999)
        self.assertEqual(b["limits_kn_knm"][1:],[.02]*5)

    def test_connectivity_and_archive_cannot_hide_or_duplicate_ends(self):
        mesh,owners,bases = project()
        mesh["Objects and Elements - Frames"]["rows"][0]["ObjType"] = "Frame"
        with self.assertRaisesRegex(ValueError,"UNKNOWN_LINE"):
            end_plan(mesh,owners,bases)
        sample = {"corners":[["left-cell","p"]],"cases":{"S":{STEP:[[1]*6],"Max":[[2]*6]}}}
        edge = {"components":COMPONENTS,"areas":{"left":sample},"frames":{}}
        with self.assertRaisesRegex(ValueError, "SIGNED_STEP"):
            archived_actions(edge,self.plan,"S")
        sample.update(corners=[["left-cell","p"]]*2,cases={"S":{STEP:[[1]*6]*2}})
        with self.assertRaisesRegex(ValueError,"INCIDENCE"):
            archived_actions(edge,self.plan,"S")

    def test_extra_read_requires_exact_generation_step_side_and_integrity(self):
        captured = {"payload_sha256":"p"*64,"solved_sha256":"a"*64}
        key = ("left","@LC-in","q")
        row = {**self.plan[key],"case":"S","step":STEP,"step_number":0,"method":"FrameJointForce",
               "local_kn_knm":self.actions[key]}
        raw = {"schema":"tbdy.next.opening-line-ends.v1","components":COMPONENTS,"units":6,
               "pressure_payload_sha256":captured["payload_sha256"],"solved_sha256":captured["solved_sha256"],
               "rows":[row],"shell_witness_verified":True,"selection_restored":True}
        self.assertEqual(supplemental_actions(seal(deepcopy(raw)),captured,"S",self.plan),{key:self.actions[key]})
        for change in ({"step":"Max"},{"end":"I"},{"step_number":1}):
            bad = deepcopy(raw)
            bad["rows"][0].update(change)
            with self.assertRaises(ValueError):
                supplemental_actions(seal(bad),captured,"S",self.plan)
        for change in ({"rows":[row,row]},{"solved_sha256":"b"*64},{"selection_restored":False}):
            with self.assertRaises(ValueError):
                supplemental_actions(seal({**raw,**change}),captured,"S",self.plan)
        altered = seal(deepcopy(raw))
        altered["rows"].clear()
        with self.assertRaises(ValueError):
            supplemental_actions(altered,captured,"S",self.plan)

    def test_sealed_view_carries_missing_rows_and_units_for_both_consumers(self):
        local = {k:v for k,v in self.actions.items() if self.plan[k]["group"] == "shell"}
        result = {**self.check(local),"case":"S","step":STEP,"origin_m":self.origin,"panels":["W1","W2"]}
        pier = {"pier":"A","story":"L","geometry":{"panels":[{"opening_anchorage":{"local_equilibrium":result}}]}}
        view = transition_tables([], [pier])["7.21"]
        self.assertIn("HOLD",view["status"])
        self.assertIn("0/2 crossing ends",view["note"])
        self.assertIn("0/2 internal ends",view["note"])
        self.assertIn("O = (0.000, 0.000, 0.000) m",view["note"])
        self.assertEqual(view["rows"][0][8:15],[None]*7)
        self.assertEqual(view["rows"][1][8:14],[1,2,3,4,5,6])
        self.assertTrue(all(len(row) == len(view["columns"]) for row in view["rows"]))
        self.assertEqual(transition_tables([],[]),{})

    def test_single_open_session_with_another_model_is_untouched(self):
        class ExistingWindow:
            def GetModelFilename(self, absolute):
                return str(Path.cwd() / "working.EDB")
            def __getattr__(self, name):
                raise AssertionError("Unexpected call on the working model: " + name)
        source = {"pier_section_forces":{"read":{"pressure_shells":seal({"solved_sha256":"0"*64})}}}
        with self.assertRaisesRegex(ValueError,"hash-matched private solution"):
            native_reader().capture(ExistingWindow(),Path.cwd()/"private.EDB",source,Path.cwd(),None)

    def test_native_element_request_rejects_wrong_signed_step_and_partial_arrays(self):
        reader = native_reader()
        key = ("left","@LC-in","q")
        raw = [1,*[[v] for v in ("","@LC-in","q",reader.CASE,STEP,0,*self.actions[key])],0]
        self.assertEqual(reader.signed_rows(raw,{key:self.plan[key]},"FrameJointForce"),(1,{key:self.actions[key]}))
        self.assertEqual(reader.signed_rows([0,*([None]*12),0],{key:self.plan[key]},"FrameJointForce"),(0,{}))
        raw[5] = ["Max"]
        with self.assertRaisesRegex(ValueError,"identity"):
            reader.signed_rows(raw,{key:self.plan[key]},"FrameJointForce")
        raw[5] = []
        with self.assertRaisesRegex(ValueError,"arrays"):
            reader.signed_rows(raw,{key:self.plan[key]},"FrameJointForce")
