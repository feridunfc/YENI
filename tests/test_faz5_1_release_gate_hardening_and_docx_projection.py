"""Focused tests for Faz 5.1: fail-closed release_gate hardening (V27/UNRESOLVED/SLS) and S8 DOCX V27-V31/G1-G7 tables."""
from __future__ import annotations

import hashlib
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    DECISION_READY_FOR_SIGNOFF,
    evaluate_release_gate,
)
from tbdy_next.reporting_docx import render_docx_projection
from tests.test_faz3_4_release_gate_and_signoff import _all_clear_summary


class Faz51ReleaseGateHardeningAndDocxTests(unittest.TestCase):
    def test_slab_flexure_exceedance_fails_g7_even_without_sls_exceedance(self) -> None:
        s = _all_clear_summary()
        s["slabs_and_supports"]["slab_flexure"] = {
            "evaluated": 130,
            "expected": 130,
            "satisfied_count": 126,
            "exceedance_count": 4,
        }
        res = evaluate_release_gate(s)
        self.assertEqual(res["decision"], DECISION_NOT_READY)
        self.assertIn("G7_WALLS_SLABS_AND_SUPPORTS", res["failed_gates"])
        g7 = next(g for g in res["gates"] if g["id"] == "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertIn("SLAB_FLEXURE_EXCEEDANCES:4", g7["reasons"])
        self.assertEqual(g7["details"]["slab_flex_exc"], 4)

    def test_unresolved_slab_status_holds_g7(self) -> None:
        s = _all_clear_summary()
        s["slabs_and_supports"]["slab_thickness_status"] = (
            "0 calculated / 1071 slab objects. 1071 with unresolved geometry or loading."
        )
        res = evaluate_release_gate(s)
        self.assertEqual(res["decision"], DECISION_NOT_READY)
        self.assertIn("G7_WALLS_SLABS_AND_SUPPORTS", res["held_gates"])
        g7 = next(g for g in res["gates"] if g["id"] == "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertTrue(any(r.startswith("SLAB_STATUS_INCOMPLETE:") for r in g7["reasons"]))

    def test_expected_nonzero_with_zero_evaluated_sls_holds_g6_and_g7(self) -> None:
        s = _all_clear_summary()
        s["beams"]["serviceability"] = {
            "expected": 307,
            "evaluated_deflection": 0,
            "deflection_exceedances": 0,
            "crack_exceedances": 0,
        }
        s["slabs_and_supports"]["slab_serviceability"] = {
            "expected": 1026,
            "evaluated_deflection": 0,
            "deflection_exceedances": 0,
            "crack_exceedances": 0,
        }
        res = evaluate_release_gate(s)
        self.assertEqual(res["decision"], DECISION_NOT_READY)
        g6 = next(g for g in res["gates"] if g["id"] == "G6_BEAMS_ULS_AND_SLS")
        g7 = next(g for g in res["gates"] if g["id"] == "G7_WALLS_SLABS_AND_SUPPORTS")
        self.assertIn("BEAM_SLS_NOT_EVALUATED", g6["reasons"])
        self.assertIn("SLAB_SLS_NOT_EVALUATED", g7["reasons"])

        # Synthetic minimal summary without 'expected' stays READY_FOR_SIGNOFF
        clean = _all_clear_summary()
        self.assertEqual(evaluate_release_gate(clean)["decision"], DECISION_READY_FOR_SIGNOFF)

    def test_docx_projection_appends_sls_and_release_gate_tables_preserving_template(self) -> None:
        import docx

        s = deepcopy(_all_clear_summary())
        s["slabs_and_supports"]["slab_flexure"] = {
            "evaluated": 130,
            "expected": 130,
            "satisfied_count": 126,
            "exceedance_count": 4,
        }
        s["slabs_and_supports"]["slab_serviceability"] = {
            "expected": 130,
            "evaluated_deflection": 130,
            "deflection_within_limit": 104,
            "deflection_exceedances": 26,
            "evaluated_crack": 130,
            "crack_within_limit": 80,
            "crack_exceedances": 50,
            "excluded_wall_with_slab_section_count": 1,
            "fe_singularity_suspected_exceedances": 25,
            "ts500_min_rho_violated_exceedances": 0,
        }
        s["beams"]["serviceability"] = {
            "expected": 39,
            "evaluated_deflection": 39,
            "deflection_within_limit": 38,
            "deflection_exceedances": 1,
            "evaluated_crack": 39,
            "crack_within_limit": 39,
            "crack_exceedances": 0,
        }

        with TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            tpl = tdir / "tpl.docx"
            out = tdir / "out.docx"
            doc = docx.Document()
            doc.add_paragraph("Test rapor")
            doc.save(str(tpl))
            tpl_sha_before = hashlib.sha256(tpl.read_bytes()).hexdigest()

            rep = render_docx_projection(s, tpl, out)
            tpl_sha_after = hashlib.sha256(tpl.read_bytes()).hexdigest()
            self.assertEqual(tpl_sha_before, tpl_sha_after)
            self.assertIn("slabs_and_sls_summary", rep["tables_populated"])
            self.assertIn("release_gate_summary", rep["tables_populated"])

            rendered = docx.Document(str(out))
            all_text = "\n".join(
                cell.text for tbl in rendered.tables for row in tbl.rows for cell in row.cells
            )
            self.assertIn("V27 Döşeme Eğilme", all_text)
            self.assertIn("25 FE tekillik", all_text)
            self.assertIn("SLAB_FLEXURE_EXCEEDANCES:4", all_text)
            self.assertIn("G7_WALLS_SLABS_AND_SUPPORTS", all_text)
            self.assertIn("NOT_READY", all_text)


if __name__ == "__main__":
    unittest.main()
