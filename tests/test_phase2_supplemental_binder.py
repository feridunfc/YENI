"""End-to-end tests for Phase 2 supplemental SLS/shell binder and production owners."""
from __future__ import annotations

import copy
import unittest

from tbdy_next.engineering.phase2_supplemental_binder import (
    SCHEMA,
    bind_phase2_sls_shell_inputs,
)
from tbdy_next.engineering.serviceability_checks import (
    evaluate_beam_serviceability,
    evaluate_slab_serviceability,
)
from tbdy_next.engineering.slab_flexure import evaluate_slab_flexure
from tbdy_next.engineering.supplemental_sources import normalize_supplemental_inputs
from tbdy_next.etabs_source_gateway_windows import SourceError, seal, verify


def _make_parent_payload():
    return {
        "vs06_b1_geometry_source": {
            "table_reads": {
                "Point Object Connectivity": {
                    "status": "CAPTURED",
                    "row_count": 6,
                    "rows": [
                        {"UniqueName": "1", "X": "0.0", "Y": "0.0", "Z": "4.5"},
                        {"UniqueName": "2", "X": "4.0", "Y": "0.0", "Z": "4.5"},
                        {"UniqueName": "3", "X": "4.0", "Y": "5.0", "Z": "4.5"},
                        {"UniqueName": "4", "X": "0.0", "Y": "5.0", "Z": "4.5"},
                        {"UniqueName": "10", "X": "0.0", "Y": "0.0", "Z": "4.5"},
                        {"UniqueName": "11", "X": "6.0", "Y": "0.0", "Z": "4.5"},
                    ],
                },
                "Area Assignments - Section Properties": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "33", "Story": "+4.50", "Label": "F1", "PropType": "Slab", "SectProp": "Slab_d=15"},
                        {"UniqueName": "99", "Story": "Base", "Label": "M1", "PropType": "Slab", "SectProp": "Foundation_60cm"},
                    ],
                },
            }
        },
        "geometry_capture": {
            "tables": {
                "BEAM_CONNECTIVITY": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "10", "Story": "+4.50", "BeamBay": "B1", "UniquePtI": "10", "UniquePtJ": "11"},
                        {"UniqueName": "415", "Story": "+4.50", "BeamBay": "B2", "UniquePtI": "10", "UniquePtJ": "11"},
                    ],
                },
                "FRAME_ASSIGNMENTS": {
                    "status": "CAPTURED",
                    "row_count": 2,
                    "rows": [
                        {"UniqueName": "10", "AnalysisSect": "B30x60"},
                        {"UniqueName": "415", "AnalysisSect": "B30x60"},
                    ],
                },
                "RECTANGULAR_SECTIONS": {
                    "status": "CAPTURED",
                    "row_count": 1,
                    "rows": [{"Name": "B30x60", "t2": "0.3", "t3": "0.6"}],
                },
            }
        },
    }


def _make_beam_capture(parent_sha: str, model_sha: str):
    return seal(
        {
            "schema": "tbdy.next.phase2-beam-sls-forces.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "force_source": {
                "errors": {"415": "BankError: FORCE_STATION_NEGATIVE_OR_FULL_KEY_DUPLICATE"},
                "rowsets": {
                    "10": {
                        "NumberResults": 4,
                        "LoadCase": ["LC_DL", "LC_SDL", "LC_LL", "Grav_Service"],
                        "ObjSta": [3.0, 3.0, 3.0, 3.0],
                        "M3": [40.0, 15.0, 20.0, 75.0],
                    }
                },
            },
        }
    )


