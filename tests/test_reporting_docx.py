"""S8 slice v0: Word projection is a pure, honest projection of sealed results."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

HAS_DOCX = importlib.util.find_spec("docx") is not None

SUMMARY = {
    "run_id": "RUN-test",
    "model": "C:\\models\\B-BLOK_Revised_Rev1.$et",
    "engineering_release": "NOT_READY",
    "provenance": {"results_sha256": "f" * 64},
}


@unittest.skipUnless(HAS_DOCX, "optional docx-report dependency not installed")
class DocxProjectionTests(unittest.TestCase):
    def _template(self, directory: Path) -> Path:
        import docx

        document = docx.Document()
        document.add_paragraph("Proje: [PROJE ADI] Blok: [BLOK ADI]")
        document.add_paragraph("Yükseklik [X.XX] m — [Henüz Çözüm Yok]")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "[PROJE ADI]"
        table.cell(0, 1).text = "[Eklenecek]"
        path = directory / "template.docx"
        document.save(str(path))
        return path

    def test_identity_tokens_filled_verbatim_from_sealed_summary(self):
        from tbdy_next.reporting_docx import render_docx_projection
        import docx

        with TemporaryDirectory() as tmp:
            template = self._template(Path(tmp))
            out = Path(tmp) / "out.docx"
            report = render_docx_projection(SUMMARY, template, out)
            document = docx.Document(str(out))
            self.assertEqual(document.paragraphs[0].text,
                             "Proje: B-BLOK_Revised_Rev1 Blok: B-BLOK_Revised_Rev1")
            self.assertEqual(document.tables[0].cell(0, 0).text, "B-BLOK_Revised_Rev1")
            self.assertEqual(report["filled"]["[PROJE ADI]"], "B-BLOK_Revised_Rev1")
            self.assertEqual(report["run_id"], "RUN-test")
            self.assertEqual(report["results_sha256"], "f" * 64)
            self.assertEqual(report["engineering_release"], "NOT_READY")

    def test_unmapped_tokens_stay_visible_and_are_counted(self):
        from tbdy_next.reporting_docx import render_docx_projection
        import docx

        with TemporaryDirectory() as tmp:
            template = self._template(Path(tmp))
            out = Path(tmp) / "out.docx"
            report = render_docx_projection(SUMMARY, template, out)
            document = docx.Document(str(out))
            self.assertIn("[X.XX]", document.paragraphs[1].text)
            self.assertIn("[Henüz Çözüm Yok]", document.paragraphs[1].text)
            self.assertEqual(document.tables[0].cell(0, 1).text, "[Eklenecek]")
            self.assertEqual(report["unfilled"]["[X.XX]"], 1)
            self.assertEqual(report["unfilled"]["[Henüz Çözüm Yok]"], 1)
            self.assertEqual(report["unfilled"]["[Eklenecek]"], 1)
            self.assertNotIn("[X.XX]", report["filled"])

    def test_missing_model_identity_fills_nothing(self):
        from tbdy_next.reporting_docx import render_docx_projection
        import docx

        with TemporaryDirectory() as tmp:
            template = self._template(Path(tmp))
            out = Path(tmp) / "out.docx"
            report = render_docx_projection({"run_id": "RUN-x"}, template, out)
            self.assertEqual(report["filled"], {})
            document = docx.Document(str(out))
            self.assertIn("[PROJE ADI]", document.paragraphs[0].text)

    def test_template_file_is_not_modified(self):
        from tbdy_next.reporting_docx import render_docx_projection

        with TemporaryDirectory() as tmp:
            template = self._template(Path(tmp))
            before = template.read_bytes()
            render_docx_projection(SUMMARY, template, Path(tmp) / "out.docx")
            self.assertEqual(template.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()