"""Create an editable draft, never a project. Bind selectors to the entire original export."""
from dataclasses import replace
from pathlib import Path

from .address import inspect_address, require
from .diagnostics import refresh
from .mapping import resolve_map
from .plan import READ_ONLY, TEXT, digest, plan, unique_rows
from .report import save_reports
from .sheet import read_inventory, write_book

RULES = {"screens", "parts", "fields", "keep", "offsets", "node", "replacements", "substrings"}


def _selection(rules, key, options):
    if key not in rules:
        return set()
    values = rules[key]
    require(type(values) is list and 1 <= len(values) <= 50000 and
            all(isinstance(v, str) for v in values) and len(set(values)) == len(values),
            f"Use a non-empty list of unique strings for {key}")
    unknown = set(values) - options
    require(not unknown, f"{key} 有未找到的选择项 / unknown selector {sorted(unknown)[:4]}")
    return set(values)


def _rules(rows, rules):
    require(type(rules) is dict and rules.keys() <= RULES, "Unknown rule. Check the bulk-plan example")
    parts = {r.screen + "/" + r.part for r in rows}
    screens = _selection(rules, "screens", {r.screen for r in rows})
    selected = _selection(rules, "parts", parts)
    fields = _selection(rules, "fields", {r.field for r in rows})
    keep = _selection(rules, "keep", parts | {r.key for r in rows})
    offsets = rules.get("offsets", {})
    exact = rules.get("replacements", {})
    substrings = rules.get("substrings", {})
    require(all(type(rule) is dict and len(rule) <= 1000 for rule in (offsets, exact, substrings)) and
            (offsets or exact or substrings), "Supply offsets, replacements or substrings")
    require(all(type(v) is int and abs(v) < 10**9 for v in offsets.values()),
            "Offsets must be signed decimal integers")
    for spec in (exact, substrings):
        require(all(type(a) is str and type(b) is str and a and b.strip() and max(len(a), len(b)) <= 2048
                    for a, b in spec.items()), "Use literal, nonblank replacement strings")
    require(len(substrings) <= 64, "Use at most 64 substring rules")
    node = rules.get("node")
    require("node" not in rules or (isinstance(node, str) and node.strip() and offsets),
            "node filters address offsets only. Use the device name without brackets")
    hits, evidence, channels = set(), {}, set()
    draft = []
    for number, row in enumerate(rows, 2):
        part = row.screen + "/" + row.part
        before, _ = row.validate()
        if part in keep or row.key in keep:
            evidence[row.key] = "明确保留 / keep selector"
        if ((screens and row.screen not in screens) or (selected and part not in selected) or
                (fields and row.field not in fields) or part in keep or row.key in keep or
                row.field in READ_ONLY):
            draft.append(row)
            continue
        new = ""
        if before:
            if before.area in offsets and (not node or before.node.casefold() == node.casefold()):
                offset = offsets[before.area]
                channels.add(before.node.casefold())
                hits.add(("offset", before.area))
                new = inspect_address(row.driver, row.old, row.width, offset)["shifted"]
                evidence[row.key] = f"[{before.node}] {before.area} {offset:+d} · base {before.radix}"
        else:
            found = [key for key in substrings if key in row.old]
            require(len(found) + int(row.old in exact) <= 1, f"G{number} 同时命中多个文字规则 / ambiguous text")
            if row.old in exact:
                hits.add(("exact", row.old))
                new = exact[row.old]
                evidence[row.key] = "文字全匹配 / exact text"
            elif found:
                hits.add(("substring", found[0]))
                new = row.old.replace(found[0], substrings[found[0]])
                evidence[row.key] = "文字片段 / literal substring"
        draft.append(replace(row, new=new) if new and new != row.old else row)
    require(len(channels) <= 1, "多个 PLC 命中，请指定 node / select one PLC for offsets")
    requested = {(kind, k) for kind, group in (("offset", offsets), ("exact", exact),
                                               ("substring", substrings)) for k in group}
    require(hits == requested, f"存在未命中的规则 / unused rules {sorted(requested - hits)[:3]}")
    return draft, evidence


