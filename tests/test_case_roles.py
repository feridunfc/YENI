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


if __name__ == "__main__":
    unittest.main()