def _make_shell_capture(parent_sha: str, model_sha: str):
    slab_props = {
        "status": "CAPTURED",
        "row_count": 2,
        "rows": [
            {"Name": "Slab_d=15", "PropType": "Slab", "Thickness": "0.15", "Material": "C35/45"},
            {"Name": "Foundation_60cm", "PropType": "Mat", "Thickness": "0.6", "Material": "Mat"},
        ],
    }
    shell_rows = []
    for case, m11, m22, m12 in (
        ("Grav_Ult", -14.0, -10.0, 2.0),
        ("Grav_Service", -9.5, -7.0, 1.2),
        ("LC_DL", -5.0, -3.5, 0.5),
        ("LC_SDL", -2.0, -1.5, 0.2),
        ("LC_LL", -2.5, -2.0, 0.5),
    ):
        for uid in ("33", "99"):
            shell_rows.append(
                {
                    "UniqueName": uid,
                    "ShellElm": f"{uid}-1",
                    "Joint": "1",
                    "OutputCase": case,
                    "M11": str(m11),
                    "M22": str(m22),
                    "M12": str(m12),
                }
            )
    return seal(
        {
            "schema": "tbdy.next.phase2-shell-diaphragm-raft.v1",
            "parent_input_sha256": parent_sha,
            "model_sha256": model_sha,
            "tables": {
                "table_reads": {
                    "Slab Property Definitions": slab_props,
                    "Floor Object Connectivity": {
                        "status": "CAPTURED",
                        "row_count": 2,
                        "rows": [
                            {"UniqueName": "33", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"},
                            {"UniqueName": "99", "UniquePt1": "1", "UniquePt2": "2", "UniquePt3": "3", "UniquePt4": "4"},
                        ],
                    },
                    "Element Forces - Area Shells": {
                        "status": "CAPTURED",
                        "row_count": len(shell_rows),
                        "rows": shell_rows,
                    },
                }
            },
        }
    )


class Phase2SupplementalBinderTests(unittest.TestCase):
    def setUp(self):
        self.parent_sha = "a" * 64
        self.model_sha = "b" * 64
        self.parent_payload = _make_parent_payload()
        self.beam_capture = _make_beam_capture(self.parent_sha, self.model_sha)
        self.shell_capture = _make_shell_capture(self.parent_sha, self.model_sha)

    def test_binds_slabs_and_beams_into_existing_production_owners(self):
        packet = bind_phase2_sls_shell_inputs(
            self.parent_payload,
            self.parent_sha,
            self.beam_capture,
            self.shell_capture,
        )
        self.assertEqual(packet["schema"], SCHEMA)
        verify(packet)

        normalized = normalize_supplemental_inputs(
            {"phase2_sls_shell_inputs": packet},
            input_sha=self.parent_sha,
            source=self.parent_payload,
        )
        self.assertIn("sls-shell-source", normalized)

        source = {
            **self.parent_payload,
            "column_axial": {
                "r10_source": {
                    "table_reads": {
                        "Slab Property Definitions": packet["slab_property_definitions"],
                    }
                }
            },
            "slab_flexure_inputs": packet["slab_flexure_inputs"],
            "slab_serviceability_inputs": packet["slab_serviceability_inputs"],
            "beam_serviceability_inputs": packet["beam_serviceability_inputs"],
        }

        flex = evaluate_slab_flexure(source)
        self.assertEqual(flex["expected"], 1)
        self.assertEqual(flex["evaluated"], 1)

        slab_sls = evaluate_slab_serviceability(source)
        self.assertEqual(slab_sls["expected"], 1)
        self.assertEqual(slab_sls["evaluated_deflection"], 1)
        self.assertEqual(slab_sls["evaluated_crack"], 1)

        beam_sls = evaluate_beam_serviceability(source)
        self.assertEqual(beam_sls["expected"], 2)
        self.assertEqual(beam_sls["evaluated_deflection"], 1)
        self.assertEqual(beam_sls["evaluated_crack"], 1)
        row_415 = next(r for r in beam_sls["rows"] if r["uid"] == "415")
        self.assertEqual(row_415["status"], "Missing input")

    def test_rejects_mismatched_parent_or_model_sha(self):
        bad_parent = _make_beam_capture("c" * 64, self.model_sha)
        with self.assertRaises(SourceError) as ctx:
            bind_phase2_sls_shell_inputs(
                self.parent_payload, self.parent_sha, bad_parent, self.shell_capture
            )
        self.assertIn("SUPPLEMENTAL_PARENT_SHA256_MISMATCH", str(ctx.exception))

        bad_model = _make_shell_capture(self.parent_sha, "d" * 64)
        with self.assertRaises(SourceError) as ctx2:
            bind_phase2_sls_shell_inputs(
                self.parent_payload, self.parent_sha, self.beam_capture, bad_model
            )
        self.assertIn("SUPPLEMENTAL_MODEL_SHA256_MISMATCH", str(ctx2.exception))

        packet = bind_phase2_sls_shell_inputs(
            self.parent_payload, self.parent_sha, self.beam_capture, self.shell_capture
        )
        tampered = copy.deepcopy(packet)
        tampered["summary"]["beam_serviceability_beam_count"] = 999
        with self.assertRaises(SourceError):
            verify(tampered)


if __name__ == "__main__":
    unittest.main()
