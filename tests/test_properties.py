import copy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from openpyxl import load_workbook

from proface_guard.compose import blueprint, compose, numeric_size
from proface_guard.files import json_input, sha
from proface_guard.native import inventory
from proface_guard.properties import (_compare, _prepare, export_parts, inline_rows, part_apply,
                                      part_preview, property_rows)
from proface_guard.report import html_report
from proface_guard.sheet import read_inventory, write_book

STARTER = Path(__file__).resolve().parents[1] / "examples/starter.json"


def model():
    parts = [
        dict(type="switch_lamp", parts_id="S", x=5, y=15, index=0, width=100, height=40, lamp=True,
             sw=True, bit_action_code=2, actions=1, lamp_bit_count=2, lamp_word_count=2,
             addresses={"bit_address": "[PLC1]M10", "lamp_bit_address": "[PLC1]M20"},
             labels=["Hold", "Ready"], label_refs=["StringTable#-1"]*2, artwork_0="SW_PL001_OFF",
             artwork_1="SW_PL001_ON", fill_0="#0000FF", fill_1="#00FF00", frame_0="#FF0000", frame_1="#000000"),
        dict(type="switch_lamp", parts_id="A", x=120, y=15, index=1, width=100, height=40, lamp=False,
             sw=True, actions=1, word_action_code=1, word_length_code=0, word_format=3, word_constant=5,
             addresses={"word_address": "[PLC1]D100", "base_address": "[PLC1]D110"},
             labels=["Plus"], label_refs=["StringTable#-1"], artwork_0="SW_PL001_OFF", fill_0="#FF0000"),
        dict(type="text", parts_id="", index=2, x=15, y=100, width=64, height=16, indexed=False,
             text_ref="StringTable#-1", text="Move me")
    ]
    return dict(hardware=dict(width=800, height=600, plc_devices=[
        dict(device_name="PLC1", driver_id=131085, is_internal=False)]),
        pages=[dict(screen_type="Base", screen=1, title="Demo", parts=parts)],
        check=dict(passed=True, error_count=0, warning_count=0))


def rule(field="frame_1", old="#000000", new="#ff0000", part="S"):
    return dict(parts=["B1/"+part], field=field, old=old, new=new)


