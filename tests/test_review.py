"""Regression tests for workbook completeness, device names and evidence scope."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import BytesIO, StringIO, TextIOWrapper
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

from proface_guard.cli import main
from proface_guard.files import sha
from proface_guard.mcp import Server
from proface_guard.native import inventory
from proface_guard.plan import Row, audit, fixture_readback, plan
from proface_guard.report import html_report
from proface_guard.sheet import PRINT_REL, PRINT_TYPE, read_book, write_book
from proface_guard.workflow import demo, preview, report_page, summary, verify
from tests.test_guard import simulated

A = Row("B1", "A", "word_address", "MIT_SLMP", 16, "[PLC1]D100", "[PLC1]D300")
B = replace(A, part="B", old=A.new, new="")
C = replace(B, old="[PLC1]D350")


def change(path, action):
    book = load_workbook(path)
    try:
        action(book)
        book.save(path)
    finally:
        book.close()


class SpreadsheetReview(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.book = self.root / "map.xlsx"
        self.actual = self.root / "observed.xlsx"
        write_book(self.book, [A, C], "a" * 64, chinese=True)
        write_book(self.actual, fixture_readback([A, C]), "b" * 64)
        self.server = Server(self.root)
        self.server.request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})

    def call(self, name, **args):
        request = dict(jsonrpc="2.0", id=2, method="tools/call",
                       params=dict(name="guard_" + name, arguments=args))
        return self.server.request(request)["result"]

    def test_batch_error_pages_are_independent_of_row_filters(self):
        folder = self.root / "failed"
        ref = self.root / "unknown.xlsx"
        book = Workbook()
        book.active.append(["old", "new"])
        for i in range(12):
            book.active.append([f"D{700+i}", f"D{800+i}"])
        book.save(ref)
        book.close()
        full = preview(self.book, folder, reference=ref)
        self.assertEqual((full["status"], full["blocked"], full["batch_errors"]), ("blocked", 0, 12))
        path = "failed/report.json"
        args = dict(report=path, view="issues", where={"screen": "B99"}, limit=10)
        first = self.call("report", **args)["structuredContent"]
        self.assertEqual((first["report_status"], first["total"], first["batch_errors"]), ("blocked", 0, 12))
        # The batch also has one uncovered edit outside the filtered screen.
        self.assertEqual((first["issue_count"], first["review_count"], first["needs_review"]), (13, 1, True))
        self.assertEqual((first["results"], first["next_offset"]), ([], 10))
        last = self.call("report", **args, offset=10)["structuredContent"]
        self.assertEqual(last["errors"], full["errors"][10:])
        self.assertEqual(first["errors"] + last["errors"], full["errors"])
        self.assertIsNone(last["next_offset"])
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["report", str(self.root / path), "--limit", "12"]), 0)
        page = json.loads(out.getvalue())
        self.assertEqual(page["errors_count"], 12)
        self.assertEqual(page["errors"], full["errors"])
        self.assertIn("Batch errors · 12", (folder / "report.html").read_text(encoding="utf8"))

    def test_rows_and_batch_errors_page_without_repeating_either(self):
        folder = self.root / "pages"
        report = preview(self.book, folder)
        path = folder / "report.json"
        for count in (0, 1, 10, 11, 12):
            errors = [str(i) for i in range(count)]
            report.update(errors=errors, status="blocked" if count else "preview")
            path.write_text(json.dumps(report), encoding="utf8")
            for limit in (1, 10, 50):
                with self.subTest(count=count, limit=limit):
                    got, cells, offset = [], [], 0
                    while offset is not None:
                        page = report_page(path, view="all", offset=offset, limit=limit)
                        got.extend(page["errors"])
                        cells.extend(item["cell"] for item in page["results"])
                        self.assertIn(page["next_offset"], (None, offset + limit))
                        offset = page["next_offset"]
                    self.assertEqual((got, cells), (errors, ["G2", "G3"]))

    def test_address_evidence_and_reference_status_in_report(self):
        demo(self.root / "trial")
        folder = self.root / "checked"
        report = preview(self.root / "trial/changes.xlsx", folder,
                         reference=self.root / "trial/address-map.xlsx")
        self.assertTrue(report["needs_review"])
        for view in ("all", "changes"):
            rows = self.call("report", report="checked/report.json", view=view)["structuredContent"]["results"]
            self.assertEqual(rows[0]["reference_status"], "matched")
            for name in ("driver", "width", "radix"):
                self.assertEqual(rows[0][name], report["rows"][0][name])
            self.assertEqual((rows[0]["driver"], rows[0]["width"], rows[0]["radix"]), ("MIT_SLMP", 32, 10))
            self.assertEqual(rows[3]["reference_status"], "uncovered")
            self.assertNotIn("radix", rows[3])
        html = (folder / "report.html").read_text(encoding="utf8")
        self.assertIn("缺依据 4", html)
        self.assertIn('href="#G5"', html)
        self.assertIn("未做独立核对", (self.root / "trial/preview/report.html").read_text(encoding="utf8"))

    def test_uncovered_change_counts_as_one_issue_in_every_view(self):
        demo(self.root / "trial")
        args = dict(workbook="trial/changes.xlsx", folder="checked", reference="trial/address-map.xlsx")
        concise = self.call("preview", **args)["structuredContent"]
        self.assertEqual((concise["blocked"], len(concise["issue_rows"])), (0, 4))
        self.assertEqual(concise["issue_count"], 4)
        file = self.root / "checked/report.json"
        doc = json.loads(file.read_bytes())
        self.assertEqual(doc["issue_count"], 4)
        self.assertIn('人工核对 · Review', file.with_suffix(".html").read_text(encoding="utf8"))
        page = self.call("report", report="checked/report.json", where={"screen": "B99"})["structuredContent"]
        self.assertEqual((page["total"], page["results"], page["next_offset"]), (0, [], None))
        self.assertEqual((page["issue_count"], page["review_count"], page["needs_review"]), (4, 4, True))
        self.assertEqual(page["recorded_kind"], "spreadsheet_preview")
        self.assertNotIn("approval", page)
        with redirect_stdout(StringIO()) as stream:
            rc = main(["preview", str(self.root / args["workbook"]), str(self.root / "cli"),
                       "--reference", str(self.root / args["reference"])])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(stream.getvalue())["issue_count"], 4)

    def test_findings_deduplicate_reviews_and_preserve_mismatches(self):
        rows = [A, replace(A, part="B", new="")]
        report = plan(rows)
        self.assertEqual(report["review_count"], 2)
        observed = fixture_readback(rows)
        for matches in (True, False):
            if not matches:
                observed[0] = replace(observed[0], old="[PLC1]D310")
            checked = audit(report, observed)
            checked["rows"][0]["review"] *= 2
            concise = summary(checked)
            self.assertEqual((concise["mismatches"], concise["issue_count"]), (int(not matches), 2))
            self.assertEqual(len(concise["issue_rows"]), 2)

    def test_issue_count_is_not_limited_by_summary_or_untrusted_totals(self):
        report = plan([replace(A, part=str(i), new="bad") for i in range(12)])
        report.update(errors=["batch error"], issue_count=0, review_count=999, needs_review=True,
                      verification_kind="unknown from disk", native_verified=True)
        concise = summary(report)
        self.assertEqual((len(concise["issue_rows"]), concise["issue_count"]), (8, 13))
        path = self.root / "report.json"
        path.write_text(json.dumps(report), encoding="utf8")
        page = report_page(path, limit=2)
        self.assertEqual((page["total"], page["issue_count"], page["review_count"]), (12, 13, 0))
        self.assertFalse(page["needs_review"])
        self.assertEqual(page["recorded_kind"], "unknown")
        self.assertNotIn("native_verified", page)

    def test_cli_json_preserves_unicode_in_redirected_reports(self):
        for encoding in ("cp1252", "gbk", "utf-8"):
            target = self.root / ("演示-" + encoding)
            with self.subTest(encoding=encoding), TextIOWrapper(
                    BytesIO(), encoding=encoding, write_through=True) as out:
                with redirect_stdout(out), redirect_stderr(StringIO()):
                    rc = main(["demo", str(target), "--zh"])
                self.assertEqual(rc, 0)
                raw = out.buffer.getvalue()
                self.assertEqual(json.loads(raw)["folder"], str(target))
                if encoding == "utf-8":
                    self.assertIn("演示".encode(), raw)
                self.assertTrue((target / "inventory.xlsx").is_file())

    def test_cli_json_preserves_address_and_error_on_legacy_streams(self):
        with (TextIOWrapper(BytesIO(), encoding="cp1252", write_through=True) as out,
              TextIOWrapper(BytesIO(), encoding="cp1252", write_through=True) as err,
              redirect_stdout(out), redirect_stderr(err)):
            self.assertEqual(main(["address", "MITFXETH", "[工位]X10", "1"]), 0)
            self.assertEqual(main(["address", "MITFXETH", "[工位]X8", "1"]), 2)
            self.assertEqual(json.loads(out.buffer.getvalue())["node"], "工位")
            failure = json.loads(err.buffer.getvalue())
            self.assertEqual(failure["type"], "ValueError")
            self.assertIn("[工位]X8", failure["error"])

    def test_retained_collision_and_deleted_owner(self):
        path = self.root / "collision.xlsx"
        write_book(path, [A, B])
        self.assertEqual(preview(path, self.root / "full")["blocked"], 2)
        change(path, lambda b: b["Changes"].delete_rows(3))
        dest = self.root / "missing"
        stdout = StringIO()
        with redirect_stdout(stdout):
            rc = main(["preview", str(path), str(dest)])
        self.assertEqual(rc, 1)
        summary = json.loads(stdout.getvalue())
        self.assertEqual(summary["status"], "blocked")
        self.assertEqual(summary["inventory_integrity"], "mismatch")
        self.assertTrue(summary["errors_count"])
        self.assertNotIn("approval", summary)
        html = (dest / "report.html").read_text(encoding="utf8")
        self.assertIn("清单", html)
        self.assertIn("整批拦截，未写入工程", html)
        self.assertNotIn('<tr class="edit">', html)
        res = self.call("preview", workbook=path.name, folder="mcp")
        self.assertTrue(res["isError"])
        self.assertEqual(res["structuredContent"]["status"], "blocked")

    def test_a_to_f_and_same_count_replacement(self):
        values = ["W2", "X", "base_address", "MIT_QETH", 32, "[PLC1]D390"]
        for column, value in zip("ABCDEF", values):
            with self.subTest(column=column):
                path = self.root / (column + ".xlsx")
                write_book(path, [A, C], chinese=False)
                change(path, lambda b: b["Changes"].__setitem__(column + "3", value))
                result = preview(path, self.root / column)
                self.assertEqual(result["inventory_integrity"], "mismatch")
                self.assertEqual(result["status"], "blocked")
                with self.assertRaises(ValueError):
                    read_book(path)

    def test_addition_and_duplicate(self):
        change(self.book, lambda b: b["Changes"].append(
            ["W1", "Extra", "label_1", "", 0, "Click", "Press", ""]))
        self.assertEqual(preview(self.book, self.root / "more")["status"], "blocked")
        change(self.actual, lambda b: b["Changes"].__setitem__("B3", "A"))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            preview(self.actual, self.root / "duplicate")

    def test_edit_new_values_and_reorder_whole_rows(self):
        def reorder(book):
            sheet = book["Changes"]
            for left, right in zip(sheet[2], sheet[3]):
                left.value, right.value = right.value, left.value
            sheet["G3"] = "[plc1]D400"
        change(self.book, reorder)
        result = preview(self.book, self.root / "sorted")
        self.assertEqual((result["status"], result["inventory_integrity"]), ("preview", "matched"))
        self.assertEqual(result["rows"][1]["new"], "[plc1]D400")
        self.assertEqual(result["rows"][1]["normalized"], "[PLC1]D00000400")
        self.assertFalse(result["native_verified"])

    def test_ordinary_empty_xlsx_folders_survive_resave(self):
        with ZipFile(self.book, "a") as archive:
            for name in ("_rels/", "docProps/", "xl/", "xl/_rels/", "xl/tables/", "xl/theme/",
                         "xl/worksheets/", "xl/worksheets/_rels/"):
                archive.writestr(name, b"")
        self.assertEqual(read_book(self.book)[0], [A, C])
        with ZipFile(self.book, "a") as archive:
            archive.writestr("xl/embeddings/", b"")
        with self.assertRaisesRegex(ValueError, "directory"):
            read_book(self.book)
        with ZipFile(self.actual, "a") as archive:
            archive.writestr("xl/", b"not an empty directory")
        with self.assertRaisesRegex(ValueError, "directory"):
            read_book(self.actual)

    def test_only_declared_worksheet_print_metadata_is_ignored(self):
        part = "xl/printerSettings/printerSettings1.bin"
        rels = "xl/worksheets/_rels/sheet1.xml.rels"

        def resave(filename, relationship=PRINT_REL, mime=PRINT_TYPE):
            target = self.root / filename
            with ZipFile(self.book) as source, ZipFile(target, "w") as dest:
                for name in source.namelist():
                    payload = source.read(name)
                    if name == "[Content_Types].xml":
                        declaration = f'<Default Extension="bin" ContentType="{mime}"/>'
                        payload = payload.replace(b"</Types>", declaration.encode() + b"</Types>")
                    elif name == rels and relationship:
                        link = (f'<Relationship Id="print" Type="{relationship}" '
                                'Target="../printerSettings/printerSettings1.bin"/>')
                        payload = payload.replace(b"</Relationships>", link.encode() + b"</Relationships>")
                    dest.writestr(name, payload)
                dest.writestr(part, b"opaque test print setup")
            return target

        self.assertEqual(read_book(resave("print.xlsx"))[0], [A, C])
        with self.assertRaisesRegex(ValueError, "printer settings"):
            read_book(resave("unlinked.xlsx", relationship=""))
        with self.assertRaisesRegex(ValueError, "printer settings"):
            read_book(resave("wrong-type.xlsx", mime="application/octet-stream"))
        with self.assertRaisesRegex(ValueError, "relationship"):
            read_book(resave("wrong-link.xlsx", relationship="other"))

    def test_metadata_not_trusted_when_damaged(self):
        change(self.book, lambda b: b["Source"].delete_rows(3))
        with self.assertRaisesRegex(ValueError, "Source"):
            read_book(self.book)
        change(self.actual, lambda b: b["Source"].__setitem__("B1", "c" * 64))
        report = preview(self.actual, self.root / "changed-origin")
        self.assertEqual(report["inventory_integrity"], "mismatch")
        self.assertEqual(report["status"], "blocked")

    def test_legacy_and_missing_source_are_explicit(self):
        change(self.book, lambda b: b["Source"].delete_rows(2, 10))
        change(self.actual, lambda b: b.remove(b["Source"]))
        self.assertEqual(read_book(self.book), ([A, C], "a" * 64))
        self.assertEqual(read_book(self.actual)[1], "")
        for i, path in enumerate((self.book, self.actual)):
            result = preview(path, self.root / str(i))
            self.assertEqual(result["inventory_integrity"], "unknown")
            self.assertIn("删行", result["scope"])
            self.assertFalse(result["native_verified"])
        dest = self.root / "legacy"
        result = verify(self.book, self.actual, dest)
        self.assertEqual((result["status"], result["inventory_integrity"]), ("verified", "unknown"))
        page = (dest / "report.html").read_text(encoding="utf8")
        self.assertIn("完整性未知", page)
        self.assertNotIn("Verified", page)

    def test_verify_detects_same_omission_on_both_sides(self):
        for file in (self.book, self.actual):
            change(file, lambda b: b["Changes"].delete_rows(3))
        report = verify(self.book, self.actual, self.root / "omitted")
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["inventory_integrity"], "mismatch")
        self.assertEqual(len(report["errors"]), 2)
        self.assertFalse(report["native_verified"])
        res = self.call("verify", workbook=self.book.name, observed=self.actual.name, folder="mcp")
        self.assertTrue(res["isError"])

    def test_corrupted_observed_side_alone_is_blocked(self):
        change(self.actual, lambda b: b["Changes"].__setitem__("F3", "[PLC1]D220"))
        result = verify(self.book, self.actual, self.root / "comparison")
        self.assertEqual(result["status"], "blocked")
        self.assertIn("observed", result["errors"][0].lower())

    def test_table_success_is_not_native_evidence(self):
        before = sha(self.book)
        res = self.call("verify", workbook=self.book.name, observed=self.actual.name, folder="mcp")
        self.assertFalse(res["isError"])
        concise = res["structuredContent"]
        self.assertEqual(concise["status"], "verified")
        self.assertEqual(concise["verification_kind"], "spreadsheet_comparison")
        self.assertEqual(concise["inventory_integrity"], "matched")
        self.assertFalse(concise["native_verified"])
        html = (self.root / "mcp" / "report.html").read_text(encoding="utf8")
        self.assertIn("表格相符 / Table match", html)
        self.assertIn("对照表值", html)
        self.assertNotIn("Verified", html)
        self.assertEqual(sha(self.book), before)
        result = audit(plan([A]), fixture_readback([A]))
        self.assertNotIn("Verified", html_report(result))

    def test_honest_mismatch_and_a_blocked_plan(self):
        different = self.root / "different.xlsx"
        write_book(different, [replace(A, old="[PLC1]D985", new=""), C])
        out = self.root / "disagree"
        result = verify(self.book, different, out)
        self.assertEqual((result["status"], result["mismatches"]), ("failed", 1))
        self.assertIn("Table mismatch", (out / "report.html").read_text(encoding="utf8"))
        blocked = self.root / "blocked.xlsx"
        write_book(blocked, [A, B])
        self.assertEqual(verify(blocked, different, self.root / "stop")["status"], "blocked")

    def test_quick_start_as_documented(self):
        folder = self.root / "demo"
        self.assertEqual(demo(folder, chinese=True)["blocked"], 3)
        def fix(book):
            book["Changes"]["G3"] = "[PLC1]D230"
            book["Changes"]["G6"] = "[PLC2]X10"
        change(folder / "conflicts.xlsx", fix)
        report = preview(folder / "conflicts.xlsx", self.root / "fixed")
        self.assertEqual((report["changes"], report["kept"], report["blocked"]), (6, 1, 0))
        self.assertEqual(report["inventory_integrity"], "matched")


class DeviceNames(unittest.TestCase):
    def test_case_only_is_kept_and_cross_plc_is_blocked(self):
        for field, width, addr in (("word_address", 16, "D100"), ("interlock_address", 1, "M1"),
                                   ("bit_address", 1, "X1F")):
            row = replace(A, field=field, width=width, old="[PlC1]" + addr, new="[plc1]" + addr)
            self.assertEqual(plan([row])["kept"], 1)
            self.assertEqual(plan([replace(row, new="[PLC2]" + addr)])["blocked"], 1)
        interlock = Row("B1", "IL", "interlock_address", "MIT_SLMP", 1, "[PlC]M1", "[PLC]M2")
        self.assertEqual(plan([interlock])["blocked"], 1)

    def test_same_casefolded_signal_and_retained_owner(self):
        alias = replace(A, part="Alias", old="[plc1]D100", new="[plc1]D300")
        self.assertEqual(plan([A, alias])["changes"], 2)
        self.assertEqual(plan([A, replace(alias, new="")])["changes"], 1)
        self.assertEqual(plan([A, replace(B, old="[plc1]D300")])["blocked"], 2)
        self.assertEqual(plan([A, replace(C, driver="MIT_QETH", old="[plc1]D350")])["status"],
                         "blocked")
        self.assertEqual(plan([A, replace(C, old="[PLC2]D300")])["blocked"], 0)

    def test_authoritative_node_and_comparison(self):
        project = replace(A, old="[LineA]D100", new="")
        input_row = replace(A, old="[LINEA]D100", new="[linea]D102")
        result = plan([input_row], baseline=[project])
        self.assertEqual(result["status"], "preview")
        self.assertEqual(result["rows"][0]["normalized"], "[LineA]D00000102")
        self.assertEqual(audit(result, [replace(project, old="[LiNeA]D102")])["mismatches"], 0)
        self.assertEqual(audit(result, [replace(project, old="[LineB]D102")])["mismatches"], 1)
        stale = replace(input_row, old="[linea]D101")
        self.assertEqual(plan([stale], baseline=[project])["status"], "blocked")
        label = Row("B2", "A", "text", "", 0, "OK")
        self.assertEqual(audit(plan([label]), [replace(label, old="ok")])["mismatches"], 1)

    def test_inventory_resolves_unique_driver_and_rejects_aliases(self):
        data = simulated()
        channels = data["hardware"]["plc_devices"]
        channels[0]["device_name"] = "plc1"
        inv = inventory(data)
        self.assertEqual((len(inv.rows), inv.excluded, inv.blockers), (24, [], []))
        self.assertTrue(all(r.old.startswith("[plc1]") for r in inv.rows if r.driver))
        channels.append(dict(channels[0], device_name="PLC1"))
        with self.assertRaisesRegex(ValueError, "Duplicate|Ambiguous"):
            inventory(data)

    def test_unknown_external_node_cannot_drop_out_of_coverage(self):
        data = simulated()
        data["hardware"]["plc_devices"][0]["device_name"] = "Other"
        self.assertTrue(inventory(data).blockers)
