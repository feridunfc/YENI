"""S6-early slices 1-2: fail-closed case-role resolution (AUD-04).

The R08 story second-order owner and the VS05 normative spectrum identity gate
must read project case/pattern names through the resolved role mapping. The
reference-family template path stays byte-identical (pinned digest); a
differently-named second model passes the same arithmetic only with an
explicit, fully validated declaration. Acquisition/CLI parameter defaults are
centralized on the single template constant, and a drift gate forbids bare
project literals in every wired file.
"""
import inspect
from pathlib import Path
import unittest
from unittest.mock import patch

from test_engine_r08_story import example
from test_vs05_normative_checks import approved_shape, base_facts, drift_facts

from tbdy_next.column_engine.native_archive import digest
from tbdy_next.engineering import story_pdelta
from tbdy_next.case_roles import (
    CaseRoleError, REFERENCE_FAMILY_CASE_ROLES, ROLE_KEYS, resolve_case_roles,
)
from tbdy_next.engineering.story_pdelta import StorySourceError, review_story_pdelta
from tbdy_next.normative_checks import (
    BASE_PROOFS, DRIFT_PROOFS,
    directional_base_shear_check, directional_effective_drift_check,
)

# Frozen BEFORE the resolution wiring: the Mode A template result must not drift.
DEFAULT_RESULT_SHA256 = "904ff2e5e1777488dd8c3e629d44f6ac08e23588cca1d2846305a585536882b2"

SECOND_MODEL_ROLES = {
    "live_load_pattern": "LIVE_P",
    "spectrum_case_x": "SPEC_X",
    "spectrum_case_y": "SPEC_Y",
    "gravity_service_combination": "GRAV_S",
    "gravity_ultimate_combination": "GRAV_U",
}


def second_model():
    """Same physical numbers, completely different project naming."""
    source = example()
    source["weight_terms"] = {"DL_P": 1.0, "SDL_P": 1.0, "WDL_P": 1.0,
                              "DDL_P": 1.0, "LIVE_P": 0.3}
    source["combination_name"] = "WGT_SYNTH"
    for axis, case in (("X", "SPEC_X"), ("Y", "SPEC_Y")):
        source["directions"][axis]["shear_case"] = case
        source["directions"][axis]["drift_case"] = case
    for row, name in zip(source["stories"], ("Z2", "Z1")):
        row["story"] = name
    source["case_roles"] = dict(SECOND_MODEL_ROLES)
    return source


