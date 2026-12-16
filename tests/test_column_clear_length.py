"""Source-bound column faces and force-cut alignment."""
from unittest import TestCase
from unittest.mock import patch

from tbdy_next.column_engine.native_archive import digest
from tbdy_next.engineering.column_clear_length import (
    FACE_BASIS, WALL_CONNECTIVITY, WALL_COUPLED, WALL_PROPERTIES, project_column_clear_lengths,
)
from tbdy_next.engineering.column_r08_local_live import (
    PHYSICAL_CLEAR_LENGTH_GATE, WALL_COUPLED_LENGTH_GATE, project_column_r08_local_live,
)
from tbdy_next.engineering.column_r10_live import _build_frame_catalog, _column_capacity_shear_ve
from tbdy_next.etabs_geometry import AREA_ELEMENTS, AREA_INSERTION, FLOOR_CONNECTIVITY, FRAME_INSERTION, SLAB_PROPERTIES
from test_r08_local_live import _r08_local_fixture


def table(fields, rows, *, units=None, version=1, omitted=()):
    keys = fields.split()
    return {"status": "CAPTURED", "api_signature": "seven_list", "fields": keys, "row_count": len(rows),
            "rows": [dict(zip(keys, row, strict=True)) for row in rows],
            "field_metadata": {"status": "OK", "field_keys": keys + list(omitted),
                               "table_version": version, "units_by_field": units or {}}}


def fixture():
    model = "C:/model.edb"
    geometry_tables = {
        "RECTANGULAR_SECTIONS": table("Name t2 t3", [("Rect", ".5", ".7")], units={"t2": "m", "t3": "m"}),
        "COLUMN_CONNECTIVITY": table("UniqueName Story UniquePtI UniquePtJ Length",
                                     [("C", "L1", "P0", "P1", "4.5")], units={"Length": "m"}),
        "BEAM_CONNECTIVITY": table("UniqueName Story UniquePtI UniquePtJ", [("B", "L1", "P1", "P2")]),
        "FRAME_ASSIGNMENTS": table("UniqueName Story Label Type AnalysisSect AxisAngle",
                                   [("C", "L1", "C1", "Column", "Rect", "None"),
                                    ("B", "L1", "B1", "Beam", "Rect", "None")],
                                   units={"AxisAngle": "deg"}),
    }
    points = [("P0", "Base", "0", "0", "-4.5"), ("P1", "L1", "0", "0", "0"),
              ("P2", "L1", "3", "0", "0"), ("S1", "Base", "-1", "-1", "-4.5"),
              ("S2", "Base", "1", "-1", "-4.5"), ("S3", "Base", "1", "1", "-4.5"),
              ("S4", "Base", "-1", "1", "-4.5")]
    frame_offsets = ("XI", "YI", "ZI", "XJ", "YJ", "ZJ")
    shell_offsets = ("Offset1", "Offset2", "Offset3")
    r10_tables = {
        FRAME_INSERTION: table("UniqueName Story Label CardinalPt Mirror2 Mirror3",
                               [("C", "L1", "C1", "10 (Centroid)", "No", "No"),
                                ("B", "L1", "B1", "8 (Top Center)", "No", "No")],
                               units=dict.fromkeys(frame_offsets, "m"), omitted=frame_offsets + ("OffsetCSys",)),
        AREA_INSERTION: table("UniqueName Story Label CardinalPt", [("M", "Base", "F", "Top")], version=2,
                              units=dict.fromkeys(shell_offsets, "m"),
                              omitted=shell_offsets + ("CoordSys", "PointLabel", "PointName", "PointNumber")),
        SLAB_PROPERTIES: table("Name PropType ModelType Thickness", [("Mat1", "Mat", "Shell-Thick", "0.9")],
                               units={"Thickness": "m"}),
        FLOOR_CONNECTIVITY: table("UniqueName Story FloorBay UniquePt1 UniquePt2 UniquePt3 UniquePt4",
                                  [("M", "Base", "F", "S1", "S2", "S3", "S4")]),
        AREA_ELEMENTS: table("Story ElmName ObjType ObjName ObjLabel ElmJt1 ElmJt2 ElmJt3",
                             [("Base", "M-1", "Floor", "M", "F", "P0", "S1", "S2")]),
        "Objects and Elements - Joints": table(
            "ElmName ObjName ObjType Story GlobalX GlobalY GlobalZ",
            [(uid, uid, "Joint", story, x, y, z) for uid, story, x, y, z in points],
            units=dict.fromkeys(("GlobalX", "GlobalY", "GlobalZ"), "m")),
    }
    b1 = {
        "model": model, "source_only": True, "model_locked": True, "model_units_code": 6,
        "model_units_unchanged": True, "case_selection_before": [], "case_selection_after": [],
        "selection_restored": True,
        "table_reads": {
            "Point Object Connectivity": table("UniqueName Story X Y Z", points, units=dict.fromkeys("XYZ", "m")),
            "Area Assignments - Section Properties": table(
                "UniqueName Story Label PropType SectProp", [("M", "Base", "F", "Slab", "Mat1")]),
        },
    }
    b1["payload_sha256"] = digest(b1)
    source = {
        "source_mode": "LIVE_ETABS", "capture_metadata": {"model_filename": model, "model_locked_observed": True},
        "geometry_capture": {"present_units": 6, "present_units_after": 6, "unit_state_unchanged": True,
                             "tables": geometry_tables},
        "column_axial": {"r10_source": {"schema": "tbdy.next.r10-live-source.v1", "model_locked_before": True,
                                       "model_locked_after": True, "units_before": 6, "units_after": 6,
                                       "table_reads": r10_tables}},
        "vs06_b1_geometry_source": b1,
    }
    scope = {
        "analysis_mesh": {"members": {"C": {"roster_bound": True, "expected_analysis_element_ids": ["C"],
                                            "analysis_element_end_joints": {"C": ["P0", "P1"]}}}},
        "configured_output_cuts": {"C": {"status": "REQUIRED_SUBSET_BOUND", "length_m": 4.5, "offset_i_m": 0,
                                         "offset_j_m": .7, "cuts": [
                                            {"analysis_element_id": "C", "object_station_m": x, "element_station_m": x}
                                            for x in (0., 3.8)]}},
    }
    return source, r10_tables, scope


