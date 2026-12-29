"""Opt in only on Windows with a licensed, matching GP-Pro EX installation."""
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from openpyxl import Workbook, load_workbook

from proface_guard.address import parse, PROFILES
from proface_guard.compose import compose
from proface_guard.files import json_bytes, json_input, sha
from proface_guard.native import _call, apply, doctor, export_book, snapshot
from proface_guard.sheet import read_book, write_book
from proface_guard.workflow import preview

STARTER = Path(__file__).resolve().parents[1] / "examples" / "starter.json"

EDITS = {
    "B1/@0/text": "Demo mode 1",
    "B1/SL_0001/word_address": "[PLC1]D212",
    "B1/SL_0001/base_address": "[PLC1]D214",
    "B1/SL_0001/label_0": "Add five",
    "B1/SL_0002/word_address": "[PLC1]D216",
    "B1/SL_0003/lamp_bit_address": "[PLC1]M35",
    "B1/SL_0004/lamp_word_address": "[PLC1]D220",
    "B1/SL_0005/lamp_bit_address": "[PLC1]M36",
    "B1/SL_0005/bit_address": "[PLC1]M37",
    "B1/SL_0005/label_1": "Yes",
    "B1/DD_0000/word_address": "[PLC1]D222",
    "B2/SL_0000/lamp_bit_address": "[PLC1]X2C",
    "B2/DD_0000/word_address": "[PLC1]D224",
}