class ResolverContract(unittest.TestCase):
    def test_none_selects_the_reference_family_template(self):
        self.assertEqual(resolve_case_roles(None), REFERENCE_FAMILY_CASE_ROLES)
        self.assertEqual(set(REFERENCE_FAMILY_CASE_ROLES), set(ROLE_KEYS))

    def test_valid_second_model_declaration_resolves_verbatim(self):
        self.assertEqual(resolve_case_roles(SECOND_MODEL_ROLES), SECOND_MODEL_ROLES)

    def test_missing_extra_or_non_mapping_declarations_are_rejected(self):
        for bad in ({}, [], "RSX", 5,
                    {k: v for k, v in SECOND_MODEL_ROLES.items() if k != "live_load_pattern"},
                    {**SECOND_MODEL_ROLES, "unexpected_role": "X"}):
            with self.subTest(bad=bad), self.assertRaisesRegex(
                    CaseRoleError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
                resolve_case_roles(bad)

    def test_invalid_names_are_rejected_per_role(self):
        for value in ("", "  ", " RSX", "RSX ", None, 7, True, "a" * 161, "RS\nX"):
            with self.subTest(value=value), self.assertRaisesRegex(
                    CaseRoleError, "CASE_ROLE_NAME_INVALID:spectrum_case_x"):
                resolve_case_roles({**SECOND_MODEL_ROLES, "spectrum_case_x": value})

    def test_identical_direction_or_gravity_names_are_rejected(self):
        with self.assertRaisesRegex(CaseRoleError, "SPECTRUM_DIRECTION_NAMES_IDENTICAL"):
            resolve_case_roles({**SECOND_MODEL_ROLES, "spectrum_case_y": "SPEC_X"})
        with self.assertRaisesRegex(CaseRoleError, "GRAVITY_COMBINATION_NAMES_IDENTICAL"):
            resolve_case_roles({**SECOND_MODEL_ROLES, "gravity_ultimate_combination": "GRAV_S"})


class OwnerRoleResolution(unittest.TestCase):
    def test_template_path_result_is_byte_identical(self):
        result = review_story_pdelta(example())
        self.assertEqual(result["result_sha256"], DEFAULT_RESULT_SHA256)
        self.assertNotIn("case_roles", result)
        self.assertNotIn("case_roles_provenance", result)

    def test_second_model_reproduces_the_same_physics_with_its_own_names(self):
        baseline = review_story_pdelta(example())
        result = review_story_pdelta(second_model())
        self.assertEqual(result["case_roles"], SECOND_MODEL_ROLES)
        self.assertEqual(result["case_roles_provenance"], "EXPLICIT_SOURCE_DECLARATION")
        self.assertEqual(result["theta_max"], baseline["theta_max"])
        self.assertEqual(result["limit_reference"], baseline["limit_reference"])
        for got, want in zip(result["rows"], baseline["rows"]):
            for axis in ("X", "Y"):
                self.assertEqual(got["axes"][axis]["theta_II_reference"],
                                 want["axes"][axis]["theta_II_reference"])
        self.assertEqual(result["rows"][0]["axes"]["X"]["case"], "SPEC_X")
        self.assertEqual(result["rows"][0]["axes"]["Y"]["case"], "SPEC_Y")
        self.assertEqual([row["story"] for row in result["rows"]], ["Z2", "Z1"])
        body = {k: v for k, v in result.items() if k != "result_sha256"}
        self.assertEqual(digest(body), result["result_sha256"])

    def test_second_model_without_declaration_holds_not_guesses(self):
        source = second_model()
        del source["case_roles"]
        with self.assertRaisesRegex(StorySourceError, "LIVE_LOAD_MASS_PARTICIPATION_MISSING"):
            review_story_pdelta(source)

    def test_declaration_must_match_the_actual_source_rows(self):
        source = second_model()
        source["directions"]["X"]["shear_case"] = "RSX"
        with self.assertRaisesRegex(StorySourceError, "MIXED_CASE"):
            review_story_pdelta(source)

    def test_second_model_gravity_names_cannot_impersonate_seismic_weight(self):
        for name in ("GRAV_S", "GRAV_U"):
            source = second_model()
            source["combination_name"] = name
            with self.subTest(name=name), self.assertRaisesRegex(
                    StorySourceError, "GRAVITY_COMBINATION"):
                review_story_pdelta(source)

    def test_second_model_live_factor_still_reconciled(self):
        source = second_model()
        source["weight_terms"]["LIVE_P"] = 1.0
        with self.assertRaisesRegex(StorySourceError, "N_LIVE"):
            review_story_pdelta(source)

    def test_invalid_declaration_holds_before_any_scalar_evaluation(self):
        source = second_model()
        del source["case_roles"]["spectrum_case_y"]
        with patch.object(story_pdelta, "theta_ii_reference") as owner:
            with self.assertRaisesRegex(StorySourceError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
                review_story_pdelta(source)
            owner.assert_not_called()

    def test_template_gravity_and_live_guards_unchanged(self):
        for name in ("Grav_Service", "Grav_Ult"):
            source = example()
            source["combination_name"] = name
            with self.subTest(name=name), self.assertRaisesRegex(
                    StorySourceError, "GRAVITY_COMBINATION"):
                review_story_pdelta(source)
        source = example()
        source["weight_terms"]["LC_LL"] = 1.0
        with self.assertRaisesRegex(StorySourceError, "N_LIVE"):
            review_story_pdelta(source)


class NormativeSpectrumIdentityGate(unittest.TestCase):
    """Slice 2: directional base-shear / effective-drift case identity gate."""

    def _second_model(self, facts, proofs):
        facts = dict(facts)
        facts["case"] = "SPEC_X"
        facts["case_roles"] = dict(SECOND_MODEL_ROLES)
        evidence = approved_shape(proofs)
        evidence["source_refs"]["analysis_case"] = "SPEC_X"
        return facts, evidence

    def test_template_path_unchanged(self):
        r = directional_base_shear_check(base_facts(), approved_shape(BASE_PROOFS))
        self.assertEqual(r["execution"], "EXECUTED_NUMERIC_FORMULA")
        d = directional_effective_drift_check(drift_facts(), approved_shape(DRIFT_PROOFS))
        self.assertEqual(d["execution"], "EXECUTED_NUMERIC_FORMULA")

    def test_second_model_same_arithmetic_with_its_own_case_name(self):
        facts, evidence = self._second_model(base_facts(), BASE_PROOFS)
        got = directional_base_shear_check(facts, evidence)
        want = directional_base_shear_check(base_facts(), approved_shape(BASE_PROOFS))
        self.assertEqual(got["execution"], "EXECUTED_NUMERIC_FORMULA")
        self.assertEqual(got["status"], want["status"])
        self.assertEqual(got["calculation"], want["calculation"])
        dfacts, devidence = self._second_model(drift_facts(), DRIFT_PROOFS)
        gd = directional_effective_drift_check(dfacts, devidence)
        wd = directional_effective_drift_check(drift_facts(), approved_shape(DRIFT_PROOFS))
        self.assertEqual(gd["execution"], "EXECUTED_NUMERIC_FORMULA")
        self.assertEqual(gd["status"], wd["status"])
        self.assertEqual(gd["calculation"], wd["calculation"])

    def test_second_model_without_declaration_is_denied(self):
        facts = dict(base_facts())
        facts["case"] = "SPEC_X"
        evidence = approved_shape(BASE_PROOFS)
        evidence["source_refs"]["analysis_case"] = "SPEC_X"
        r = directional_base_shear_check(facts, evidence)
        self.assertEqual(r["status"], "NOT_PROVEN")
        self.assertIn("CASE_OR_DIRECTION_SOURCE_IDENTITY_MISMATCH", r["missing_evidence"])

    def test_declaration_must_match_the_facts_case(self):
        facts, evidence = self._second_model(base_facts(), BASE_PROOFS)
        facts["case"] = "RSX"
        r = directional_base_shear_check(facts, evidence)
        self.assertEqual(r["status"], "NOT_PROVEN")
        self.assertIn("CASE_OR_DIRECTION_SOURCE_IDENTITY_MISMATCH", r["missing_evidence"])

    def test_invalid_declaration_blocks_before_arithmetic(self):
        facts, evidence = self._second_model(base_facts(), BASE_PROOFS)
        facts["case_roles"] = {}
        r = directional_base_shear_check(facts, evidence)
        self.assertEqual(r["status"], "NOT_PROVEN")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", r["missing_evidence"])
        self.assertIsNone(r["calculation"])


class CentralizedDefaultsAndDriftGate(unittest.TestCase):
    def test_acquisition_defaults_equal_the_template_contract(self):
        from tbdy_next.basis_linkage import LoadRoleBook
        from tbdy_next.next_capture import capture_next_facts
        from tbdy_next.analysis_sources import capture_analysis_sources
        from tbdy_next.diaphragm_probe import capture_diaphragm_modal_probe
        from tbdy_next.etabs_model_actions import extract_story_shears
        book = LoadRoleBook()
        self.assertEqual(book.x_spectrum_case, REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"])
        self.assertEqual(book.y_spectrum_case, REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"])
        for func in (capture_next_facts, capture_analysis_sources):
            params = inspect.signature(func).parameters
            self.assertEqual(params["x_case"].default, REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"])
            self.assertEqual(params["y_case"].default, REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"])
        probe = inspect.signature(capture_diaphragm_modal_probe).parameters
        self.assertEqual(probe["spectrum_cases"].default,
                         (REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
                          REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"]))
        shears = inspect.signature(extract_story_shears).parameters
        self.assertEqual(shears["cases"].default,
                         ("LC_EQX", "LC_EQY", REFERENCE_FAMILY_CASE_ROLES["spectrum_case_x"],
                          REFERENCE_FAMILY_CASE_ROLES["spectrum_case_y"]))

    def test_no_bare_project_literals_in_wired_files(self):
        # Drift gate: every file wired to the resolver or centralized on the
        # template constant must stay free of bare project-name literals.
        root = Path(__file__).resolve().parents[1] / "src" / "tbdy_next"
        wired = (
            "case_roles.py",  # owns the single template declaration
            "engineering/story_pdelta.py",
            "normative_checks.py",
            "cli.py",
            "etabs_model_actions.py",
            "basis_linkage.py",
            "analysis_sources.py",
            "next_capture.py",
            "diaphragm_probe.py",
        )
        offenders = []
        for name in wired:
            text = (root / name).read_text(encoding="utf-8")
            if name == "case_roles.py":
                continue  # the template constant itself is the declaration site
            for literal in ('"RSX"', '"RSY"', '"LC_LL"'):
                if literal in text:
                    offenders.append(name + ":" + literal)
        self.assertEqual(offenders, [])

    def test_no_bare_project_literals_in_slice3_wired_files(self):
        # S6 slice 3: capture-side R08 + the VS04/VS06 receipt chain resolve
        # through the resolver; none may keep bare project-name literals.
        root = Path(__file__).resolve().parents[1] / "src" / "tbdy_next"
        wired = (
            "story_second_order.py",
            "spectrum_reconstruction.py",
            "diaphragm_linkage.py",
            "r05_story_irregularity.py",
            "effective_drift_readiness.py",
            "base_shear_screening.py",
            "story_delta.py",
            "story_slot_ledger.py",
            "story_physical_source.py",
            "soft_story_b2.py",
        )
        offenders = []
        for name in wired:
            text = (root / name).read_text(encoding="utf-8")
            for literal in ('"RSX"', '"RSY"', '"LC_LL"'):
                if literal in text:
                    offenders.append(name + ":" + literal)
        self.assertEqual(offenders, [])


# ---------------------------------------------------------------------------
# S6 slice 3 — capture-side R08 + VS04/VS06 receipt-chain role wiring (AUD-04)
# ---------------------------------------------------------------------------
import hashlib
import json
from copy import deepcopy

from tbdy_next.canonical import digest as canonical_digest
from tbdy_next.story_second_order import bind_story_second_order
from tbdy_next.spectrum_reconstruction import (
    review_spectrum_reconstruction, SOURCE_ONLY,
)
from tbdy_next.diaphragm_linkage import review_vs04h_source
from tbdy_next.base_shear_screening import review_base_shear_screening
from tbdy_next.effective_drift_readiness import (
    EffectiveDriftReadinessError, review_effective_drift_readiness,
)
from tbdy_next.story_delta import calculate
from tbdy_next.story_slot_ledger import build_story_slot_ledger
from tbdy_next.story_physical_source import review_story_physical_source
from tbdy_next.story_drift_binding import bind_story_drift
from tbdy_next.soft_story_b2 import bind_soft_story_b2
from tbdy_next import r05_story_irregularity

from test_r08_story_second_order import fixture as r08_fixture
from test_vs04i_spectrum import fixture as vs04i_fixture
from test_vs04h_linkage import _fixture as vs04h_fixture, _prior as vs04h_prior
from test_vs04j_base_shear import fixture as vs04j_fixture
from test_vs06_effective_drift_readiness import inputs as vs06_inputs
from test_vs05_story_delta import fixture as vs05_fixture
from test_vs05_story_drift_binding import seal as seal_capture
from test_vs07_soft_story_b2 import b2_source

# Frozen BEFORE the slice-3 wiring: every Mode A template output must not drift.
SLICE3_MODE_A_SHA256 = {
    "story_second_order_bind": "7d2a5fa60809926a0b215af06b070fbc11afa4fa2a55aba8c1cfea005221ab85",
    "spectrum_reconstruction": "9dcd2ed1f162e33422decaaa5025b418265f9ec5038465b8f97f22b83581153b",
    "diaphragm_linkage": "ab14683fb615d715349d5eb6fe9e5bd39d61cb336942d4ffd5d1a9d93f4c8a36",
    "base_shear_screening": "c5e68275595fd9d79b20f4b82c5c6270e847cab2f571ff73e665811a950f589e",
    "effective_drift_readiness": "926db3789f26a2f1bf1506ebec27c947296cc9b06f7f14a79709d21ffa7f0cbb",
    "story_delta_calculate": "afd4bde3cb5afc3166f720038da5e19de6a8c63273061cc0bbf68cd477c6391e",
    "story_slot_ledger": "07747a455e5b1c4cf6d733ec1df8ff226ec068268564787cb14eda23ac77f179",
    "story_physical_source": "49a44e6d75598a1acd528fb2256ae3f9704de9edafd349b78297649196abcbb5",
    "story_drift_binding": "e147c2fbf50803df55e39ae2f7cd3b4cc40c75d2f529facdfb42840f4fd3b5e3",
    "soft_story_b2": "c05c2ee12edf4d67929ca1dd98bf102c26643591612231248c81af226624a93e",
}

_RENAMES = {"RSX": "SPEC_X", "RSY": "SPEC_Y", "LC_LL": "LIVE_P"}


def _rename(obj):
    """Deep-rename exact project case/pattern strings to the second-model names."""
    if isinstance(obj, dict):
        return {_RENAMES.get(k, k): _rename(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_rename(v) for v in obj]
    if isinstance(obj, str):
        return _RENAMES.get(obj, obj)
    return obj


def _seal_hash(body):
    serial = (json.dumps(body, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    return hashlib.sha256(serial).hexdigest()


def _reseal(obj):
    """Recompute payload_sha256 on every nested sealed capture, innermost first."""
    if isinstance(obj, dict):
        obj = {k: _reseal(v) for k, v in obj.items()}
        if "payload_sha256" in obj:
            obj["payload_sha256"] = _seal_hash(
                {k: v for k, v in obj.items() if k != "payload_sha256"})
        return obj
    if isinstance(obj, list):
        return [_reseal(v) for v in obj]
    return obj


def _second_chain_source():
    src = _rename(vs05_fixture())
    src["case_roles"] = dict(SECOND_MODEL_ROLES)
    return seal_capture(src)


class Slice3ModeAByteIdentity(unittest.TestCase):
    def test_template_outputs_match_frozen_digests(self):
        got = {
            "story_second_order_bind": canonical_digest(bind_story_second_order(r08_fixture())),
            "spectrum_reconstruction": canonical_digest(review_spectrum_reconstruction(*vs04i_fixture())),
            "diaphragm_linkage": canonical_digest(
                review_vs04h_source(vs04h_fixture(), prior_modal_replay=vs04h_prior(vs04h_fixture()))),
            "base_shear_screening": canonical_digest(review_base_shear_screening(*vs04j_fixture())),
            "effective_drift_readiness": canonical_digest(review_effective_drift_readiness(*vs06_inputs())),
            "story_delta_calculate": canonical_digest(calculate(vs05_fixture())),
            "story_slot_ledger": canonical_digest(build_story_slot_ledger(*vs06_inputs()[:2])),
            "story_physical_source": canonical_digest(vs06_inputs()[3]),
            "story_drift_binding": canonical_digest(bind_story_drift(seal_capture(vs05_fixture()))),
            "soft_story_b2": canonical_digest(bind_soft_story_b2(b2_source())),
        }
        self.assertEqual(got, SLICE3_MODE_A_SHA256)

    def test_template_results_carry_no_case_roles_key(self):
        self.assertNotIn("case_roles", bind_story_second_order(r08_fixture()))


class Slice3SecondModel(unittest.TestCase):
    def test_r08_capture_bundle_reproduces_theta_with_its_own_names(self):
        baseline = bind_story_second_order(r08_fixture())
        bundle = _reseal(_rename(r08_fixture()))
        bundle["case_roles"] = dict(SECOND_MODEL_ROLES)
        result = bind_story_second_order(bundle)
        self.assertEqual(result["execution_status"], "SOURCE_NUMERICAL_ONLY")
        self.assertEqual(result["case_roles"], SECOND_MODEL_ROLES)
        self.assertEqual(result["case_roles_provenance"], "EXPLICIT_SOURCE_DECLARATION")
        self.assertEqual(result["configuration"]["x_case"], "SPEC_X")
        self.assertEqual(result["configuration"]["y_case"], "SPEC_Y")
        for got, want in zip(result["results"], baseline["results"]):
            self.assertEqual(got["theta_ii_candidate"], want["theta_ii_candidate"])
            self.assertEqual(got["case"], "SPEC_X" if got["direction"] == "X" else "SPEC_Y")
        for axis in ("X", "Y"):
            self.assertEqual(result["direction_results"][axis]["theta_max_candidate"],
                             baseline["direction_results"][axis]["theta_max_candidate"])

    def test_vs05_vs06_chain_reproduces_numbers_with_its_own_names(self):
        base_src, base_rec, base_ledger, base_phys, catalog = vs06_inputs()
        src = _second_chain_source()
        rec = bind_story_drift(src)
        ledger = build_story_slot_ledger(src, rec)
        phys = review_story_physical_source(src, rec, ledger)
        eff = review_effective_drift_readiness(src, rec, ledger, phys, catalog)
        base_eff = review_effective_drift_readiness(base_src, base_rec, base_ledger, base_phys, catalog)
        self.assertEqual(rec["execution_status"], "EXECUTED_SOURCE_NUMERICAL")
        self.assertEqual(ledger["source_numeric_count"], base_ledger["source_numeric_count"])
        self.assertEqual(ledger["expected_slot_count"], base_ledger["expected_slot_count"])
        self.assertEqual({s["case"] for s in ledger["slots"]}, {"SPEC_X", "SPEC_Y"})
        self.assertEqual(eff["expected_story_direction_instances"],
                         base_eff["expected_story_direction_instances"])
        self.assertEqual(eff["candidate_fcr_not_proven"], base_eff["candidate_fcr_not_proven"])
        self.assertEqual(eff["formula_executed_count"], 0)
        delta = calculate(src)
        base_delta = calculate(vs05_fixture())
        self.assertEqual(delta["story_deltas"][0]["etabs_derived_delta_m"],
                         base_delta["story_deltas"][0]["etabs_derived_delta_m"])
        self.assertEqual(delta["story_deltas"][0]["case"], "SPEC_X")

    def test_soft_story_b2_reproduces_means_with_its_own_names(self):
        baseline = bind_soft_story_b2(b2_source())
        src = _rename(b2_source())
        src["case_roles"] = dict(SECOND_MODEL_ROLES)
        src["payload_sha256"] = _seal_hash({k: v for k, v in src.items() if k != "payload_sha256"})
        result = bind_soft_story_b2(src)
        self.assertEqual(result["case_roles"], {"SPEC_X": "X", "SPEC_Y": "Y"})
        self.assertEqual(result["threshold_exceeded_comparisons"],
                         baseline["threshold_exceeded_comparisons"])
        self.assertEqual(result["evaluated_count"], baseline["evaluated_count"])
        self.assertEqual(result["story_results"][0]["eta_ki_candidate"],
                         baseline["story_results"][0]["eta_ki_candidate"])
        for got, want in zip(result["story_results"], baseline["story_results"]):
            self.assertEqual(got["eta_ki_candidate"], want["eta_ki_candidate"])
        for got, want in zip(result["items"], baseline["items"]):
            self.assertEqual(got["eta_ki_candidate"], want["eta_ki_candidate"])
            self.assertEqual(got["case"], "SPEC_X" if got["direction"] == "X" else "SPEC_Y")

    def test_spectrum_reconstruction_reproduces_residuals_with_its_own_names(self):
        baseline = review_spectrum_reconstruction(*vs04i_fixture())
        e, g, m = (_rename(x) for x in vs04i_fixture())
        e["case_roles"] = dict(SECOND_MODEL_ROLES)
        result = review_spectrum_reconstruction(e, g, m)
        self.assertEqual(result["status"], SOURCE_ONLY)
        self.assertEqual(result["max_absolute_residual_m_s2"], baseline["max_absolute_residual_m_s2"])
        self.assertEqual(result["reconstructed_modal_rows"], 200)
        self.assertEqual(result["case_row_count"], {"SPEC_X": 100, "SPEC_Y": 100})

    def test_diaphragm_linkage_reproduces_modal_links_with_its_own_names(self):
        base_h = vs04h_fixture()
        baseline = review_vs04h_source(base_h, prior_modal_replay=vs04h_prior(base_h))
        h = _rename(base_h)
        h["source"]["case_roles"] = dict(SECOND_MODEL_ROLES)
        # The prior replay carries mode/period only (case-name independent).
        result = review_vs04h_source(h, prior_modal_replay=vs04h_prior(base_h))
        self.assertEqual(result["observed_source_component_count"], 4)
        modal = result["components"][3]["source_facts"]
        self.assertEqual(modal["cases"], ["SPEC_X", "SPEC_Y"])
        self.assertEqual(modal["comparison_rows"], 100)
        self.assertEqual(modal["compared_to_vs04d_modal_modes"], 100)

    def test_base_shear_screening_reproduces_minimum_term_with_its_own_names(self):
        baseline = review_base_shear_screening(*vs04j_fixture())
        basis, selected, modal = (_rename(x) for x in vs04j_fixture())
        basis["case_roles"] = dict(SECOND_MODEL_ROLES)
        basis["source"]["role_book"] = {"x_spectrum_case": "SPEC_X", "y_spectrum_case": "SPEC_Y"}
        result = review_base_shear_screening(basis, selected, modal)
        self.assertEqual(result["status"], baseline["status"])
        self.assertEqual(result["conditional_eq_4_19_minimum_term_kn"],
                         baseline["conditional_eq_4_19_minimum_term_kn"])
        self.assertEqual(set(result["source_case_base_reaction_components_kn"]),
                         {"SPEC_X_FX", "SPEC_Y_FY"})


class Slice3FailClosed(unittest.TestCase):
    def test_r08_invalid_declaration_blocks_before_owner_arithmetic(self):
        bundle = r08_fixture()
        bundle["case_roles"] = {}
        with patch("tbdy_next.story_second_order.review_story_pdelta") as owner:
            result = bind_story_second_order(bundle)
            owner.assert_not_called()
        self.assertEqual(result["execution_status"], "BLOCKED")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", result["reason_codes"])

    def test_r08_renamed_bundle_without_declaration_holds(self):
        bundle = _reseal(_rename(r08_fixture()))  # no case_roles declaration
        result = bind_story_second_order(bundle)
        self.assertEqual(result["execution_status"], "BLOCKED")
        self.assertIn("R08_EXACT_PROJECT_CASE_BINDING_REQUIRED", result["reason_codes"])

    def test_spectrum_invalid_declaration_blocks(self):
        e, g, m = vs04i_fixture()
        e["case_roles"] = {}
        result = review_spectrum_reconstruction(e, g, m)
        self.assertEqual(result["status"], "NOT_PROVEN")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", result["reason_codes"])

    def test_spectrum_renamed_without_declaration_holds(self):
        e, g, m = (_rename(x) for x in vs04i_fixture())
        result = review_spectrum_reconstruction(e, g, m)
        self.assertEqual(result["status"], "NOT_PROVEN")
        self.assertIn("CAPTURE_INVARIANT_INVALID", result["reason_codes"])

    def test_diaphragm_invalid_declaration_rejects(self):
        h = vs04h_fixture()
        h["source"]["case_roles"] = {}
        result = review_vs04h_source(h, prior_modal_replay=vs04h_prior(h))
        self.assertEqual(result["status"], "SOURCE_REJECTED")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", result["reason_codes"])

    def test_base_shear_invalid_declaration_blocks(self):
        basis, selected, modal = vs04j_fixture()
        basis["case_roles"] = {}
        result = review_base_shear_screening(basis, selected, modal)
        self.assertEqual(result["status"], "NOT_PROVEN")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", result["reason_codes"])

    def test_effective_drift_invalid_declaration_raises(self):
        src, rec, ledger, phys, catalog = vs06_inputs()
        bad = deepcopy(src)
        bad["case_roles"] = {}
        bad = seal_capture({k: v for k, v in bad.items() if k != "payload_sha256"})
        with self.assertRaisesRegex(EffectiveDriftReadinessError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
            review_effective_drift_readiness(bad, rec, ledger, phys, catalog)

    def test_story_delta_invalid_declaration_raises_before_arithmetic(self):
        bad = seal_capture({**vs05_fixture(), "case_roles": {}})
        with self.assertRaisesRegex(CaseRoleError, "CASE_ROLE_DECLARATION_KEYS_INVALID"):
            calculate(bad)

    def test_renamed_chain_without_declaration_admits_no_numeric_slot(self):
        src = seal_capture(_rename(vs05_fixture()))  # renamed, no declaration
        rec = bind_story_drift(src)
        ledger = build_story_slot_ledger(src, rec)
        self.assertEqual(ledger["source_numeric_count"], 0)

    def test_r05_invalid_declaration_blocks_before_drift_replay(self):
        report = {
            "schema": r05_story_irregularity.REPORT_SCHEMA,
            "run_id": "RUN-SLICE3-NEGATIVE",
            "formal_compliance": "NOT_PROVEN",
            "engineering_release": "NOT_READY",
            "source_snapshot": {
                "source_mode": "LIVE_ETABS",
                "vs05_delta_source": {"analysis_generation_proven": False, "case_roles": {}},
            },
        }
        with patch.object(r05_story_irregularity, "bind_story_drift") as drift:
            result = r05_story_irregularity.review_r05_story_irregularities(
                report, "0" * 64, catalog={})
            drift.assert_not_called()
        self.assertEqual(result["status"], "BLOCKED_REPLAY")
        self.assertIn("CASE_ROLE_DECLARATION_KEYS_INVALID", result["reason_codes"])


if __name__ == "__main__":
    unittest.main()