class Properties(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = model()
        self.inv = inventory(self.data)
        self.source = self.root/"demo.prx"
        self.source.write_bytes(b"mock")
        self.checksum = sha(self.source)
        self.book = self.root/"parts.xlsx"

    def test_grouped_and_nonstandard_art_not_replaced(self):
        parts = self.data["pages"][0]["parts"]
        parts[0]["artwork_1"] = "different"
        parts[1]["actions"] = 2
        rows, _, skipped = property_rows(self.data, inventory(self.data))
        self.assertEqual(len(skipped), 2)
        self.assertFalse(any(row.part == "A" or row.field == "frame_1" for row in rows))
        self.assertFalse(any(row.part == "@2" and row.field == "width" for row in rows))

    def test_typed_excel_property_roundtrip(self):
        with patch("proface_guard.properties.snapshot", return_value=(self.data, self.checksum)):
            result = export_parts(self.source, self.book, zh=True)
        self.assertEqual(result["sheet"], "Parts")
        rows = read_inventory(self.book, properties=True).rows
        with self.assertRaises(ValueError):
            read_inventory(self.book)
        excel = load_workbook(self.book)
        for n, r in enumerate(rows, 2):
            if r.field == "word_constant":
                excel["Parts"][f"G{n}"] = 9
        excel.save(self.book)
        excel.close()
        r, jobs, expected = _prepare(self.data, self.checksum, self.inv, workbook=self.book)
        self.assertEqual((r["changes"], r["review_count"], r["status"]), (1, 0, "preview"))
        self.assertEqual(jobs[0]["new"], 9)
        self.assertEqual(expected["pages"][0]["parts"][1]["word_constant"], 9)
        self.assertIn("部件属性预览", html_report(r))
        with self.assertRaisesRegex(ValueError, "changed"):
            _prepare(self.data, "0"*64, self.inv, workbook=self.book)
        write_book(self.root/"missing.xlsx", rows[:-1], self.checksum, properties=True)
        with self.assertRaisesRegex(ValueError, "Missing"):
            _prepare(self.data, self.checksum, self.inv, workbook=self.root/"missing.xlsx")

    def test_step_change_flags_only_visible_old_number_tokens(self):
        for label, count in (("+5", 1), ("增量＋５", 1), ("增加 5 mm", 1), ("15", 0), ("50", 0), ("速度＋", 0)):
            self.data["pages"][0]["parts"][1]["labels"] = [label]
            report, _, expected = _prepare(self.data, self.checksum, inventory(self.data),
                                           edits=[rule("word_constant", 5, 10, "A")])
            self.assertEqual(report["review_count"], count, label)
            self.assertEqual(expected["pages"][0]["parts"][1]["labels"], [label])

    def test_preflight_checks_all_properties_and_allowed_fields(self):
        for entry in (rule("fill_1", "#00FF00", "red"), rule("height", 40, 0),
                      rule("word_constant", 5, 32768, "A"), rule("word_action", "add", "write", "A"),
                      rule("width", 100, 200), rule("x", 5, 790)):
            with self.subTest(entry=entry):
                report, _, _ = _prepare(self.data, self.checksum, self.inv, edits=[entry])
                self.assertEqual((report["status"], report["blocked"]), ("blocked", 1))
        for entry in (rule("address", "M10", "M11"), rule("frame_1", "#FFFFFF", "#000000"),
                      rule("width", 64, 80, "@2"), rule(part="unknown"), rule(new=False),
                      dict(rule(), custom="forbidden")):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                _prepare(self.data, self.checksum, self.inv, edits=[entry])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            inline_rows(property_rows(self.data, self.inv)[0], [rule(), rule()])

    def test_property_pair_preserves_unrelated_fields(self):
        edits = [rule(), rule("word_constant", 5, 9, "A"), rule("word_action", "add", "subtract", "A")]
        plan, jobs, expected = _prepare(self.data, self.checksum, self.inv, edits=edits)
        self.assertEqual(plan["review_count"], 1)
        self.assertEqual([j["field"] for j in jobs], ["frame_1", "word_action_code", "word_constant"])
        self.assertEqual(expected["pages"][0]["parts"][1]["addresses"]["base_address"], "[PLC1]D110")
        self.assertEqual(_compare(plan, expected, self.inv)["mismatches"], 0)
        self.assertEqual(_compare(plan, self.data, self.inv)["mismatches"], 3)
        self.assertEqual(self.data, model())

    def test_scratch_probe_blocks_normalization_and_binds_approval(self):
        plan, _, expected = _prepare(self.data, self.checksum, self.inv, edits=[rule()])
        with patch("proface_guard.properties.snapshot", return_value=(self.data, self.checksum)), \
                patch("proface_guard.properties._call", return_value=self.data) as probe:
            result = part_preview(self.source, self.root/"bad", edits=[rule()])
            self.assertEqual((result["status"], result["batch_errors"]), ("blocked", 1))
            self.assertIn("frame_1", result["errors"][0])
            self.assertNotIn("verified.prx", {p.name for p in self.root.rglob("*")})
            probe.return_value = expected
            good = part_preview(self.source, self.root/"ok", edits=[rule()])
            self.assertEqual(good["status"], "preview")
            with self.assertRaisesRegex(ValueError, "Stale"):
                part_apply(self.source, self.root/"no", result["approval"], edits=[rule()])
            self.assertFalse((self.root/"no").exists())

    def test_add_subtract_change_needs_review(self):
        edit = [rule("word_action", "add", "subtract", "A")]
        _, _, target = _prepare(self.data, self.checksum, self.inv, edits=edit)
        with patch("proface_guard.properties.snapshot", return_value=(self.data, self.checksum)), \
                patch("proface_guard.properties._call", return_value=target):
            r = part_preview(self.source, self.root/"review", edits=edit)
            with self.assertRaisesRegex(ValueError, "acknowledge_review"):
                part_apply(self.source, self.root/"no", r["approval"], edits=edit)
            self.assertFalse((self.root/"no").exists())

    def test_decimal_display_grid_and_label_fit(self):
        self.assertEqual(numeric_size(7, 144, 48), (112, 48))
        self.assertEqual(numeric_size(4, 128, 56), (128, 56))
        self.assertEqual(numeric_size(6, 192, 56), (192, 56))
        self.assertEqual(numeric_size(3, 80, 72), (72, 64))
        self.assertEqual(numeric_size(3, 300, 192), (192, 128))
        spec = json_input(STARTER)
        spec["screens"][0]["parts"][7].update(width=144, height=48, digits=7)
        self.assertEqual(blueprint(spec)["status"], "blocked")
        self.assertIsNone(blueprint(spec)["approval"])
        spec["screens"][0]["parts"][7].update(width=112)
        spec["screens"][0]["parts"][1]["label"] = "请先逐项核对全部设备再开始运行"
        self.assertTrue(blueprint(spec)["layout_warnings"])
