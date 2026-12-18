import unittest
from dataclasses import replace

from proface_guard.address import inspect_address, parse
from proface_guard.plan import Row, audit, fixture_readback, plan


def word(name, old, new="", width=16, field="word_address"):
    return Row("B1", name, field, "MIT_SLMP", width,
               "[PLC1]" + old, "[PLC1]" + new if new else "")


class Profiles(unittest.TestCase):
    def test_xy_depends_on_channel(self):
        for driver, radix, value in (("MIT_QETH", 16, 16), ("MIT_SLMP", 16, 16), ("MITFXETH", 8, 8)):
            for prefix in "XY":
                detail = inspect_address(driver, "[PLC1]" + prefix + "10", 1)
                self.assertEqual((detail["radix"], detail["decimal"]), (radix, value))
                self.assertEqual(detail["writable_area"], prefix == "Y")
        self.assertEqual(parse("MIT_QETH", "[PLC1]xa", 1).normalized, "[PLC1]X0000A")

    def test_m_and_d_remain_decimal(self):
        for driver in ("MIT_QETH", "MIT_SLMP", "MITFXETH"):
            for name, width in (("M10", 1), ("D10", 16)):
                self.assertEqual(parse(driver, "[PLC1]" + name, width).value, 10)

    def test_named_areas(self):
        for label, width, value in (("W1F", 16, 31), ("B1F", 1, 31), ("ZR30", 32, 30)):
            self.assertEqual(parse("MIT_SLMP", "[CELL_A]" + label, width).value, value)
        self.assertEqual(parse("MIT_SLMP", "[PLC1]D10.f", 1).bit, 15)

    def test_modbus_tables(self):
        for driver in ("MOD_GRE", "MOD_TCPM"):
            for table in "0134":
                raw = "[MB]" + table + "00001"
                detail = inspect_address(driver, raw, 1 if table in "01" else 16)
                self.assertEqual(detail["normalized"], raw)
                self.assertEqual(detail["writable_area"], table in "04")

    def test_safe_offsets(self):
        for driver, source, expected, width in (("MITFXETH", "X7", "X010", 1),
                                               ("MIT_SLMP", "X1F", "X0000020", 1),
                                               ("MIT_SLMP", "M19", "M00000020", 1),
                                               ("MIT_SLMP", "D19.A", "D00000020.A", 1),
                                               ("MOD_GRE", "400009", "400010", 16)):
            self.assertEqual(inspect_address(driver, "[P]" + source, width, 1)["shifted"],
                             "[P]" + expected)
        with self.assertRaises(ValueError):
            inspect_address("MITFXETH", "[P]X0", 1, -1)
        with self.assertRaises(ValueError):
            inspect_address("MOD_GRE", "[P]400001", 16, -1)

    def test_rejections(self):
        for drv, addr, width in [
            ("unknown", "[P]M1", 1), ("MITFXETH", "[P]X8", 1), ("MITFXETH", "[P]B10", 1),
            ("MIT_QETH", "[P]D1F", 16), ("MIT_SLMP", "[P]M1A", 1),
            ("MIT_QETH", "[P]D1.10", 1), ("MIT_QETH", "[P]Y1.0", 1),
            ("MIT_SLMP", "[P]D5", 1), ("MIT_SLMP", "[P]X5", 16),
            ("MIT_SLMP", "D1", 16), ("MIT_SLMP", "[P]D0", True),
            ("MIT_SLMP", "[P]D99999999", 32), ("MOD_GRE", "[P]40001", 16),
            ("MOD_GRE", "[P]400000", 16), ("MOD_GRE", "[P]465536", 32),
            ("MOD_TCPM", "[P]000003", 32), ("MOD_TCPM", "[P]400001", 1),
        ]:
            with self.subTest(addr=addr), self.assertRaises(ValueError):
                parse(drv, addr, width)


