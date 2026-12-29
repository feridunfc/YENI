"""Independent audit fail-closed gates: area modifiers, occupancy, sealed basis, Stage-4 binding."""
from __future__ import annotations

from copy import deepcopy
import unittest

from tbdy_next.canonical import digest
from tbdy_next.engineering.model_audit_gate import (
    audit_tbdy_model_by_coefficients,
    resolve_table_4_3_occupancy,
)
from tbdy_next.engineering.project_basis import (
    SCHEMA,
    validate_and_seal_project_basis,
    verify_project_basis_record,
)
from tbdy_next.engineering.release_gate import (
    audit_stage4_evidence_pack,
    evaluate_stage4_signoff_readiness,
)
from tbdy_next.preflight_capture import (
    _read_table_with_status,
    build_preflight_snapshot_from_tables,
)
from tbdy_next.project_runner import merge_project_parameters
from tests.test_faz10c_coefficient_audit_and_wall_oracle import _office_generic_snapshot
from tests.test_faz11_blood_panel_capture_and_runner import _base_table_kwargs
from tests.test_faz17_stage4_signoff_and_oracle_gate import _clean_summary, _signoff_payload
from tbdy_next.engineering.release_gate import sign_engineer_signoff


def _check(res: dict, check_id: str) -> dict:
    return next(c for c in res["checks"] if c["id"] == check_id)


class _FakeDisplayDb:
    def __init__(self, tables: dict[str, tuple[list[str], list[dict]]] | None = None, *, fail_keys: set[str] | None = None):
        self._tables = tables or {}
        self._fail_keys = fail_keys or set()

    def GetTableForDisplayArray(self, key, *_args):
        if key in self._fail_keys:
            raise RuntimeError(f"forced read failure:{key}")
        if key not in self._tables:
            return ("", 0, [], 0, [], 0, 1)
        fields, rows = self._tables[key]
        flat = [str(r.get(f, "")) for r in rows for f in fields]
        return (key, 1, fields, len(rows), flat, 0, 0)


