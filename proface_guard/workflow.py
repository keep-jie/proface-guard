"""Shared high-level operations for the command line and MCP server."""
from dataclasses import replace
from pathlib import Path

from .address import require
from .files import json_bytes, output
from .diagnostics import brief, finding_counts, select_rows
from .mapping import check_reference
from .plan import Row, audit, fixture_readback, plan
from .report import save_reports
from .sheet import read_inventory, write_book, write_example_map


def _table_report(book, observed=None, *, reference=None, **policy):
    # A valid source hash in Excel alone says nothing about the contents of a PRX.
    books = {"planned": book}
    if observed is not None:
        books["observed"] = observed
    labels = {"planned": "计划表 / Planned", "observed": "对照表 / Observed"}
    problems = [f"{labels[side]} — {b.problem}" for side, b in books.items() if b.problem]
    integrity = {side: b.integrity for side, b in books.items()}
    state = "mismatch" if problems else "unknown" if "unknown" in integrity.values() else "matched"
    report = plan(book.rows, book.source, blockers=problems, **policy)
    check_reference(report, book.rows, reference)
    if observed is None:
        kind = "spreadsheet_preview"
        scope = "仅检查表内数据，未与工程核对 / Spreadsheet preview only. No PRX check."
    else:
        kind = "spreadsheet_comparison"
        scope = "仅比对两份表格，未重开工程 / Spreadsheet comparison only. No PRX check."
        if report["status"] == "preview":
            report = audit(report, observed.rows)
        report["observed_source_sha256"] = observed.source
    if state == "unknown":
        scope += (" 完整性未知。缺少导出清单，删行会导致漏检。"
                  " / Unknown completeness. Missing export inventory. Deleted rows may go undetected.")
    report.update(scope=scope, verification_kind=kind, native_verified=False,
                  inventory_integrity=state, input_integrity=integrity,
                  approval_scope="spreadsheet_only")
    return report


def preview(workbook, folder, project=None, *, reference=None, **policy):
    if project:
        from .native import native_preview
        report = native_preview(project, workbook, reference=reference, **policy)[0]
    else:
        report = _table_report(read_inventory(workbook), reference=reference, **policy)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save_reports(folder, report)
    return report


def verify(workbook, observed, folder, **policy):
    report = _table_report(read_inventory(workbook), read_inventory(observed), **policy)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save_reports(folder, report)
    return report


def demo(folder, chinese=False):
    """No proprietary files, network or HMI installation required."""
    from .tutorial import CASES, write_guide
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    rows = [
        Row("B1", "DD_0000", "word_address", "MIT_SLMP", 32, "[PLC1]D100", "[PLC1]D220",
            "计数值 · Counter (2 words)"),
        Row("B1", "SL_0001", "word_address", "MIT_SLMP", 16, "[PLC1]D110", "[PLC1]D230",
            "预设值 · Preset"),
        Row("B1", "SL_0002", "lamp_bit_address", "MIT_SLMP", 1, "[PLC1]X1F", "[PLC1]X2A",
            "到位 · In position"),
        Row("B1", "SL_0002", "label_1", "", 0, "OK", "Ready", "亮灯文字 · On label"),
        Row("B2", "SL_0003", "lamp_bit_address", "MITFXETH", 1, "[PLC2]X7", "[PLC2]X10",
            "八进制 · Octal"),
        Row("B2", "SL_0004", "lamp_bit_address", "MITFXETH", 1, "[PLC2]M19", "",
            "保留 · Keep decimal"),
        Row("W1", "DD_0000", "word_address", "MOD_TCPM", 16, "[PLC3]400001", "[PLC3]400011",
            "保持寄存器 · Holding register"),
    ]
    broken = list(rows)
    broken[1] = replace(broken[1], new="[PLC1]D221")
    broken[4] = replace(broken[4], new="[PLC2]X8")
    write_example_map(folder / "address-map.xlsx", chinese)
    write_example_map(folder / "field-map.xlsx", chinese, detailed=True)
    samples = {"inventory": [replace(r, new="") for r in rows], "changes": rows,
               "conflicts": broken, "sample-readback": fixture_readback(rows)}
    # Identical address edits, only G5 differs. The independent map is authored separately.
    for name, caption in (("label-wrong", "故障"), ("label-blank", ""), ("label-ready", "Ready")):
        table = list(samples["inventory"])
        table[:2] = rows[:2]
        table[3] = replace(table[3], new=caption)
        samples[name] = table
    for name, table in samples.items():
        write_book(folder / (name + ".xlsx"), table, chinese=chinese)
    planned = preview(folder / "changes.xlsx", folder / "preview")
    rejected = preview(folder / "conflicts.xlsx", folder / "blocked")
    matched = verify(folder / "changes.xlsx", folder / "sample-readback.xlsx", folder / "comparison")
    require((planned["changes"], rejected["blocked"], matched["mismatches"]) == (6, 3, 0),
            "Demo self-check failed")
    cases = {name: preview(folder / draft, folder / name, reference=folder / reference)
             for name, draft, reference in CASES}
    write_guide(folder, cases)
    return dict(status="demo", scope="synthetic tables only", changes=planned["changes"],
                blocked=rejected["blocked"], mismatches=matched["mismatches"],
                start_here="index.html" if chinese else "index.en.html",
                example_issues=[brief(r) for r in select_rows(rejected)],
                example_rules={"node": "PLC1", "offsets": {"D": 120}, "replacements": {"OK": "Ready"}},
                next_step="Open start_here. Compare G5 with address-map.xlsx and field-map.xlsx. "
                          "Repair G3 to [PLC1]D230 and G6 to [PLC2]X10 in a copy of conflicts.xlsx.")


