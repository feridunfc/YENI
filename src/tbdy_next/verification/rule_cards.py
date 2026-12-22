"""Leaf loader and fail-closed lookup for TS500/TBDY normative rule cards."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Mapping

DATA_PATH = Path(__file__).parent / "data" / "RULE_CARDS.json"


class RuleCardError(ValueError):
    """Raised when a required normative rule card is missing or unqualified."""


@lru_cache(maxsize=1)
def load_rule_cards() -> dict[str, dict[str, Any]]:
    """Load and validate rule cards keyed by ``rule_id``."""
    try:
        payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuleCardError(f"RULE_CARDS_LOAD_FAILED:{exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("rules"), list):
        raise RuleCardError("RULE_CARDS_SCHEMA_INVALID")
    indexed: dict[str, dict[str, Any]] = {}
    for entry in payload["rules"]:
        if not isinstance(entry, Mapping):
            raise RuleCardError("RULE_CARD_ENTRY_NOT_MAPPING")
        rule_id = entry.get("rule_id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            raise RuleCardError("RULE_CARD_ID_INVALID")
        if rule_id in indexed:
            raise RuleCardError(f"RULE_CARD_ID_DUPLICATE:{rule_id}")
        indexed[rule_id] = dict(entry)
    return indexed


def require_rule_card(
    rule_id: str,
    *,
    cards: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return a compact provenance binding or raise ``RuleCardError``."""
    catalog = load_rule_cards() if cards is None else cards
    card = catalog.get(rule_id) if isinstance(catalog, Mapping) else None
    if (
        not isinstance(card, Mapping)
        or not isinstance(card.get("standard_ref"), str)
        or not card["standard_ref"].strip()
        or not isinstance(card.get("decision"), str)
        or not card["decision"].strip()
    ):
        raise RuleCardError(f"RULE_CARD_MISSING_OR_UNQUALIFIED:{rule_id}")
    return {
        "rule_card_id": str(card["rule_id"]),
        "standard_ref": str(card["standard_ref"]),
        "normative_status": str(card.get("normative_status") or "UNSPECIFIED"),
        "clause_excerpt_ref": card.get("clause_excerpt_ref"),
    }


def rule_card_binding(
    rule_id: str,
    *,
    cards: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Non-raising wrapper returning ``(binding, error_message)``."""
    try:
        return require_rule_card(rule_id, cards=cards), None
    except RuleCardError as exc:
        return None, str(exc)
