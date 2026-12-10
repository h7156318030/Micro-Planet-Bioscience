"""Spreadsheets as the page shows them."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from biomni_ui.results import sheet_view as sv


class Shown(unittest.TestCase):
    def test_numbers_follow_their_formats(self):
        cases = ((0.1234, "0.0%", "12.3%"), (1234567.5, "#,##0.00", "1,234,567.50"), (3.0, "General", "3"), (0.1 + 0.2, "General", "0.3"), (1500, '"¥"#,##0', "¥1,500"),
                 (12000.0, "0.00E+00", "1.20E+04"), (7, "General", "7"), (True, "General", "TRUE"), (None, "General", ""))
        for value, fmt, wanted in cases:
            self.assertEqual(sv.shown(value, fmt), wanted, (value, fmt))
        self.assertEqual(sv.shown(dt.datetime(2026, 11, 26)), "2026-11-26")
        self.assertEqual(sv.shown(dt.datetime(2026, 11, 26, 8, 5)), "2026-11-26 08:05")


class Views(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def book(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "临床数据"
        ws.append(["药物", "ORR", "人数"])
        ws["A1"].font = Font(bold=True)
        ws["A1"].fill = PatternFill("solid", fgColor="FFDDEBF7")
        for i in range(1, 1201):
            ws.append([f"药物{i}", i / 1000, i])
        ws["B2"].number_format = "0.0%"
        ws.merge_cells("A1203:C1203")
        ws["A1203"] = "合计说明"
        ws["A1203"].alignment = Alignment(horizontal="center")
        ws.column_dimensions["A"].width = 30
        ws.freeze_panes = "B2"
        other = wb.create_sheet("公式")
        other["A1"] = "=1+1"
        hidden = wb.create_sheet("隐藏")
        hidden.sheet_state = "hidden"
        path = self.root / "t.xlsx"
        wb.save(path)
        return path

    def test_a_page_of_rows_with_looks_widths_merges_and_sheets(self):
        path = self.book()
        first = sv.view(path)
        self.assertEqual([s["name"] for s in first["sheets"]], ["临床数据", "公式", "隐藏"])
        self.assertEqual((first["sheet"], first["start"], len(first["rows"]), first["total_rows"], first["total_cols"]), ("临床数据", 0, 500, 1203, 3))
        head = first["rows"][0][0]
        self.assertEqual(head[0], "药物")
        self.assertEqual(first["styles"][head[1]], {"b": 1, "bg": "#DDEBF7"})
        self.assertEqual(first["rows"][1][1][0], "0.1%")
        self.assertEqual(first["widths"][0], 215)
        self.assertEqual(first["frozen"], {"row": 1, "col": 1})
        self.assertEqual(first["merges"], [])
        last = sv.view(path, "临床数据", start=1000)
        self.assertEqual(last["merges"], [[1202, 0, 1202, 2]])
        self.assertEqual(len(last["rows"]), 203)

    def test_a_search_looks_through_the_whole_sheet_and_a_formula_without_a_value_is_shown(self):
        path = self.book()
        self.assertEqual(sv.view(path, query="药物1199")["hits"], [[1199, 0]])
        self.assertEqual(sv.view(path, "公式")["rows"], [["=1+1"]])

    def test_csv_in_the_old_chinese_encoding_and_a_file_that_changed(self):
        path = self.root / "g.csv"
        path.write_bytes("基因,值\nBRCA1,2".encode("gbk"))
        self.assertEqual(sv.view(path)["rows"], [["基因", "值"], ["BRCA1", "2"]])
        path.write_text("a,b\n1,2\n3,4", encoding="utf-8")
        self.assertEqual(sv.view(path)["total_rows"], 3)

    def test_a_file_that_states_a_wrong_used_range_is_still_read_whole(self):
        import re
        import zipfile

        wb = openpyxl.Workbook()
        for i in range(20):
            wb.active.append([i, f"=A{i + 1}*2"])
        good = self.root / "good.xlsx"
        wb.save(good)
        bad = self.root / "bad.xlsx"
        with zipfile.ZipFile(good) as src, zipfile.ZipFile(bad, "w") as out:
            for name in src.namelist():
                data = src.read(name)
                if name == "xl/worksheets/sheet1.xml":
                    data = re.sub(rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="A1"/>', data)
                out.writestr(name, data)
        view = sv.view(bad)
        self.assertEqual((view["total_rows"], view["rows"][19][1]), (20, "=A20*2"))

    def test_other_files_are_refused(self):
        path = self.root / "x.docx"
        path.write_bytes(b"PK")
        with self.assertRaises(ValueError):
            sv.view(path)


if __name__ == "__main__":
    unittest.main()
