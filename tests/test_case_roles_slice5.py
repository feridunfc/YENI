"""S6 slice 5a (AUD-04): capture/report-side case-role wiring.

Seven files with clean resolution points (source / parent_payload / report in
scope, or simple acquisition-default centralization) read project case/pattern
names through the resolver or the single template constant. Mode A stays
byte-identical (enforced by the sealed owner tests + full offline gate); these
tests add the drift gate and a self-contained report-projection Mode A/B check.
The deeper historical/reference-bound validators (transition_design_trace,
wall_interface_transfer, live_source_pipeline, r04_offline_evidence) and the
threaded kernels (column_mat_support, vs06_drift_scenario, vs05_d4_source_authority)
are slice 5b.
"""
from pathlib import Path
import unittest

from tbdy_next.case_roles import CaseRoleError, REFERENCE_FAMILY_CASE_ROLES
from tbdy_next.engineer_summary_report import _extract_storey_shears

ROOT = Path(__file__).resolve().parents[1] / "src" / "tbdy_next"

SECOND_MODEL_ROLES = {
    "live_load_pattern": "LIVE_P",
    "spectrum_case_x": "SPEC_X",
    "spectrum_case_y": "SPEC_Y",
    "gravity_service_combination": "GRAV_S",
    "gravity_ultimate_combination": "GRAV_U",
}


class Slice5aDriftGate(unittest.TestCase):
    def test_no_bare_project_literals_in_slice5a_files(self):
        wired = (
            "live_etabs.py",
            "engineering/live_column.py",
            "phase2_supplemental_capture.py",
            "engineering/phase2_supplemental_binder.py",
            "drift_site.py",
            "archived_source_bridge.py",
            "engineer_summary_report.py",
        )
        offenders = []
        for name in wired:
            text = (ROOT / name).read_text(encoding="utf-8")
            for literal in ('"RSX"', '"RSY"', '"LC_LL"'):
                if literal in text:
                    offenders.append(name + ":" + literal)
        self.assertEqual(offenders, [])

    def test_acquisition_defaults_equal_the_template_contract(self):
        from tbdy_next.phase2_supplemental_capture import (
            EQUIVALENT_STATIC_CASES, BEAM_SLS_COMBINATIONS, SHELL_CASES,
        )
        from tbdy_next.engineering.phase2_supplemental_binder import LIVE_CASE
        from tbdy_next.engineering.live_column import GRAV_ULT
        ref = REFERENCE_FAMILY_CASE_ROLES
        self.assertEqual(EQUIVALENT_STATIC_CASES[-2:],
                         (ref["spectrum_case_x"], ref["spectrum_case_y"]))
        self.assertEqual(BEAM_SLS_COMBINATIONS[-1], ref["live_load_pattern"])
        self.assertEqual(SHELL_CASES[-1], ref["live_load_pattern"])
        self.assertEqual(LIVE_CASE, ref["live_load_pattern"])
        self.assertIn((ref["live_load_pattern"], "1.6"), GRAV_ULT)


class Slice5aReportProjection(unittest.TestCase):
    """_extract_storey_shears is a pure projection: it reads resolved case names
    from the sealed report's source_snapshot, never recalculates anything."""

    def _report(self, roles):
        snapshot = {} if roles is None else {"case_roles": dict(roles)}
        return {
            "source_snapshot": snapshot,
            "equivalent_storey_forces": {"weight_kn": "1000", "directions": []},
        }

    def _theta(self, x_label, y_label):
        return [["+9.00", x_label, "", "", "100"], ["+9.00", y_label, "", "", "200"]]

    def test_template_path_projects_modal_shears(self):
        out = _extract_storey_shears(self._report(None), self._theta("RSX Max", "RSY Max"))
        row = out["rows"][0]
        self.assertEqual(row["v_modal_x_kn"], "100")
        self.assertEqual(row["v_modal_y_kn"], "200")

    def test_second_model_projects_with_its_own_names(self):
        out = _extract_storey_shears(self._report(SECOND_MODEL_ROLES),
                                     self._theta("SPEC_X Max", "SPEC_Y Max"))
        row = out["rows"][0]
        self.assertEqual(row["v_modal_x_kn"], "100")
        self.assertEqual(row["v_modal_y_kn"], "200")

    def test_second_model_without_declaration_does_not_match_template_names(self):
        # Renamed labels but no declaration: template names do not match, so the
        # modal shear cells stay empty (no silent wrong projection).
        out = _extract_storey_shears(self._report(None), self._theta("SPEC_X Max", "SPEC_Y Max"))
        row = out["rows"][0]
        self.assertEqual(row["v_modal_x_kn"], "")
        self.assertEqual(row["v_modal_y_kn"], "")

    def test_invalid_declaration_blocks_before_projection(self):
        with self.assertRaisesRegex(CaseRoleError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
            _extract_storey_shears(self._report({}), self._theta("RSX Max", "RSY Max"))


if __name__ == "__main__":
    unittest.main()