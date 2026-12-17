"""Governance and handoff reconciliation drift tests."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_json(path: Path):
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _commit_matches(left, right) -> bool:
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    left = left.strip().lower()
    right = right.strip().lower()
    if not left or not right:
        return False
    if left == right:
        return True
    shorter = min(len(left), len(right))
    if shorter < 7:
        return False
    return left.startswith(right) or right.startswith(left)


def _card_count(value):
    if isinstance(value, (list, dict)):
        return len(value)
    return None


def _gap_records(doc):
    if isinstance(doc, list):
        return doc
    if not isinstance(doc, dict):
        return None
    for key in ("gaps", "engineering_gaps", "items"):
        candidate = doc.get(key)
        if isinstance(candidate, list):
            return candidate
    return None


def _assert_no_stale_current_claim(testcase, text: str, label: str):
    pattern = re.compile(
        r"(?i)\b(?:current|active)(?:\s+active)?(?:\s+task)?\b"
        r"[^\n]{0,80}\bV27\s*/\s*CHK-150\b"
    )
    if pattern.search(text):
        testcase.fail(f"{label} claims V27 / CHK-150 as the current/active task")


def _assert_not_stale_start(testcase, text: str, label: str):
    head = text.lstrip("\ufeff \t\r\n")
    pattern = re.compile(
        r"(?i)^(?:#[^\n]*\n+\s*)?\*{0,2}current\s+task\s*[·:;\-–—]?\s*V27\s*/\s*CHK-150\b"
    )
    if pattern.search(head):
        testcase.fail(f"{label} starts with stale header 'Current task · V27 / CHK-150'")


class GovernanceReconciliationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = ROOT
        cls.wp = _load_json(cls.root / "docs/supervisor/WORKER_PLAN.json")
        cls.recon_path = cls.root / cls.wp["reconciliation_manifest"]
        cls.recon = _load_json(cls.recon_path)
        cls.gaps_doc = _load_json(cls.root / "docs/ENGINEERING_GAPS.yaml")
        cls.ledger = _load_json(cls.root / "docs/VERIFICATION_LEDGER.json")

        cls.doc_texts = {
            name: _read_text(cls.root / name)
            for name in (
                "AGENTS.md",
                "docs/CURRENT_STATE.md",
                "docs/context/MASTER_HANDOFF.md",
                "docs/supervisor/ROADMAP.md",
            )
        }

    def test_worker_plan_is_authoritative(self):
        wp = self.wp
        self.assertIsInstance(wp, dict)

        active_task = wp.get("active_task")
        self.assertIsInstance(active_task, str)
        self.assertTrue(active_task.strip())

        self.assertEqual(wp.get("formal_release"), "NOT_READY")

        inspected_base = wp.get("inspected_base")
        self.assertIsInstance(inspected_base, str)
        self.assertRegex(inspected_base, r"^[0-9a-fA-F]{7,40}$")

        as_of = wp.get("as_of")
        self.assertIsInstance(as_of, str)
        self.assertRegex(as_of, r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")

        evidence_id = wp.get("evidence_id")
        self.assertIsInstance(evidence_id, str)
        self.assertTrue(evidence_id.strip())

        manifest = wp.get("reconciliation_manifest")
        self.assertIsInstance(manifest, str)
        self.assertTrue(manifest.strip())
        self.assertFalse(Path(manifest).is_absolute())
        self.assertTrue((self.root / manifest).is_file())

        tasks = wp.get("tasks")
        self.assertIsInstance(tasks, list)
        matching = [
            task
            for task in tasks
            if isinstance(task, dict)
            and task.get("id") == active_task
            and task.get("status") == "ACTIVE"
        ]
        self.assertTrue(
            matching,
            f"WORKER_PLAN.json tasks must contain id={active_task!r} with status='ACTIVE'",
        )

    def test_reconciliation_manifest_consistency(self):
        wp = self.wp
        recon = self.recon

        self.assertEqual(recon.get("active_task"), wp["active_task"])
        self.assertEqual(recon.get("formal_release"), wp["formal_release"])

        models = recon.get("models")
        self.assertIsInstance(models, dict)
        for model_name in ("kompakt_b", "B_BLOK_Revised"):
            self.assertIn(model_name, models)
            model = models[model_name]
            self.assertIsInstance(model, dict)

            run_id = model.get("run_id")
            self.assertIsInstance(run_id, str)
            self.assertTrue(run_id.strip())

            self.assertEqual(
                _card_count(model.get("v01_v36_accounting")),
                36,
                f"{model_name}.v01_v36_accounting must contain 36 cards",
            )

            counts = model.get("disposition_counts")
            self.assertIsInstance(counts, dict)
            self.assertTrue(
                all(isinstance(v, int) and not isinstance(v, bool) for v in counts.values())
            )
            self.assertEqual(
                sum(counts.values()),
                36,
                f"{model_name}.disposition_counts must sum to 36",
            )

    def test_engineering_gaps_consistency(self):
        wp = self.wp
        gaps_doc = self.gaps_doc

        self.assertEqual(gaps_doc.get("active_task"), wp["active_task"])
        self.assertIs(gaps_doc.get("local_reconciled"), True)

        records = _gap_records(gaps_doc)
        self.assertIsNotNone(records, "ENGINEERING_GAPS.yaml must expose GAP records")

        expected_ids = {f"GAP-{i:03d}" for i in range(1, 19)}
        ids = []
        for record in records:
            self.assertIsInstance(record, dict)
            gap_id = record.get("id", record.get("gap_id"))
            self.assertIsInstance(gap_id, str)
            ids.append(gap_id)
            self.assertIn(
                record.get("status"),
                {"OPEN", "PARTIAL", "CLOSED"},
                f"{gap_id} has invalid status",
            )

        self.assertEqual(len(ids), len(set(ids)), "Duplicate GAP IDs found")
        self.assertEqual(set(ids), expected_ids, "Must contain GAP-001 through GAP-018 exactly")

        baseline = gaps_doc.get("baseline_implementation_commit")
        self.assertIsInstance(baseline, str)
        self.assertTrue(
            _commit_matches(baseline, wp["inspected_base"]),
            "baseline_implementation_commit must match WORKER_PLAN.json inspected_base",
        )

    def test_verification_ledger_consistency(self):
        wp = self.wp
        ledger = self.ledger

        release_at_baseline = ledger.get("release_at_baseline")
        self.assertIsInstance(release_at_baseline, dict)
        self.assertEqual(
            release_at_baseline.get("engineering_release"),
            wp["formal_release"],
        )

        checkpoint = ledger.get("local_checkpoint")
        self.assertIsInstance(checkpoint, dict)
        self.assertEqual(checkpoint.get("active_task"), wp["active_task"])
        self.assertTrue(
            _commit_matches(checkpoint.get("inspected_base_commit"), wp["inspected_base"]),
            "local_checkpoint.inspected_base_commit must match WORKER_PLAN.json inspected_base",
        )

        records = ledger.get("records")
        self.assertIsInstance(records, list)
        self.assertGreaterEqual(len(records), 198)

        record_ids = []
        for record in records:
            self.assertIsInstance(record, dict)
            record_id = record.get("id")
            self.assertIsInstance(record_id, str)
            self.assertTrue(record_id.strip())
            record_ids.append(record_id)

        self.assertEqual(
            len(record_ids),
            len(set(record_ids)),
            "VERIFICATION_LEDGER.json record IDs must be unique",
        )
        self.assertIn(wp["evidence_id"], record_ids)

    def test_markdown_documents_align_with_worker_plan(self):
        wp = self.wp
        active_task = wp["active_task"]
        texts = self.doc_texts

        agents = texts["AGENTS.md"]
        agents_lower = agents.lower()
        self.assertIn("worker_plan.json", agents_lower)
        self.assertIn("single", agents_lower)
        self.assertIn("authority", agents_lower)
        self.assertTrue(
            "active-task" in agents_lower
            or "active task" in agents_lower
            or "active_task" in agents_lower,
            "AGENTS.md must designate WORKER_PLAN.json as the single active-task authority",
        )

        current_state_path = self.root / "docs/CURRENT_STATE.md"
        self.assertLessEqual(current_state_path.stat().st_size, 25_000)
        current_state = texts["docs/CURRENT_STATE.md"]
        self.assertIn(active_task, current_state)
        _assert_no_stale_current_claim(self, current_state, "docs/CURRENT_STATE.md")

        for name in ("docs/context/MASTER_HANDOFF.md", "docs/supervisor/ROADMAP.md"):
            text = texts[name]
            self.assertIn(active_task, text, f"{name} must mention active_task")
            self.assertIn("WORKER_PLAN.json", text, f"{name} must mention WORKER_PLAN.json")
            _assert_not_stale_start(self, text, name)


if __name__ == "__main__":
    unittest.main()
