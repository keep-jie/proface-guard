"""Explainable, bounded review signals. Never infer an axis from nearby artwork."""
from collections import defaultdict
from unicodedata import east_asian_width


def link_rows(items):
    # An example of both sides is enough even for 50,000 references to one signal.
    return [f"G{entry['row']}" for entry in items[:12]]


def review(items, code, message):
    cells = link_rows(items)
    for item in items:
        item.setdefault("review", []).append(dict(code=code, message=message, cells=cells,
                                                   involved=len(items)))


def _role_order(cmd, feedback):
    return (cmd.value, cmd.bit or 0) < (feedback.value, feedback.bit or 0)


def consistency(addresses):
    shared = defaultdict(list)
    buttons = defaultdict(dict)
    for item, before, after in addresses:
        shared[before].append((item, after))
        if item["field"] in ("bit_address", "lamp_bit_address"):
            buttons[item["screen"], item["part"]][item["field"]] = (item, before, after)
    for group in shared.values():
        if len({after for _, after in group}) <= 1:
            continue
        # Put one representative of each outcome first in the related-cell list.
        first = {}
        for item, after in group:
            first.setdefault(after, item)
        items = list(first.values()) + [i for i, a in group if first[a] is not i]
        if sum(i["field"] == "base_address" for i in items) > 1:
            review(items, "split_base", "同一运算基准被拆分，请核对加减按钮 / split arithmetic base")
        else:
            review(items, "split_reference", "同一旧址的去向不一致，含保留项时请核对漏改 / split reference")
    for pair in buttons.values():
        if len(pair) != 2:
            continue
        cmd, old_cmd, new_cmd = pair["bit_address"]
        lamp, old_fb, new_fb = pair["lamp_bit_address"]
        if old_cmd == old_fb or new_cmd == new_fb:
            continue
        swapped = old_cmd == new_fb and old_fb == new_cmd
        comparable = (old_cmd.node == old_fb.node and
                      old_cmd.area == old_fb.area == new_cmd.area == new_fb.area)
        if swapped or (comparable and _role_order(old_cmd, old_fb) != _role_order(new_cmd, new_fb)):
            review([cmd, lamp], "role_reversal",
                   "命令与反馈地址的相对顺序反转，需对照独立点表 / check command and feedback roles")


def label_estimate(text):
    """Conservative reference grid, *not* a native font measurement."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    width = max(sum(16 if east_asian_width(c) in ("F", "W") else 8 for c in line) for line in lines)
    return width + 8, len(lines) * 16 + 4


def label_review(item, part):
    width, height = label_estimate(item["new"])
    if width > part["width"] or height > part["height"]:
        review([item], "label_fit",
               f"标签估算 {width}×{height} px，部件 {part['width']}×{part['height']} px，"
               "请检查字体及截断 / estimated label fit only")


def refresh(report):
    for row in report["rows"]:
        if row["issues"]:
            row["state"] = "blocked"
    for name, state in (("changes", "edit"), ("kept", "keep"), ("blocked", "blocked")):
        report[name] = sum(row["state"] == state for row in report["rows"])
    report["review_count"] = sum(bool(row.get("review")) for row in report["rows"])
    report["needs_review"] = bool(report["review_count"])
    report["batch_errors"] = len(report["errors"])
    report["status"] = "blocked" if report["blocked"] or report["errors"] else "preview"


def brief(row):
    """Only selected report fields go over stdio. User-provided strings are data."""
    result = {k: str(row.get(k, ""))[:160] for k in ("key", "old", "new")}
    result["cell"] = f"G{row['row']}"
    for k in ("screen", "part", "field", "note"):
        if row.get(k):
            result[k] = str(row[k])[:160]
    if row.get("issues"):
        result["issues"] = [str(issue)[:220] for issue in row["issues"][:3]]
    if row.get("related"):
        result["related"] = [str(x)[:16] for x in row["related"][:12]]
    if row.get("review"):
        result["review"] = [
            dict(code=str(w.get("code", ""))[:60], message=str(w.get("message", ""))[:220],
                 cells=[str(c)[:16] for c in w.get("cells", [])[:12]])
            for w in row["review"][:3]]
    if row.get("radix") in (8, 10, 16) and row.get("width") in (1, 16, 32):
        result.update(driver=str(row.get("driver", ""))[:80], width=row["width"], radix=row["radix"])
    for k in ("actual", "held", "evidence", "reference_target", "reference_status", "normalized", "state"):
        if k in row:
            result[k] = str(row[k])[:180]
    return result


def select_rows(report, view="issues"):
    for r in report["rows"]:
        if (view == "all" or (view == "issues" and (r["issues"] or r.get("review"))) or
                (view == "changes" and r["state"] == "edit") or
                (view == "held" and r.get("held")) or (view == "review" and r.get("review"))):
            yield r


def finding_counts(report):
    """Count the full issues view, not a display page or the number of messages."""
    flagged = sum(1 for _ in select_rows(report))
    reviews = sum(1 for _ in select_rows(report, "review"))
    errors = len(report.get("errors", []))
    return dict(issue_count=flagged + errors, review_count=reviews,
                needs_review=bool(reviews), batch_errors=errors)