def project(source, scope):
    frames, _, meta = _build_frame_catalog(source)
    return project_column_clear_lengths(source, frames, meta["adjacency"], ["C"], scope)


def wall_below_fixture(*, wall_top_z="-4.5"):
    source, tables, scope = fixture()
    b1 = source["vs06_b1_geometry_source"]
    b1_tables = b1["table_reads"]
    point_table = b1_tables["Point Object Connectivity"]
    more = [("W1", "Below", "0", "0", "-6.5"), ("W2", "Below", "2", "0", "-6.5"),
            ("W3", "Base", "2", "0", wall_top_z)]
    if wall_top_z != "-4.5":
        more.append(("W4", "Base", "0", "0", wall_top_z))
    point_table["rows"].extend(dict(zip(point_table["fields"], row)) for row in more)
    point_table["row_count"] = len(point_table["rows"])
    b1_tables[WALL_CONNECTIVITY] = table(
        "UniqueName Story WallBay UniquePt1 UniquePt2 UniquePt3 UniquePt4",
        [("W", "Base", "W", "W1", "W2", "W3", "P0" if len(more) == 3 else "W4")])
    b1_tables[WALL_PROPERTIES] = table("Name ModelType Thickness", [("PW", "Shell-Thick", ".4")],
                                       units={"Thickness": "m"})
    assignments = b1_tables["Area Assignments - Section Properties"]
    assignments["rows"].append(dict(zip(assignments["fields"], ("W", "Base", "W", "Wall", "PW"))))
    assignments["row_count"] = 2
    b1["payload_sha256"] = digest({k: v for k, v in b1.items() if k != "payload_sha256"})
    insert = tables[AREA_INSERTION]
    insert["rows"].append(dict(zip(insert["fields"], ("W", "Base", "W", "Middle"))))
    insert["row_count"] = 2
    elems = tables[AREA_ELEMENTS]
    elems["rows"].append(dict(zip(elems["fields"], ("Base", "W-1", "Wall", "W", "W", "P0", "W1", "W2"))))
    elems["row_count"] = 2
    tables[SLAB_PROPERTIES]["rows"][0]["PropType"] = "Slab"
    return source, scope


