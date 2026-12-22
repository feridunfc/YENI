"""Tests for S3 R08 safe-copy basename matching and non-G2 per-storey Q numerical owner."""
import inspect
import unittest

from tbdy_next.engineering import g2_contract
from tbdy_next.engineering.story_sway_index import (
    HOLD_CLASSIFICATION,
    StorySwayIndexError,
    evaluate_story_sway_index,
)
from tbdy_next.story_second_order import model_basename_matches
from tbdy_next.story_second_order_capture import (
    StorySecondOrderCaptureError,
    capture_story_second_order,
)


class _FakeSap:
    def __init__(self, filename: str):
        self._filename = filename

    def GetModelIsLocked(self):
        return True

    def GetPresentUnits(self):
        return 6

    def GetModelFilename(self, include_path=True):
        return self._filename

    @property
    def DatabaseTables(self):
        raise RuntimeError("REACHED_DB")


class ModelBasenameMatchTests(unittest.TestCase):
    def test_exact_and_safe_copy_edb_et_pairs(self):
        self.assertTrue(model_basename_matches("kompakt_b.EDB", "kompakt_b.EDB"))
        self.assertTrue(model_basename_matches(r"C:\tmp\KOMPAKT_B.edb", "kompakt_b.EDB"))
        self.assertTrue(model_basename_matches(r"C:\tmp\B-BLOK_Revised_Rev1.EDB", "B-BLOK_Revised_Rev1.$et"))
        self.assertTrue(model_basename_matches("B-BLOK_Revised_Rev1.$et", "B-BLOK_Revised_Rev1.EDB"))
        self.assertFalse(model_basename_matches(r"C:\tmp\A-BLOK_E226_R1.EDB", "kompakt_b.EDB"))
        self.assertFalse(model_basename_matches("B-BLOK_Revised_Rev1.txt", "B-BLOK_Revised_Rev1.EDB"))
        self.assertFalse(model_basename_matches("", "kompakt_b.EDB"))

    def test_capture_accepts_matching_et_stem_and_rejects_foreign_stem(self):
        cfg = {
            "x_case": "RSX",
            "y_case": "RSY",
            "weight_combo": "WGHT",
            "R": "7",
            "D": "2.5",
            "Ch": "1",
            "live_model_basename": "B-BLOK_Revised_Rev1.$et",
        }
        # Matching .EDB safe copy passes the basename gate and proceeds to DatabaseTables.
        with self.assertRaisesRegex(RuntimeError, "REACHED_DB"):
            capture_story_second_order(_FakeSap(r"C:\tmp\B-BLOK_Revised_Rev1.EDB"), configuration=cfg)
        # Foreign stem fails closed at the basename gate.
        with self.assertRaisesRegex(StorySecondOrderCaptureError, "R08_PROJECT_MODEL_CONFIGURATION_MISMATCH"):
            capture_story_second_order(_FakeSap(r"C:\tmp\A-BLOK_E226_R1.EDB"), configuration=cfg)


def _row(**overrides):
    base = {
        "story": "+0.00",
        "direction": "X",
        "combination_id": "Duct_SeisX",
        "step_type": "Max",
        "drift_population": "AVERAGE_STORY_DRIFT",
        "avg_drift_ratio": 0.002145,
        "total_axial_load_kn": 208224.0,
        "total_story_shear_kn": 14222.0,
        "story_height_m": 4.5,
        "includes_walls": True,
    }
    base.update(overrides)
    return base


class StorySwayIndexTests(unittest.TestCase):
    def test_mixed_storey_profile_near_limit_and_boundary(self):
        rows = [
            _row(story="+0.00", direction="X", avg_drift_ratio=0.002145, total_story_shear_kn=14222.0),
            _row(story="+0.00", direction="Y", combination_id="Duct_SeisY", avg_drift_ratio=0.001835, total_story_shear_kn=14225.0),
            _row(story="+4.50", direction="X", avg_drift_ratio=0.0034, total_story_shear_kn=14160.0),
            _row(story="+9.00", direction="X", avg_drift_ratio=0.002, total_axial_load_kn=100000.0, total_story_shear_kn=6000.0, story_height_m=4.0),
        ]
        out = evaluate_story_sway_index(rows, model_id="FIXTURE")
        self.assertEqual((out["expected"], out["evaluated"], out["held"]), (4, 4, 0))
        self.assertTrue(out["mixed_storey_system"])
        self.assertEqual(out["engineering_classification"], HOLD_CLASSIFICATION)
        self.assertIs(out["motor_sway_policy_changed"], False)
        self.assertEqual(out["formal_compliance"], "NOT_PROVEN")
        self.assertEqual(out["engineering_release"], "NOT_READY")

        bx, by, up, exact = out["rows"]
        self.assertAlmostEqual(bx["phi_q"], 0.047107, places=5)
        self.assertEqual(bx["numerical_branch"], "SWAY_PREVENTED_NUMERICAL")
        self.assertTrue(bx["near_limit_warning"])
        self.assertAlmostEqual(by["phi_q"], 0.040291, places=5)
        self.assertEqual(by["numerical_branch"], "SWAY_PREVENTED_NUMERICAL")
        self.assertFalse(by["near_limit_warning"])
        self.assertGreater(up["phi_q"], 0.05)
        self.assertEqual(up["numerical_branch"], "SWAY_PERMITTED_NUMERICAL")
        self.assertAlmostEqual(exact["phi_q"], 0.05, places=12)
        self.assertEqual(exact["numerical_branch"], "SWAY_PREVENTED_NUMERICAL")
        self.assertTrue(exact["near_limit_warning"])
        # Deterministic canonical digest.
        self.assertEqual(out["result_sha256"], evaluate_story_sway_index(rows, model_id="FIXTURE")["result_sha256"])

    def test_fail_closed_holds_preserve_denominator(self):
        with self.assertRaisesRegex(StorySwayIndexError, "SWAY_INDEX_ROWS_REQUIRED"):
            evaluate_story_sway_index([])
        rows = [
            _row(story="+0.00", direction="X", drift_population="MAX_ONLY"),
            _row(story="+4.50", direction="X", total_story_shear_kn=0.0),
            _row(story="+9.00", direction="X", total_axial_load_kn=-1.0),
            _row(story="+14.5", direction="X", story_height_m=0.0),
        ]
        out = evaluate_story_sway_index(rows)
        self.assertEqual((out["expected"], out["evaluated"], out["held"]), (4, 0, 4))
        self.assertEqual(out["rows"][0]["status"], "HOLD_UNQUALIFIED_DRIFT_POPULATION")
        for idx in (1, 2, 3):
            self.assertEqual(out["rows"][idx]["status"], "HOLD_MISSING_OR_INVALID_OPERAND")
            self.assertIsNone(out["rows"][idx]["phi_q"])
        self.assertFalse(out["mixed_storey_system"])


class G2FingerprintUnaffectedTests(unittest.TestCase):
    def test_s3_modules_outside_g2_fingerprint_list(self):
        src = inspect.getsource(g2_contract.frame_implementation_sha256)
        for rel in (
            "story_second_order.py",
            "story_second_order_capture.py",
            "live_etabs.py",
            "engineering/story_sway_index.py",
        ):
            self.assertNotIn(rel, src)


if __name__ == "__main__":
    unittest.main()
