"""S2 consumer binding tests (AUD-06 / AUD-07 / AUD-08): leaf loader and fail-closed consumers."""
import base64
from hashlib import sha256
import inspect
import unittest
from unittest.mock import patch

from test_serviceability_checks import BEAM_BENCHMARK, beam_source, slab_source, table as sls_table
from test_vs15_column_pmm import inputs as pmm_inputs
from tbdy_next.column_engine.column_pmm import build_column_pmm
from tbdy_next.column_engine.column_pmm_quality import build_column_pmm_quality
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.raft_punching import raft_punching
from tbdy_next.engineering.serviceability_checks import (
    evaluate_beam_serviceability,
    evaluate_slab_serviceability,
)
from tbdy_next.engineering.slab_thickness import slab_thickness
from tbdy_next.verification.rule_cards import (
    RuleCardError,
    require_rule_card,
    rule_card_binding,
)


def _slab_table(rows, units=None):
    fields = list(rows[0])
    return {"status": "CAPTURED", "fields": fields, "rows": rows, "row_count": len(rows),
            "field_metadata": {"status": "OK", "field_keys": fields, "units_by_field": units or {}}}


def _one_way_slab_inputs(thickness="0.12"):
    coords = {"A": (0, 0), "B": (8.5, 0), "C": (8.5, 3.5), "D": (0, 3.5)}
    beams = list(zip("wxyz", ("A B", "B C", "C D", "D A")))
    sections = {
        "CONTROLS": ["UNITS KN M C"],
        "STORIES - IN SEQUENCE FROM TOP": ["STORY Level HEIGHT 3", "STORY Base ELEV 0"],
        "FRAME SECTIONS": ['FRAMESECTION R SHAPE "Concrete Rectangular" D 0.6 B 0.5'],
        "POINT COORDINATES": [f"POINT {k} {x} {y}" for k, (x, y) in coords.items()],
        "LINE CONNECTIVITIES": [f"LINE {k} BEAM {pts} 0" for k, pts in beams],
        "LINE ASSIGNS": [f"LINEASSIGN {k} Level SECTION R CARDINALPT 8" for k, _ in beams],
        "AREA CONNECTIVITIES": ["AREA P FLOOR 4 A B C D 0 0 0 0"],
        "AREA ASSIGNS": ["AREAASSIGN P Level SECTION Plate CARDINALPOINT TOP"],
        "SLAB PROPERTIES": [f"SHELLPROP Plate PROPTYPE Slab SLABTHICKNESS {thickness}"],
        "SHELL OBJECT LOADS": ["AREALOAD P Level TYPE UNIFF DIR GRAV LC Service FVAL 3.0"],
        "POINT OBJECT LOADS": [],
        "END OF MODEL FILE": [],
    }
    raw = "\n".join(f"$ {name}\n" + "\n".join(rows) for name, rows in sections.items()).encode()
    frames = [dict(UniqueName=str(500 + i), Label=k, Story="Level", Type="Beam", AnalysisSect="R", AxisAngle="0")
              for i, (k, _) in enumerate(beams)]
    source = {
        "analysis_archive": {"model_export_base64": base64.b64encode(raw).decode(),
                             "observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64},
        "vs06_b1_geometry_source": {"table_reads": {"Area Assignments - Section Properties": _slab_table(
            [dict(UniqueName="71", Label="P", Story="Level", PropType="Slab", SectProp="Plate")])}},
        "geometry_capture": {"tables": {
            "RECTANGULAR_SECTIONS": _slab_table([dict(Name="R", DesignType="Beam", t2="0.5")], {"t2": "m"}),
            "FRAME_ASSIGNMENTS": _slab_table(frames, {"AxisAngle": "deg"}),
        }},
        "column_axial": {"r10_source": {"table_reads": {"Slab Property Definitions": _slab_table(
            [dict(Name="Plate", PropType="Slab", ModelType="Shell-Thin", Thickness=thickness)], {"Thickness": "m"})}}},
    }
    order = {"observed_edb_sha256": "a" * 64, "source_data_sha256": "b" * 64,
             "model_export_sha256": sha256(raw).hexdigest()}
    return source, order


class RuleCardLoaderTests(unittest.TestCase):
    def test_s2_rule_cards_load_with_provenance(self):
        for rule_id in (
            "TS500_7_1_K1",
            "TS500_11_2_2_ONE_WAY_THICKNESS",
            "TS500_13_3_CRACK_AND_SLS",
        ):
            binding = require_rule_card(rule_id)
            self.assertEqual(binding["rule_card_id"], rule_id)
            self.assertEqual(binding["normative_status"], "MIXED")
            self.assertEqual(binding["clause_excerpt_ref"], "docs/supervisor/S2_NORMATIVE_SOURCES_20261221.md")
            self.assertTrue(binding["standard_ref"])

    def test_missing_or_malformed_card_fails_closed(self):
        with self.assertRaisesRegex(RuleCardError, "RULE_CARD_MISSING_OR_UNQUALIFIED:NO_SUCH"):
            require_rule_card("NO_SUCH", cards={})
        for bad in (
            {"rule_id": "X", "standard_ref": "", "decision": "ok"},
            {"rule_id": "X", "standard_ref": "TS500", "decision": "   "},
        ):
            with self.assertRaisesRegex(RuleCardError, "RULE_CARD_MISSING_OR_UNQUALIFIED:X"):
                require_rule_card("X", cards={"X": bad})
        binding, err = rule_card_binding("NO_SUCH", cards={})
        self.assertIsNone(binding)
        self.assertEqual(err, "RULE_CARD_MISSING_OR_UNQUALIFIED:NO_SUCH")


class SlabThicknessBindingTests(unittest.TestCase):
    def test_one_way_row_carries_rule_card_metadata(self):
        out = slab_thickness(*_one_way_slab_inputs())
        row, = out["rows"]
        self.assertEqual(row["status"], "Meets minimum")
        self.assertEqual(row["rule_card_id"], "TS500_11_2_2_ONE_WAY_THICKNESS")
        self.assertEqual(row["normative_status"], "MIXED")
        self.assertEqual(row["clause_excerpt_ref"], "docs/supervisor/S2_NORMATIVE_SOURCES_20261221.md")

    def test_missing_rule_card_holds_one_way_row(self):
        with patch("tbdy_next.verification.rule_cards.load_rule_cards", return_value={}):
            out = slab_thickness(*_one_way_slab_inputs())
        self.assertEqual(out["expected"], 1)
        self.assertEqual(out["evaluated"], 0)
        row, = out["rows"]
        self.assertEqual(row["status"], "Missing input")
        self.assertNotIn("required_mm", row)
        self.assertIn("RULE_CARD_MISSING_OR_UNQUALIFIED:TS500_11_2_2_ONE_WAY_THICKNESS", row["reason"])


class ServiceabilityBindingTests(unittest.TestCase):
    def _beam_source_with_steel(self):
        src = beam_source(with_packet=True)
        src["geometry_capture"]["tables"]["BEAM_CONNECTIVITY"] = sls_table([
            dict(UniqueName="349", Label="B53", Story="Level", Length="7.2"),
            dict(UniqueName="900", Label="ST1", Story="Level", Length="4.0"),
        ])
        src["vs06_b1_geometry_source"] = {"table_reads": {
            "Frame Assignments - Section Properties": sls_table([
                dict(UniqueName="900", SectProp="HE160A", Shape="Steel I/Wide Flange"),
            ])
        }}
        return src

    def test_slab_sls_positive_and_fail_closed(self):
        ok = evaluate_slab_serviceability(slab_source(with_packet=True))
        self.assertEqual(ok["rule_card"]["rule_card_id"], "TS500_13_3_CRACK_AND_SLS")
        row = next(r for r in ok["rows"] if r["uid"] == "71")
        self.assertEqual(row["status"], "Within limit")
        self.assertEqual(row["rule_card_id"], "TS500_13_3_CRACK_AND_SLS")
        self.assertEqual(row["normative_status"], "MIXED")

        with patch("tbdy_next.verification.rule_cards.load_rule_cards", return_value={}):
            held = evaluate_slab_serviceability(slab_source(with_packet=True))
        self.assertEqual(held["expected"], 2)
        self.assertEqual(held["evaluated"], 0)
        self.assertIsNone(held["rule_card"])
        self.assertIn("RULE_CARD_MISSING_OR_UNQUALIFIED:TS500_13_3_CRACK_AND_SLS", held["rule_card_error"])
        row = next(r for r in held["rows"] if r["uid"] == "71")
        self.assertEqual(row["status"], "Missing input")
        self.assertEqual(row["normative_status"], "UNRESOLVED")
        self.assertIsNone(row["rule_card_id"])
        self.assertIn("RULE_CARD_MISSING_OR_UNQUALIFIED:TS500_13_3_CRACK_AND_SLS", row["reason"])

    def test_beam_sls_positive_and_fail_closed_preserves_steel_scope(self):
        ok = evaluate_beam_serviceability(self._beam_source_with_steel())
        self.assertEqual(ok["rule_card"]["rule_card_id"], "TS500_13_3_CRACK_AND_SLS")
        rc = next(r for r in ok["rows"] if r["uid"] == "349")
        steel = next(r for r in ok["rows"] if r["uid"] == "900")
        self.assertEqual(rc["status"], "Within limit")
        self.assertEqual(rc["rule_card_id"], "TS500_13_3_CRACK_AND_SLS")
        self.assertEqual(steel["status"], "Outside scope")

        with patch("tbdy_next.verification.rule_cards.load_rule_cards", return_value={}):
            held = evaluate_beam_serviceability(self._beam_source_with_steel())
        self.assertEqual(held["expected"], 2)
        self.assertEqual(held["evaluated"], 0)
        self.assertIsNone(held["rule_card"])
        rc = next(r for r in held["rows"] if r["uid"] == "349")
        steel = next(r for r in held["rows"] if r["uid"] == "900")
        self.assertEqual(rc["status"], "Missing input")
        self.assertEqual(rc["normative_status"], "UNRESOLVED")
        self.assertIn("RULE_CARD_MISSING_OR_UNQUALIFIED:TS500_13_3_CRACK_AND_SLS", rc["reason"])
        self.assertEqual(steel["status"], "Outside scope")


class K1ConsumersBindingTests(unittest.TestCase):
    def test_column_pmm_quality_binds_k1_and_fails_closed(self):
        _, chain, _, stability, cages = pmm_inputs()
        pmm = build_column_pmm(chain, cages, stability)
        out = build_column_pmm_quality(chain, cages, pmm)
        self.assertEqual(out["normative_rule_cards"]["k1"]["rule_card_id"], "TS500_7_1_K1")
        self.assertEqual(out["normative_rule_cards"]["k1"]["normative_status"], "MIXED")
        self.assertEqual(out["status_counts"], {"NUMERICAL_COMPARISON_MATCH": 6})
        with patch("tbdy_next.verification.rule_cards.load_rule_cards", return_value={}):
            with self.assertRaisesRegex(RuleCardError, "RULE_CARD_MISSING_OR_UNQUALIFIED:TS500_7_1_K1"):
                build_column_pmm_quality(chain, cages, pmm)

    def test_raft_punching_fails_closed_without_k1_card(self):
        with patch("tbdy_next.verification.rule_cards.load_rule_cards", return_value={}):
            with self.assertRaisesRegex(RuleCardError, "RULE_CARD_MISSING_OR_UNQUALIFIED:TS500_7_1_K1"):
                raft_punching({}, {}, "")


class G2FingerprintUnaffectedTests(unittest.TestCase):
    def test_bound_modules_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "verification/rule_cards.py",
            "engineering/slab_thickness.py",
            "engineering/serviceability_checks.py",
            "column_engine/column_pmm_quality.py",
            "engineering/raft_punching.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
