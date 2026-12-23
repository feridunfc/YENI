"""Tests for CLI named rebar preset loading and reporting.py modular split."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
from unittest import TestCase

from tbdy_next import reporting, reporting_column_bank, reporting_modal
from tbdy_next.engineering.cli_adapter import _load_selection_arg
from tbdy_next.engineering.rebar_presets import get_beam_preset, get_column_preset


class CliRebarPresetsAndSplitTests(TestCase):
    def test_load_selection_arg_supports_default_bare_prefix_json_and_fails_closed(self) -> None:
        self.assertIsNone(_load_selection_arg(None, "beam"))
        self.assertEqual(
            _load_selection_arg("default", "beam"),
            get_beam_preset("DEFAULT_BASELINE"),
        )
        self.assertEqual(
            _load_selection_arg("TBDY_DUCTILE_BEAM_16_10_80_4LEG", "beam"),
            get_beam_preset("TBDY_DUCTILE_BEAM_16_10_80_4LEG"),
        )
        self.assertEqual(
            _load_selection_arg("preset:ETEX_REFERENCE_BEAM_16_10_100_4LEG", "beam"),
            get_beam_preset("ETEX_REFERENCE_BEAM_16_10_100_4LEG"),
        )
        self.assertEqual(
            _load_selection_arg("TBDY_DUCTILE_COLUMN_14_12_75", "column"),
            get_column_preset("TBDY_DUCTILE_COLUMN_14_12_75"),
        )
        with self.assertRaisesRegex(ValueError, "UNKNOWN_REBAR_PRESET"):
            _load_selection_arg("preset:NO_SUCH_PRESET", "beam")
        with self.assertRaisesRegex(ValueError, "UNKNOWN_REBAR_PRESET"):
            _load_selection_arg("preset:NO_SUCH_PRESET", "column")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "custom_beam.json"
            p.write_text(
                json.dumps({"stirrup_confinement": {"diameter_mm": 10, "spacing_mm": 90.0, "legs": 4}}),
                encoding="utf-8",
            )
            loaded = _load_selection_arg(str(p), "beam")
            assert loaded is not None
            self.assertEqual(loaded["stirrup_confinement"]["spacing_mm"], 90.0)
            self.assertEqual(loaded["stirrup_confinement"]["legs"], 4)

    def test_reporting_reexports_and_line_count_guard(self) -> None:
        self.assertIs(reporting.build_column_bank_html, reporting_column_bank.build_column_bank_html)
        self.assertIs(reporting._column_cage_svg, reporting_column_bank._column_cage_svg)
        self.assertIs(reporting._tsc_spectrum_parameters, reporting_modal.tsc_spectrum_parameters)
        self.assertIs(reporting._dominant_modal_periods, reporting_modal.dominant_modal_periods)

        rep_path = Path(__file__).resolve().parents[1] / "src" / "tbdy_next" / "reporting.py"
        line_count = len(rep_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 5150, f"reporting.py grew back to {line_count} lines")