def nonmatching_wall_fixture(*, meshed=False, x=0.):
    """A physical interior wall with no shared frame/shell analysis corner IDs."""
    source, tables, scope = fixture()
    b1 = source["vs06_b1_geometry_source"]
    points = [("W0", "L1", str(x), "0", "-3.25"), ("W1", "L1", str(x + 2), "0", "-3.25"),
              ("W2", "L1", str(x + 2), "0", "-.75"), ("W3", "L1", str(x), "0", "-.75")]

    def append(record, values):
        record["rows"].extend(dict(zip(record["fields"], row, strict=True)) for row in values)
        record["row_count"] = len(record["rows"])

    append(b1["table_reads"]["Point Object Connectivity"], points)
    b1["table_reads"][WALL_CONNECTIVITY] = table("UniqueName Story WallBay UniquePt1 UniquePt2 UniquePt3 UniquePt4",
        [("W", "L1", "W", "W0", "W1", "W2", "W3")])
    b1["table_reads"][WALL_PROPERTIES] = table("Name ModelType Thickness", [("PW", "Shell-Thick", ".4")],
                                            units={"Thickness": "m"})
    append(b1["table_reads"]["Area Assignments - Section Properties"], [("W", "L1", "W", "Wall", "PW")])
    append(tables[AREA_INSERTION], [("W", "L1", "W", "Middle")])
    append(tables[AREA_ELEMENTS], [("L1", "W-1", "Wall", "W", "W", "W0", "W1", "W2")])
    append(tables["Objects and Elements - Joints"], [(uid, uid, "Joint", story, a, b, z)
           for uid, story, a, b, z in points])
    if meshed:
        append(tables["Objects and Elements - Joints"], [(n, "C", "Frame", "L1", "0", "0", z)
               for n, z in (("G0", "-3"), ("G1", "-1"))])
        scope["analysis_mesh"]["members"]["C"].update(expected_analysis_element_ids=["C-1", "C-2", "C-3"],
            analysis_element_end_joints={"C-1": ["P0", "G0"], "C-2": ["G0", "G1"], "C-3": ["G1", "P1"]})
        scope["configured_output_cuts"]["C"]["cuts"] = [
            {"analysis_element_id": "C-1", "object_station_m": 0., "element_station_m": 0.},
            {"analysis_element_id": "C-3", "object_station_m": 3.8, "element_station_m": .3}]
    b1["payload_sha256"] = digest({k: v for k, v in b1.items() if k != "payload_sha256"})
    return source, scope


