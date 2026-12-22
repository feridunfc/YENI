"""S6 slice 5b (AUD-04): deep historical/reference-bound validators + threaded kernels.

The remaining seven files read project case/pattern names through the resolver
(or, for the C104 reference study, through the sealed deck cross-checked against
the resolver). Mode A stays byte-identical (enforced by the sealed owner tests +
the full offline gate); these tests add the drift gate, Mode A/B reproduction and
fail-closed negatives for each wired owner. No prepared success dictionary replaces
an engineering stage output: every positive path runs the real owner arithmetic.
"""
from pathlib import Path
import unittest

from tbdy_next.case_roles import CaseRoleError
from test_case_roles import SECOND_MODEL_ROLES, _rename

ROOT = Path(__file__).resolve().parents[1] / "src" / "tbdy_next"


class Slice5bDriftGate(unittest.TestCase):
    def test_no_bare_project_literals_in_slice5b_files(self):
        wired = (
            "live_source_pipeline.py",
            "r04_offline_evidence.py",
            "engineering/transition_design_trace.py",
            "engineering/wall_interface_transfer.py",
            "vs05_d4_source_authority.py",
            "vs06_drift_scenario.py",
            "engineering/column_mat_support.py",
        )
        offenders = []
        for name in wired:
            text = (ROOT / name).read_text(encoding="utf-8")
            for literal in ('"RSX"', '"RSY"', '"LC_LL"'):
                if literal in text:
                    offenders.append(name + ":" + literal)
        self.assertEqual(offenders, [])