@unittest.skipUnless(os.environ.get("GUARD_NATIVE_TESTS") == "1", "optional offline GP-Pro EX tests")
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        status = doctor()
        if not status["native_ready"]:
            raise RuntimeError(status)
        cls.work = tempfile.TemporaryDirectory(prefix="guard-")
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name)
        cls.created = compose(STARTER, cls.root / "created", compose(STARTER)["approval"])
        cls.project = cls.root / "created" / "verified.prx"
        cls.table = cls.root / "inventory.xlsx"
        export_book(cls.project, cls.table, chinese=True)
        cls.rows, cls.source = read_book(cls.table)

    def test_creation_and_roundtrip(self):
        self.assertEqual(self.created["fields"], 24)
        self.assertEqual(self.created["count"], 10)
        updated = [replace(r, new=EDITS.get(r.key, "")) for r in self.rows]
        book = self.root / "changes.xlsx"
        write_book(book, updated, self.source)
        plan = preview(book, self.root / "review", self.project)
        self.assertEqual((plan["changes"], plan["kept"], plan["blocked"]), (13, 11, 0))
        self.assertEqual(plan["excluded"], [])
        dest = self.root / "applied"
        # The historical fixture intentionally reverses the relative order M23/M24 -> M37/M36.
        self.assertEqual(plan["review_count"], 2)
        self.assertEqual({entry["key"] for entry in plan["rows"] if entry.get("review")},
                         {"B1/SL_0005/bit_address", "B1/SL_0005/lamp_bit_address"})
        with self.assertRaisesRegex(ValueError, "acknowledge_review"):
            apply(self.project, book, dest, plan["approval"])
        self.assertFalse(dest.exists())
        result = apply(self.project, book, dest, plan["approval"], acknowledge_review=True)
        self.assertTrue(result["review_acknowledged"])
        self.assertEqual(result["status"], "verified", result.get("errors"))
        self.assertEqual(result["mismatches"], 0)
        self.assertEqual(sha(self.project), self.source)
        self.assertEqual(sha(dest / "verified.prx"), result["output_sha256"])
        self.assertEqual(result["verification_kind"], "native_readback")
        self.assertTrue(result["native_verified"])
        self.assertIn("工程已回读 / Verified", (dest / "report.html").read_text(encoding="utf8"))
        self.assertTrue((dest / "report.html").exists())
        self.assertTrue(all(r["verified"] for r in result["rows"]))
        self.assertEqual(result["native_check"]["warning_count"], 0)
        self.assertEqual(result["native_check"]["error_count"], 0)

    def test_reference_coverage_requires_review_before_native_copy(self):
        changes = {"B1/SL_0001/word_address": "[PLC1]D212", "B1/SL_0001/label_0": "Add five"}
        rows = [replace(r, new=changes.get(r.key, "")) for r in self.rows]
        book, reference = self.root / "partial.xlsx", self.root / "pairs.xlsx"
        write_book(book, rows, self.source)
        pairs = Workbook()
        pairs.active.append(["old", "new"])
        pairs.active.append(["[PLC1]D110", "[PLC1]D212"])
        pairs.save(reference)
        pairs.close()
        report = preview(book, self.root / "partial-review", self.project, reference=reference)
        self.assertEqual((report["status"], report["changes"], report["review_count"]), ("preview", 2, 1))
        self.assertEqual(report["reference"]["uncovered_changes"], 1)
        flagged, = [r for r in report["rows"] if r.get("review")]
        self.assertEqual(flagged["key"], "B1/SL_0001/label_0")
        self.assertEqual(flagged["review"][0]["code"], "missing_reference")
        dest = self.root / "partial-verified"
        with self.assertRaisesRegex(ValueError, "acknowledge_review"):
            apply(self.project, book, dest, report["approval"], reference=reference)
        with self.assertRaisesRegex(ValueError, "stale"):
            apply(self.project, book, dest, report["approval"], acknowledge_review=True)
        self.assertFalse(dest.exists())
        result = apply(self.project, book, dest, report["approval"], reference=reference, acknowledge_review=True)
        self.assertTrue(result["review_acknowledged"] and result["native_verified"])
        self.assertEqual((result["verification_kind"], result["mismatches"]), ("native_readback", 0))
        self.assertEqual(sha(self.project), self.source)

    def test_stale_and_omitted(self):
        dest = self.root / "forbidden"
        with self.assertRaisesRegex(ValueError, "changed"):
            snapshot(self.project, "0" * 64)
        with self.assertRaisesRegex(ValueError, "stale"):
            apply(self.project, self.table, dest, "bad")
        self.assertFalse(dest.exists())
        edited = self.root / "omitted.xlsx"
        write_book(edited, self.rows[1:], self.source)
        self.assertEqual(preview(edited, self.root / "rejected", self.project)["status"], "blocked")

    def test_mixed_case_target_and_legacy_preview(self):
        # Fill G in the exported workbook. Keep every other cell intact.
        edited, legacy = self.root / "mixed.xlsx", self.root / "legacy.xlsx"
        book = load_workbook(self.table)
        try:
            for n, row in enumerate(self.rows, 2):
                if row.key == "B1/SL_0001/word_address":
                    book["Changes"][f"G{n}"] = "[plc1]D212"
                elif row.key == "B1/SL_0000/word_address":
                    book["Changes"][f"G{n}"] = row.old.replace("PLC1", "Plc1")
            book.save(edited)
            book["Source"].delete_rows(2, 3)
            book.save(legacy)
        finally:
            book.close()
        old = preview(legacy, self.root / "legacy-review", self.project)
        self.assertEqual((old["inventory_integrity"], old["changes"]), ("unknown", 1))
        table = preview(edited, self.root / "mixed-table")
        target = self.root / "mixed-applied"
        with self.assertRaisesRegex(ValueError, "stale"):
            apply(self.project, edited, target, table["approval"])
        self.assertFalse(target.exists())
        result = preview(edited, self.root / "mixed-preview", self.project)
        self.assertEqual(result["verification_kind"], "native_preview")
        self.assertEqual(result["inventory_integrity"], "matched")
        self.assertFalse(result["native_verified"])
        self.assertEqual((result["changes"], result["kept"], result["excluded"]), (1, 23, []))
        html = (self.root / "mixed-preview/report.html").read_text(encoding="utf8")
        self.assertNotIn("Verified", html)
        self.assertIn("[PLC1]D00000212", html)
        applied = apply(self.project, edited, target, result["approval"])
        self.assertTrue(applied["native_verified"])
        row = next(r for r in applied["rows"] if r["state"] == "edit")
        self.assertEqual((row["new"], row["actual"]), ("[plc1]D212", "[PLC1]D00000212"))
        self.assertEqual(sha(self.project), self.source)

    def test_damaged_inventory_and_missing_legacy_row(self):
        damaged, legacy = self.root / "damaged.xlsx", self.root / "short-legacy.xlsx"
        book = load_workbook(self.table)
        try:
            book["Changes"].delete_rows(2)
            book.save(damaged)
            book["Source"].delete_rows(2, 3)
            book.save(legacy)
        finally:
            book.close()
        for index, path in enumerate((damaged, legacy)):
            result = preview(path, self.root / f"short-preview-{index}", self.project)
            self.assertEqual(result["status"], "blocked")
            self.assertTrue(any("missing" in err for err in result["errors"]))
            self.assertEqual(result["inventory_integrity"], ("mismatch", "unknown")[index])
            self.assertFalse(result["native_verified"])

    def test_chinese_labels_and_reflow(self):
        spec = json_input(STARTER)
        page = spec["screens"][0]
        page["title"] = "离线试验"
        page["parts"][0]["text"] = "工作台"
        page["parts"][2]["label"] = "加五"
        page["parts"][4].update(label_on="就绪", color_on="#12AB96", frame_color="#FF9010")
        path = self.root / "labels.json"
        path.write_bytes(json_bytes(spec))
        compose(path, self.root / "zh", compose(path)["approval"])
        project = self.root / "zh" / "verified.prx"
        template = self.root / "original-zh.xlsx"
        export_book(project, template, True)
        rows, src = read_book(template)
        changes = {"B1/@0/text": "工作台一号", "B1/SL_0001/label_0": "计数加五",
                   "B1/SL_0003/label_1": "已就绪"}
        target = self.root / "edited-zh.xlsx"
        write_book(target, [replace(r, new=changes.get(r.key, "")) for r in rows], src, True)
        review = preview(target, self.root / "zh-review", project)
        self.assertEqual(review["changes"], 3)
        self.assertGreater(review["rows"][0]["new_width"], review["rows"][0]["old_width"])
        result = apply(project, target, self.root / "zh-output", review["approval"])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["mismatches"], 0)

    def test_native_drivers(self):
        for driver, profile in PROFILES.items():
            with self.subTest(driver=driver):
                bits, words = {
                    16: ("X7 X8 XA X1F Y10 M10 M19 B1E D10.0 D10.F", "D100 W1F ZR0 R10"),
                    8: ("X7 X10 Y10 M10 M19 D10.0 D10.F", "D100 R10"),
                    None: ("000001 100001", "400001 300001"),
                }[profile.xy_base]
                spec = json_input(STARTER)
                spec["driver"] = driver
                part = spec["screens"][1]["parts"][1]
                part["address"] = "[PLC1]" + words.split()[0]
                spec["screens"] = [dict(screen=1, title="Test", parts=[part])]
                path = self.root / (driver + ".json")
                path.write_bytes(json_bytes(spec))
                target = self.root / driver
                compose(path, target, compose(path)["approval"])
                with tempfile.TemporaryDirectory(prefix="guard-") as temp:
                    shutil.copyfile(target / "verified.prx", Path(temp) / "input.prx")
                    tests = [(addr, width) for names, width in [(bits, 1), (words, 16)]
                             for addr in names.split()]
                    items = [dict(address="[PLC1]" + k, bit=w == 1) for k, w in tests]
                    native = _call("validate", folder=temp, items=items)["items"]
                    self.assertEqual(len(native), len(items))
                    for (name, width), result in zip(tests, native):
                        expected = parse(driver, "[PLC1]" + name, width)
                        self.assertEqual(expected.normalized, result["normalized"], driver + " " + name)
                    if profile.xy_base == 8:
                        negative = _call("validate", folder=temp, items=[
                            dict(address="[PLC1]X8", bit=True)])["items"][0]
                        self.assertFalse(negative["normalized"])

    def test_property_grid_patch_and_real_native_reopen(self):
        from proface_guard.properties import export_parts, part_preview, part_apply
        from proface_guard.sheet import read_inventory
        original = self.root / "properties.xlsx"
        export_parts(self.project, original)
        rows = read_inventory(original, properties=True).rows
        changes = {
            "B1/SL_0001/word_constant": "12",
            "B1/SL_0001/word_action": "subtract",
            "B1/SL_0002/word_action": "add",
            "B1/SL_0003/fill_0": "#00FF00",
            "B1/SL_0004/frame_1": "#0000FF",
            "B1/SL_0005/frame_0": "#FF0000",
            "B1/SL_0005/width": "152",
            "B1/SL_0005/x": "418",
            "B1/DD_0000/y": "330",
        }
        updated = [replace(r, new=changes.get(r.key, "")) for r in rows]
        table = self.root/"new-properties.xlsx"
        write_book(table, updated, self.source, properties=True)
        plan = part_preview(self.project, self.root/"property-preview", workbook=table)
        self.assertEqual(plan["status"], "preview", plan["errors"])
        self.assertEqual(plan["changes"], len(changes))
        self.assertEqual(plan["review_count"], 2)
        target = self.root/"property-output"
        done = part_apply(self.project, target, plan["approval"], workbook=table, acknowledge_review=True)
        self.assertTrue(done["native_verified"])
        self.assertEqual(done["mismatches"], 0)
        self.assertEqual(sha(self.project), self.source)
        export_parts(target/"verified.prx", self.root/"again.xlsx")
        values = {r.key: r.old for r in read_inventory(self.root/"again.xlsx", properties=True).rows}
        self.assertEqual({r.key: r.target for r in updated}, values)

    def test_cross_area_scope_cannot_be_reused(self):
        edited = self.root/"cross.xlsx"
        rows = [replace(r, new="ZR0") if r.key == "B1/DD_0000/word_address" else r for r in self.rows]
        write_book(edited, rows, self.source)
        self.assertEqual(preview(edited, self.root/"cross-block", self.project)["status"], "blocked")
        flags = dict(allow_d_zr=True, resolve_short=True)
        ok = preview(edited, self.root/"cross-check", self.project, **flags)
        self.assertEqual((ok["status"], ok["cross_area_count"]), ("preview", 1))
        target = self.root/"cross-applied"
        with self.assertRaisesRegex(ValueError, "stale"):
            apply(self.project, edited, target, ok["approval"], resolve_short=True)
        self.assertFalse(target.exists())
        result = apply(self.project, edited, target, ok["approval"], **flags)
        self.assertTrue(result["native_verified"])
        self.assertEqual(result["mismatches"], 0)
        changed = [r for r in result["rows"] if r["state"] == "edit"]
        self.assertEqual(changed[0]["actual"], "[PLC1]ZR00000000")