class ColumnClearLengthTests(TestCase):
    def test_nonmatching_wall_overlap_cannot_silently_become_an_isolated_column(self):
        for meshed in (False, True):
            source, scope = nonmatching_wall_fixture(meshed=meshed)
            row = project(source, scope)["per_member"]["C"]
            with self.subTest(meshed=meshed):
                self.assertEqual(row["status"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
                self.assertEqual(row["reason"], "NONMATCHING_WALL_CONTACT_REQUIRES_CONNECTION_BASIS")
                self.assertEqual(row["potential_interior_wall_contacts"][0]["wall_id"], "W")
                self.assertEqual(row["potential_interior_wall_contacts"][0]["connection_status"],
                                 "NOT_ESTABLISHED_BY_GEOMETRY")

    def test_a_wall_away_from_the_column_axis_does_not_remove_the_bound_span(self):
        source, scope = nonmatching_wall_fixture(x=3.)
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], FACE_BASIS)
        self.assertEqual(row["physical_length_m"], 3.8)

    def test_top_mat_and_beam_soffit_bind_both_native_end_cuts(self):
        source, _, scope = fixture()
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], FACE_BASIS)
        self.assertEqual(row["physical_length_m"], 3.8)
        self.assertEqual(row["faces"]["I"]["slabs"][0]["analysis_element_ids"], ["M-1"])
        self.assertEqual(row["faces"]["J"]["beams"][0]["end"], "I")
        self.assertEqual(row["end_cuts"]["J"], ["C", 3.8, "C", 3.8])

    def test_equal_span_with_shifted_native_end_cuts_cannot_bind_geometry(self):
        source, _, scope = fixture()
        grid = scope["configured_output_cuts"]["C"]
        grid.update(offset_i_m=.1, offset_j_m=.6)
        for cut in grid["cuts"]:
            cut["object_station_m"] += .1
        row = project(source, scope)["per_member"]["C"]
        self.assertAlmostEqual(row["physical_length_m"], row["offset_length_m"])
        self.assertEqual(row["status"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        self.assertIn("both native force cuts", row["reason"])

    def test_top_center_with_native_translation_does_not_get_unshifted_faces(self):
        source, records, scope = fixture()
        insertion = records[FRAME_INSERTION]
        fields = [k for k in insertion["field_metadata"]["field_keys"] if k not in insertion["fields"]]
        insertion["fields"].extend(fields)
        for row in insertion["rows"]:
            row.update(dict.fromkeys(fields, "0"), OffsetCSys="Global")
        insertion["rows"][1]["ZI"] = ".1"
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        self.assertIn("Beam B", row["reason"])

    def test_mat_polygon_does_not_prove_contact_without_a_shared_analysis_joint(self):
        source, records, scope = fixture()
        records[AREA_ELEMENTS]["rows"][0]["ElmJt1"] = "S3"
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        self.assertIn("no supported beam panel or mat", row["reason"])

    def test_wall_contact_blocks_the_flat_support_model(self):
        source, records, scope = fixture()
        record = records[AREA_ELEMENTS]
        record["rows"].append({**record["rows"][0], "ObjType": "Wall", "ElmName": "W-1", "ObjName": "W"})
        record["row_count"] += 1
        self.assertIn("Wall contact", project(source, scope)["per_member"]["C"]["reason"])

    def test_slab_and_terminating_wall_prove_the_lower_face_without_a_beam(self):
        source, scope = wall_below_fixture()
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], FACE_BASIS)
        self.assertEqual(row["physical_length_m"], 3.8)
        self.assertEqual(row["faces"]["I"]["walls_below"][0]["analysis_element_ids"], ["W-1"])
        self.assertFalse(row["faces"]["I"]["beams"])

    def test_wall_continuing_above_lower_joint_does_not_prove_that_face(self):
        source, scope = wall_below_fixture(wall_top_z="-4")
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        self.assertIn("does not end below lower joint", row["reason"])

    def test_old_capture_has_no_physical_face_projection(self):
        source, records, scope = fixture()
        records.clear()
        self.assertIsNone(project(source, scope))

    def test_r08_consumes_the_same_length_and_keeps_effective_length_gate(self):
        source, geometry, axial, pmm = _r08_local_fixture()
        proof = {"member_id": "127", "status": FACE_BASIS, "physical_length_m": 3.8}
        r10 = {"member_id": "127", "physical_clear_lengths": {"per_member": {"127": proof}}}
        output = project_column_r08_local_live(source, geometry, axial, pmm, r10_live=r10)
        self.assertEqual(output["candidate_span_mm"], 3800.0)
        self.assertEqual(output["span_basis"], FACE_BASIS)
        self.assertNotIn(PHYSICAL_CLEAR_LENGTH_GATE, output["open_gates"])
        self.assertIn("END_RESTRAINTS_K_AND_SWAY_CLASSIFICATION_NOT_APPROVED", output["open_gates"])

    def test_r08_does_not_magnify_a_wall_coupled_column_using_the_native_cut_span(self):
        source, geometry, axial, pmm = _r08_local_fixture()
        coupled = {"member_id": "127", "status": WALL_COUPLED}
        r10 = {"member_id": "127", "physical_clear_lengths": {"per_member": {"127": coupled}}}

        output = project_column_r08_local_live(source, geometry, axial, pmm, r10_live=r10)

        self.assertGreater(output["observed_reduced_span_mm"], 0)
        self.assertEqual(output["span_basis"], WALL_COUPLED)
        self.assertEqual(output["execution_status"], "NOT_RUN")
        self.assertIsNone(output["candidate_span_mm"])
        self.assertIsNone(output["stiffness_and_euler"])
        self.assertFalse(output["combination_scenarios"])
        self.assertNotIn("magnified_selected_pmm", output)
        self.assertNotIn("spectral_envelope_pmm_scenario", output)
        self.assertIn(WALL_COUPLED_LENGTH_GATE, output["open_gates"])

    def test_r10_does_not_use_offsets_as_capacity_shear_span_for_wall_coupled_column(self):
        proof = {"member_id": "127", "status": WALL_COUPLED, "offset_length_m": 3.8}
        with patch("tbdy_next.engineering.column_r10_live._column_clear_length_m") as fallback:
            result = _column_capacity_shear_ve(
                uid="127", col_frame={"axes_global": [(0, 0, 1), (1, 0, 0), (0, 1, 0)]},
                scwb_joints=[], transverse_shear={"shear_stations": []},
                source={}, geometry={}, axial={}, physical_length=proof, use_engineer_selection=True,
            )
        fallback.assert_not_called()
        self.assertIsNone(result["clear_length_m"])
        self.assertEqual(result["clear_length_basis"], WALL_COUPLED)
        self.assertEqual(result["status"], "WALL_COUPLED_CAPACITY_SHEAR_REQUIRES_PHYSICAL_SPAN")
        self.assertEqual(result["axes"], {})
        self.assertNotIn("assigned_spectral", result)

    def test_no_translation_accepts_sparse_none_csys_and_rejects_corrupt_active_csys(self):
        from tbdy_next.engineering.column_clear_length import _FRAME_TRANSLATION, _no_translation
        from tbdy_next.engineering.live_column import LiveEvidenceError

        sparse_none = {"OffsetCSys": "None", **{k: "None" for k in _FRAME_TRANSLATION}}
        self.assertTrue(_no_translation(sparse_none, _FRAME_TRANSLATION))

        dropped = {"OffsetCSys": "Local", "XI": "0", "YI": "0", "ZI": "-0.3", "XJ": "0", "YJ": "0", "ZJ": "0"}
        self.assertFalse(_no_translation(dropped, _FRAME_TRANSLATION))

        corrupt = {"OffsetCSys": "Local", **{k: "None" for k in _FRAME_TRANSLATION}}
        with self.assertRaises(LiveEvidenceError):
            _no_translation(corrupt, _FRAME_TRANSLATION)

    def test_clockwise_floor_and_local3_beam_eccentricity(self):
        from tbdy_next.engineering.column_clear_length import (
            _FRAME_TRANSLATION, _floor_at_joint, _no_vertical_beam_translation,
        )
        points = {
            "P1": {"X": "0", "Y": "0", "Z": "0"}, "P2": {"X": "0", "Y": "4", "Z": "0"},
            "P3": {"X": "4", "Y": "4", "Z": "0"}, "P4": {"X": "4", "Y": "0", "Z": "0"},
        }
        polygons = [{"UniquePt1": "P1", "UniquePt2": "P2", "UniquePt3": "P3", "UniquePt4": "P4"}]
        self.assertEqual(_floor_at_joint(polygons, (2.0, 2.0, 0.0), points), ["P4", "P3", "P2", "P1"])
        collinear = {
            "P1": {"X": "0", "Y": "0", "Z": "0"}, "P2": {"X": "2", "Y": "0", "Z": "0"},
            "P3": {"X": "4", "Y": "0", "Z": "0"}, "P4": {"X": "6", "Y": "0", "Z": "0"},
        }
        with self.assertRaises(ValueError):
            _floor_at_joint(polygons, (2.0, 0.0, 0.0), collinear)
        axes = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))
        self.assertTrue(_no_vertical_beam_translation(
            {"OffsetCSys": "Local", "XI": "0", "XJ": "0", "YI": "0", "YJ": "0", "ZI": "-0.3", "ZJ": "0"},
            _FRAME_TRANSLATION, axes,
        ))
        self.assertFalse(_no_vertical_beam_translation(
            {"OffsetCSys": "Local", "XI": "0", "XJ": "0", "YI": "-0.3", "YJ": "0", "ZI": "0", "ZJ": "0"},
            _FRAME_TRANSLATION, axes,
        ))
        self.assertFalse(_no_vertical_beam_translation(
            {"OffsetCSys": "Global", "XI": "0", "XJ": "0", "YI": "0", "YJ": "0", "ZI": "-0.3", "ZJ": "0"},
            _FRAME_TRANSLATION, axes,
        ))

    def test_unresolved_column_preserves_verified_end_cuts(self):
        source, records, scope = fixture()
        insertion = records[FRAME_INSERTION]
        fields = [k for k in insertion["field_metadata"]["field_keys"] if k not in insertion["fields"]]
        insertion["fields"].extend(fields)
        for row in insertion["rows"]:
            row.update(dict.fromkeys(fields, "0"), OffsetCSys="Global")
        insertion["rows"][1]["ZI"] = ".1"
        row = project(source, scope)["per_member"]["C"]
        self.assertEqual(row["status"], "MODEL_CLEAR_LENGTH_UNRESOLVED")
        self.assertEqual(row["end_cuts"], {"I": ["C", 0.0, "C", 0.0], "J": ["C", 3.8, "C", 3.8]})

    def test_rigid_zone_trailing_mesh_element_omitted_and_in_span_required(self):
        from tbdy_next.engineering.column_pmm import _analysis_element_coverage, _mesh_cut_positions
        from tbdy_next.engineering.scwb_axial import _configured_end

        length = 5.15
        zs = [-length + i * (length / 6) for i in range(7)]
        coords = {f"J{i}": [0.0, 0.0, z] for i, z in enumerate(zs)}
        mesh = {
            "expected_analysis_element_ids": [f"258-{i + 1}" for i in range(6)],
            "analysis_element_end_joints": {f"258-{i + 1}": [f"J{i}", f"J{i + 1}"] for i in range(6)},
            "roster_bound": True,
            "reason": None,
        }
        ends = {"UniquePtI": "J0", "UniquePtJ": "J6"}
        cuts, active, reason = _mesh_cut_positions(mesh, ends, coords, length, 4.20)
        self.assertIsNone(reason)
        self.assertEqual(active, ["258-1", "258-2", "258-3", "258-4", "258-5"])
        grid = {
            "status": "REQUIRED_SUBSET_BOUND",
            "length_m": length,
            "offset_i_m": 0.0,
            "offset_j_m": 0.95,
            "active_analysis_element_ids": active,
            "cuts": [{"object_station_m": o, "analysis_element_id": e, "element_station_m": s} for o, e, s in cuts],
        }
        self.assertIsNone(_analysis_element_coverage([("258", 0.0, e, 0.0) for e in active], mesh, grid)["reason"])
        self.assertEqual(
            _analysis_element_coverage([("258", 0.0, e, 0.0) for e in active if e != "258-3"], mesh, grid)["reason"],
            "ANALYSIS_ELEMENT_FORCE_COVERAGE_UNRESOLVED",
        )
        cfg = {"analysis_mesh": {"members": {"258": mesh}}, "configured_output_cuts": {"258": grid}}
        self.assertEqual(
            _configured_end(cfg, {"frame_id": "258", "point_i": "J0", "point_j": "J6"}, "J")[0][2],
            "258-5",
        )
        self.assertEqual(
            _mesh_cut_positions(mesh, ends, coords, length, length * 5 / 6)[2],
            "J_OFFSET_REACHES_INTERIOR_ANALYSIS_JOINT",
        )

    def test_storey_critical_loads_excludes_unresolved_column_with_zero_euler_credit(self):
        from types import SimpleNamespace
        from tbdy_next.engineering.frame_storey_design import MECHANICAL, storey_critical_loads

        source = {"column_axial": {"pmm_section_source": {"table_reads": {MECHANICAL: {
            "status": "CAPTURED",
            "table_key": MECHANICAL,
            "field_metadata": {
                "status": "OK",
                "field_keys": ["Material", "E1"],
                "units_by_field": {"Material": "", "E1": "kN/m2"},
            },
            "fields": ["Material", "E1"],
            "rows": [{"Material": "C30", "E1": "32000000"}],
            "row_count": 1,
        }}}}}
        col = {
            "material_name": "C30",
            "dims": SimpleNamespace(bending_depth_m2_mm=500.0, bending_depth_m3_mm=500.0),
            "axes_global": [(0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
        }
        storey = {"C1": col, "C2": dict(col)}
        physical = {
            "C1": {"member_id": "C1", "status": FACE_BASIS, "physical_length_m": 3.8},
            "C2": {"member_id": "C2", "status": "MODEL_CLEAR_LENGTH_UNRESOLVED"},
        }
        ratios = {"C1": {ax: {
            "I": {"basis": "FRAME_SECTION_REFERENCE", "alpha_web": 1.0},
            "J": {"basis": "FRAME_SECTION_REFERENCE", "alpha_web": 1.0},
        } for ax in ("M2", "M3")}}

        nk = storey_critical_loads(source, storey, physical, ratios, allow_wall_hinge=False)
        expected = storey_critical_loads(source, {"C1": storey["C1"]}, {"C1": physical["C1"]}, ratios, allow_wall_hinge=False)
        self.assertEqual(nk, expected)
        self.assertGreater(nk["X"], 0.0)
        self.assertGreater(nk["Y"], 0.0)
