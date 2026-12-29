"""Read ordinary point tables into explicit inventory slots, without editing either input."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from .address import DEVICE, NODE, parse, require
from .diagnostics import refresh, review
from .plan import READ_ONLY, TEXT, canonical, unique_rows
from .sheet import MAX_BYTES, _xlsx

PAIRS = {("原地址", "新地址"), ("旧地址", "新地址"), ("old", "new"), ("old_address", "new_address")}
SLOTS = {("画面", "部件", "字段", "旧值", "新值"), ("screen", "part", "field", "old", "new")}
AXES = {("工位", "轴号", "轴名", "新轴名", "当前位置", "新位置", "命令", "新命令", "反馈", "新反馈"),
        ("模块", "轴号", "轴名", "新轴名", "当前位置", "新位置", "命令", "新命令", "反馈", "新反馈"),
        ("station", "axis", "name", "new_name", "position", "new_position", "command",
         "new_command", "feedback", "new_feedback")}


def read_map(path):
    path = Path(path)
    require(path.suffix.lower() == ".xlsx" and path.stat().st_size <= MAX_BYTES,
            "Expected a plain .xlsx map up to 16 MiB")
    raw = path.read_bytes()
    _xlsx(raw, last_column="J")
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        require(len(book.sheetnames) == 1 and book.worksheets and book.worksheets[0].sheet_state == "visible",
                "只保留一个可见工作表 / single visible mapping sheet required")
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        records = sheet.iter_rows(max_col=10)
        headers = [c.value for c in next(records, [])]
        while headers and headers[-1] is None:
            headers.pop()
        header = tuple(headers)
        kind = "pairs" if header in PAIRS else "axes" if header in AXES else "slots" if header in SLOTS else ""
        require(kind, "请使用 原地址/新地址、工位轴号十列或画面部件字段五列 / unsupported map header")
        lines = []
        for n, record in enumerate(records, 2):
            require(all(c.data_type not in ("f", "e") for c in record), f"Map row {n}: use literal values")
            require(all(c.value is None for c in record[len(header):]), f"Map row {n}: extra column")
            values = [c.value if c.value is not None else "" for c in record[:len(header)]]
            if not any(v != "" for v in values):
                continue
            for i, val in enumerate(values):
                if kind == "axes" and i < 2 and type(val) is int:
                    values[i] = str(val)
                else:
                    require(isinstance(val, str) and len(val) <= 2048,
                            f"点表第 {n} 行请用文本保存地址 / store addresses as text")
            lines.append((n, values))
        require(0 < len(lines) <= 50000, "No mapping rows or too many rows")
        return kind, lines, sha256(raw).hexdigest()
    finally:
        book.close()


def _address_key(value):
    match = NODE.fullmatch(value)
    if match:
        node, raw = match[1].casefold(), match[2].upper()
    else:
        node, raw = "", value.upper()
    device = DEVICE.fullmatch(raw)
    if device:
        area, digits, bit = device.groups()
        raw = area + (digits.lstrip("0") or "0") + ("." + bit if bit else "")
    return node, raw


@dataclass
class Mapping:
    targets: dict
    evidence: dict
    errors: list
    omissions: list
    summary: dict


def resolve_map(rows, path, *, allow_d_zr=False):
    kind, lines, checksum = read_map(path)
    slots = unique_rows(rows)
    index = defaultdict(list)
    labels = defaultdict(lambda: defaultdict(list))
    targets, evidence, errors, omissions = {}, {}, [], []
    seen_axes, seen_rules, axis_names = set(), set(), set()
    for row in rows:
        if row.field == "text":
            labels[row.old][row.screen].append(row)
        elif row.field not in TEXT and row.field not in READ_ONLY:
            node, body = _address_key(row.old)
            index[("", body)].append(row)
            index[(node, body)].append(row)

    def bind(old, new, origin, role="", key=None):
        if not old and not new and key is None:
            return
        require(old or (key in slots and slots[key].field in TEXT), "Missing old value")
        selector = key if key is not None else _address_key(old)
        require((selector, role) not in seen_rules, "Duplicate mapping rule")
        seen_rules.add((selector, role))
        candidates = ([slots[key]] if key in slots else []) if key is not None else index.get(selector, [])
        if role:
            candidates = [row for row in candidates if row.field == role]
        require(candidates, f"找不到旧值或字段 / no matching slot for {old[:90]}")
        if key is None:
            identities = {(row.driver, row.width, _address_key(row.old)) for row in candidates}
            require(len(identities) == 1, "同名地址跨设备或位宽，请用五列指定字段 / ambiguous address")
        for row in candidates:
            require(row.key not in targets and row.key not in pending,
                    f"重复映射 / duplicate mapping {row.key}")
            require(row.field not in READ_ONLY or not new, "Interlock edits disabled")
            candidate = replace(row, new=new)
            if row.field in TEXT:
                require(old == row.old, f"Stale text {row.key}")
                candidate.validate()
            else:
                before = parse(row.driver, row.old, row.width)
                explicit = old if old.startswith("[") else f"[{before.node}]{old}"
                require(parse(row.driver, explicit, row.width).on_node(before.node) == before,
                        f"旧地址不符 / stale address {row.key}")
                _, after = candidate.validate(allow_d_zr=allow_d_zr, resolve_short=True)
                if new:
                    candidate = replace(candidate, new=after.normalized)
            pending[row.key] = (candidate.new, origin)

    for n, values in lines:
        # An invalid axis must not appear partially matched in a blocked report.
        pending = {}
        origin = f"点表 {n} / Map {n}"
        try:
            if kind == "pairs":
                bind(*values, origin)
            elif kind == "slots":
                screen, part, field, old, new = values
                key = "/".join((screen, part, field))
                require(key in slots and (screen, part, field) == (slots[key].screen, slots[key].part,
                                                                    slots[key].field), "Unknown slot")
                bind(old, new, origin, key=key)
            else:
                station, axis, label, rename = values[:4]
                if not all(x.strip() for x in (station, axis, label)):
                    omissions.append(f"{origin} 缺工位、轴号或轴名，整行保留 / incomplete axis, skipped")
                    if any(values[3::2]):
                        errors.append(f"{origin} 缺少轴标识却有新值 / targets on unidentified axis")
                    continue
                axis_id = (station.strip().casefold(), axis.strip().casefold())
                require(axis_id not in seen_axes, "Duplicate station and axis")
                seen_axes.add(axis_id)
                origin += f" · {station[:40]}/{axis[:40]}"
                for i, role in ((4, "word_address"), (6, "bit_address"), (8, "lamp_bit_address")):
                    bind(values[i], values[i+1], origin + " · " + role, role)
                # Only bind repeated text on pages containing a matched role for this axis.
                # A title, a screen number and physical proximity are not evidence.
                axis_names.add(label)
                pages = labels.get(label, {})
                linked = {slots[k].screen for k in pending}
                choose = linked.intersection(pages)
                if not linked and len(pages) == 1:
                    choose = set(pages)
                require(choose, "轴名缺少唯一画面依据，请用五列明细 / no unambiguous label page")
                for screen in sorted(choose):
                    group = pages[screen]
                    require(len(group) == 1, f"{screen} 有同名轴，请用五列明细 / ambiguous label")
                    bind(label, rename, origin + " · 轴名 " + screen, key=group[0].key)
            for slot, (value, trace) in pending.items():
                targets[slot], evidence[slot] = value, trace
        except ValueError as exc:
            errors.append(f"{origin} {exc}")
    details = dict(format=kind, sha256=checksum, input_rows=len(lines), matched_fields=len(targets),
                   unmatched_fields=len(rows) - len(targets), preserved=sum(not v for v in targets.values()),
                   skipped_rows=len(omissions), errors=len(errors))
    if kind == "axes":
        unmatched = [r.key for r in rows if r.field == "text" and r.old in axis_names and r.key not in targets]
        details.update(unassigned_labels=len(unmatched), unassigned_examples=unmatched[:10])
    return Mapping(targets, evidence, errors, omissions, details)


def _reference_status(item, row, result, policy):
    """Compare a single slot without changing its proposed value or any planner errors."""
    expected = replace(row, new=result.targets[row.key]) if row.key in result.targets else None
    if expected is not None:
        item["evidence"] = result.evidence[row.key]
        item["reference_target"] = expected.target

    # Overlaps have valid values on both sides. Other planner errors (invalid
    # address, stale inventory slot, etc.) preclude a reliable comparison.
    if item["issues"] and not item.get("overlap"):
        return "invalid"
    old, proposed = canonical(row, **policy)
    if expected is None:
        if old == proposed:
            return "kept"
        review([item], "missing_reference",
               "独立点表未覆盖此修改，请人工核对 / Change not covered by reference. Check manually.")
        return "uncovered"
    if proposed == canonical(expected, **policy)[1]:
        return "kept" if old == proposed else "matched"
    if old == proposed:
        reason = "漏改，与独立点表不符 / reference mismatch (omitted change)"
        status = "omitted"
    else:
        reason = "目标值与独立点表不符 / reference mismatch (wrong value)"
        status = "wrong"
    item["issues"].append(f"{reason} → {expected.target[:130]}")
    return status


def check_reference(report, rows, reference):
    """Measure changes separately from inventory coverage. Never fill missing targets."""
    if reference is None:
        return
    policy = report["policy"]
    result = resolve_map(rows, reference, allow_d_zr=policy["allow_d_zr"])
    report.update(reference=result.summary, map_omissions=result.omissions)
    report["errors"].extend(result.errors)
    if result.omissions:
        report["errors"].append("独立点表存在未识别的轴 / incomplete reference axes")
    counts = Counter()
    for item, row in zip(report["rows"], rows, strict=True):
        status = _reference_status(item, row, result, policy)
        item["reference_status"] = status
        counts[status] += 1
    # Count each valid, canonical change once, even when a conflict blocks it.
    # Omissions have an expected change but no actual proposal.
    covered = counts["matched"] + counts["wrong"]
    report["reference"].update(proposed_changes=covered + counts["uncovered"],
                               covered_changes=covered, uncovered_changes=counts["uncovered"],
                               matched_changes=counts["matched"], wrong_changes=counts["wrong"],
                               omitted_changes=counts["omitted"])
    refresh(report)
