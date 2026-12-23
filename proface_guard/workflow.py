"""Shared high-level operations for the command line and MCP server."""
from dataclasses import replace
from pathlib import Path

from .address import require
from .files import json_bytes, output
from .plan import Row, audit, fixture_readback, plan
from .report import save_reports
from .sheet import read_inventory, write_book


def _table_report(book, observed=None):
    # A valid source hash in Excel alone says nothing about the contents of a PRX.
    books = {"planned": book}
    if observed is not None:
        books["observed"] = observed
    labels = {"planned": "计划表 / Planned", "observed": "对照表 / Observed"}
    problems = [f"{labels[side]} — {b.problem}" for side, b in books.items() if b.problem]
    integrity = {side: b.integrity for side, b in books.items()}
    state = "mismatch" if problems else "unknown" if "unknown" in integrity.values() else "matched"
    report = plan(book.rows, book.source, blockers=problems)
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


def preview(workbook, folder, project=None):
    if project:
        from .native import native_preview
        report = native_preview(project, workbook)[0]
    else:
        report = _table_report(read_inventory(workbook))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save_reports(folder, report)
    return report


def verify(workbook, observed, folder):
    report = _table_report(read_inventory(workbook), read_inventory(observed))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save_reports(folder, report)
    return report


def demo(folder, chinese=False):
    """No proprietary files, network or HMI installation required."""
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
    samples = {"changes": rows, "conflicts": broken, "sample-readback": fixture_readback(rows)}
    for name, table in samples.items():
        write_book(folder / (name + ".xlsx"), table, chinese=chinese)
    planned = preview(folder / "changes.xlsx", folder / "preview")
    rejected = preview(folder / "conflicts.xlsx", folder / "blocked")
    matched = verify(folder / "changes.xlsx", folder / "sample-readback.xlsx", folder / "comparison")
    require((planned["changes"], rejected["blocked"], matched["mismatches"]) == (6, 3, 0),
            "Demo self-check failed")
    return dict(status="demo", scope="synthetic tables only", changes=planned["changes"],
                blocked=rejected["blocked"], mismatches=matched["mismatches"])


def summary(result):
    # Limit protocol and terminal output. Full details stay in the user's local folder.
    concise = {k: v for k, v in result.items() if k not in
               {"rows", "pages", "hardware", "errors", "excluded", "blockers", "native_check", "check"}}
    if "rows" in result:
        concise["fields"] = len(result["rows"])
        concise["text_resizes"] = sum("new_width" in row for row in result["rows"])
    if "pages" in result:
        concise["screens"] = len(result["pages"])
    for k in ("errors", "excluded", "blockers"):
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
