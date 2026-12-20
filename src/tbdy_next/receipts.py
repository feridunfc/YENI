"""Small append-only on-disk stage receipts. No generic event bus or database."""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import uuid

from .archive_blobs import PACK_THRESHOLD, store_archive
from .canonical import legacy_newline_bytes
from typing import Any, Mapping


def canonical_bytes(value: Mapping[str, Any]) -> bytes:
    # Frozen historical receipt envelope: trailing newline; NaN was tolerated
    # here before the canonical layer existed, so that exact behavior is kept.
    return legacy_newline_bytes(value, allow_nan=True)


def receipt_paths(directory: Path) -> list[Path]:
    """Return numbered receipts in append order, rejecting ambiguous ordinals."""
    by_index = {}
    for path in directory.glob("[0-9]*-*.json"):
        prefix = path.stem.partition("-")[0]
        if not prefix.isascii() or not prefix.isdecimal():
            continue
        index = int(prefix)
        if index in by_index:
            raise ValueError(f"DUPLICATE_RECEIPT_INDEX:{index}")
        by_index[index] = path
    return [by_index[index] for index in sorted(by_index)]


class ReceiptRun:
    def __init__(self, root: Path):
        self.run_id = "RUN-" + uuid.uuid4().hex
        self.root = Path(root) / self.run_id
        self.root.mkdir(parents=True, exist_ok=False)
        self._counter = 0
        self.listing_steps = []
        self.modal_timestamp = None
        self.stage_graph = None
        self.supplemental_inputs: dict[str, Any] | None = None
        self.drift_reference_comparison: dict | None = None
        self.drift_member_request: dict | None = None
        self.equivalent_static_tables: dict | None = None
        self.equivalent_static_export: bytes | None = None

    def archive_input(self, payload: bytes, *, expected_sha256: str) -> Path:
        """Keep original uploaded input locally; never commit it to the public repo."""
        if sha256(payload).hexdigest() != expected_sha256:
            raise ValueError("Source input SHA-256 mismatch")
        target = self.root / "input.source"
        store_archive(target, payload, digest=expected_sha256)
        return target

    def record(self, stage: str, payload: Mapping[str, Any], *, input_sha256: str,
               receipt_schema: str | None = None) -> Path:
        if self.stage_graph is not None:
            self.stage_graph.validate(stage, payload, input_sha256)
        record = {
            "run_id": self.run_id,
            "stage": stage,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "input_sha256": input_sha256,
            "payload": dict(payload),
        }
        if receipt_schema is not None:
            record["receipt_schema"] = receipt_schema
        record["receipt_sha256"] = sha256(canonical_bytes(record)).hexdigest()
        if stage == "engine-results":
            body = canonical_bytes(record["payload"])
            if len(body) >= PACK_THRESHOLD:
                digest = sha256(body).hexdigest()
                store_archive(self.root / "engine-results.payload", body, digest=digest)
                record["payload"] = {"archived_payload_sha256": digest}
        target = self.root / f"{self._counter+1:02d}-{stage.lower()}.json"
        if target.exists():
            raise FileExistsError(f"Receipt already published: {target.name}")
        body = json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        with NamedTemporaryFile(dir=self.root, delete=False, suffix=".tmp") as temp:
            pending = Path(temp.name)
        try:
            with pending.open("w", encoding="utf-8") as stream:
                stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
            # On Windows rename is atomic and fails if a concurrent writer published first.
            if os.name == "nt":
                os.rename(pending, target)
            else:
                os.link(pending, target)
                pending.unlink()
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
        self._counter += 1
        if self.stage_graph is not None:
            self.stage_graph.accepted(stage, payload)
        self.listing_steps.append({"stage": stage, "status": payload.get("status"), "receipt_sha256": record["receipt_sha256"]})
        if stage == "modal":
            self.modal_timestamp = record["captured_at_utc"]
        return target
