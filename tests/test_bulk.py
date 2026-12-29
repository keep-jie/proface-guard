from dataclasses import replace
import json
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook

from proface_guard.bulk import draft
from proface_guard.mcp import invoke, workspace
from proface_guard.plan import Row, audit, fixture_readback, plan
from proface_guard.sheet import read_book, read_inventory, write_book
from proface_guard.workflow import consistency_check, preview, report_page, summary, verify


def row(part, old, field="word_address", width=16, driver="MIT_SLMP", screen="B1", node="P"):
    return Row(screen, part, field, driver, width, f"[{node}]{old}")


def literal_map(path, *lines):
    book = Workbook()
    for line in lines:
        book.active.append(line)
    book.save(path)
    book.close()
    return path


class Semantics(TestCase):
    def test_cross_area_is_opt_in_and_same_node(self):
        for driver in ("MIT_SLMP", "MIT_QETH"):
            for old, new in (("D40", "ZR0"), ("ZR10", "D55")):
                edit = replace(row("DD", old, driver=driver, width=32), new="[p]" + new)
                self.assertEqual(plan([edit])["blocked"], 1)
                plan_a = plan([edit], allow_d_zr=True)
                self.assertEqual(plan_a["cross_area_count"], 1)
                self.assertEqual(audit(plan_a, fixture_readback([edit]))["mismatches"], 0)
                self.assertNotEqual(plan([edit])["approval"], plan_a["approval"])
                for bad in ("[P]R10", "[P]M101", "[OTHER]D40", "[P]ZR99999999"):
                    self.assertEqual(plan([replace(edit, new=bad)], allow_d_zr=True)["blocked"], 1)
        fx = replace(row("fx", "D0", driver="MITFXETH"), new="[P]ZR3")
        bit = replace(row("bit", "D0.1", "lamp_bit_address", 1), new="[P]ZR1.1")
        self.assertEqual(plan([fx, bit], allow_d_zr=True)["blocked"], 2)

    def test_cross_area_checks_second_word_and_subfield(self):
        edit = replace(row("a", "D100", width=32), new="[P]ZR11")
        retained = row("b", "ZR12.F", "lamp_bit_address", 1)
        result = plan([edit, retained], allow_d_zr=True)
        self.assertEqual(result["blocked"], 2)
        self.assertEqual(result["rows"][1]["related"], ["G2"])

    def test_short_resolution_is_per_row(self):
        r = replace(row("DD", "D40", node="A"), new="D100")
        self.assertEqual(plan([r])["blocked"], 1)
        x = plan([r], resolve_short=True)
        self.assertEqual(x["rows"][0]["normalized"], "[A]D00000100")
        self.assertEqual(audit(x, [replace(r, old="[A]D100", new="")])["status"], "verified")
        self.assertEqual(plan([replace(r, new="[B]D100")], resolve_short=True)["blocked"], 1)
        for bad in (1, "yes", None):
            with self.assertRaises(ValueError):
                plan([r], resolve_short=bad)

    def test_aliases_and_retained_bases(self):
        for field, code in (("word_address", "split_reference"), ("base_address", "split_base")):
            a = row("s1", "D0020", field)
            b = replace(a, part="s2", old="[p]D20", new="[P]D30")
            report = plan([a, b])
            self.assertEqual((report["status"], report["review_count"]), ("preview", 2))
            self.assertEqual(report["rows"][0]["review"][0]["code"], code)
            self.assertEqual(report["rows"][1]["review"][0]["cells"], ["G2", "G3"])
            self.assertFalse(plan([replace(a, new="[P]D030"), b])["needs_review"])

    def test_command_feedback_reversal_has_no_automatic_correction(self):
        a = replace(row("sl", "M20", "bit_address", 1), new="[P]M130")
        b = replace(row("sl", "M30", "lamp_bit_address", 1), new="[P]M120")
        r = plan([a, b])
        self.assertEqual(r["review_count"], 2)
        self.assertEqual(r["rows"][0]["review"][0]["code"], "role_reversal")
        self.assertEqual(r["rows"][1]["new"], b.new)
        self.assertFalse(plan([a, replace(b, part="different")])["needs_review"])
        self.assertFalse(plan([a, replace(b, new="[P]M131")])["needs_review"])


