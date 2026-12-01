"""Checks for pre-request recovery and the case/step denominator at C104 cuts."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from run_c104_crossed_meshes import digest, frame_cuts, pristine_refinement, read_assigned_again, verify_editable_start
from tbdy_next.column_engine.source_bank import FIELDS


MESH = {"C104_segments":[
    {"element_id":"lower", "z_m":[-1.55,-1.50]},
    {"element_id":"upper", "z_m":[-1.50,-1.45]},
]}


def frame_fixture(combos, include_signed=True):
    rows = []
    for element, ends in (("lower", [-1.55,-1.50]), ("upper", [-1.50,-1.45])):
        for side, z in enumerate(ends):
            cases = ([("LC_DL","Single Value")] if include_signed else []) + list(combos)
            for case, step in cases:
                rows.append(("211",5.15+z,element,.05*side,case,step,0,1.,2.,3.,4.,5.,6.))
    data = dict(zip(FIELDS,zip(*rows)))
    data.update(NumberResults=len(rows),pRetVal=0)
    return {"errors":{}, "units_code":6, "output_selection_before":{}, "output_selection_after":{},
            "output_selection_during":{"combos":{"Duct_SeisX":True}}, "rowsets":{"211":data}}


class C104RefinementCaptureTests(unittest.TestCase):
    def test_only_untouched_single_copy_can_resume_before_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            copy = folder / "C104_D_vertical.EDB"
            copy.write_bytes(b"sealed D input")
            sha = digest(copy)
            self.assertTrue(pristine_refinement(copy, sha))
            self.assertFalse(pristine_refinement(copy, "wrong"))
            (folder / "analysis-requested.json").write_text("{}")
            self.assertFalse(pristine_refinement(copy, sha))

    def test_editable_fallback_requires_divisions_identity_and_restraints(self):
        sap = Mock()
        sap.AreaObj.GetLabelFromName.return_value = ("W21", "+0.00", 0)
        wall = {"UniqueName":"436", "Label":"W21", "Story":"+0.00", "Nv":"206",
                "Nh":"14", "MeshOption":"Mesh Nv x Nh", "Restraints":"Yes"}
        expected = {"436":wall}
        editable = {k:v for k,v in wall.items() if k not in ("Label","Story")}
        verify_editable_start(sap, [editable], expected)
        for key, value in (("Nv","103"), ("Nh","28"), ("Restraints","No")):
            with self.assertRaisesRegex(ValueError,"Initial editable mesh"):
                verify_editable_start(sap, [{**editable,key:value}], expected)
        sap.AreaObj.GetLabelFromName.return_value = ("W21", "+4.50", 0)
        with self.assertRaisesRegex(ValueError,"identity"):
            verify_editable_start(sap, [editable], expected)

    def test_selection_flags_do_not_supply_missing_native_face_or_step(self):
        signed = frame_cuts(frame_fixture([]), MESH)
        complete = frame_cuts(frame_fixture([("Duct_SeisX","Max"),("Duct_SeisX","Min")]), MESH)
        self.assertEqual(len(signed),4)
        self.assertEqual(len(complete-signed),8)
        self.assertIn((-1.50,1,"Duct_SeisX","Min",0),complete-signed)
        self.assertIn((-1.50,0,"Duct_SeisX","Min",0),complete-signed)
        wrong = frame_fixture([("Duct_SeisX","Max")])
        wrong["rowsets"]["211"]["ElmSta"] = tuple(0.3 for _ in wrong["rowsets"]["211"]["ElmSta"])
        self.assertFalse(frame_cuts(wrong,MESH))

    def test_supplement_must_match_the_original_signed_witnesses(self):
        complete = frame_fixture([("Duct_SeisX","Max"),("Duct_SeisX","Min")])
        expected = frame_cuts(complete,MESH)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name, value in (("analysis_mesh",MESH),("finished",{}),("frame_forces",frame_fixture([])),
                                ("assigned-frame-forces",complete)):
                (folder/(name+".json")).write_text(json.dumps(value))
            self.assertTrue(read_assigned_again(None,folder,(),(),expected))
            force = complete["rowsets"]["211"]
            force["P"] = list(force["P"])
            force["P"][0] += 1
            (folder/"assigned-frame-forces.json").write_text(json.dumps(complete))
            with self.assertRaisesRegex(ValueError,"sealed forces"):
                read_assigned_again(None,folder,(),(),expected)

    def test_unlocked_copy_has_no_supplement_and_never_requests_analysis(self):
        sap = Mock()
        sap.Analyze.GetCaseStatus.return_value = (1,["LC_DL"],[1],0)
        sap.GetModelIsLocked.return_value = False
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name,value in (("analysis_mesh",MESH),("finished",{}),("frame_forces",frame_fixture([]))):
                (folder/(name+".json")).write_text(json.dumps(value))
            needed = frame_cuts(frame_fixture([("Duct_SeisX","Max")]),MESH)
            self.assertFalse(read_assigned_again(sap,folder,("Duct_SeisX",),("LC_DL",),needed))
            sap.Analyze.RunAnalysis.assert_not_called()
            self.assertFalse((folder/"assigned-frame-forces.json").exists())

    def test_combination_only_native_call_needs_separately_retained_signed_controls(self):
        steps = [("Duct_SeisX","Max"),("Duct_SeisX","Min")]
        needed = frame_cuts(frame_fixture(steps),MESH)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name,value in (("analysis_mesh",MESH),("finished",{}),("frame_forces",frame_fixture([])),
                               ("assigned-frame-forces",frame_fixture(steps,include_signed=False))):
                (folder/(name+".json")).write_text(json.dumps(value))
            with self.assertRaises(FileNotFoundError):
                read_assigned_again(None,folder,(),(),needed)
            (folder/"assigned-frame-controls.json").write_text(json.dumps(frame_fixture([])))
            self.assertTrue(read_assigned_again(None,folder,(),(),needed))
