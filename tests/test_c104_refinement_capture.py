"""Checks for pre-request recovery and the case/step denominator at C104 cuts."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import run_c104_crossed_meshes as runner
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
    def test_completed_readback_is_immutable_and_retries_are_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"finished.json"
            runner.save_readback(path,{"counts":[14,8]})
            runner.save_readback(path,{"counts":[14,8]})
            with self.assertRaisesRegex(ValueError,"Recovered numerical result changed"):
                runner.save_readback(path,{"counts":[28,16]})
            self.assertEqual(json.loads(path.read_bytes()),{"counts":[14,8]})
            self.assertEqual(list(path.parent.iterdir()),[path])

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

    def test_etabs_reopen_backup_must_be_an_independent_exact_copy_of_d(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp)/"C104_D_vertical.EDB"
            clone.write_bytes(b"D source")
            backup = clone.with_suffix(".ebk")
            backup.write_bytes(clone.read_bytes())
            self.assertTrue(pristine_refinement(clone,digest(clone)))
            backup.write_bytes(b"another generation")
            self.assertFalse(pristine_refinement(clone,digest(clone)))
            backup.write_bytes(clone.read_bytes())
            (clone.parent/"analysis-requested.json").write_text("{}")
            self.assertFalse(pristine_refinement(clone,digest(clone)))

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


class VerticalDInputTests(unittest.TestCase):
    """Exercise the native table read/edit/read sequence before any solver call."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clone = self.root / "D_vertical" / "C104_D_vertical.EDB"
        self.clone.parent.mkdir()
        self.clone.write_bytes(b"archived D EDB")
        self.d_sha = digest(self.clone)
        self.d_deck = self.root / "D.$et"
        self.template = self.root / "D.EDB"
        self.template.write_bytes(self.clone.read_bytes())
        self.h_model = self.root / "D_horizontal" / "C104_D_horizontal.EDB"
        self.h_model.parent.mkdir()
        self.h_model.write_bytes(b"solved H EDB")
        self.policies = {"436":[False], "437":[False], "438":[True]}
        self.rows = {uid:dict(UniqueName=uid,Label=label,Story="+0.00",MeshOption="Mesh Nv x Nh",
                              Nv=nv,Nh=nh,Restraints="Yes")
                     for uid,label,nv,nh in (("436","W21","206","14"),("437","W22","60","8"),("438","W23","2","3"))}
        self.expected = {u:dict(self.rows[u]) for u in runner.WALLS}
        self.d_deck.write_text(self.deck(),encoding="ascii")
        self.rows["436"]["Nh"], self.rows["437"]["Nh"] = "28", "16"
        h_deck = self.h_model.with_suffix(".$et")
        h_deck.write_text(self.deck(),encoding="ascii")
        h_mesh, h_policy = (self.h_model.parent/n for n in ("mesh_assignments.json","wall-policies.json"))
        h_mesh.write_text(json.dumps({u:self.rows[u] for u in runner.WALLS}))
        h_policy.write_text(json.dumps(self.policies))
        seal = dict(inputs_match_reference=True,vertical=2,horizontal=4,model_sha_before_final_save=digest(self.h_model),
                    input_export_sha256=digest(h_deck),mesh_assignment_sha256=digest(h_mesh),wall_policy_sha256=digest(h_policy))
        (self.h_model.parent/"finished.json").write_text(json.dumps(seal))
        self.sap = Mock()
        self.sap.GetModelIsLocked.return_value = False
        self.active = self.clone
        self.sap.GetModelFilename.side_effect = lambda *_: str(self.active)
        self.sap.AreaObj.GetLabelFromName.side_effect = lambda u,*_: (self.rows[u]["Label"],self.rows[u]["Story"],0)
        self.sap.AreaObj.GetEdgeConstraint.side_effect = lambda u,*_: (*self.policies[u],0)
        self.sap.File.ExportFile.side_effect = self.export
        self.db = self.sap.DatabaseTables
        self.db.GetTableForDisplayArray.side_effect = lambda *_: ([],*self.table_arrays(True))
        self.db.GetTableForEditingArray.side_effect = lambda *_: self.table_arrays(False)
        self.db.SetTableForEditingArray.side_effect = self.edit
        self.db.ApplyEditedTables.return_value = (0,0,0,0,"",0)
        self.exports = {}
        self.strict_guard = Mock(side_effect=lambda: self.assertEqual(self.active,self.clone,"foreign model"))
        self.guard = Mock(side_effect=lambda: runner.guard_vertical_preparation(
            self.sap,self.clone,self.d_sha,self.exports,self.strict_guard))

    def deck(self):
        text = ["$ export", '  STORY "Base" HEIGHT 3']
        for r in self.rows.values():
            text.append('  AREAASSIGN  "{Label}"  "{Story}"  MESHVERT {Nv} MESHHORIZ {Nh} ADDRESTRAINT "{Restraints}"'.format(**r))
        return "\n".join(text)+"\n"

    def export(self, filename, kind):
        self.assertEqual(kind,1)
        Path(filename).write_text(self.deck(),encoding="ascii")
        self.active = Path(filename)
        return 0

    def table_arrays(self, display):
        keys = list(self.rows["436"]) if display else ["UniqueName","MeshOption","Nv","Nh","Restraints"]
        return 2,keys,len(self.rows),[r[k] for r in self.rows.values() for k in keys],0

    def edit(self, key, version, fields, count, flat):
        self.guard.assert_called()
        self.assertEqual((key,version,count),(runner.MESH,2,len(self.rows)))
        for index in range(0,len(flat),len(fields)):
            row = dict(zip(fields,flat[index:index+len(fields)]))
            self.rows[row["UniqueName"]].update(row)
        return 0

    def restore(self):
        return runner.restore_vertical_d_start(self.sap,self.clone,self.d_sha,self.d_deck,self.expected,
                    runner.read_table(self.db,runner.MESH),self.policies,self.guard,self.exports)

    def test_resident_horizontal_restores_two_counts_and_seals_both_exports(self):
        untouched = dict(self.rows["438"])
        display, receipt = self.restore()
        self.assertEqual({u:self.rows[u] for u in runner.WALLS},self.expected)
        self.assertEqual(self.rows["438"],untouched)
        self.assertEqual(len(display["rows"]),3)
        proof = self.root/receipt["file"]
        self.assertEqual(receipt["sha256"],digest(proof))
        record = json.loads(proof.read_bytes())
        self.assertEqual(record["changed_fields"],[["436","Nh"],["437","Nh"]])
        for name,key in (("before","before_e2k_sha256"),("restored-D","restored_D_e2k_sha256")):
            self.assertEqual(digest(proof.with_name(name+".e2k")),record[key])
        self.assertGreaterEqual(self.guard.call_count,6)
        self.assertTrue(runner.previous_vertical_export(self.active,self.clone,self.template,self.d_sha))
        self.assertEqual(self.active.name,"restored-D.e2k")
        self.sap.Analyze.RunAnalysis.assert_not_called()
        self.sap.File.Save.assert_not_called()

    def test_changed_unrelated_physical_input_blocks_before_edit(self):
        self.rows["438"]["Nv"] = "4"
        with self.assertRaisesRegex(ValueError,"Live physical deck differs"):
            self.restore()
        self.db.SetTableForEditingArray.assert_not_called()
        self.sap.Analyze.RunAnalysis.assert_not_called()

    def test_existing_submission_blocks_before_export_or_edit(self):
        (self.clone.parent/"analysis-requested.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"vertical input"):
            self.restore()
        self.sap.File.ExportFile.assert_not_called()
        self.db.SetTableForEditingArray.assert_not_called()

    def test_horizontal_source_hash_mismatch_blocks_before_export_or_edit(self):
        self.h_model.write_bytes(b"another model")
        with self.assertRaisesRegex(ValueError,"sealed horizontal source"):
            self.restore()
        self.sap.File.ExportFile.assert_not_called()
        self.db.SetTableForEditingArray.assert_not_called()

    def test_export_to_unrelated_active_model_never_authorizes_an_edit(self):
        def switch_to_foreign(filename,kind):
            result = self.export(filename,kind)
            self.active = self.h_model
            return result
        self.sap.File.ExportFile.side_effect = switch_to_foreign
        with self.assertRaisesRegex(AssertionError,"foreign model"):
            self.restore()
        self.db.SetTableForEditingArray.assert_not_called()
        self.sap.Analyze.RunAnalysis.assert_not_called()

    def test_native_vertical_stem_alias_requires_a_verified_export(self):
        alias = self.clone.with_suffix(".e2k")
        self.assertFalse(runner.previous_vertical_export(alias,self.clone,self.template,self.d_sha))
        def export_using_binary_stem(filename,kind):
            result = self.export(filename,kind)
            self.active = alias
            return result
        self.sap.File.ExportFile.side_effect = export_using_binary_stem
        self.restore()
        self.assertEqual(self.active,alias)
        self.assertTrue(runner.previous_vertical_export(alias,self.clone,self.template,self.d_sha))
        self.assertEqual({u:self.rows[u] for u in runner.WALLS},self.expected)
        self.sap.File.Save.assert_not_called()
        self.sap.Analyze.RunAnalysis.assert_not_called()
        alias.write_text("unrelated physical file",encoding="ascii")
        self.assertFalse(runner.previous_vertical_export(alias,self.clone,self.template,self.d_sha))
        with self.assertRaisesRegex(AssertionError,"foreign model"):
            self.guard()

    def test_matching_filename_requires_verified_input_bytes_in_its_private_folder(self):
        self.restore()
        accepted = self.active
        accepted.write_text("changed",encoding="ascii")
        with self.assertRaisesRegex(ValueError,"active text export changed"):
            self.guard()
        with self.assertRaisesRegex(ValueError,"deck mesh"):
            runner.previous_vertical_export(accepted,self.clone,self.template,self.d_sha)
        self.assertIsNone(runner.vertical_export_file(self.root/"untouched"/"restored-D.e2k",self.clone))
