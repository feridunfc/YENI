"""Atomic, exclusive receipt and small-blob publication with crash recovery (AUD-10)."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tbdy_next.archive_blobs import store_archive
from tbdy_next.receipts import ReceiptRun, receipt_paths


class ReceiptAtomicWriteTests(unittest.TestCase):
    def test_interrupted_record_leaves_no_partial_receipt_and_retry_succeeds(self):
        with TemporaryDirectory() as tmp:
            run = ReceiptRun(Path(tmp))
            with patch("tbdy_next.receipts.os.rename", side_effect=OSError("simulated crash")), \
                    patch("tbdy_next.receipts.os.link", side_effect=OSError("simulated crash")):
                with self.assertRaises(OSError):
                    run.record("physical", {"status": "OK"}, input_sha256="a" * 64)
            self.assertEqual(receipt_paths(run.root), [])
            self.assertEqual(list(run.root.iterdir()), [])
            target = run.record("physical", {"status": "OK"}, input_sha256="a" * 64)
            paths = receipt_paths(run.root)
            self.assertEqual(paths, [target])
            record = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(record["stage"], "physical")
            self.assertIn("receipt_sha256", record)

    def test_existing_receipt_is_never_overwritten(self):
        with TemporaryDirectory() as tmp:
            run = ReceiptRun(Path(tmp))
            run.record("physical", {"status": "OK"}, input_sha256="a" * 64)
            sentinel = run.root / "02-physical.json"
            sentinel.write_text("sentinel", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                run.record("physical", {"status": "OK"}, input_sha256="a" * 64)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "sentinel")

    def test_store_archive_small_payload_atomic_and_exclusive(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "input.source"
            raw = b"small-payload"
            with patch("tbdy_next.archive_blobs.os.rename", side_effect=OSError("crash")), \
                    patch("tbdy_next.archive_blobs.os.link", side_effect=OSError("crash")):
                with self.assertRaises(OSError):
                    store_archive(target, raw)
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(tmp).iterdir()), [])
            store_archive(target, raw)
            self.assertEqual(target.read_bytes(), raw)
            with self.assertRaises(FileExistsError):
                store_archive(target, raw)


if __name__ == "__main__":
    unittest.main()