from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from openpyxl import load_workbook

from proface_guard.files import json_input, output, sha
from proface_guard.plan import Row, plan
from proface_guard.report import html_report
from proface_guard.sheet import read_book, write_book
from proface_guard.workflow import demo, preview, verify

ROW = Row("B1", "SL_0001", "label_1", "", 0, "=2+2", "中文", "Read only <>&")


class Sheets(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.book = self.root / "map.xlsx"
        write_book(self.book, [ROW], "a" * 64, chinese=True)

    def change(self, fn):
        book = load_workbook(self.book)
        try:
            fn(book)
            book.save(self.book)
        finally:
            book.close()

    def test_unicode_and_formula_like_label(self):
        self.assertEqual(read_book(self.book), ([ROW], "a" * 64))
        self.change(lambda b: b["Changes"].__setitem__("G2", "计数加五"))
        self.assertEqual(read_book(self.book)[0][0].new, "计数加五")

    def test_no_clobber(self):
        before = sha(self.book)
        with self.assertRaises(FileExistsError):
            write_book(self.book, [replace(ROW, new="overwrite")])
        with self.assertRaises(FileExistsError):
            output(self.book, b"bad")
        self.assertEqual(sha(self.book), before)
        self.assertFalse(list(self.root.glob(".guard-*")))

    def test_formula(self):
        self.change(lambda b: b["Changes"].__setitem__("G2", "=2+2"))
        with self.assertRaisesRegex(ValueError, "literal"):
            read_book(self.book)

    def test_link(self):
        self.change(lambda b: setattr(b["Changes"]["G2"], "hyperlink", "https://example.org/"))
        with self.assertRaisesRegex(ValueError, "External"):
            read_book(self.book)

    def test_hidden_column(self):
        self.change(lambda b: setattr(b["Changes"].column_dimensions["G"], "hidden", True))
        with self.assertRaisesRegex(ValueError, "Unhide"):
            read_book(self.book)

    def test_numeric_address(self):
        self.change(lambda b: b["Changes"].__setitem__("G2", 1234))
        with self.assertRaisesRegex(ValueError, "text cells"):
            read_book(self.book)

    def test_unknown_sheet(self):
        self.change(lambda b: b.create_sheet("Hidden"))
        with self.assertRaisesRegex(ValueError, "Changes"):
            read_book(self.book)

    def test_extra_column(self):
        self.change(lambda b: b["Changes"].__setitem__("I4", "discarded?"))
        with self.assertRaisesRegex(ValueError, "outside"):
            read_book(self.book)

    def test_structural_edit(self):
        self.change(lambda b: b["Changes"].merge_cells("A2:B2"))
        with self.assertRaisesRegex(ValueError, "literal"):
            read_book(self.book)

    def test_extra_binary_or_bad_file(self):
        with ZipFile(self.book, "a") as z:
            z.writestr("xl/vbaProject.bin", b"invalid")
        with self.assertRaisesRegex(ValueError, "plain"):
            read_book(self.book)
        bad = self.root / "bad.xlsx"
        bad.write_bytes(b"INVALID")
        with self.assertRaisesRegex(ValueError, "archive"):
            read_book(bad)

    def test_fingerprint(self):
        self.change(lambda b: b["Source"].__setitem__("B1", "anything"))
        with self.assertRaisesRegex(ValueError, "hash"):
            read_book(self.book)

    def test_json_input(self):
        for i, raw in enumerate(['{"n":1,"n":2}', '{"n":NaN}', '{"n":Infinity}']):
            path = self.root / f"{i}.json"
            path.write_text(raw, encoding="utf8")
            with self.assertRaises(ValueError):
                json_input(path)

    def test_html_escape_and_error_path(self):
        report = plan([replace(ROW, new="<script>evil()</script>")], excluded=["<a>"])
        report["rows"][0].update(reference_status="wrong", reference_target="<img src=x>",
                                 issues=["test"])
        for status in ("preview", "failed"):
            raw = html_report(dict(report, status=status, errors=["<b>"]))
            self.assertNotIn("<script>", raw)
            self.assertNotIn("<img", raw)
            self.assertIn("&lt;img src=x&gt;", raw)
            self.assertIn("&lt;script&gt;", raw)
            self.assertIn("default-src 'none'", raw)
            self.assertIn("&lt;a&gt;", raw)

    def test_demo_and_readback_difference(self):
        folder = self.root / "offline"
        result = demo(folder)
        self.assertEqual(result["start_here"], "index.en.html")
        self.assertTrue((folder / result["start_here"]).is_file())
        original = (folder / "field-map.xlsx").read_bytes()
        with self.assertRaises(FileExistsError):
            demo(folder)
        self.assertEqual(original, (folder / "field-map.xlsx").read_bytes())
        self.assertEqual([result[t] for t in ("changes", "blocked", "mismatches")], [6, 3, 0])
        expected = folder / "changes.xlsx"
        with self.assertRaises(FileExistsError):
            preview(expected, folder)
        observed = folder / "sample-readback.xlsx"
        rows, _ = read_book(observed)
        rows[0] = replace(rows[0], old="[PLC1]D500")
        bad = folder / "other.xlsx"
        write_book(bad, rows)
        review = self.root / "review"
        report = verify(expected, bad, review)
        self.assertEqual((report["status"], report["mismatches"]), ("failed", 1))
        self.assertEqual(json_input(review / "report.json")["rows"][0]["actual"], "[PLC1]D500")
        self.assertIn("D500", (review / "report.html").read_text(encoding="utf8"))