class Slice5bColumnMatSupport(unittest.TestCase):
    def test_template_path_unchanged(self):
        from test_column_mat_support import setup, evaluate
        from tbdy_next.engineering.column_mat_support import BOUND
        source, scope = setup()
        got = evaluate(source, scope)
        self.assertEqual(got["status"], BOUND)
        self.assertEqual(got["spectral_joint_reference"]["X"]["case"], "RSX")
        self.assertEqual(got["spectral_joint_reference"]["X"]["relative_m"], .001956)
        self.assertEqual(got["spectral_joint_reference"]["Y"]["relative_m"], .001931)

    def test_second_model_reproduces_drift_with_its_own_names(self):
        from test_column_mat_support import setup, evaluate
        from tbdy_next.engineering.column_mat_support import BOUND
        from tbdy_next.etabs_source_gateway_windows import seal
        source, scope = setup()
        source = _rename(source)
        source["case_roles"] = dict(SECOND_MODEL_ROLES)
        snap = source["vs05_delta_source"]
        source["vs05_delta_source"] = seal({k: v for k, v in snap.items() if k != "payload_sha256"})
        got = evaluate(source, scope)
        self.assertEqual(got["status"], BOUND)
        self.assertEqual(got["spectral_joint_reference"]["X"]["case"], "SPEC_X")
        self.assertEqual(got["spectral_joint_reference"]["X"]["relative_m"], .001956)
        self.assertEqual(got["spectral_joint_reference"]["Y"]["relative_m"], .001931)

    def test_invalid_declaration_raises_before_reading(self):
        from test_column_mat_support import setup, evaluate
        source, scope = setup()
        source["case_roles"] = {}
        with self.assertRaisesRegex(CaseRoleError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
            evaluate(source, scope)

    def test_renamed_without_declaration_reports_missing_not_wrong_numbers(self):
        from test_column_mat_support import setup, evaluate
        from tbdy_next.etabs_source_gateway_windows import seal
        source, scope = setup()
        source = _rename(source)
        snap = source["vs05_delta_source"]
        source["vs05_delta_source"] = seal({k: v for k, v in snap.items() if k != "payload_sha256"})
        got = evaluate(source, scope)
        self.assertEqual(got["spectral_joint_reference"], {})
        self.assertEqual(set(got["missing_spectral_cases"]), {"RSX", "RSY"})


class Slice5bD4SourceAuthority(unittest.TestCase):
    def test_template_path_unchanged(self):
        from test_vs05_d4_source_authority import payload, d3_for
        from tbdy_next.vs05_d4_source_authority import audit_d4_source_authority
        r = payload()
        x = audit_d4_source_authority(r, d3_for(r))
        self.assertTrue(x["source_case_catalog"]["x_y_case_shape_consistent"])
        self.assertEqual(set(x["source_case_catalog"]["spectrum_case_roles"]), {"RSX", "RSY"})

    def test_second_model_qualifies_with_its_own_names(self):
        from test_vs05_d4_source_authority import payload, d3_for
        from tbdy_next.vs05_d4_source_authority import audit_d4_source_authority
        r = _rename(payload())
        r["source_snapshot"]["case_roles"] = dict(SECOND_MODEL_ROLES)
        x = audit_d4_source_authority(r, d3_for(r))
        self.assertTrue(x["source_case_catalog"]["x_y_case_shape_consistent"])
        self.assertEqual(set(x["source_case_catalog"]["spectrum_case_roles"]), {"SPEC_X", "SPEC_Y"})

    def test_invalid_declaration_raises(self):
        from test_vs05_d4_source_authority import payload
        from tbdy_next.vs05_d4_source_authority import audit_d4_source_authority
        r = payload()
        r["source_snapshot"]["case_roles"] = {}
        with self.assertRaisesRegex(CaseRoleError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
            audit_d4_source_authority(r)

    def test_renamed_without_declaration_is_incomplete(self):
        from test_vs05_d4_source_authority import payload
        from tbdy_next.vs05_d4_source_authority import audit_d4_source_authority
        x = audit_d4_source_authority(_rename(payload()))
        self.assertFalse(x["source_case_catalog"]["x_y_case_shape_consistent"])
        self.assertIn("RSX_RSY_CASE_ROLE_LINKAGE_INCOMPLETE", x["source_blocker_codes"])


class Slice5bDriftScenario(unittest.TestCase):
    def test_second_model_reproduces_utilization_with_its_own_names(self):
        from test_vs06_c2_drift_scenario import scenario_report
        from tbdy_next.vs06_drift_scenario import evaluate_drift_scenario
        base = evaluate_drift_scenario(scenario_report())
        report = _rename(scenario_report())
        report["source_snapshot"]["case_roles"] = dict(SECOND_MODEL_ROLES)
        got = evaluate_drift_scenario(report)
        self.assertEqual(got["expected_story_direction_count"], base["expected_story_direction_count"])
        self.assertEqual(got["conditional_within_count"], base["conditional_within_count"])
        self.assertEqual(got["conditional_exceeds_count"], base["conditional_exceeds_count"])
        by_slot = {(r["story"], r["direction"]): r for r in base["rows"]}
        for r in got["rows"]:
            self.assertEqual(r["case"], "SPEC_X" if r["direction"] == "X" else "SPEC_Y")
            self.assertEqual(r["utilization_ratio"], by_slot[(r["story"], r["direction"])]["utilization_ratio"])

    def test_invalid_declaration_raises(self):
        from test_vs06_c2_drift_scenario import scenario_report
        from tbdy_next.vs06_drift_scenario import DriftScenarioError, evaluate_drift_scenario
        report = scenario_report()
        report["source_snapshot"]["case_roles"] = {}
        with self.assertRaisesRegex(DriftScenarioError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
            evaluate_drift_scenario(report)

    def test_renamed_without_declaration_rejects_primary_direction(self):
        from test_vs06_c2_drift_scenario import scenario_report
        from tbdy_next.vs06_drift_scenario import DriftScenarioError, evaluate_drift_scenario
        with self.assertRaisesRegex(DriftScenarioError, "NOT_PRIMARY_DIRECTION"):
            evaluate_drift_scenario(_rename(scenario_report()))


class Slice5bLiveSourcePipeline(unittest.TestCase):
    def test_template_display_dependency_reconciled(self):
        from test_vs04_source_contract_v2 import diagnostic_candidate
        from tbdy_next.live_source_pipeline import _v2_modal_display_resolution
        payload, legacy = diagnostic_candidate()
        r = _v2_modal_display_resolution(payload, legacy)
        self.assertEqual(r["status"], "SOURCE_DISPLAY_SELECTION_DEPENDENCY_RECONCILED")

    def test_second_model_reconciles_with_its_own_names(self):
        from test_vs04_source_contract_v2 import diagnostic_candidate
        from tbdy_next.live_source_pipeline import _v2_modal_display_resolution
        payload, legacy = diagnostic_candidate()
        payload = _rename(payload)
        legacy = _rename(legacy)
        payload["case_roles"] = dict(SECOND_MODEL_ROLES)
        r = _v2_modal_display_resolution(payload, legacy)
        self.assertEqual(r["status"], "SOURCE_DISPLAY_SELECTION_DEPENDENCY_RECONCILED")

    def test_invalid_declaration_blocks_v2(self):
        from test_vs04_source_contract_v2 import diagnostic_candidate
        from tbdy_next.live_source_pipeline import _v2_modal_display_resolution
        payload, legacy = diagnostic_candidate()
        payload["case_roles"] = {}
        r = _v2_modal_display_resolution(payload, legacy)
        self.assertEqual(r["status"], "NOT_PROVEN")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", r["reason_codes"])


class Slice5bTransitionTrace(unittest.TestCase):
    def test_explicit_spectral_accepts_second_model_max_step(self):
        from tbdy_next.engineering.transition_design_trace import _base_rows
        raw = [2, ["LC_EQX", "SPEC_X"], ["Single Value", "Max"], [0, 0],
               [-4000, 3200], [0, 0], [0, 0], [0, 0], [0, 0], [0, 0], 0, 0, 0]
        _, rows = _base_rows(raw, ("LC_EQX", "SPEC_X"), spectral=("SPEC_X",))
        self.assertEqual(rows["SPEC_X"]["FX"], 3200)

    def test_template_default_does_not_accept_renamed_spectral_max(self):
        from tbdy_next.engineering.transition_design_trace import _base_rows
        raw = [2, ["LC_EQX", "SPEC_X"], ["Single Value", "Max"], [0, 0],
               [-4000, 3200], [0, 0], [0, 0], [0, 0], [0, 0], [0, 0], 0, 0, 0]
        with self.assertRaisesRegex(ValueError, "STEP"):
            _base_rows(raw, ("LC_EQX", "SPEC_X"))


def _r04_report(case_roles=None, requested=None):
    snap = {
        "schema": "tbdy.next.modal.capture.v1",
        "source_mode": "LIVE_ETABS",
        "source_identity": "fixture",
        "analysis_sources": {
            "analysis_generation_proven": False,
            "combination_roles_approved": False,
            "requested_cases": requested or {"modal": "Modal", "x_candidate": "RSX", "y_candidate": "RSY"},
        },
        "vs04_basis_probe": {},
        "vs04_diaphragm_probe": {},
    }
    if case_roles is not None:
        snap["case_roles"] = case_roles
    return {
        "schema": "tbdy.next.complete.engineering.report.v1",
        "run_id": "RUN-" + "a" * 32,
        "formal_compliance": "NOT_PROVEN",
        "engineering_release": "NOT_READY",
        "source_snapshot": snap,
    }


class Slice5bR04OfflineEvidence(unittest.TestCase):
    def test_invalid_declaration_blocks_replay(self):
        from tbdy_next.r04_offline_evidence import review_r04_historical_run
        out = review_r04_historical_run(_r04_report(case_roles={}), "0" * 64)
        self.assertEqual(out["status"], "BLOCKED_SOURCE_REPLAY")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", out["reason_codes"])

    def test_renamed_requested_cases_without_declaration_rejected(self):
        from tbdy_next.r04_offline_evidence import review_r04_historical_run
        out = review_r04_historical_run(
            _r04_report(requested={"modal": "Modal", "x_candidate": "SPEC_X", "y_candidate": "SPEC_Y"}),
            "0" * 64)
        self.assertEqual(out["status"], "BLOCKED_SOURCE_REPLAY")
        self.assertIn("UNAPPROVED_CASE_OR_GENERATION_CLAIM", out["reason_codes"])

    def test_second_model_declaration_passes_case_gate(self):
        from tbdy_next.r04_offline_evidence import review_r04_historical_run
        out = review_r04_historical_run(
            _r04_report(case_roles=dict(SECOND_MODEL_ROLES),
                        requested={"modal": "Modal", "x_candidate": "SPEC_X", "y_candidate": "SPEC_Y"}),
            "0" * 64)
        # The case-role gate passes; later source stages still fail closed on the
        # minimal fixture (no full archived tables), never a fabricated PASS.
        self.assertNotIn("UNAPPROVED_CASE_OR_GENERATION_CLAIM", out["reason_codes"])
        self.assertNotIn("CASE_ROLE_DECLARATION_KEYS_INVALID", out["reason_codes"])
        self.assertEqual(out["formal_compliance"], "NOT_PROVEN")


class Slice5bWallInterfaceTransfer(unittest.TestCase):
    def test_project_interface_uses_deck_spectrum_case_names(self):
        from tbdy_next.engineering.coupled_wall_transition import SIGNED_CASES
        from tbdy_next.engineering.wall_interface_transfer import PAIR, project_interface
        ident = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        raw = {"origin_m": [0.0, 0.0, 0.0], "walls": {PAIR[0]: {"x_m": [0.0, 0.0]}}}
        corners = [["Wall", u, "e" + u, "n" + u] for u in PAIR]
        edge_rows = [["Wall", u, "e" + u, "n" + u, c, "Single Value", 0, 0, 0, 0, 0, 0, 0]
                     for u in PAIR for c in SIGNED_CASES]
        cases = [*SIGNED_CASES, "SPEC_X", "SPEC_Y"]
        steps = ["Single Value"] * len(SIGNED_CASES) + ["Max", "Max"]
        zeros = [0] * len(cases)
        fx = [0] * len(SIGNED_CASES) + [3200, 0]
        fy = [0] * len(SIGNED_CASES) + [0, 2900]
        base = [len(cases), cases, steps, zeros, fx, fy, zeros, zeros, zeros, zeros, 0, 0, 0]
        data = {
            "incident_corners": corners,
            "coordinates": {"n" + u: [0.0, 0.0, 0.0] for u in PAIR},
            "matrices": {"n" + u: ident for u in PAIR},
            "edge_rows": edge_rows,
            "base_reactions": base,
            "capture_sha256": "a" * 64,
            "file_sha256": "b" * 64,
            "controls": {},
            "tables": {},
            "w23_mesh": {},
            "walls": {},
            "incident_frames": [],
        }
        deck = {"directions": {"X": {"spectrum_case": "SPEC_X"}, "Y": {"spectrum_case": "SPEC_Y"}}}
        out = project_interface(raw, data, {}, deck)
        self.assertEqual(out["base_reactions"]["SPEC_X"]["FX"], 3200)
        self.assertEqual(out["base_reactions"]["SPEC_Y"]["FY"], 2900)


if __name__ == "__main__":
    unittest.main()
