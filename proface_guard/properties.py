"""Review and patch a small, explicit allow-list of existing Base-screen properties."""
from collections import defaultdict
import copy
from dataclasses import asdict, replace
from pathlib import Path
import re
import shutil
import tempfile
from unicodedata import normalize

from .address import require
from .diagnostics import label_estimate, refresh, review
from .files import sha
from .native import (_area, _call, _same_pages, inventory, project_check, snapshot,
                     write_checked)
from .plan import Row, digest, unique_rows
from .report import save_reports
from .sheet import read_inventory, write_book

GEOMETRY = {"x", "y", "width", "height"}
COLORS = {"fill_0", "fill_1", "frame_0", "frame_1"}
ACTIONS = {1: "add", 2: "subtract"}
ACTION_CODES = {v: k for k, v in ACTIONS.items()}
STOCK = {"SW_PL001_OFF": "SW_PL001_ON", "LM_PL202_OFF": "LM_PL202_ON"}
SCOPE = "基础画面 · 可核验的部件属性 / Base screens, supported properties only"


def property_rows(data, inv):
    rows, slots, exclusions = [], {}, list(inv.excluded)
    known = set(inv.slots.values())
    for pg, page in enumerate(data["pages"]):
        if page["screen_type"] != "Base":
            exclusions.append(f"{page['screen_type']} {page['screen']} properties not supported")
            continue
        screen = "B" + str(page["screen"])
        for idx, part in enumerate(page["parts"]):
            if (pg, idx) not in known:
                continue
            name = part["parts_id"] or f"@{idx}"
            key = screen + "/" + name
            typ = part["type"]
            note = str(page["title"])[:200] + " · " + typ

            def add(field, value, hint):
                row = Row(screen, name, field, typ, idx, str(value), "", note + " · " + hint)
                rows.append(row)
                slots[row.key] = pg, idx

            bounds = ("x", "y", "width", "height") if typ == "switch_lamp" else ("x", "y")
            for field in bounds:
                v = part.get(field)
                if type(v) in (int, float) and 0 <= v <= 65535 and int(v) == v:
                    add(field, int(v), "整数像素 / px")
            if typ != "switch_lamp":
                continue
            art = part.get("artwork_0")
            if art in STOCK and (not part.get("lamp") or part.get("artwork_1") == STOCK[art]):
                for state in range(2 if part.get("lamp") else 1):
                    for prefix in ("fill_", "frame_"):
                        field = prefix + str(state)
                        color = part.get(field)
                        if color and re.fullmatch("#[0-9A-F]{6}", color):
                            add(field, color, part[f"artwork_{state}"] + " · #RRGGBB")
            else:
                exclusions.append(key + " 非已验证的标准图形，保留颜色 / custom or unknown graphic")
            action = part.get("word_action_code")
            if action is None:
                continue
            arithmetic = action in ACTIONS and part.get("word_format") == 3 and "base_address" in part["addresses"]
            preset = action == 0 and part.get("word_format") == 0
            value = part.get("word_constant")
            if (part.get("actions") == 1 and part.get("word_length_code") == 0 and
                    "word_address" in part["addresses"] and (arithmetic or preset) and
                    type(value) is int and 0 <= value <= 32767):
                if arithmetic:
                    add("word_action", ACTIONS[action], "add / subtract · " + part["addresses"]["base_address"])
                add("word_constant", value, "步长 / step" if arithmetic else "写入值 / preset")
            else:
                exclusions.append(key + " 非简单十六位常量 / unsupported word operation")
    unique_rows(rows)
    require(0 < len(rows) <= 50000, "No supported properties or over 50,000 rows")
    return rows, slots, exclusions


def export_parts(project, workbook, zh=False):
    data, source = snapshot(project)
    inv = inventory(data)
    rows, _, exclusions = property_rows(data, inv)
    write_book(workbook, rows, source, zh, properties=True)
    return dict(source_sha256=source, fields=len(rows), excluded=exclusions,
                blockers=inv.blockers, check=data["check"], scope=SCOPE,
                sheet="Parts", editable_column="G")


