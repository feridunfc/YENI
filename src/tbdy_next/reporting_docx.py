"""Pure Word projection of sealed engineer-summary results (S8 slice v0).

Single-owner discipline: this module performs NO calculation. Every filled value
comes verbatim from the sealed summary payload; tokens without a sealed source
stay visibly unfilled and are counted in the fill report. Section-to-stage
mapping and table population are later slices; v0 fills identity tokens only.
Requires the optional ``docx-report`` dependency group (python-docx).
"""
from __future__ import annotations

from pathlib import Path
import re

TOKEN_RE = re.compile(r"\[[^\[\]]{1,60}\]")
SCHEMA = "tbdy.next.docx-projection.v0"


def identity_token_map(summary: dict) -> dict[str, str]:
    """Map identity tokens from the sealed model identity only."""
    model = str(summary.get("model") or "")
    base = Path(model.replace("\\", "/")).name
    stem = base.split(".")[0] if base else ""
    if not stem:
        return {}
    return {"[PROJE ADI]": stem, "[BLOK ADI]": stem}


def _iter_paragraphs(document):
    yield from document.paragraphs
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def render_docx_projection(summary: dict, template_path, out_path) -> dict:
    """Fill mapped tokens in a copy of the template; report filled/unfilled.

    The template file is never modified. Unmapped tokens (including status
    markers such as '[Henüz Çözüm Yok]') are preserved verbatim so missing
    results remain visible instead of being fabricated.
    """
    import docx  # optional dependency: docx-report

    mapping = identity_token_map(summary)
    document = docx.Document(str(template_path))
    filled: dict[str, str] = {}
    unfilled: dict[str, int] = {}
    for para in _iter_paragraphs(document):
        text = para.text
        tokens = TOKEN_RE.findall(text)
        if not tokens:
            continue
        new = text
        for tok in tokens:
            if tok in mapping:
                new = new.replace(tok, mapping[tok])
                filled[tok] = mapping[tok]
            else:
                unfilled[tok] = unfilled.get(tok, 0) + 1
        if new != text:
            # v0 rewrite keeps the first run's formatting; mixed-run formatting
            # inside a token paragraph is not preserved (documented limitation).
            for i, run in enumerate(para.runs):
                run.text = new if i == 0 else ""
    document.save(str(out_path))
    return {
        "schema": SCHEMA,
        "run_id": summary.get("run_id"),
        "results_sha256": (summary.get("provenance") or {}).get("results_sha256"),
        "template": str(template_path),
        "output": str(out_path),
        "filled": filled,
        "unfilled": unfilled,
        "engineering_release": summary.get("engineering_release", "NOT_READY"),
    }