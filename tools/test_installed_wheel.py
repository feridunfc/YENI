"""Install the wheel in isolation; verify reports, PMM v6 and offline scenarios."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import venv


TESTS = Path(__file__).resolve().parents[1] / "tests"
WHEEL_TESTS = (
    "test_beam_end_shear",
    "test_slab_thickness",
    "test_slab_flexure",
    "test_serviceability_checks",
    "test_diaphragm_transfer",
    "test_sprint06_report",
    "test_v22_joint_report",
    "test_v25_wall_shear",
    "test_support_disposition",
    "test_wall_opening_anchorage",
    "test_opening_joint_balance",
    "test_faz3_beams_coupling_g6",
    "test_vs06_c2_drift_scenario.Vs06C2HttpIntegration.test_live_once_then_scenario_and_json_html_no_com",
    "test_audit_hardening.PmmAnalysisMeshContracts",
    "test_audit_hardening.SpectrumPopulationContracts",
    "test_r08_local_live.R08LocalUnitTests",
    "test_engine_r08_story",
    "test_vs26_golden_gate",
    "test_etabs_source_gateway.GatewayTests.test_pmm_reads_mesh_and_station_assignments_through_one_connected_model",
    "test_etabs_source_gateway.GatewayTests.test_pmm_reads_unrounded_native_coordinates_only_for_meshed_columns",
    "test_offline_design_scenario",
    "test_design_member_dependencies",
    "test_alpha_design_iteration",
    "test_alpha_joint_feasibility",
    "test_alpha_low_axial_credit",
    "test_structural_demand_floors",
    "test_mixed_design_demands",
    "test_native_demand_sources",
    "test_same_source_spectral_replay",
    "test_r13_joint_adapters",
    "test_r10_low_axial",
    "test_scwb_axial_interval",
    "test_story_alpha_applicability",
    "test_column_spectral_shear",
    "test_column_clear_length",
    "test_column_effective_length",
    "test_column_mat_support",
    "test_rebar_selection",
    "test_recorded_column_calculation_report",
    "test_adopted_analysis_basis",
    "test_adopted_second_order_basis",
    "test_golden_scalar_adapters",
    "test_scoped_alpha_applicability",
    "test_spectral_shear_failure_propagation",
    "test_r14_adopted_basis",
    "test_vertical_slice_pipeline",
    "test_whole_building_packet_replay",
    "test_axial_idealization",
    "test_variable_axial_vertical_slice",
    "test_vs1_gap012_beam_fck_native_fallback_and_sls",
    "test_vs2_gap015_oblique_pier_web_and_multigrade_concrete",
    "test_vs3_gap009_story_sway_index_wiring",
    "test_vs4_gap006_display_ulp_cut_census_and_rect_faces",
    "test_vs5_gap011_detailing_anchorage_and_foundation_continuation",
    "test_vs6_gap018_spectral_demand_policy",
    "test_faz7_storey_cut_ulp_and_init_signoff",
    "test_faz8_web_release_gate_and_signoff",
    "test_faz9_model_independent_raft_contact_punching",
    "test_faz10a_p0_gates_and_hardening",
    "test_faz10b_engineering_correctness",
    "test_faz10c_coefficient_audit_and_wall_oracle",
    "test_faz11_blood_panel_capture_and_runner",
    "test_faz12_superstructure_holds_and_ui",
    "test_faz13_walls_foundations_and_closure_ui",
    "test_faz14a_stage4_synthetic_oracles",
    "test_faz14b_pdf_normative_oracles",
    "test_faz15_stage3_unrelated_office_e2e",
    "test_faz16_v33_and_basement_restraint_capture",
    "test_faz17_stage4_signoff_and_oracle_gate",
    "test_faz18_same_basis_wall_oracle",
    "test_faz19_live_precision_and_restraints_capture",
    "test_vsa_slab_fe_singularity_hold",
    "test_vsb_vsp_kpis_coupling_and_project_basis",
    "test_vsd_slab_thickness_clearlen_and_basis_runner",
    "test_vse_preflight_hardening",
    "test_slice1_readers_v08",
    "test_independent_audit_fail_closed",
    "test_report_projection_invariants",
    "test_bilingual_formal_engineering_report",
    "test_docx_formal_report_projection",
    "test_slice_b_and_d_e2e_gates",
    "test_slice_e1_transparency_and_invariants",
    "test_slice_f1_e2_report_clarity",
    "test_slice_f3_audit_closures",
    "test_slice_g1_equiv_static_bind",
    "test_slice_h1_crash_preflight_api",
    "test_slice_h1_report_ssot",
    "test_slice_h2_ssot_polish",
    "test_phase2_g2_core_fixes",
    "test_phase_r1_remediation_mvp",
    "test_phase_r2_engineer_remediation",
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel_directory", type=Path)
    args = parser.parse_args()
    wheels = sorted(args.wheel_directory.resolve().glob("tbdy_next_engine-*.whl"))
    if len(wheels) != 1:
        parser.error("Expected exactly one YENI wheel.")

    with TemporaryDirectory() as temporary:
        isolated = Path(temporary)
        environment = isolated / "venv"
        venv.create(environment, with_pip=True)
        python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        subprocess.run(
            [
                python, "-I", "-m", "pip", "install", "--disable-pip-version-check",
                "--no-index", "--no-deps", str(wheels[0]),
            ],
            cwd=isolated, check=True,
        )
        fingerprint = ("import json, sys\n"
                       "if len(sys.argv) == 2: sys.path.insert(0, sys.argv[1])\n"
                       "from tbdy_next.engineering.pipeline_snapshot import method_fingerprint\n"
                       "print(json.dumps(method_fingerprint(), sort_keys=True))")
        installed = subprocess.check_output([python, "-I", "-B", "-c", fingerprint], cwd=isolated)
        checkout = subprocess.check_output([python, "-I", "-B", "-c", fingerprint, str(TESTS.parent / "src")],
                                           cwd=isolated)
        if installed != checkout:
            raise RuntimeError("Installed wheel and source checkout have different method fingerprints")
        subprocess.run(
            [
                python, "-I", "-B", "-c",
                "from pathlib import Path\n"
                "import sys\n"
                "import unittest\n"
                "import tbdy_next\n"
                "package = Path(tbdy_next.__file__).resolve()\n"
                "if not package.is_relative_to(Path(sys.prefix).resolve()):\n"
                "    raise SystemExit(f'Expected the isolated wheel installation, got {package}')\n"
                "sys.path.append(sys.argv[1])\n"
                "unittest.main(module=None, argv=['unittest', '-v', *sys.argv[2:]])\n",
                str(TESTS), *WHEEL_TESTS,
            ],
            cwd=isolated, check=True,
        )


if __name__ == "__main__":
    main()
