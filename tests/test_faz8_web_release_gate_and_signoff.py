"""Faz 8 tests: web.py GET/POST /api/release-gate and GET /api/signoff-draft HTTP parity."""
from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tbdy_next import web
from tbdy_next.engineering.release_gate import (
    DECISION_NOT_READY,
    DECISION_READY_FOR_SIGNOFF,
    DECISION_SIGNED_CANDIDATE,
    SIGNOFF_SCHEMA,
)
from tbdy_next.reporting import ReportUnavailable

_RUN_ID = "RUN-dddddddddddddddddddddddddddddddd"


def _all_clear_summary() -> dict:
    return {
        "run_id": _RUN_ID,
        "model": "TEST.EDB",
        "engineering_release": "NOT_READY",
        "formal_compliance": "NOT_PROVEN",
        "provenance": {"input_sha256": "1" * 64, "results_sha256": "2" * 64},
        "preflight_model_audit": {
            "profile_id": "ETEX_TBDY2018_TWO_STAGE_V2",
            "gate_decision": "QUALIFIED_FOR_CALCULATION",
            "checks": [{"check_id": "ANALYSIS_GENERATION", "status": "PASS"}],
        },
        "physical_scope": {"story_count": 3, "stories": [], "object_counts": {}},
        "global_behavior": {
            "drift_summary": {"evaluated_count": 12},
            "drifts_periods_diaphragm": {"drift_rows": [{"direction": "X", "ratio_0008": 0.4}]},
            "storey_theta": {"rows": [["S1", "RSX/X", "1", "1", "1", "1", "0.01", "0.085"]]},
            "modal_base_shear_scaling": {
                "evaluated_directions": 2,
                "governing_gamma_e": "0.90",
                "beta_x": 1.0,
                "beta_y": 1.0,
                "status": "WITHIN_LIMIT",
            },
            "spectral_demand_policy": {
                "status": "CONSERVATIVE_BOUND_REVIEW_REQUIRED",
                "total_bound_review_items": 2,
            },
        },
        "columns": {
            "expected_count": 4,
            "status_counts": {"conditional": 4},
            "failed_columns": [],
            "column_engineering": {"axial": {"total": 4, "exceedances": 0}},
        },
        "joints_and_scwb": {"scwb": {"total": 4, "below_1_0_count": 0}},
        "beams": {
            "beam_count": 4,
            "qualified_beam_count": 4,
            "concurrent_longitudinal_exceedances": 0,
            "concurrent_stirrup_exceedances": 0,
            "combined_web_crushing_exceedances": 0,
            "serviceability": {"deflection_exceedances": 0, "crack_exceedances": 0},
        },
        "walls_and_joints": {
            "wall_capacity_shear_status": "DELIVERED_SCOPED_RESULT",
            "wall_sections_summary": {"axial_limit_exceedances": 0},
        },
        "slabs_and_supports": {
            "slab_thickness_status": "DELIVERED_SCOPED_RESULT",
            "slab_serviceability": {"deflection_exceedances": 0, "crack_exceedances": 0},
            "failed_support_count": 0,
            "held_support_count": 0,
        },
    }


