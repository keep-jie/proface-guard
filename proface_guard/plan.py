"""Pure planner. A conflict blocks the entire batch. No automatic displacement."""
from collections import defaultdict
from dataclasses import dataclass, asdict, replace
from hashlib import sha256
import json
import re
from .address import parse, require
from .diagnostics import consistency, refresh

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

    def validate(self, *, allow_d_zr=False, resolve_short=False):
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
        raw = self.target
        require(not raw.lstrip().startswith("="), "地址含公式文本，请选择性粘贴为值 / paste the address value only")
        if resolve_short and not raw.startswith("["):
            raw = f"[{a.node}]{raw}"
        b = a if raw == self.old else parse(self.driver, raw, self.width).on_node(a.node)
        allowed = (allow_d_zr is True and self.driver in ("MIT_QETH", "MIT_SLMP")
                   and self.width in (16, 32) and {a.area, b.area} == {"D", "ZR"})
        require((a.area == b.area or allowed) and (a.bit is None) == (b.bit is None),
                "默认禁止跨区，D↔ZR 整字须显式启用 allow_d_zr / device area change")
        require(a == b or self.field not in READ_ONLY, "Interlock edits disabled")
        require(a == b or self.field != "bit_address" or b.writable, "Read-only input")
        return a, b


def canonical(row, **policy):
    old, new = row.validate(**policy)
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


def plan(rows, source="", baseline=None, excluded=(), blockers=(), *, allow_d_zr=False, resolve_short=False):
    require(type(allow_d_zr) is bool and type(resolve_short) is bool, "Expected boolean policy flags")
    policy = dict(allow_d_zr=allow_d_zr, resolve_short=resolve_short)
    addressed = []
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
            before, after = row.validate(**policy)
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
            if before.area != after.area:
                item["cross_area"] = before.area + " → " + after.area
            addressed.append((item, before, after))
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
                message = f"地址占用 / overlap G{other[0]['row']} {other[0]['key']} ({other[0]['normalized']})"
                for it in items:
                    if not it["issues"]:
                        it["issues"].append(message)
                        it["related"] = [f"G{x['row']}" for x in other[:12]]
                        it["overlap"] = True
    consistency(addressed)
    report = dict(schema=2, source_sha256=source, rows=fields, errors=errors,
                  excluded=list(excluded), policy=policy,
                  cross_area_count=sum("cross_area" in it for it in fields),
                  resolved_count=sum("resolved_node" in it for it in fields))
    refresh(report)
    report["approval"] = digest(report)
    return report


def audit(report, observed):
    """Compare all inventoried fields, including untouched ones and unexpected keys."""
    require(report["status"] == "preview", "Cannot verify a blocked plan")
    actual = unique_rows(observed)
    output = []
    for item in report["rows"]:
        target = Row(**{k: item[k] for k in COLUMNS})
        expect = canonical(target, **report.get("policy", {}))[1]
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
    return dict(report, rows=output, errors=errors, batch_errors=len(errors), mismatches=misses,
                status="failed" if misses else "verified")


def fixture_readback(rows):
    """Generate synthetic expected values for the tutorial only."""
    return [replace(r, old=r.target, new="") for r in rows]
