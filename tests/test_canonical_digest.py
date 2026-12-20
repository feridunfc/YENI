"""AUD-03 regression: one canonical hashing layer, two frozen conventions.

Every former private ``_digest`` entry point must resolve to the single
definition in ``tbdy_next.canonical``. The trailing-newline family is frozen
for historical seal compatibility; the no-newline family is canonical for all
new code. These tests hash a nested payload with unicode, floats and empty
containers through every former entry point and pin the audit's measured
digests so a convention drift fails loudly instead of silently.
"""
from hashlib import sha256
import re
import unittest
from pathlib import Path

from tbdy_next import canonical
from tbdy_next import analysis_sources
from tbdy_next import compiled_dag
from tbdy_next import earthquake_combinations
from tbdy_next import physical_story_scope
from tbdy_next import r05_story_irregularity
from tbdy_next import receipts
from tbdy_next import source_control_bundle
from tbdy_next import story_physical_source
from tbdy_next import vs05_d4_source_authority
from tbdy_next import wall_geometry
from tbdy_next.engineering import design_scenario
from tbdy_next.engineering import pipeline_snapshot

# Measured in the 2026-12-20 audit on {'x': 1, 'y': 'tr'} and reproduced
# in-process before the repair; both values are frozen contract fixtures.
AUDIT_PAYLOAD = {"x": 1, "y": "tr"}
AUDIT_CANONICAL_SHA = "6bb9b67e9179ababe3d3a49c938343eb604da0c541ad5d2b8a524d23fa73cb96"
AUDIT_NEWLINE_SHA = "7cf89f02a64beb9f30c4dc176031be0728da63f57fc110a442d5354e08edaf4f"

NESTED_PAYLOAD = {
    "z": [],
    "a": {"empty_dict": {}, "empty_list": [], "nested": [1, 2.5, -0.125, True, None]},
    "unicode": "çğıöşü ÇĞİÖŞÜ 日本 0.00",
    "float": 1284.125997,
    "int": 42,
    "bool": False,
    "none": None,
}


class CanonicalDigestContract(unittest.TestCase):
    def test_audit_measured_digests_are_frozen(self):
        self.assertEqual(canonical.digest(AUDIT_PAYLOAD), AUDIT_CANONICAL_SHA)
        self.assertEqual(canonical.legacy_newline_digest(AUDIT_PAYLOAD), AUDIT_NEWLINE_SHA)

    def test_no_newline_entry_points_share_one_definition(self):
        for module in (analysis_sources, r05_story_irregularity,
                       design_scenario, pipeline_snapshot):
            self.assertIs(module._digest, canonical.digest, module.__name__)
        self.assertIs(design_scenario._bytes, canonical.canonical_bytes)

    def test_newline_entry_points_share_one_definition(self):
        for module in (physical_story_scope, vs05_d4_source_authority,
                       earthquake_combinations, source_control_bundle, wall_geometry):
            self.assertIs(module._digest, canonical.legacy_newline_digest, module.__name__)
        self.assertIs(vs05_d4_source_authority._canonical, canonical.legacy_newline_bytes)
        self.assertIs(story_physical_source._canonical, canonical.legacy_newline_bytes)

    def test_nested_payload_through_every_former_entry_point(self):
        expected_canonical = canonical.digest(NESTED_PAYLOAD)
        expected_legacy = canonical.legacy_newline_digest(NESTED_PAYLOAD)
        for module in (analysis_sources, r05_story_irregularity,
                       design_scenario, pipeline_snapshot):
            self.assertEqual(module._digest(NESTED_PAYLOAD), expected_canonical, module.__name__)
        for module in (physical_story_scope, vs05_d4_source_authority,
                       earthquake_combinations, source_control_bundle, wall_geometry):
            self.assertEqual(module._digest(NESTED_PAYLOAD), expected_legacy, module.__name__)
        self.assertEqual(compiled_dag._canonical_sha(NESTED_PAYLOAD), expected_legacy)
        self.assertEqual(story_physical_source._canonical(NESTED_PAYLOAD),
                         canonical.legacy_newline_bytes(NESTED_PAYLOAD))
        self.assertEqual(compiled_dag.canonical_json(NESTED_PAYLOAD),
                         canonical.legacy_newline_bytes(NESTED_PAYLOAD))
        self.assertEqual(receipts.canonical_bytes(NESTED_PAYLOAD),
                         canonical.legacy_newline_bytes(NESTED_PAYLOAD, allow_nan=True))
        self.assertEqual(design_scenario._bytes(NESTED_PAYLOAD),
                         canonical.canonical_bytes(NESTED_PAYLOAD))

    def test_conventions_differ_only_by_trailing_newline(self):
        raw = canonical.canonical_bytes(NESTED_PAYLOAD)
        legacy = canonical.legacy_newline_bytes(NESTED_PAYLOAD)
        self.assertEqual(legacy, raw + b"\n")
        self.assertEqual(canonical.legacy_newline_digest(NESTED_PAYLOAD),
                         sha256(raw + b"\n").hexdigest())
        self.assertNotEqual(canonical.digest(NESTED_PAYLOAD),
                            canonical.legacy_newline_digest(NESTED_PAYLOAD))

    def test_key_order_independent_and_unicode_not_escaped(self):
        reordered = dict(reversed(list(NESTED_PAYLOAD.items())))
        self.assertEqual(canonical.digest(reordered), canonical.digest(NESTED_PAYLOAD))
        self.assertIn("çğıöşü".encode("utf-8"), canonical.canonical_bytes(NESTED_PAYLOAD))
        self.assertNotIn(b"\\u", canonical.canonical_bytes(NESTED_PAYLOAD))

    def test_non_finite_rejected_by_both_digest_conventions(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                canonical.digest({"v": bad})
            with self.assertRaises(ValueError):
                canonical.legacy_newline_digest({"v": bad})

    def test_receipt_envelope_keeps_historical_nan_tolerance(self):
        # receipts.canonical_bytes predates NaN rejection; its exact historical
        # bytes must not change or sealed receipt_sha256 values stop verifying.
        raw = receipts.canonical_bytes({"v": float("nan")})
        self.assertEqual(raw, b'{"v":NaN}\n')

    def test_no_local_digest_definitions_remain_in_product_source(self):
        root = Path(canonical.__file__).resolve().parent
        pattern = re.compile(r"^\s*def (_digest|_bytes|_canonical)\(", re.MULTILINE)
        offenders = []
        for path in sorted(root.rglob("*.py")):
            if pattern.search(path.read_text(encoding="utf-8")):
                offenders.append(path.relative_to(root).as_posix())
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