def _http_json(url: str, *, method: str = "GET", payload: dict | None = None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        return err.code, dict(err.headers), json.loads(err.read().decode("utf-8"))


class TestFaz8WebReleaseGateAndSignoff(unittest.TestCase):
    def _serve(self, tmp_dir: Path):
        handler = web.make_handler(tmp_dir)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread, f"http://127.0.0.1:{server.server_address[1]}"

    def test_release_gate_and_signoff_draft_lifecycle(self):
        with TemporaryDirectory() as tmp:
            server, thread, base = self._serve(Path(tmp))
            try:
                summary = _all_clear_summary()
                with (
                    mock.patch.object(web, "build_complete_report", return_value={}),
                    mock.patch("tbdy_next.engineer_summary_report.build_engineer_summary", return_value=summary),
                ):
                    code, hdrs, body = _http_json(f"{base}/api/release-gate?run_id={_RUN_ID}")
                    self.assertEqual(code, 200)
                    self.assertEqual(hdrs.get("Cache-Control"), "no-store")
                    self.assertEqual(body["decision"], DECISION_READY_FOR_SIGNOFF)
                    self.assertEqual(body["spectral_demand_policy_summary"]["total_bound_review_items"], 2)

                    code, hdrs, draft = _http_json(f"{base}/api/signoff-draft?run_id={_RUN_ID}")
                    self.assertEqual(code, 200)
                    self.assertEqual(draft["schema"], SIGNOFF_SCHEMA)
                    self.assertEqual(draft["input_sha256"], "1" * 64)
                    self.assertEqual(draft["results_sha256"], "2" * 64)
                    self.assertIs(draft["approved_model_profile"], False)
                    self.assertIs(draft["spectral_demand_policy_accepted"], False)

                    # Untouched draft -> fail-closed NOT_READY
                    code, _, res_untouched = _http_json(
                        f"{base}/api/release-gate",
                        method="POST",
                        payload={"run_id": _RUN_ID, "signoff": draft},
                    )
                    self.assertEqual(code, 200)
                    self.assertEqual(res_untouched["decision"], DECISION_NOT_READY)
                    self.assertIs(res_untouched["signoff"]["valid"], False)

                    # Signed fields without spectral policy acknowledgement -> NOT_READY
                    signed = {
                        **draft,
                        "engineer_name": "Ada Lovelace",
                        "license_id": "IMO-9999",
                        "signed_at_utc": "2026-12-26T13:00:00Z",
                        "approved_model_profile": True,
                        "load_case_roles_approved": True,
                    }
                    signed.pop("spectral_demand_policy_accepted")
                    code, _, res_no_ack = _http_json(
                        f"{base}/api/release-gate",
                        method="POST",
                        payload={"run_id": _RUN_ID, "signoff": signed},
                    )
                    self.assertEqual(code, 200)
                    self.assertEqual(res_no_ack["decision"], DECISION_NOT_READY)
                    self.assertIn("SPECTRAL_DEMAND_POLICY_ACCEPTANCE_REQUIRED", res_no_ack["signoff"]["reasons"])

                    # Explicit acknowledgement -> SIGNED_ENGINEER_RELEASE_CANDIDATE
                    signed["spectral_demand_policy_accepted"] = True
                    code, _, res_ok = _http_json(
                        f"{base}/api/release-gate",
                        method="POST",
                        payload={"run_id": _RUN_ID, "signoff": signed},
                    )
                    self.assertEqual(code, 200)
                    self.assertEqual(res_ok["decision"], DECISION_SIGNED_CANDIDATE)
                    self.assertTrue(res_ok["signoff"]["spectral_policy_acknowledged"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)

    def test_negative_validation_errors(self):
        with TemporaryDirectory() as tmp:
            server, thread, base = self._serve(Path(tmp))
            try:
                code, _, body = _http_json(f"{base}/api/release-gate?run_id=BAD")
                self.assertEqual(code, 400)
                self.assertEqual(body["error"], "EXACT_RUN_ID_REQUIRED")

                code, _, body = _http_json(
                    f"{base}/api/release-gate",
                    method="POST",
                    payload={"run_id": _RUN_ID, "signoff": "not-an-object"},
                )
                self.assertEqual(code, 400)
                self.assertEqual(body["error"], "SIGNOFF_MUST_BE_OBJECT")

                with mock.patch.object(web, "build_complete_report", side_effect=ReportUnavailable("missing")):
                    code, _, body = _http_json(f"{base}/api/signoff-draft?run_id={_RUN_ID}")
                    self.assertEqual(code, 404)
                    self.assertEqual(body["error"], "VERIFIED_FIVE_CHECK_REPORT_NOT_FOUND")
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
