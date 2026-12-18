"""Pure planner. A conflict blocks the entire batch. No automatic displacement."""
from collections import defaultdict
from dataclasses import dataclass, asdict, replace
from hashlib import sha256
import json
import re
from .address import parse, require

COLUMNS = ("screen", "part", "field", "driver", "width", "old", "new", "note")
TEXT = {"text", "label_0", "label_1"}
BITS = {"bit_address", "lamp_bit_address", "interlock_address"}
WORDS = {"word_address", "base_address", "lamp_word_address"}
READ_ONLY = {"interlock_address"}


@dataclass(frozen=True)
class Row:
    screen: str
    part: str
    field: str
    driver: str
    width: int
    old: str
    new: str = ""
    note: str = ""

    @property
    def key(self):
        return "/".join((self.screen, self.part, self.field))

    @property
    def target(self):
        return self.new or self.old

    def validate(self):
        require(re.fullmatch(r"[BW][1-9][0-9]{0,4}", self.screen), "Expected B1 or W1")
        require(re.fullmatch(r"[\w@.-]{1,80}", self.part), "Invalid part ID")
        require(self.field in TEXT | BITS | WORDS, "Unsupported field")
        require(type(self.width) is int, "Width must be an integer")
        require(max(len(self.old), len(self.new), len(self.note)) <= 2048, "Field too long")
        if self.field in TEXT:
            require(self.width == 0 and not self.driver, "Text requires width 0 and empty driver")
            require(not self.new or self.new.strip(), "Blank replacement text")
            return None, None
        require(self.width in ((1,) if self.field in BITS else
                               (16,) if self.field == "lamp_word_address" else (16, 32)),
                "Field and width differ")
        a = parse(self.driver, self.old, self.width)
        b = a if self.target == self.old else parse(self.driver, self.target, self.width).on_node(a.node)
        require(a.area == b.area and (a.bit is None) == (b.bit is None),
                "禁止跨软元件区替换 / device area change")
        require(a == b or self.field not in READ_ONLY, "Interlock edits disabled")
        require(a == b or self.field != "bit_address" or b.writable, "Read-only input")
        return a, b


def canonical(row):
    old, new = row.validate()
    if not old:
        return row.old, row.target  # Text and captions are case-sensitive.
    # Area, number and bit syntax are already canonical. Fold only device names.
    node = old.node.casefold()
    return old.on_node(node).normalized, new.on_node(node).normalized


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def unique_rows(rows):
    result = {}
    for row in rows:
        require(row.key not in result, f"部件槽重复 / duplicate slot {row.key}")
        result[row.key] = row
    return result


def plan(rows, source="", baseline=None, excluded=(), blockers=()):
    require(0 < len(rows) <= 50000, "Expected 1–50000 data rows")
    errors = list(blockers)
    rows_by_key = unique_rows(rows)
    expected = unique_rows(baseline) if baseline is not None else None
    if expected is not None:
        for key in sorted(expected.keys() - rows_by_key.keys()):
            errors.append(f"缺行 / missing {key}")
    fields = []
    occupied = defaultdict(dict)
    nodes = {}
    for number, row in enumerate(rows, 2):
        item = dict(asdict(row), row=number, key=row.key, state="keep", issues=[])
        fields.append(item)
        try:
            before, after = row.validate()
            if expected is not None:
                ref = expected.get(row.key)
                require(ref is not None, "Unknown part or slot")
                require((ref.width, ref.driver) == (row.width, row.driver), "驱动或位宽不符 / metadata mismatch")
                original, _ = ref.validate()
                if original is None:
                    unchanged = ref.old == row.old
                else:
                    before = before.on_node(original.node)
                    after = after.on_node(original.node)
                    unchanged = before == original
                require(unchanged, "旧值与工程不符 / stale old value")
            changed = before != after if before else row.old != row.target
            if changed:
                item["state"] = "edit"
            if not before:
                continue
            # Bound references already use the project spelling. For table-only plans,
            # group aliases by the first old spelling, including retained references.
            driver, name = nodes.setdefault(before.node.casefold(), (row.driver, before.node))
            require(driver == row.driver, "PLC has inconsistent drivers")
            before, after = before.on_node(name), after.on_node(name)
            item.update(radix=before.radix, normalized=after.normalized)
            if not row.target.startswith(f"[{name}]"):
                item["resolved_node"] = name
            # Group identical references. A signal intentionally shared before the move
            # can remain shared. Joining different signals is never inferred to be safe.
            for cell, mask in after.cells():
                signature = (before, after, mask)
                occupied[cell].setdefault(signature, []).append(item)
        except ValueError as exc:
            item["issues"].append(str(exc))

    for cell, groups in occupied.items():
        # Mark all owners, even if several different retained fields cover one bit.
        # One witness per group avoids quadratic work for heavily aliased signals.
        if len(groups) < 2:
            continue
        for bit in range(16):
            owners = [(old != new, items) for (old, new, mask), items in groups.items()
                      if mask & (1 << bit)]
            if len(owners) < 2:
                continue
            witness = next((items for changed, items in owners if changed), None)
            if witness is None:
                continue
            for _, items in owners:
                other = witness
                if items is witness:
                    other = owners[1][1] if owners[0][1] is witness else owners[0][1]
                message = "地址占用 / overlap " + other[0]["key"]
                for it in items:
                    if not it["issues"]:
                        it["issues"].append(message)
    for item in fields:
        if item["issues"]:
            item["state"] = "blocked"
    count = lambda state: sum(r["state"] == state for r in fields)
    report = dict(schema=1, source_sha256=source, rows=fields, errors=errors,
                  excluded=list(excluded), changes=count("edit"), kept=count("keep"),
                  blocked=count("blocked"), status="preview")
    if errors or report["blocked"]:
        report["status"] = "blocked"
    report["approval"] = digest(report)
    return report


def audit(report, observed):
    """Compare all inventoried fields, including untouched ones and unexpected keys."""
    require(report["status"] == "preview", "Cannot verify a blocked plan")
    actual = unique_rows(observed)
    output = []
    for item in report["rows"]:
        target = Row(**{k: item[k] for k in COLUMNS})
        expect = canonical(target)[1]
        got = actual.pop(target.key, None)
        issue = ""
        try:
            require(got is not None, "缺少回读 / missing")
            require(not got.new, "Readback must contain actual values in old, with new empty")
            require((got.driver, got.width) == (target.driver, target.width), "Driver or width changed")
            require(canonical(got)[0] == expect, "回读不一致 / mismatch")
        except ValueError as exc:
            issue = str(exc)
        output.append(dict(item, actual=got.old if got else None, verified=not issue,
                           issues=[issue] if issue else []))
    errors = [f"额外字段 / unexpected {key}" for key in sorted(actual)]
    misses = sum(not row["verified"] for row in output) + len(errors)
    return dict(report, rows=output, errors=errors, mismatches=misses,
                status="failed" if misses else "verified")


def fixture_readback(rows):
    """Generate synthetic expected values for the tutorial only."""
    return [replace(r, old=r.target, new="") for r in rows]