def _resolve_conflicts(rows, source, policy, hold):
    held = {}
    # Never mask syntax, width, interlock, or driver errors. Re-run after every wave
    # because restoring A to the old address can invalidate a previously legal move B.
    for wave in range(1, min(128, 1000000 // len(rows)) + 2):
        report = plan(rows, source, **policy)
        if not hold or report["status"] == "preview":
            break
        blocked = [it for it in report["rows"] if it["issues"]]
        if report["errors"] or any(not it.get("overlap") for it in blocked):
            break
        if wave > min(128, 1000000 // len(rows)):
            report["errors"].append("连锁冲突过多，请分组复核 / too many cascades")
            break
        updated = {}
        for item in blocked:
            key = item["key"]
            orig = rows[item["row"] - 2]
            if key not in held:
                held[key] = (f"第{wave}轮 · {orig.new or orig.old} · {item['issues'][0]}", bool(orig.new))
            if orig.new:
                updated[key] = replace(orig, new="")
        require(updated, "Could not restore conflicting targets")
        rows = [updated.get(r.key, r) for r in rows]
    for item in report["rows"]:
        if item["key"] in held:
            item["held"] = held[item["key"]][0]
    report.update(held_count=sum(changed for _, changed in held.values()), held_owners=len(held))
    return rows, report


def draft(workbook, folder, *, rules=None, mapping=None, conflict_policy="block",
          allow_d_zr=False, resolve_short=False, zh=False):
    require(conflict_policy in ("block", "keep"), "conflict_policy must be block or keep")
    book = read_inventory(workbook)
    require(book.integrity == "matched", book.problem or "先导出带清单的新表 / fresh Guard inventory required")
    rows = book.rows
    unique_rows(rows)
    require(rules is None or mapping is None, "Use either rules or an import map")
    if rules is not None or mapping is not None:
        require(not any(row.new for row in rows), "请使用 G 列为空的完整导出表 / start with an empty G column")
    else:
        require(conflict_policy == "keep" or resolve_short, "Supply rules, or request keep on a filled plan")
    evidence, imported = {}, None
    if mapping is not None:
        imported = resolve_map(rows, mapping, allow_d_zr=allow_d_zr)
        rows = [replace(r, new=imported.targets.get(r.key, "")) for r in rows]
        evidence = imported.evidence
    elif rules is not None:
        rows, evidence = _rules(rows, rules)
    policy = dict(allow_d_zr=allow_d_zr, resolve_short=resolve_short)
    rows, report = _resolve_conflicts(rows, book.source, policy, conflict_policy == "keep")
    if imported:
        report.update(mapping=imported.summary, map_omissions=imported.omissions)
        report["errors"].extend(imported.errors)
    if rules is not None:
        report.update(rules=rules, rules_sha256=digest(rules))
    report.update(verification_kind="spreadsheet_draft", inventory_integrity=book.integrity,
                  approval_scope="draft_only", conflict_policy=conflict_policy, native_verified=False,
                  scope="草案，须重新预览并核对工程 / Draft only. Preview against the source PRX.")
    report.pop("approval", None)
    for item in report["rows"]:
        if item["key"] in evidence:
            item["evidence"] = evidence[item["key"]]
        if resolve_short and item.get("normalized") and item["new"] and not item["new"].startswith("["):
            i = item["row"] - 2
            item["evidence"] = f"简写 / shorthand {item['new']}"
            item["new"] = item["normalized"]
            rows[i] = replace(rows[i], new=item["new"])
    refresh(report)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    if not report["errors"] and not any(r["issues"] and not r.get("overlap") for r in report["rows"]):
        write_book(folder / "draft.xlsx", rows, book.source, zh)
        report["draft"] = "draft.xlsx"
    save_reports(folder, report)
    return report
