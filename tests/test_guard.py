import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from proface_guard.address import PROFILES
from proface_guard.compose import blueprint, compare, compose
from proface_guard.files import json_input
from proface_guard.native import (
    _same_pages, _text_layout, apply, inventory, project_check, validate_targets,
)
from proface_guard.plan import plan

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "examples" / "starter.json"


def simulated():
    expected = compose(STARTER)
    hw = dict(width=800, height=600, hmi_model="GP-4601T", plc_devices=[
        dict(device_name="PLC1", driver_id=PROFILES["MIT_SLMP"].code, is_internal=False)])
    data = dict(hardware=hw, pages=copy.deepcopy(expected["pages"]),
                check=dict(passed=True, error_count=0, warning_count=0))
    for page in data["pages"]:
        for i, part in enumerate(page["parts"]):
            part.update(index=i, parts_id=f"Demo_{i}")
            if part["type"] == "text":
                part.update(text_ref="StringTable#-1", width=88, height=16)
            if "labels" in part:
                part["label_refs"] = ["StringTable#-1"] * len(part["labels"])
    return data


class Blueprints(TestCase):
    def test_design(self):
        demo = compose(STARTER)
        self.assertEqual(demo["count"], 10)
        self.assertEqual(compare(demo, simulated()), 24)
        parts = demo["pages"][0]["parts"]
        self.assertEqual([parts[n]["word_action_code"] for n in (1, 2, 3)], [0, 1, 2])
        self.assertEqual(parts[2]["word_format"], 3)
        self.assertEqual(parts[3]["word_constant"], 3)
        self.assertNotEqual(parts[3]["addresses"]["base_address"], parts[3]["addresses"]["word_address"])
        self.assertEqual(parts[4]["lamp_mode"], 0)
        self.assertEqual(parts[5]["lamp_mode"], 1)
        self.assertEqual(parts[6]["frame_1"], "#FFFF00")
        self.assertEqual(parts[6]["fill_1"], "#00FF00")

    def test_bad_parts(self):
        for n, changes in [(2, {"value": 65535}), (2, {"value": True}), (2, {"action": "unknown"}),
                           (2, {"address": "[PLC2]D3"}), (2, {"color": "#xx0000"}),
                           (3, {"x": 720}), (3, {"extra": 1}), (4, {"label_off": ""}),
                           (5, {"labels": ["A", "B", "C"]}), (6, {"address": "[PLC1]X10"}),
                           (7, {"data_type": "other"})]:
            spec = json_input(STARTER)
            spec["screens"][0]["parts"][n].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                blueprint(spec)

    def test_missing_basis_and_duplicate_page(self):
        spec = json_input(STARTER)
        spec["screens"][1]["screen"] = 1
        with self.assertRaises(ValueError):
            blueprint(spec)
        spec = json_input(STARTER)
        del spec["screens"][0]["parts"][2]["base_address"]
        with self.assertRaises(ValueError):
            blueprint(spec)

    def test_stale_approval_cannot_start_worker(self):
        with TemporaryDirectory() as directory, patch("proface_guard.native._call") as worker:
            target = Path(directory) / "no"
            with self.assertRaisesRegex(ValueError, "approval"):
                compose(STARTER, target, "0" * 64)
            self.assertFalse(target.exists())
            worker.assert_not_called()

    def test_detect_lost_properties(self):
        for n, key in [(2, "word_action_code"), (2, "word_constant"), (2, "word_format"),
                       (3, "addresses"), (4, "lamp_mode"), (5, "frame_1"), (6, "lamp"),
                       (6, "labels"), (7, "digits"), (7, "width")]:
            data = simulated()
            data["pages"][0]["parts"][n].pop(key)
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare(compose(STARTER), data)

    def test_driver_from_device(self):
        data = simulated()
        data["hardware"]["plc_devices"][0]["driver_id"] = 999999
        inv = inventory(data)
        self.assertTrue(inv.blockers)
        self.assertTrue(inv.excluded)
        self.assertFalse(any(row.driver for row in inv.rows))

    def test_shared_text_and_group_skipped(self):
        data = simulated()
        part = data["pages"][0]["parts"]
        part[0]["text_ref"] = "StringTable#3"
        part[2]["actions"] = 3
        part[3]["type"] = "group"
        part[7]["address_type"] = 1
        inv = inventory(data)
        self.assertEqual(len(inv.excluded), 4)
        self.assertFalse(any(r.screen == "B1" and r.part in ["Demo_0", "Demo_2", "Demo_3", "Demo_7"]
                             for r in inv.rows))

    def test_unrelated_layout_changes_and_warnings(self):
        original = simulated()
        other = simulated()
        other["pages"][0]["parts"][4]["frame_1"] = "#AAAAAA"
        other["pages"][1]["parts"][1]["x"] += 20
        self.assertEqual(len(_same_pages(original, other)), 2)
        other["check"]["warning_count"] = 1
        with self.assertRaises(ValueError):
            project_check(other)

    def test_text_reflow_must_fit(self):
        data = simulated()
        inv = inventory(data)
        field = {"key": "B1/Demo_0/text", "field": "text", "state": "edit", "note": ""}
        measure = dict(screen_type="Base", screen=1, index=0, width=98, height=16)
        report = dict(rows=[field])
        _text_layout(report, data, inv, [measure])
        self.assertEqual(field["new_width"], 98)
        for bad in (dict(measure, height=32), dict(measure, width=800)):
            with self.assertRaises(ValueError):
                _text_layout(report, data, inv, [bad])
        data["pages"][0]["parts"][1].update(x=126, y=24)
        with self.assertRaisesRegex(ValueError, "overlap"):
            _text_layout(report, data, inv, [measure])

    def test_multiple_text_issues_are_located_in_a_single_pass(self):
        data = simulated()
        first = data["pages"][0]["parts"][0]
        second = dict(first, parts_id="OtherText", index=8, x=720)
        data["pages"][0]["parts"].append(second)
        inv = inventory(data)
        target = lambda key: dict(key="B1/" + key + "/text", field="text", state="edit", note="")
        rows = [target("Demo_0"), target("OtherText")]
        measured = [dict(screen_type="Base", screen=1, index=k, width=800, height=16) for k in (0, 8)]
        with self.assertRaisesRegex(ValueError, "outside screen"):
            _text_layout({"rows": rows}, data, inv, measured)
        self.assertTrue(all("outside screen" in row["issues"][0] for row in rows))

    def test_native_address_rejection(self):
        rows = [{"state": "edit", "field": "word_address", "driver": "MIT_SLMP",
                 "normalized": "[PLC1]D00000099", "width": 32}]
        with patch("proface_guard.native._call", return_value=dict(
                items=[{"input": "[PLC1]D00000099", "normalized": None}, {}], texts=[])) as worker:
            with self.assertRaisesRegex(ValueError, "rejected"):
                validate_targets(".", dict(rows=rows))
            self.assertEqual(worker.call_args.kwargs["items"][1]["address"], "[PLC1]D00000100")
            self.assertEqual(len(rows[0]["issues"]), 2)
            self.assertIn("[PLC1]D00000100", rows[0]["issues"][1])

    def test_failed_write_never_publishes(self):
        with TemporaryDirectory() as directory:
            from dataclasses import replace
            from proface_guard.files import sha
            root = Path(directory)
            src, dest = root / "source.prx", root / "output"
            src.write_bytes(b"mock")
            data = simulated()
            inv = inventory(data)
            rows = inv.rows[:]
            rows[0] = replace(rows[0], new="Offline 123")
            plan_data = plan(rows, sha(src), inv.rows)
            with patch("proface_guard.native.native_preview", return_value=(plan_data, data, inv)), \
                    patch("proface_guard.native._call", return_value={"applied": 0}):
                with self.assertRaisesRegex(ValueError, "Partial"):
                    apply(src, "dummy.xlsx", dest, plan_data["approval"])
            self.assertEqual(src.read_bytes(), b"mock")
            self.assertFalse((dest / "verified.prx").exists())
            self.assertEqual(json_input(dest / "report.json")["status"], "failed")
            self.assertTrue((dest / "report.html").exists())