def inline_rows(rows, edits):
    require(type(edits) is list and 1 <= len(edits) <= 500, "Supply 1..500 property rules")
    original = unique_rows(rows)
    changes = {}
    for n, entry in enumerate(edits, 1):
        require(type(entry) is dict and entry.keys() == {"parts", "field", "old", "new"},
                f"Edit {n}: expected parts, field, old, new")
        parts, field = entry["parts"], entry["field"]
        require(type(parts) is list and 1 <= len(parts) <= 5000 and type(field) is str,
                f"Edit {n}: list explicit screen/part keys")
        require(all(type(entry[k]) in (str, int) and 0 < len(str(entry[k])) <= 80 for k in ("old", "new")),
                "Use a short literal old and new value")
        for part in parts:
            require(type(part) is str and part.count("/") == 1 and "/" not in field, "Use B1/SL_0000")
            key = part + "/" + field
            require(key in original, f"Unknown or unsupported property {key}")
            require(key not in changes, f"Duplicate property {key}")
            require(original[key].old == str(entry["old"]), f"Stale original property {key}")
            changes[key] = str(entry["new"])
    return [replace(r, new=changes.get(r.key, "")) for r in rows]


def _parse_value(field, value):
    if field in COLORS:
        require(re.fullmatch("#[0-9a-fA-F]{6}", value), "Use #RRGGBB")
        return value.upper()
    if field == "word_action":
        require(value in ACTION_CODES, "Only add ↔ subtract")
        return ACTION_CODES[value]
    require(field in GEOMETRY | {"word_constant"} and re.fullmatch(r"[0-9]{1,5}", value),
            "Expected a nonnegative integer")
    number = int(value)
    if field == "word_constant":
        require(number <= 32767, "Word step/preset must be 0..32767")
    elif field in ("width", "height"):
        require(number >= 8, "Size must be at least 8 pixels")
    return number


def _layout(data, expected, moved):
    hw = data["hardware"]
    for (pg, idx), items in moved.items():
        orig, target = data["pages"][pg]["parts"], expected["pages"][pg]["parts"]
        part = target[idx]
        if (part["x"] < 0 or part["y"] < 0 or part["x"] + part["width"] > hw["width"] or
                part["y"] + part["height"] > hw["height"]):
            for item in items:
                item["issues"].append("超出画面 / outside screen")
        for i, other in enumerate(target):
            if i == idx:
                continue
            if _area(part, other) > _area(orig[idx], orig[i]):
                for item in items:
                    item["issues"].append(f"新增重叠 / increases overlap with {other['parts_id'] or '@'+str(i)}")
                break
        if part["width"] < orig[idx]["width"] or part["height"] < orig[idx]["height"]:
            for label in part.get("labels", []):
                w, h = label_estimate(label)
                if w > part["width"] or h > part["height"]:
                    review(items, "label_fit", "缩小后文字可能截断 / estimated caption clipping")
                    break