class Drafts(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Use the server's canonical root even when Windows TEMP uses an 8.3 alias.
        self.root = workspace(folder.name)
        self.book = self.root / "template.xlsx"
        self.table = self.root / "map.xlsx"
        self.out = self.root / "result"
        pos = row("DD", "D10", width=32)
        txt = Row("B1", "@1", "text", "", 0, "A01轴")
        self.rows = [
            pos, replace(pos, screen="B2"), txt, replace(txt, screen="B2"),
            row("SW", "M100", "bit_address", 1), row("SW", "M200", "lamp_bit_address", 1),
            row("SW", "M300", "interlock_address", 1), Row("B1", "SW", "label_0", "", 0, "点动"),
            row("other", "M400", "lamp_bit_address", 1)]
        write_book(self.book, self.rows, "a" * 64)

    def test_draft_keeps_bound_inventory_and_never_overwrites(self):
        original = self.book.read_bytes()
        rules = {"offsets": {"M": 1000, "D": 40}, "substrings": {"轴": "移载轴"},
                 "replacements": {"点动": "寸动"}, "keep": ["B1/other"]}
        report = draft(self.book, self.out, rules=rules, zh=True)
        self.assertEqual((report["changes"], report["kept"]), (7, 2))
        self.assertNotIn("approval", report)
        result = read_inventory(self.out / "draft.xlsx")
        self.assertEqual((result.source, result.integrity), ("a"*64, "matched"))
        self.assertEqual([r.new for r in result.rows[2:]], ["A01移载轴"] * 2 +
                         ["[P]M00001100", "[P]M00001200", "", "寸动", ""])
        self.assertEqual([replace(r, new="") for r in result.rows], self.rows)
        with self.assertRaises(FileExistsError):
            draft(self.book, self.out, rules=rules)
        self.assertEqual(self.book.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, "empty"):
            draft(self.out / "draft.xlsx", self.root / "bad", rules=rules)

    def test_whole_part_or_field_selectors_must_match(self):
        for spec in ({"keep": ["B2/SW"]}, {"parts": []}, {"screens": ["B100"]},
                     {"fields": ["color"]}, {"offsets": {"D": True}}, {"offsets": {"W": 2}},
                     {"offsets": {"M": -200}}, {"node": "unresolved"}, {"mystery": True},
                     {"substrings": {"01": "02", "轴": "X"}}):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                draft(self.book, self.out, rules={"offsets": {"M": 1}, **spec})
        r = draft(self.book, self.out, rules={"screens": ["B2"], "parts": ["B2/DD"],
                                            "fields": ["word_address"], "offsets": {"D": 100}})
        self.assertEqual((r["changes"], r["review_count"]), (1, 2))

    def test_offsets_are_driver_aware_and_scoped(self):
        rows = [row("a", "X7", "lamp_bit_address", 1, "MITFXETH", node="FX"),
                row("b", "X7", "lamp_bit_address", 1, "MIT_QETH", node="Q")]
        data = self.root / "mixed.xlsx"
        write_book(data, rows)
        with self.assertRaisesRegex(ValueError, "PLC"):
            draft(data, self.out, rules={"offsets": {"X": 1}})
        draft(data, self.out, rules={"offsets": {"X": 1}, "node": "fx"})
        self.assertEqual([r.new for r in read_book(self.out/"draft.xlsx")[0]], ["[FX]X010", ""])

    def test_pairs_match_aliased_slots_and_exact_roles(self):
        literal_map(self.table, ("原地址", "新地址"), ("d0010", "D20"), ("[p]M200", "M210"))
        r = draft(self.book, self.out, mapping=self.table)
        self.assertEqual((r["mapping"]["matched_fields"], r["changes"]), (3, 3))
        self.assertEqual(r["rows"][0]["normalized"], "[P]D00000020")
        self.assertIn("Map 2", r["rows"][1]["evidence"])
        self.assertEqual(r["rows"][4]["state"], "keep")
        x = consistency_check(self.out/"draft.xlsx", self.table)
        self.assertNotIn("approval", x)
        self.assertEqual(x["status"], "preview")
        self.assertEqual(consistency_check(self.book, self.table)["blocked"], 3)

    def test_axes_support_numbers_and_leave_absent_roles_untouched(self):
        header = ["工位", "轴号", "轴名", "新轴名", "当前位置", "新位置", "命令", "新命令", "反馈", "新反馈"]
        literal_map(self.table, header, ["A", 1, "A01轴", "A01送料", "D10", "D20", "M100", "M150",
                                        "M200", "M250"], ["A", 2])
        r = draft(self.book, self.out, mapping=self.table)
        self.assertEqual((r["mapping"]["skipped_rows"], r["changes"]), (1, 6))
        self.assertIn("A/1", r["rows"][2]["evidence"])
        self.assertEqual(r["rows"][7]["state"], "keep")
        self.assertEqual(consistency_check(self.book, self.table)["status"], "blocked")

    def test_blank_axis_with_targets_cannot_generate_draft(self):
        header = ["模块", "轴号", "轴名", "新轴名", "当前位置", "新位置", "命令", "新命令", "反馈", "新反馈"]
        literal_map(self.table, header, [1, 2, None, None, "D10", "D20"])
        r = draft(self.book, self.out, mapping=self.table)
        self.assertEqual((r["changes"], r["batch_errors"], r["status"]), (0, 1, "blocked"))
        self.assertFalse((self.out/"draft.xlsx").exists())

    def test_unmatched_ambiguous_duplicate_stale_or_locked_map_fails_closed(self):
        mixed = self.root/"both.xlsx"
        write_book(mixed, self.rows + [row("DD2", "D10", width=32, node="Q")])
        for n, data in enumerate([
                [("old", "new"), ("D10", "D11")], [("old", "new"), ("D123", "D11")],
                [("old", "new"), ("M100", "M101"), ("M0100", "M102")],
                [("old", "new"), ("[P]D10", "[Q]D40")],
                [("画面", "部件", "字段", "旧值", "新值"), ("B1", "DD", "word_address", "D11", "D12")],
                [("画面", "部件", "字段", "旧值", "新值"), ("B1", "SW", "interlock_address", "M300", "M310")],
                [("old", "new"), ("M100", "D22")]]):
            with self.subTest(n=n):
                table = literal_map(self.table, *data)
                report = draft(mixed, self.root/str(n), mapping=table)
                self.assertEqual(report["status"], "blocked")
                self.assertNotIn("draft", report)
        literal_map(self.table, ("old", "new"), ("[P]D10", "D20"))
        self.assertEqual(draft(mixed, self.out, mapping=self.table)["changes"], 2)

    def test_slot_map_distinguishes_among_same_old_addresses(self):
        literal_map(self.table, ("screen", "part", "field", "old", "new"),
                    ("B2", "DD", "word_address", "D10", "D22"), ("B1", "SW", "label_0", "点动", "寸动"))
        report = draft(self.book, self.out, mapping=self.table)
        self.assertEqual((report["changes"], report["review_count"]), (2, 2))
        self.assertEqual(report["rows"][0]["state"], "keep")
        self.assertEqual(report["rows"][7]["new"], "寸动")

    def test_only_clean_maps(self):
        for kind in ("number", "formula", "hidden", "merged", "extra", "sheets"):
            book = Workbook()
            active = book.active
            active.append(["原地址", "新地址"])
            active.append(["D10", {"number": 11, "formula": "=1+1"}.get(kind, "D11")])
            if kind == "hidden":
                active.row_dimensions[2].hidden = True
            if kind == "merged":
                active.merge_cells("A2:B2")
            if kind == "extra":
                active["C2"] = "unknown"
            if kind == "sheets":
                book.create_sheet()
            book.save(self.table)
            book.close()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                draft(self.book, self.out, mapping=self.table)
        self.assertFalse(self.out.exists())

    def test_hold_all_owners_until_stable(self):
        # D1 and D2 join at D10. Restoring both causes D3 -> D2 then D4 -> D3 to conflict.
        rows = [replace(row("p"+str(i), f"D{i}"), new=f"[P]D{n}")
                for i, n in enumerate([10, 10, 2, 3, 6], start=1)]
        write_book(self.table, rows)
        result = draft(self.table, self.out, conflict_policy="keep")
        self.assertEqual((result["changes"], result["held_count"], result["review_count"]), (1, 4, 0))
        self.assertIn("第3轮", result["rows"][3]["held"])
        self.assertEqual([r.new for r in read_book(self.out/"draft.xlsx")[0]], ["", "", "", "", "[P]D6"])
        x = report_page(self.out/"report.json", "held", limit=1)
        self.assertEqual((x["total"], x["next_offset"]), (4, 1))
        self.assertEqual(report_page(self.out/"report.json", "held", offset=1)["results"][0]["cell"], "G3")

    def test_hold_preserves_both_double_word_aliases(self):
        rows = [replace(r, new="[P]D20") for r in self.rows[:2]] + [replace(row("other", "D80"), new="[P]D21")]
        write_book(self.table, rows)
        result = preview(self.table, self.root/"preview")
        self.assertEqual(result["blocked"], 3)
        self.assertEqual(summary(result)["issue_rows"][2]["related"], ["G2", "G3"])
        self.assertEqual(draft(self.table, self.out, conflict_policy="keep")["held_count"], 3)

    def test_mcp_relative_output_and_summary(self):
        literal_map(self.table, ("old", "new"), ("D10", "D100"))
        x = invoke("guard_import_map", dict(workbook=self.book.name, mapping=self.table.name,
                                            folder="new"), self.root, portable=True)
        self.assertEqual(x["draft"], "new/draft.xlsx")
        self.assertTrue((self.root/x["html"]).exists())
        t = invoke("guard_report", dict(report=x["report"], view="changes", limit=1), self.root, portable=True)
        self.assertEqual(t["results"][0]["cell"], "G2")
        for key, v in (("limit", 0), ("limit", 51), ("offset", -1), ("view", "missing")):
            with self.assertRaises(ValueError):
                invoke("guard_report", {"report": x["report"], key: v}, self.root)
        with self.assertRaises(ValueError):
            report_page(self.root/"different.json")

    def test_reference_is_not_claimed_as_native_and_never_auto_fixes(self):
        literal_map(self.table, ("old", "new"), ("M100", "M1100"), ("M200", "M1200"))
        rows = self.rows[:]
        rows[4] = replace(rows[4], new="[P]M1200")
        rows[5] = replace(rows[5], new="[P]M1100")
        filled = self.root/"inverted.xlsx"
        write_book(filled, rows)
        x = verify(filled, self.book, self.out, reference=self.table)
        self.assertEqual((x["status"], x["blocked"], x["review_count"]), ("blocked", 2, 2))
        self.assertFalse(x["native_verified"])
        self.assertEqual(json.loads((self.out/"report.json").read_bytes())["rows"][4]["new"], "[P]M1200")
        self.assertIn("G6", (self.out/"report.html").read_text("utf8"))

    def test_paged_review_keeps_cells_and_reference_structured(self):
        literal_map(self.table, ("old", "new"), ("D10", "D20"))
        rows = list(self.rows)
        rows[1] = replace(rows[1], new="[P]D20")
        write_book(self.root/"split.xlsx", rows)
        preview(self.root/"split.xlsx", self.out, reference=self.table)
        page = report_page(self.out/"report.json", view="review")
        self.assertEqual(page["results"][0]["review"][0]["cells"], ["G2", "G3"])
        self.assertEqual(page["results"][0]["reference_target"], "[P]D00000020")
        self.assertEqual(len(page["results"]), 2)
        self.assertNotIn("approval", page)

    def test_report_rejects_invalid_row_shape(self):
        path = self.root/"report.json"
        for item in [{"row": "G2"}, {"row": 4, "state": "edit", "issues": [], "review": [42]}]:
            path.write_text(json.dumps(dict(schema=2, status="preview", rows=[item])))
            with self.assertRaisesRegex(ValueError, "Invalid report row"):
                report_page(path)

    def test_slot_map_can_pin_an_empty_text(self):
        empty = Row("B1", "SW", "label_0", "", 0, "", "new")
        filled = self.root/"new.xlsx"
        write_book(filled, [empty])
        literal_map(self.table, ("screen", "part", "field", "old", "new"),
                    ("B1", "SW", "label_0", None, None))
        self.assertEqual(consistency_check(filled, self.table)["blocked"], 1)

    def test_text_named_like_an_address_in_device_text(self):
        rows = [row("DD", "D10", node="Text"), Row("B1", "@7", "text", "", 0, "D10")]
        book = self.root/"mixed.xlsx"
        write_book(book, rows)
        literal_map(self.table, ("old", "new"), ("[Text]D10", "D20"))
        result = draft(book, self.out, mapping=self.table)
        self.assertEqual((result["status"], result["changes"], result["kept"]), ("preview", 1, 1))

    def test_station_labels_follow_matched_old_roles_only(self):
        header = ["模块", "轴号", "轴名", "新轴名", "当前位置", "新位置", "命令", "新命令", "反馈", "新反馈"]
        rows = [row("DD", "D20", screen="B101"), row("DD", "D30", screen="B102")]
        rows.extend(Row(page, "@2", "text", "", 0, "送料") for page in ("B101", "B102", "B103"))
        inventory = self.root/"modules.xlsx"
        write_book(inventory, rows)
        literal_map(self.table, header, [1, 1, "送料", "前送料", "D20", "D220"],
                    [2, 1, "送料", "后送料", "D30", "D230"])
        result = draft(inventory, self.out, mapping=self.table)
        self.assertEqual((result["status"], result["changes"]), ("preview", 4))
        self.assertEqual([r.new for r in read_inventory(self.out/"draft.xlsx").rows[-3:]],
                         ["前送料", "后送料", ""])
        self.assertEqual(result["mapping"]["unassigned_examples"], ["B103/@2/text"])
        self.assertIn("B103/@2/text", (self.out/"report.html").read_text(encoding="utf8"))
        self.assertEqual(consistency_check(self.out/"draft.xlsx", self.table)["status"], "preview")

    def test_duplicate_labels_on_a_single_screen_are_not_guessed(self):
        header = ["工位", "轴号", "轴名", "新轴名", "当前位置", "新位置", "命令", "新命令", "反馈", "新反馈"]
        inventory = self.root/"duplicate.xlsx"
        write_book(inventory, self.rows + [replace(self.rows[2], part="@2")])
        literal_map(self.table, header, ["A", 1, "A01轴", "送料", "D10", "D20"])
        result = draft(inventory, self.out, mapping=self.table)
        self.assertEqual((result["status"], result["changes"], result["mapping"]["matched_fields"]),
                         ("blocked", 0, 0))
        self.assertFalse((self.out/"draft.xlsx").exists())
        self.assertIn("ambiguous label", result["errors"][0])

    def test_report_filters_use_exact_ids_and_casefolded_literal_search_before_paging(self):
        preview(self.book, self.out)
        opts = dict(report="result/report.json", view="all", limit=1,
                    where=dict(screen="B1", part="SW", contains="m"))
        x = invoke("guard_report", opts, self.root, portable=True)
        self.assertEqual((x["total"], x["next_offset"]), (3, 1))
        self.assertEqual(x["results"][0]["field"], "bit_address")
        opts["where"].update(field="lamp_bit_address")
        x = invoke("guard_report", opts, self.root, portable=True)
        self.assertEqual((x["total"], x["next_offset"]), (1, None))
        self.assertEqual(x["results"][0]["cell"], "G7")
        opts["where"] = {"contains": ".*"}
        self.assertEqual(invoke("guard_report", opts, self.root)["total"], 0)
        for bad in ({}, {"field": ""}, {"other": "yes"}, {"contains": 4}):
            with self.assertRaises(ValueError):
                invoke("guard_report", {**opts, "where": bad}, self.root)


class ReferenceChecks(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = workspace(folder.name)
        self.pairs = literal_map(self.root/"pairs.xlsx", ("old", "new"), ("D100", "D220"), ("D110", "D230"))
        self.slots = literal_map(self.root/"slots.xlsx", ("screen", "part", "field", "old", "new"),
                                 ("B1", "DD", "word_address", "D100", "D220"),
                                 ("B1", "SW", "word_address", "D110", "D230"),
                                 ("B1", "SL", "label_1", "OK", "Ready"))

    def test_four_drafts_with_no_partial_and_full_reference(self):
        # Outcomes at G2, G3 and G5. The other four slots should always be retained.
        cases = [
            ("offset", 140, "", ("wrong", "wrong", "kept"), ("wrong", "wrong", "omitted")),
            ("mixed", 120, "故障", ("matched", "matched", "uncovered"), ("matched", "matched", "wrong")),
            ("omitted", 120, "", ("matched", "matched", "kept"), ("matched", "matched", "omitted")),
            ("fixed", 120, "Ready", ("matched", "matched", "uncovered"), ("matched", "matched", "matched")),
        ]
        for name, offset, caption, pairs, slots in cases:
            book = self.root/(name + ".xlsx")
            rows = [replace(row("DD", "D100", width=32), new=f"[P]D{100 + offset}"),
                    replace(row("SW", "D110"), new=f"[P]D{110 + offset}"),
                    row("SL", "X1F", "lamp_bit_address", 1), Row("B1", "SL", "label_1", "", 0, "OK", caption),
                    row("A", "M3", "bit_address", 1), row("B", "D80"), row("C", "D90")]
            write_book(book, rows)
            for mode, reference, expected in (("none", None, ()), ("pairs", self.pairs, pairs),
                                               ("slots", self.slots, slots)):
                with self.subTest(draft=name, reference=mode):
                    r = preview(book, self.root/(name + "-" + mode), reference=reference)
                    self.assertFalse(r["native_verified"])
                    self.assertEqual(r["blocked"], expected.count("wrong") + expected.count("omitted"))
                    self.assertEqual(r["review_count"], expected.count("uncovered"))
                    self.assertEqual(r["needs_review"], "uncovered" in expected)
                    self.assertEqual([i["new"] for i in r["rows"]], [x.new for x in rows])
                    if reference is None:
                        self.assertNotIn("reference", r)
                        self.assertFalse(any("reference_status" in i for i in r["rows"]))
                        self.assertEqual(r["changes"], 2 + bool(caption))
                        continue
                    self.assertEqual([i["reference_status"] for i in r["rows"]],
                                     [*expected[:2], "kept", expected[2], "kept", "kept", "kept"])
                    ref = r["reference"]
                    self.assertEqual(ref["proposed_changes"], 2 + bool(caption))
                    self.assertEqual(ref["covered_changes"], expected.count("matched") + expected.count("wrong"))
                    for status in ("matched", "wrong", "omitted", "uncovered"):
                        self.assertEqual(ref[status + "_changes"], expected.count(status))
                    label = r["rows"][3]
                    if expected[2] == "uncovered":
                        self.assertEqual(label["review"][0]["code"], "missing_reference")
                        self.assertEqual(label["review"][0]["cells"], ["G5"])
                        self.assertNotIn("reference_target", label)
                    if expected[2] in ("wrong", "omitted"):
                        self.assertIn("reference mismatch", label["issues"][0])
                        self.assertIn(expected[2], label["issues"][0])
                        self.assertEqual(label["reference_target"], "Ready")

    def test_overlap_and_wrong_target_both_survive_on_one_blocked_row(self):
        book = self.root/"overlap.xlsx"
        write_book(book, [replace(row("DD", "D100", width=32), new="[P]D220"),
                          replace(row("SW", "D110"), new="[P]D221")])
        r = consistency_check(book, self.pairs)
        self.assertEqual((r["blocked"], r["reference"]["proposed_changes"]), (2, 2))
        self.assertEqual([i["reference_status"] for i in r["rows"]], ["matched", "wrong"])
        self.assertEqual(r["reference"]["wrong_changes"], 1)
        self.assertEqual(r["rows"][1]["related"], ["G2"])
        self.assertIn("overlap", r["rows"][1]["issues"][0])
        self.assertIn("reference mismatch", r["rows"][1]["issues"][1])

    def test_invalid_address_keeps_its_original_error(self):
        book = self.root/"invalid.xlsx"
        write_book(book, [replace(row("DD", "D100"), new="[P]DXYZ"), row("SW", "D110"),
                          replace(row("A", "D90"), new="[OTHER]D91")])
        r = consistency_check(book, self.pairs)
        self.assertEqual((r["blocked"], r["review_count"]), (3, 0))
        self.assertEqual([i["reference_status"] for i in r["rows"]], ["invalid", "omitted", "invalid"])
        self.assertEqual(r["reference"]["proposed_changes"], 0)
        self.assertIn("unsupported device", r["rows"][0]["issues"][0])
        self.assertIn("node change", r["rows"][2]["issues"][0])

    def test_spreadsheet_match_preserves_multiple_review_reasons_once_per_row(self):
        rows = [replace(row("A", "D10"), new="[P]D20"), row("B", "D10")]
        planned, observed = self.root/"plan.xlsx", self.root/"observed.xlsx"
        write_book(planned, rows)
        write_book(observed, fixture_readback(rows))
        ref = literal_map(self.root/"retain.xlsx", ("screen", "part", "field", "old", "new"),
                          ("B1", "B", "word_address", "D10", None))
        r = verify(planned, observed, self.root/"comparison", reference=ref)
        self.assertEqual((r["status"], r["native_verified"], r["needs_review"]), ("verified", False, True))
        self.assertEqual((r["review_count"], r["reference"]["uncovered_changes"]), (2, 1))
        self.assertCountEqual([w["code"] for w in r["rows"][0]["review"]],
                              ["missing_reference", "split_reference"])
        self.assertEqual([w["code"] for w in r["rows"][1]["review"]], ["split_reference"])

    def test_no_op_aliases_blank_targets_and_explicit_retention(self):
        book = self.root/"aliases.xlsx"
        write_book(book, [replace(row("A", "D10"), new="[p]D0010"), replace(row("B", "D20"), new="D020"),
                          replace(row("C", "D30"), new="[p]D00040"), row("D", "D50"),
                          replace(row("E", "D60"), new="[P]D61"), replace(row("F", "D70"), new="[p]D070")])
        ref = literal_map(self.root/"keep.xlsx", ("old", "new"), ("D20", None), ("D30", "D40"),
                          ("D50", "[p]D0050"), ("D60", None), ("D70", "D71"))
        r = consistency_check(book, ref, resolve_short=True)
        self.assertEqual([i["reference_status"] for i in r["rows"]],
                         ["kept", "kept", "matched", "kept", "wrong", "omitted"])
        self.assertEqual((r["reference"]["proposed_changes"], r["reference"]["covered_changes"]), (2, 2))
        self.assertEqual((r["review_count"], r["blocked"]), (0, 2))
