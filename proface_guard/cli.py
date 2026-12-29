"""Small, scriptable CLI. Diagnostics and progress never contaminate MCP stdout."""
import argparse
import json
import sys

from . import __version__
from .address import inspect_address, PROFILES


def _emit_json(payload, *, error=False):
    # Redirected Windows streams may use a local code page even with python -I.
    # JSON escapes keep the data lossless and readable by UTF-8 consumers.
    stream = sys.stderr if error else sys.stdout
    encoding = (getattr(stream, "encoding", None) or "utf-8").lower()
    escape = encoding not in ("utf-8", "utf8", "utf-8-sig")
    print(json.dumps(payload, ensure_ascii=escape, indent=None if error else 2), file=stream)


def parser():
    p = argparse.ArgumentParser(prog="proface-guard", description="Offline GP-Pro EX change review")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("doctor", help="check the local environment")
    d.add_argument("--native-required", action="store_true")
    a = sub.add_parser("address", help="inspect radix, width and canonical form")
    a.add_argument("driver", choices=sorted(PROFILES))
    a.add_argument("raw")
    a.add_argument("width", type=int, choices=[1, 16, 32])
    a.add_argument("--offset", type=int, help="decimal displacement in device numbers")
    ex = sub.add_parser("export", help="export an inventory from a saved .prx to a new .xlsx")
    ex.add_argument("project")
    ex.add_argument("workbook")
    de = sub.add_parser("demo", help="build a synthetic spreadsheet tutorial")
    de.add_argument("folder")
    for command in (ex, de):
        command.add_argument("--zh", action="store_true", help="Chinese Excel headers")
    pre = sub.add_parser("preview", help="plan changes and save HTML/JSON")
    pre.add_argument("workbook")
    pre.add_argument("folder")
    pre.add_argument("--project", help="verify against the original .prx and native driver parser")
    v = sub.add_parser("verify", help="compare two spreadsheets without opening a PRX")
    v.add_argument("workbook")
    v.add_argument("observed", help="read-back workbook with current values in old and new blank")
    v.add_argument("folder")
    ap = sub.add_parser("apply", help="check again, write a new project, reopen and verify")
    ap.add_argument("project")
    ap.add_argument("workbook")
    ap.add_argument("folder")
    ap.add_argument("--approve", required=True, help="exact digest from preview --project")
    bulk = sub.add_parser("bulk-plan", help="fill an exported workbook using scoped rules")
    mapping = sub.add_parser("import-map", help="draft a plan from an ordinary point list")
    for command in (bulk, mapping):
        command.add_argument("workbook")
        if command is mapping:
            command.add_argument("mapping")
        else:
            command.add_argument("--rules", help="JSON file. Omit to restore conflicts in an existing plan.")
        command.add_argument("folder")
        command.add_argument("--zh", action="store_true")
        command.add_argument("--conflict-policy", choices=["block", "keep"], default="block")
    check = sub.add_parser("consistency-check", help="compare proposed edits with an independent map")
    check.add_argument("workbook")
    check.add_argument("reference")
    for command in (pre, ap, v, bulk, mapping, check):
        command.add_argument("--allow-d-zr", action="store_true", help="permit whole-word D/ZR conversions")
        command.add_argument("--resolve-short", action="store_true", help="use the row's PLC for bare G addresses")
    for command in (pre, ap, v):
        command.add_argument("--reference", help="independent old/new, station or slot .xlsx map")
    ap.add_argument("--acknowledge-review", action="store_true", help="after human review of flagged rows")
    prop = sub.add_parser("parts", help="export editable component properties")
    prop.add_argument("project")
    prop.add_argument("workbook")
    prop.add_argument("--zh", action="store_true")
    edit = sub.add_parser("part-edit", help="preview component edits or create a verified copy")
    edit.add_argument("project")
    edit.add_argument("folder")
    picked = edit.add_mutually_exclusive_group(required=True)
    picked.add_argument("--workbook", help="filled Parts .xlsx")
    picked.add_argument("--edits", help="JSON file with explicit part edit list")
    edit.add_argument("--approve", help="provide the part-edit preview digest to write a copy")
    edit.add_argument("--acknowledge-review", action="store_true", help="after checking flagged properties")
    rep = sub.add_parser("report", help="read a local report.json page")
    rep.add_argument("report")
    rep.add_argument("--view", choices=("all", "issues", "review", "held", "changes"), default="issues")
    rep.add_argument("--limit", type=int, default=20)
    rep.add_argument("--offset", type=int, default=0)
    for key in ("screen", "part", "field", "contains"):
        rep.add_argument("--" + key, help="literal report filter")
    c = sub.add_parser("compose", help="preview a JSON blueprint or create a new verified project")
    c.add_argument("blueprint")
    c.add_argument("folder")
    c.add_argument("--approve", help="omit for preview. Provide the digest to create in a new folder")
    t = sub.add_parser("tools", help="print the MCP tools/list result as JSON and exit")
    m = sub.add_parser("serve", help="offer local MCP tools over stdio")
    m.add_argument("--root", required=True, help="existing dedicated workspace")
    for command in (t, m):
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--portable", action="store_true", help="spreadsheet and preview tools only")
        mode.add_argument("--allow-write", action="store_true", help="include verified PRX creation tools")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    cmd = args.command
    try:
        if cmd == "tools":
            from .catalog import definitions
            print(json.dumps({"tools": definitions(args.allow_write, portable=args.portable)}, indent=2))
            return 0
        if cmd == "serve":
            from .mcp import serve
            return serve(args.root, args.allow_write, portable=args.portable)
        if cmd == "address":
            result = inspect_address(args.driver, args.raw, args.width, args.offset)
            _emit_json(result)
            return 0

        from .compose import compose
        from .native import apply, doctor, export_book
        from .workflow import compose_preview, consistency_check, demo, preview, report_page, summary, verify
        from .files import json_input
        policy = {k: v for k, v in vars(args).items() if k in ("allow_d_zr", "resolve_short", "reference")}
        if cmd == "doctor":
            result = doctor()
        elif cmd == "demo":
            result = demo(args.folder, args.zh)
        elif cmd == "export":
            result = export_book(args.project, args.workbook, args.zh)
        elif cmd == "preview":
            result = preview(args.workbook, args.folder, args.project, **policy)
        elif cmd in ("bulk-plan", "import-map"):
            from .bulk import draft
            rules = json_input(args.rules) if getattr(args, "rules", None) else None
            result = draft(args.workbook, args.folder, rules=rules, mapping=getattr(args, "mapping", None),
                           zh=args.zh, conflict_policy=args.conflict_policy, **policy)
        elif cmd == "consistency-check":
            result = consistency_check(args.workbook, **policy)
        elif cmd == "parts":
            from .properties import export_parts
            result = export_parts(args.project, args.workbook, args.zh)
        elif cmd == "part-edit":
            from .properties import part_apply, part_preview
            edits = json_input(args.edits) if args.edits else None
            if args.approve is None:
                result = part_preview(args.project, args.folder, args.workbook, edits)
            else:
                result = part_apply(args.project, args.folder, args.approve, args.workbook, edits,
                                    args.acknowledge_review)
        elif cmd == "report":
            filters = {key: getattr(args, key) for key in ("screen", "part", "field", "contains")
                       if getattr(args, key) is not None}
            result = report_page(args.report, args.view, args.offset, args.limit, filters or None)
        elif cmd == "verify":
            result = verify(args.workbook, args.observed, args.folder, **policy)
        elif cmd == "compose":
            if args.approve is None:
                result = compose_preview(args.blueprint, args.folder)
            else:
                result = compose(args.blueprint, args.folder, args.approve)
        elif cmd == "apply":
            result = apply(args.project, args.workbook, args.folder, args.approve,
                           acknowledge_review=args.acknowledge_review, **policy)
        else:
            raise ValueError("Unknown operation")
        # report_page is already bounded. A second summary would drop errors after ten.
        concise = dict(result, errors_count=result["batch_errors"]) if cmd == "report" else summary(result)
        if hasattr(args, "folder"):
            from pathlib import Path
            folder = Path(args.folder)
            concise["folder"] = str(folder)
            if cmd == "demo":
                concise["start_here"] = str(folder / result["start_here"])
                concise.update(inventory=str(folder / "inventory.xlsx"), mapping=str(folder / "address-map.xlsx"),
                               html=str(folder / "blocked" / "report.html"),
                               report=str(folder / "blocked" / "report.json"))
            if "rows" in result:
                concise.update(html=str(folder / "report.html"), report=str(folder / "report.json"))
            if "draft" in result:
                concise["draft"] = str(folder / result["draft"])
            if result.get("native_verified"):
                concise["verified_project"] = str(folder / "verified.prx")
        _emit_json(concise)
        if cmd == "doctor" and args.native_required and not result["native_ready"]:
            return 3
        if result.get("status") in ("blocked", "failed") or result.get("blockers"):
            return 1
        return 0
    except ModuleNotFoundError:
        print(json.dumps({"error": "Run install.py and use its virtual environment."}), file=sys.stderr)
        return 2
    except Exception as exc:
        _emit_json(dict(error=str(exc), type=type(exc).__name__), error=True)
        return 2