def _prepare(data, source, inv, workbook=None, edits=None):
    require((workbook is None) != (edits is None), "Provide one Parts workbook or inline edits")
    original, slots, exclusions = property_rows(data, inv)
    if workbook is not None:
        book = read_inventory(workbook, properties=True)
        require(book.integrity == "matched" and book.source == source,
                book.problem or "工程或清单已变化 / source or property inventory changed")
        rows = book.rows
        require({r.key: replace(r, new="", note="") for r in unique_rows(rows).values()} ==
                {r.key: replace(r, note="") for r in original}, "Missing or stale property rows")
    else:
        rows = inline_rows(original, edits)
    expected = copy.deepcopy(data)
    fields, jobs = [], []
    moved = defaultdict(list)
    for n, row in enumerate(rows, 2):
        item = dict(asdict(row), key=row.key, row=n, state="keep", issues=[])
        fields.append(item)
        if not row.new:
            continue
        try:
            before = _parse_value(row.field, row.old)
            after = _parse_value(row.field, row.new)
            if before == after:
                continue
            pg, idx = slots[row.key]
            page = expected["pages"][pg]
            part = page["parts"][idx]
            field = "word_action_code" if row.field == "word_action" else row.field
            require(part[field] == before, f"Stale value {row.key}")
            part[field] = after
            jobs.append(dict(screen_type="Base", screen=page["screen"], index=idx,
                             parts_id=part["parts_id"], field=field, old=before, new=after))
            item.update(state="edit", normalized=row.new if row.field == "word_action" else str(after))
            if row.field in GEOMETRY:
                moved[pg, idx].append(item)
            if row.field == "word_action":
                review([item], "arithmetic_direction", "加减方向改变，请确认标签及基准 / check direction, caption and basis")
            if row.field == "word_constant":
                for label in part.get("labels", []):
                    if re.search(rf"(?<![0-9]){before}(?![0-9])", normalize("NFKC", label or "")):
                        review([item], "constant_caption",
                               "标签含旧数值，修改常数不会改标签 / check caption for the old value")
                        break
        except ValueError as exc:
            item["issues"].append(str(exc))
    # Action changes restore the old constant. Apply requested constant edits afterwards.
    jobs.sort(key=lambda j: j["field"] == "word_constant")
    _layout(data, expected, moved)
    report = dict(schema=2, scope=SCOPE, kind="properties", source_sha256=source, native_verified=False,
                  native_check=data["check"], rows=fields, errors=list(inv.blockers), excluded=exclusions,
                  inventory_integrity="matched", verification_kind="native_preview",
                  input_kind="properties_workbook" if workbook is not None else "explicit_parts")
    refresh(report)
    return report, jobs, expected


def _review(project, workbook, edits):
    data, source = snapshot(project)
    report, jobs, expected = _prepare(data, source, inventory(data), workbook, edits)
    if jobs and report["status"] == "preview":
        # A non-saving trial catches native size snapping and palette normalization before approval.
        with tempfile.TemporaryDirectory(prefix="guard-") as temp:
            stage = Path(temp) / "input.prx"
            shutil.copyfile(project, stage)
            require(sha(stage) == source, "Source changed")
            try:
                trial = _call("property_probe", folder=temp, changes=jobs)
                project_check(trial)
                report["errors"].extend(_same_pages(expected, trial))
            except (RuntimeError, ValueError) as exc:
                report["errors"].append("原生属性试改未通过 / native probe failed " + str(exc)[:280])
            refresh(report)
    report["approval"] = digest({k: v for k, v in report.items() if k != "native_check"})
    return report, jobs, expected


def _compare(report, actual, readback):
    found = unique_rows(property_rows(actual, readback)[0])
    output = []
    for item in report["rows"]:
        row = found.pop(item["key"], None)
        target = item.get("normalized", item["old"])
        matched = row is not None and row.old == target
        output.append(dict(item, actual=row.old if row else None, verified=matched,
                           issues=[] if matched else ["部件属性回读不符 / property mismatch"]))
    errors = ["Unexpected property " + key for key in sorted(found)]
    mismatches = sum(not r["verified"] for r in output) + len(errors)
    return dict(report, rows=output, errors=errors, mismatches=mismatches,
                status="failed" if mismatches else "verified")


def part_preview(project, folder, workbook=None, edits=None):
    report, _, _ = _review(project, workbook, edits)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save_reports(folder, report)
    return report


def part_apply(project, folder, approval, workbook=None, edits=None, acknowledge_review=False):
    report, jobs, expected = _review(project, workbook, edits)
    require(report["status"] == "preview" and jobs, "Blocked or empty property plan")
    require(approval == report["approval"], "Stale or unapproved property plan")
    require(not report["needs_review"] or acknowledge_review is True,
            "待核项未确认 / review flagged properties before setting acknowledge_review")
    report["review_acknowledged"] = report["needs_review"]
    return write_checked(Path(project), Path(folder), report, jobs, expected, _compare)