class Planner(unittest.TestCase):
    def test_second_word_collision_marks_both(self):
        result = plan([word("A", "D1", "D20", 32), word("B", "D21")])
        self.assertEqual((result["status"], result["blocked"]), ("blocked", 2))

    def test_new_shared_destination(self):
        rows = [word("A", "D1", "D10"), word("B", "D2", "D10")]
        self.assertEqual(plan(rows)["blocked"], 2)
        self.assertEqual(plan([rows[0], replace(rows[0], part="B")])["blocked"], 0)

    def test_bit_overlap(self):
        a = word("A", "D2.A", "D9.1", 1, "lamp_bit_address")
        b = word("B", "D3.A", "D9.2", 1, "lamp_bit_address")
        self.assertEqual(plan([a, b])["blocked"], 0)
        self.assertEqual(plan([a, b, word("C", "D9")])["blocked"], 3)
        self.assertEqual(plan([a, replace(b, new=a.new)])["blocked"], 2)

    def test_all_owners_of_word_and_subfield(self):
        a = word("A", "D10")
        b = word("B", "D10.0", "", 1, "lamp_bit_address")
        new = word("C", "D0", "D10")
        self.assertEqual(plan([a, b, new])["blocked"], 3)
        self.assertEqual(plan([new, b, a])["blocked"], 3)

    def test_swap_is_simultaneous(self):
        result = plan([word("A", "D1", "D2"), word("B", "D2", "D1")])
        self.assertEqual((result["changes"], result["blocked"]), (2, 0))

    def test_padding_is_not_an_edit(self):
        self.assertEqual(plan([word("A", "D2", "D00000002")])["kept"], 1)

    def test_separate_devices_and_driver_consistency(self):
        a = word("A", "D1", "D10")
        b = replace(word("B", "D10"), old="[PLC2]D10")
        self.assertEqual(plan([a, b])["blocked"], 0)
        self.assertEqual(plan([a, replace(b, old="[PLC1]D22", driver="MIT_QETH")])["blocked"], 1)

    def test_unsafe_edits(self):
        a = word("A", "D10", "D100")
        for row in (replace(a, new="[PLC2]D100"), replace(a, new="[PLC1]W100"),
                    replace(a, field="description"), replace(a, width=1),
                    word("A", "X1", "X2", 1, "bit_address"),
                    word("A", "M1", "M2", 1, "interlock_address")):
            with self.subTest(row=row):
                self.assertEqual(plan([row])["status"], "blocked")

    def test_membership_and_metadata(self):
        a, b = word("A", "D10", "D100"), word("B", "D20")
        self.assertEqual(plan([a], baseline=[a, b])["status"], "blocked")
        self.assertEqual(plan([a, b], baseline=[a])["blocked"], 1)
        self.assertEqual(plan([replace(a, width=32)], baseline=[a])["blocked"], 1)
        self.assertEqual(plan([replace(a, old="[PLC1]D30")], baseline=[a])["blocked"], 1)
        with self.assertRaises(ValueError):
            plan([a, a])

    def test_plan_binding(self):
        a = word("A", "D10", "D100")
        result = plan([a], "abc")
        self.assertEqual(result["approval"], plan([a], "abc")["approval"])
        for other in (plan([a], "xyz"), plan([replace(a, new="[PLC1]D110")], "abc"),
                      plan([a], "abc", excluded=["opaque"])):
            self.assertNotEqual(result["approval"], other["approval"])

    def test_audit_includes_kept_missing_extra(self):
        rows = [word("A", "D10", "D100"), word("B", "D20")]
        expected = plan(rows)
        correct = fixture_readback(rows)
        self.assertEqual(audit(expected, correct)["status"], "verified")
        self.assertEqual(audit(expected, rows)["status"], "failed")
        self.assertEqual(audit(expected, correct[1:])["mismatches"], 1)
        self.assertEqual(audit(expected, correct + [word("C", "D30")])["mismatches"], 1)
        self.assertEqual(audit(expected, [correct[0], word("B", "D21")])["mismatches"], 1)
        with self.assertRaises(ValueError):
            audit(plan(rows, blockers=["unknown"]), correct)

    def test_many_shared_references(self):
        rows = [word("A" + str(n), "D5", "D6") for n in range(1000)]
        self.assertEqual(plan(rows)["changes"], 1000)
        self.assertEqual(plan([*rows, word("B", "D6")])["blocked"], 1001)