def summary(result):
    # Limit protocol and terminal output. Full details stay in the user's local folder.
    concise = {k: v for k, v in result.items() if k not in
               {"rows", "pages", "hardware", "errors", "excluded", "blockers", "native_check", "check",
                "rules", "map_omissions", "properties", "layout_warnings"}}
    if "rows" in result:
        from itertools import islice
        if result.get("kind") != "properties":
            concise["reference_checked"] = "reference" in result
        concise["fields"] = len(result["rows"])
        concise["issue_rows"] = [brief(r) for r in islice(select_rows(result), 8)]
        concise["held_rows"] = [brief(r) for r in islice(select_rows(result, "held"), 8)]
        concise["examples"] = [brief(r) for r in islice(select_rows(result, "changes"), 3)]
        concise.update(finding_counts(result))
        concise["affected_parts"] = len({(r["screen"], r["part"]) for r in result["rows"]
                                         if r["state"] == "edit"})
        concise["text_resizes"] = sum("new_width" in row for row in result["rows"])
    if "pages" in result:
        concise["screens"] = len(result["pages"])
    for k in ("errors", "excluded", "blockers", "map_omissions", "layout_warnings"):
        if k in result:
            concise[k + "_count"] = len(result[k])
            concise[k] = [str(e)[:240] for e in result[k][:10]]
    check = result.get("native_check") or result.get("check")
    if check:
        concise["native_check"] = {k: check[k] for k in ("passed", "error_count", "warning_count")}
    if result.get("status") != "preview":
        concise.pop("approval", None)
    return concise


def compose_preview(path, folder):
    from .compose import compose
    result = compose(path)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    output(folder / "composition-preview.json", json_bytes(result))
    return result


def report_page(report, view="issues", offset=0, limit=20, where=None):
    """Display local evidence. A stored report never authorizes an operation."""
    import json
    source = Path(report)
    require(source.name == "report.json" and source.stat().st_size <= 128 * 1024**2,
            "Choose a Guard report.json up to 128 MiB")
    require(view in {"all", "issues", "review", "changes", "held"}, "Unknown view")
    require(type(offset) is int and 0 <= offset <= 2**31 - 1 and type(limit) is int and 1 <= limit <= 50,
            "Use a non-negative 32-bit offset and limit 1..50")
    if where is not None:
        require(type(where) is dict and where and set(where) <= {"screen", "part", "field", "contains"}
                and all(type(v) is str and v.strip() and len(v) <= 160 for v in where.values()),
                "Filter by screen, part, field or contains with non-empty text")
    exact = dict(where or {})
    needle = exact.pop("contains", "").casefold()

    def matches(row):
        if not all(row.get(k) == v for k, v in exact.items()):
            return False
        return not needle or any(needle in str(row.get(k, "")).casefold()
                                 for k in ("key", "old", "new", "actual", "note"))

    doc = json.loads(source.read_bytes())
    require(isinstance(doc, dict) and doc.get("schema") in (1, 2) and
            isinstance(doc.get("rows"), list) and len(doc["rows"]) <= 50000 and
            doc.get("status") in ("blocked", "failed", "preview", "verified"), "Invalid report")
    require(isinstance(doc.get("errors", []), list), "Invalid report errors")
    for row in doc["rows"]:
        require(isinstance(row, dict) and type(row.get("row")) is int and 2 <= row["row"] <= 50001
                and row.get("state") in ("keep", "edit", "blocked")
                and isinstance(row.get("issues"), list) and isinstance(row.get("related", []), list)
                and isinstance(row.get("review", []), list)
                and all(isinstance(w, dict) and isinstance(w.get("cells", []), list)
                        for w in row.get("review", [])), "Invalid report row")
    rows = [row for row in select_rows(doc, view) if matches(row)]
    # Filters select rows only. A batch can fail even with no matching rows.
    # Page both lists in parallel, so a single cursor exhausts both exactly once.
    errors = doc.get("errors", [])
    end = offset + limit
    # Describe the stored evidence without treating it as fresh verification.
    kind = doc.get("verification_kind")
    if kind not in ("spreadsheet_preview", "spreadsheet_comparison", "spreadsheet_draft",
                    "native_preview", "native_readback"):
        kind = "unknown"
    return dict(report_status=doc["status"], view=view, where=where or {}, total=len(rows), offset=offset,
                next_offset=end if end < max(len(rows), len(errors)) else None,
                recorded_kind=kind, **finding_counts(doc), errors=[str(x)[:240] for x in errors[offset:end]],
                results=[brief(r) for r in rows[offset:end]])


def consistency_check(workbook, reference, **policy):
    result = _table_report(read_inventory(workbook), reference=reference, **policy)
    result.pop("approval", None)
    return result
