"""The office plugin (plugins/office/tools.py): PDF pages, merging, page images, tables out of PDFs, table conversion, Pandoc
conversion and adding sections to a Word file. The files are made in a temporary folder that each test enters and leaves."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from biomni_ui.skills import plugins

plugins.capability_module("office")  # the office plugin: its tools live in plugins/office/tools.py
d = sys.modules["biomni_plugin_office_code"]


def make_pdf(path, pages):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    for i in range(pages):
        c.drawString(72, 760, f"Page {i + 1} of the test document")
        c.showPage()
    c.save()


class InTempFolder(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._tmp.cleanup)
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        self.addCleanup(os.chdir, self._cwd)


class PageLists(unittest.TestCase):
    def test_page_lists_read_ranges_and_single_pages(self):
        self.assertEqual(d._pages("", 4), [0, 1, 2, 3])
        self.assertEqual(d._pages("1-2, 4", 5), [0, 1, 3])
        self.assertEqual(d._pages("3-", 4), [2, 3])
        self.assertEqual(d._pages("2,2,1", 3), [1, 0])  # a repeated page is kept once

    def test_a_page_outside_the_document_or_an_unreadable_list_is_refused(self):
        with self.assertRaises(ValueError):
            d._pages("9", 4)
        with self.assertRaises(ValueError):
            d._pages("x-y", 4)


class Pdfs(InTempFolder):
    def test_merge_pages_and_images(self):
        make_pdf("a.pdf", 2)
        make_pdf("b.pdf", 3)
        self.assertIn("5 pages", d.pdf_merge(["a.pdf", "b.pdf"], filename="joined"))
        self.assertIn("2 of 5", d.pdf_pages("joined.pdf", "1,4", filename="some"))
        from PyPDF2 import PdfReader

        self.assertEqual(len(PdfReader("some.pdf").pages), 2)
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("pymupdf (_extra DLL) cannot load in this environment")
        msg = d.pdf_to_images("joined.pdf", "1-2", dpi=60, out_dir="pages")
        self.assertIn("Drew 2 page(s)", msg)
        self.assertTrue(Path("pages/joined_p001.png").exists())

    def test_a_missing_file_is_reported_not_raised(self):
        with self.assertRaises(ValueError):
            d.pdf_pages("missing.pdf")

    def test_tables_from_a_pdf_are_written_as_text_per_sheet(self):
        from openpyxl import load_workbook
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

        table = Table([["Gene", "Count"], ["TP53", "=1+1"], ["BRCA1", "12"]])
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black)]))
        SimpleDocTemplate("tables.pdf", pagesize=A4).build([table])
        msg = d.pdf_tables("tables.pdf", filename="genes")
        self.assertIn("genes.xlsx", msg, msg)
        ws = load_workbook("genes.xlsx").worksheets[0]
        values = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(values[0], ["Gene", "Count"])
        self.assertEqual(values[1][0], "TP53")
        self.assertEqual(ws.cell(row=2, column=2).data_type, "s")  # text that looks like a formula stays text


class Tables(InTempFolder):
    def test_csv_to_excel_and_json_keeps_chinese(self):
        Path("samples.csv").write_text("名称,数量\n甲,3\n乙,5\n", encoding="utf-8")
        self.assertIn("2 rows", d.convert_table("samples.csv", "xlsx", filename="samples"))
        self.assertIn("Converted", d.convert_table("samples.xlsx", "json", filename="samples_json"))
        rows = json.loads(Path("samples_json.json").read_text(encoding="utf-8"))
        self.assertEqual(rows[0]["名称"], "甲")

    def test_csv_to_tsv_writes_tabs(self):
        Path("samples.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.assertIn("Converted", d.convert_table("samples.csv", "tsv", filename="samples_tab"))
        self.assertIn("\t", Path("samples_tab.tsv").read_text(encoding="utf-8-sig"))

    def test_an_unknown_output_format_is_refused(self):
        Path("x.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.assertIn("Choose", d.convert_table("x.csv", "pdf"))


class Documents(InTempFolder):
    def test_pandoc_missing_is_said_plainly(self):
        Path("draft.md").write_text("# Title\n\ntext\n", encoding="utf-8")
        with mock.patch.object(d, "_pandoc", return_value=None):
            self.assertIn("Pandoc is not installed", d.convert_document("draft.md", "docx"))

    def test_markdown_becomes_word_when_pandoc_is_present(self):
        if d._pandoc() is None:
            self.skipTest("Pandoc is not installed here")
        Path("draft.md").write_text("# Title\n\nA paragraph.\n\n- one\n- two\n", encoding="utf-8")
        msg = d.convert_document("draft.md", "docx", filename="draft")
        self.assertIn("draft.docx", msg)
        from docx import Document

        self.assertIn("Title", [p.text for p in Document("draft.docx").paragraphs])

    def test_sections_are_added_to_a_copy_and_the_original_is_kept(self):
        from docx import Document

        base = Document()
        base.add_heading("Protocol", level=1)
        base.add_paragraph("Existing text.")
        base.save("protocol.docx")
        before = Path("protocol.docx").read_bytes()
        msg = d.docx_append(
            "protocol.docx",
            [{"heading": "Results", "level": 2, "text": "Found it.\n- first\n- second", "table": [["Gene", "n"], ["TP53", "3"]]}],
            filename="protocol_v2",
        )
        self.assertIn("1 added heading", msg)
        self.assertEqual(Path("protocol.docx").read_bytes(), before)
        copy = Document("protocol_v2.docx")
        texts = [p.text for p in copy.paragraphs]
        self.assertIn("Results", texts)
        self.assertIn("Found it.", texts)
        self.assertEqual(copy.tables[0].cell(1, 0).text, "TP53")


class Schemas(unittest.TestCase):
    def test_every_tool_has_a_unique_name_the_module_and_described_parameters(self):
        names = [s["name"] for s in d.SCHEMAS]
        self.assertEqual(len(set(names)), len(names))
        for s in d.SCHEMAS:
            self.assertTrue(s["description"])
            for p in s["required_parameters"] + s["optional_parameters"]:
                self.assertTrue(p["description"], (s["name"], p["name"]))


if __name__ == "__main__":
    unittest.main()