class IndependentAuditFailClosedTests(unittest.TestCase):
    def test_unread_area_modifier_table_holds_and_empty_table_is_distinct(self) -> None:
        empty = _read_table_with_status(
            _FakeDisplayDb({
                "Area Assignments - Property Modifiers": (
                    ["UniqueName", "F11Mod", "F22Mod", "F12Mod", "M11Mod", "M22Mod", "M12Mod"],
                    [],
                ),
            }),
            "Area Assignments - Property Modifiers",
        )
        self.assertEqual(empty["status"], "EMPTY_TABLE")
        self.assertEqual(empty["rows"], [])

        failed = _read_table_with_status(
            _FakeDisplayDb(fail_keys={"Area Assignments - Property Modifiers"}),
            "Area Assignments - Property Modifiers",
        )
        self.assertEqual(failed["status"], "CAPTURE_ERROR")
        self.assertEqual(failed["rows"], [])

        missing = _read_table_with_status(_FakeDisplayDb(), "Area Assignments - Property Modifiers")
        self.assertEqual(missing["status"], "CAPTURE_ERROR")

        from tbdy_next.preflight_capture import _read_area_modifier_override_table

        class _CatalogDb(_FakeDisplayDb):
            def GetAvailableTables(self):
                return (2, ("Area Assignments - Section Properties", "Story Definitions"), 0)

        absent = _read_area_modifier_override_table(_CatalogDb())
        self.assertEqual(absent["status"], "EMPTY_TABLE")
        self.assertTrue(absent["absent_from_catalog"])

        snap_empty = build_preflight_snapshot_from_tables(
            **_base_table_kwargs(),
            area_modifier_override_table_status="EMPTY_TABLE",
        )
        self.assertEqual(snap_empty["preflight_inputs"]["area_assignment_modifier_overrides"], [])
        self.assertEqual(snap_empty["preflight_inputs"]["area_assignment_modifier_table_status"], "EMPTY_TABLE")
        res_empty = audit_tbdy_model_by_coefficients(snap_empty, sds=1.0, occupancy_class="office")
        self.assertEqual(_check(res_empty, "cracked_section_modifiers")["status"], "PASS")

        snap_unread = build_preflight_snapshot_from_tables(
            **_base_table_kwargs(),
            area_modifier_override_table_status="CAPTURE_ERROR",
        )
        self.assertTrue(snap_unread["preflight_inputs"]["area_assignment_modifier_table_unread"])
        self.assertNotIn("area_assignment_modifier_overrides", snap_unread["preflight_inputs"])
        res_unread = audit_tbdy_model_by_coefficients(snap_unread, sds=1.0, occupancy_class="office")
        mc_unread = _check(res_unread, "cracked_section_modifiers")
        self.assertEqual(mc_unread["status"], "HOLD")
        self.assertIn("AREA_ASSIGNMENT_MODIFIER_TABLE_UNREAD", mc_unread["reasons"])
        self.assertEqual(res_unread["gate_decision"], "HOLD_MISSING_INPUT")

        snap_missing_uid = build_preflight_snapshot_from_tables(
            **{
                **_base_table_kwargs(),
                "area_modifier_override_rows": [
                    {"F11Mod": "1.0", "F22Mod": "1.0", "F12Mod": "1.0", "M11Mod": "1.0", "M22Mod": "1.0", "M12Mod": "1.0"},
                ],
            }
        )
        res_uid = audit_tbdy_model_by_coefficients(snap_missing_uid, sds=1.0, occupancy_class="office")
        mc_uid = _check(res_uid, "cracked_section_modifiers")
        self.assertEqual(mc_uid["status"], "HOLD")
        self.assertIn("AREA_ASSIGNMENT_OVERRIDE_UNIQUE_ID_MISSING", mc_uid["reasons"])

        snap_legacy = _office_generic_snapshot()
        del snap_legacy["preflight_inputs"]["area_assignment_modifier_overrides"]
        res_legacy = audit_tbdy_model_by_coefficients(snap_legacy, sds=1.0, occupancy_class="office")
        self.assertEqual(_check(res_legacy, "cracked_section_modifiers")["status"], "HOLD")
        self.assertIn("AREA_ASSIGNMENT_MODIFIER_TABLE_UNREAD", _check(res_legacy, "cracked_section_modifiers")["reasons"])

    def test_occupancy_class_required_and_table_4_3_n_enforced(self) -> None:
        snap = _office_generic_snapshot()
        missing = audit_tbdy_model_by_coefficients(snap, sds=1.0)
        ms_missing = _check(missing, "mass_source_and_weight")
        self.assertEqual(ms_missing["status"], "HOLD")
        self.assertIn("OCCUPANCY_CLASS_MISSING", ms_missing["reasons"])
        self.assertEqual(missing["gate_decision"], "HOLD_MISSING_INPUT")

        n_only = audit_tbdy_model_by_coefficients(snap, sds=1.0, occupancy_min_n=0.3)
        self.assertEqual(_check(n_only, "mass_source_and_weight")["status"], "HOLD")
        self.assertIn("OCCUPANCY_CLASS_MISSING", _check(n_only, "mass_source_and_weight")["reasons"])

        with self.assertRaisesRegex(ValueError, "OCCUPANCY_CLASS_MIN_N_DISAGREEMENT"):
            resolve_table_4_3_occupancy("school", 0.30)
        with self.assertRaisesRegex(ValueError, "INVALID_TBDY_TABLE_4_3_N"):
            resolve_table_4_3_occupancy("office", 0.45)
        with self.assertRaisesRegex(ValueError, "INVALID_TBDY_TABLE_4_3_N"):
            audit_tbdy_model_by_coefficients(snap, sds=1.0, occupancy_class="office", occupancy_min_n=0.45)

        ok = audit_tbdy_model_by_coefficients(snap, sds=1.0, occupancy_class="office", occupancy_min_n=0.30)
        self.assertEqual(_check(ok, "mass_source_and_weight")["status"], "PASS")
        self.assertEqual(ok["gate_decision"], "QUALIFIED_FOR_CALCULATION")

    def test_sealed_project_basis_rechecks_fields_and_records_overrides(self) -> None:
        sealed = validate_and_seal_project_basis({
            "sds": 0.85, "sd1": 0.32, "ss": 0.70, "s1": 0.25,
            "soil_class": "ZC", "bks": 2, "occupancy_class": "school_public",
            "hn_m": 24.0, "rx": 6.0, "ry": 7.0, "dx": 2.5, "dy": 2.5,
            "lambda_drift": 0.44, "drift_limit_class": "0.008", "verified_by": "Lead Eng",
        })
        verify_project_basis_record(sealed)

        tampered = deepcopy(sealed)
        tampered["project_parameters"] = dict(tampered["project_parameters"])
        tampered["project_parameters"]["I"] = 1.5
        unsigned = {k: v for k, v in tampered.items() if k != "result_sha256"}
        tampered["result_sha256"] = digest(unsigned)
        with self.assertRaisesRegex(ValueError, "PROJECT_BASIS_ENGINEERING_FIELD_MISMATCH:I"):
            verify_project_basis_record(tampered)

        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json

        with TemporaryDirectory() as tmp:
            basis_path = Path(tmp) / "project_basis.verified.json"
            basis_path.write_text(json.dumps(sealed), encoding="utf-8")
            merged, r08, recorded = merge_project_parameters(
                project_basis_path=basis_path,
                project_sds=0.90,
                project_i=1.0,
                r08_r=8.0,
            )
            self.assertEqual(merged["SDS"], 0.85)
            self.assertEqual(merged["I"], 1.2)
            self.assertEqual(merged["Rx"], 6.0)
            self.assertEqual(r08["R"], 6.0)
            self.assertEqual(recorded["SDS"]["attempted"], 0.90)
            self.assertEqual(recorded["I"]["attempted"], 1.0)
            self.assertEqual(recorded["Rx"]["attempted"], 8.0)

    def test_stage4_oracle_and_e4_bind_run_source_and_hashes(self) -> None:
        summary = _clean_summary()
        secret = "audit-bind-secret"
        signed = sign_engineer_signoff(_signoff_payload(summary), secret, key_id="k-audit")
        unbound = {
            "status": "ORACLE_VERIFIED",
            "matched_pairs": 4,
            "discrepancy_count": 0,
            "steel_mismatch_count": 0,
        }
        r_unbound = evaluate_stage4_signoff_readiness(
            summary, oracle_reconciliation=unbound, signoff=signed, signing_secret=secret,
        )
        self.assertIn("ORACLE_NOT_CLOSED:HOLD_ORACLE_RUN_BINDING_MISSING", r_unbound["blockers"])

        mismatched = {
            **unbound,
            "run_id": summary["run_id"],
            "input_sha256": "a" * 64,
            "results_sha256": "c" * 64,
        }
        r_mis = evaluate_stage4_signoff_readiness(
            summary, oracle_reconciliation=mismatched, signoff=signed, signing_secret=secret,
        )
        self.assertIn("ORACLE_NOT_CLOSED:FAIL_ORACLE_RUN_BINDING_MISMATCH", r_mis["blockers"])

        bound = {
            **unbound,
            "run_id": summary["run_id"],
            "input_sha256": summary["provenance"]["input_sha256"],
            "results_sha256": summary["provenance"]["results_sha256"],
        }
        r_ok = evaluate_stage4_signoff_readiness(
            summary, oracle_reconciliation=bound, signoff=signed, signing_secret=secret,
        )
        self.assertTrue(r_ok["oracle_closure"]["closed"])

        e4_bad_run = audit_stage4_evidence_pack(
            [{
                "evidence_class": "E4",
                "source": "independent.xlsx",
                "run_id": "RUN-OTHER",
                "input_sha256": "a" * 64,
                "results_sha256": "b" * 64,
            }],
            expected_run_id=summary["run_id"],
            expected_input_sha256=summary["provenance"]["input_sha256"],
            expected_results_sha256=summary["provenance"]["results_sha256"],
        )
        self.assertEqual(e4_bad_run["status"], "HOLD_E4_INDEPENDENT_EVIDENCE_REQUIRED")

        e4_ok = audit_stage4_evidence_pack(
            [{
                "evidence_class": "E4",
                "source": "independent.xlsx",
                "run_id": summary["run_id"],
                "input_sha256": summary["provenance"]["input_sha256"],
                "results_sha256": summary["provenance"]["results_sha256"],
            }],
            expected_run_id=summary["run_id"],
            expected_input_sha256=summary["provenance"]["input_sha256"],
            expected_results_sha256=summary["provenance"]["results_sha256"],
        )
        self.assertEqual(e4_ok["status"], "E4_INDEPENDENT_EVIDENCE_PRESENT_NOT_RELEASED")
        self.assertEqual(SCHEMA, "tbdy.next.project-seismic-basis.v1")


if __name__ == "__main__":
    unittest.main()
