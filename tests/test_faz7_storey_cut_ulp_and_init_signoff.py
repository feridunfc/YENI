"""Faz 7 tests: storey_compression 4/5/6-decimal half-ULP parity, sign-off draft & init-signoff CLI."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tbdy_next import cli
from tbdy_next.engineering.frame_storey_design import storey_compression
from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    SIGNOFF_SCHEMA,
    build_engineer_signoff_draft,
    evaluate_release_gate,
)


def _summary(*, with_provenance: bool = True, review_items: int = 4) -> dict:
    doc = {
        "run_id": "RUN-cccccccccccccccccccccccccccccccc" if with_provenance else "",
        "model": "TEST.EDB",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "provenance": (
            {"input_sha256": "a" * 64, "results_sha256": "b" * 64}
            if with_provenance
            else {}
        ),
        "preflight_model_audit": {
            "profile_id": "ETEX_TBDY2018_TWO_STAGE_V2",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [{"check_id": "ANALYSIS_GENERATION", "status": "PASS"}],
        },
        "global_behavior": {
            "spectral_demand_policy": {
                "status": "CONSERVATIVE_BOUND_REVIEW_REQUIRED" if review_items > 0 else "ALL_EVALUATED_SPECTRAL_BOUNDS_WITHIN_CAPACITY",
                "total_bound_review_items": review_items,
            }
        },
    }
    return doc


def _storey_source(*, raw_length: str, obj_j_force: float, end_j_m: float):
    from tbdy_next.column_engine.source_bank import FIELDS

    rows = [
        ("C1", 0.0, "C1", 0.0, "G1", "Single Value", 0.0, -100.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        ("C1", obj_j_force, "C1", obj_j_force, "G1", "Single Value", 0.0, -90.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    ]
    rowset = {"pRetVal": 0, "NumberResults": len(rows)}
    for idx, field in enumerate(FIELDS):
        rowset[field] = [r[idx] for r in rows]
    source = {
        "column_axial": {"force_source": {"rowsets": {"C1": rowset}}},
        "geometry_capture": {
            "tables": {
                "COLUMN_CONNECTIVITY": {
                    "rows": [{"UniqueName": "C1", "Length": raw_length}],
                }
            }
        },
    }
    physical = {"C1": {"end_cuts": {"I": ["C1", 0.0, "C1", 0.0], "J": ["C1", end_j_m, "C1", end_j_m]}}}
    groups = {"gravity": ["G1"], "ductile": []}
    return source, physical, groups


class TestFaz7StoreyCutUlpAndInitSignoff(unittest.TestCase):
    def test_storey_compression_4dec_display_ulp_and_fail_closed_boundaries(self):
        # 1. Exact 4-decimal ETABS display rounding (diff = 3.465e-5 m <= 5e-5 m) -> PASS
        src_ok, phys_ok, grp = _storey_source(raw_length="1.7195", obj_j_force=1.7194653516897451, end_j_m=1.7195)
        out = storey_compression(src_ok, phys_ok, grp)
        self.assertEqual(out["G1"], 100.0)

        # 2. Real shift > half-ULP (diff = 4.65e-4 m > 5e-5 m) -> REJECT
        src_bad, phys_bad, grp = _storey_source(raw_length="1.7195", obj_j_force=1.7194653516897451, end_j_m=1.7190)
        with self.assertRaisesRegex(ValueError, "unique physical end cut"):
            storey_compression(src_bad, phys_bad, grp)

        # 3. 2-decimal display rounding -> half-ULP is 0.0 -> REJECT
        src_2dec, phys_2dec, grp = _storey_source(raw_length="1.72", obj_j_force=1.7194653516897451, end_j_m=1.72)
        with self.assertRaisesRegex(ValueError, "unique physical end cut"):
            storey_compression(src_2dec, phys_2dec, grp)

    def test_build_engineer_signoff_draft_fail_closed_and_provenance_required(self):
        with self.assertRaisesRegex(ValueError, "SEALED_PROVENANCE_REQUIRED"):
            build_engineer_signoff_draft(_summary(with_provenance=False))

        summ = _summary(with_provenance=True, review_items=4)
        draft = build_engineer_signoff_draft(summ)
        self.assertEqual(draft["schema"], SIGNOFF_SCHEMA)
        self.assertEqual(draft["run_id"], summ["run_id"])
        self.assertEqual(draft["input_sha256"], "a" * 64)
        self.assertEqual(draft["results_sha256"], "b" * 64)
        self.assertEqual(draft["profile_id"], "ETEX_TBDY2018_TWO_STAGE_V2")
        self.assertIs(draft["approved_model_profile"], False)
        self.assertIs(draft["load_case_roles_approved"], False)
        self.assertIs(draft["spectral_demand_policy_accepted"], False)
        self.assertEqual(draft["release_gate_snapshot"]["spectral_bound_review_items"], 4)

        eval_res = evaluate_release_gate(summ, signoff=draft)
        self.assertEqual(eval_res["decision"], DECISION_NOT_READY)
        self.assertIs(eval_res["signoff"]["valid"], False)
        self.assertIn("SPECTRAL_DEMAND_POLICY_REJECTED", eval_res["signoff"]["reasons"])

    def test_cli_init_signoff_roundtrip(self):
        with TemporaryDirectory() as tmp:
            t = Path(tmp)
            summ_path = t / "summary.json"
            draft_path = t / "signoff_draft.json"
            summ_path.write_text(json.dumps(_summary(with_provenance=True, review_items=4)), encoding="utf-8")

            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                rc1 = cli.main(["init-signoff", "--summary-json", str(summ_path), "--out-signoff", str(draft_path)])
            self.assertEqual(rc1, 0)
            self.assertTrue(draft_path.exists())
            draft = json.loads(draft_path.read_text(encoding="utf-8"))
            self.assertEqual(draft["schema"], SIGNOFF_SCHEMA)

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli.main(["evaluate-release-gate", "--summary-json", str(summ_path), "--signoff", str(draft_path)])
            self.assertEqual(rc2, 3)
            out2 = json.loads(buf2.getvalue())
            self.assertEqual(out2["decision"], DECISION_NOT_READY)
            self.assertIs(out2["signoff"]["valid"], False)


if __name__ == "__main__":
    unittest.main()
