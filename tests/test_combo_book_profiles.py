"""Synthetic unit tests for Mode A/B combo-book profiles and analysis_setup propagation."""
import inspect
import unittest

from tbdy_next.canonical import digest
from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.analysis_setup import _reconcile_assigned_design_families
from tbdy_next.engineering.design_assignments import (
    ComboBookProfileError,
    design_assignments,
    load_combo_book_profile,
    project_role_catalog,
    validate_combo_book_profile,
)


def _setup_from_profile(profile: dict, *, drop_env=None, demote_to_env=None, drop_spec=None) -> dict:
    names = []
    audit = []
    for prim in profile.get("primitives", ()):
        names.append(prim)
        audit.append({"combination": prim, "operator": "Linear Add", "spectral_case_references": []})
    seen = set(names)
    for fam in profile["families"].values():
        for name in fam["names"]:
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
            op = "Envelope" if name == demote_to_env else "Linear Add"
            refs = [] if (not fam["spectrum"] or name == drop_spec) else ["SPEC_X"]
            audit.append({"combination": name, "operator": op, "spectral_case_references": refs})
    for role in profile.get("envelope_roles", {}).values():
        env_name = role["name"]
        if env_name == drop_env or env_name in seen:
            continue
        seen.add(env_name)
        names.append(env_name)
        audit.append({"combination": env_name, "operator": "Envelope", "spectral_case_references": []})
    return {
        "definition_coverage_known": True,
        "defined_combination_names": sorted(names),
        "combination_audit": audit,
    }


class ComboBookProfileTests(unittest.TestCase):
    def test_mode_a_byte_identical_default_and_named(self):
        mode_a = load_combo_book_profile("YENI_DESIGN_GROUPS_V1")
        setup = _setup_from_profile(mode_a)
        default_out = design_assignments(setup)
        named_out = design_assignments(setup, profile="YENI_DESIGN_GROUPS_V1")
        self.assertEqual(digest(default_out), digest(named_out))
        self.assertEqual(
            set(default_out.keys()),
            {"profile", "defaults", "check_groups", "groups", "envelopes", "unassigned_combinations"},
        )
        self.assertEqual(
            digest(project_role_catalog(setup, scope="upper")),
            digest(project_role_catalog(setup, scope="upper", profile="YENI_DESIGN_GROUPS_V1")),
        )

    def test_etex_tbdy2018_v1_full_qualification_upper_and_lower(self):
        prof = load_combo_book_profile("ETEX_TBDY2018_V1")
        setup = _setup_from_profile(prof)
        assigned = design_assignments(setup, profile="ETEX_TBDY2018_V1")
        self.assertEqual(assigned["profile"], "ETEX_TBDY2018_V1")
        self.assertEqual(assigned["unassigned_combinations"], [])
        self.assertEqual(assigned["primitives"], ["EQZ (2/3SdsG)", "G", "Q"])
        self.assertEqual(len(assigned["envelopes"]), 10)
        self.assertEqual(len(assigned["envelope_role_matches"]), 10)
        for role in assigned["envelope_role_matches"].values():
            self.assertEqual(role["status"], "MATCHED")
            self.assertIs(role["concurrent_vector_allowed"], False)
        routed_names = {n for sc in assigned["defaults"].values() for vals in sc.values() for n in vals}
        self.assertFalse(routed_names & set(assigned["envelopes"]))
        for scope in ("upper", "lower"):
            cat = project_role_catalog(setup, scope=scope, profile="ETEX_TBDY2018_V1")
            self.assertEqual(cat["incomplete_families"], [])
            self.assertEqual(set(cat["available_groups"]), set(cat["active_families"]))

    def test_fail_closed_operator_spectral_and_envelope_checks(self):
        prof = load_combo_book_profile("ETEX_TBDY2018_V1")
        demoted = prof["families"]["ductile_upper"]["names"][0]
        cat = project_role_catalog(_setup_from_profile(prof, demote_to_env=demoted),
                                   scope="upper", profile="ETEX_TBDY2018_V1")
        self.assertIn("ductile_upper", cat["incomplete_families"])

        no_spec = prof["families"]["wall_solid_lower"]["names"][0]
        cat_low = project_role_catalog(_setup_from_profile(prof, drop_spec=no_spec),
                                       scope="lower", profile="ETEX_TBDY2018_V1")
        self.assertIn("wall_solid_lower", cat_low["incomplete_families"])

        dropped = design_assignments(_setup_from_profile(prof, drop_env="ENVE_Temel"),
                                     profile="ETEX_TBDY2018_V1")
        self.assertEqual(dropped["envelope_role_matches"]["foundation_raft"]["status"], "MISSING")

    def test_invalid_profiles_rejected(self):
        with self.assertRaisesRegex(ComboBookProfileError, "UNKNOWN_COMBO_BOOK_PROFILE"):
            load_combo_book_profile("NO_SUCH_BOOK")
        with self.assertRaisesRegex(ComboBookProfileError, "COMBO_BOOK_PROFILE_INVALID_TYPE"):
            design_assignments({}, profile=123)
        base = {
            "id": "BAD",
            "families": {"f": {"spectrum": False, "names": ["C1"]}},
            "groups": [{"id": "g", "title": "G", "family": "f", "scopes": ["upper"], "checks": []}],
        }
        with self.assertRaisesRegex(ComboBookProfileError, "GROUP_ID_INVALID"):
            validate_combo_book_profile({**base, "groups": [base["groups"][0], base["groups"][0]]})
        with self.assertRaisesRegex(ComboBookProfileError, "GROUP_SCOPES_INVALID"):
            validate_combo_book_profile({**base, "groups": [{**base["groups"][0], "scopes": ["roof"]}]})
        with self.assertRaisesRegex(ComboBookProfileError, "GROUP_FAMILY_MISSING"):
            validate_combo_book_profile({**base, "groups": [{**base["groups"][0], "family": "missing"}]})
        with self.assertRaisesRegex(ComboBookProfileError, "ENVELOPE_CONCURRENT_VECTOR_FORBIDDEN"):
            validate_combo_book_profile({**base, "envelope_roles": {
                "bad_env": {"name": "E1", "scope": "lower", "design_purpose": "x", "concurrent_vector_allowed": True}
            }})

    def test_analysis_setup_reconciliation_propagates_profile(self):
        prof = load_combo_book_profile("ETEX_TBDY2018_V1")
        setup = _setup_from_profile(prof)
        snap = {
            "combo_book_profile": "ETEX_TBDY2018_V1",
            "column_axial": {"request": {
                "combination_source": "ASSIGNED_DESIGN",
                "design_assignment": {
                    "profile": "ETEX_TBDY2018_V1",
                    "scope": "upper",
                    "groups": {"ductile_upper": prof["families"]["ductile_upper"]["names"]},
                },
            }},
        }
        out = _reconcile_assigned_design_families(snap, setup)
        self.assertEqual(out["project_role_catalog"]["profile"], "ETEX_TBDY2018_V1")
        self.assertEqual(out["project_role_catalog"]["incomplete_families"], [])
        snap_bad = {**snap, "combo_book_profile": "NO_SUCH_BOOK"}
        with self.assertRaisesRegex(ComboBookProfileError, "UNKNOWN_COMBO_BOOK_PROFILE"):
            _reconcile_assigned_design_families(snap_bad, setup)

    def test_g2_fingerprint_list_unaffected(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        self.assertNotIn("engineering/design_assignments.py", src)
        self.assertNotIn("engineering/analysis_setup.py", src)


if __name__ == "__main__":
    unittest.main()
