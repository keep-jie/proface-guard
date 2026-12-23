"""Small, scriptable CLI. Diagnostics and progress never contaminate MCP stdout."""
import argparse
import json
import sys

from . import __version__
from .address import inspect_address, PROFILES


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
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        from .compose import compose
        from .native import apply, doctor, export_book
        from .workflow import compose_preview, demo, preview, summary, verify
        if cmd == "doctor":
            result = doctor()
        elif cmd == "demo":
            result = demo(args.folder, args.zh)
        elif cmd == "export":
            result = export_book(args.project, args.workbook, args.zh)
        elif cmd == "preview":
            result = preview(args.workbook, args.folder, args.project)
        elif cmd == "verify":
            result = verify(args.workbook, args.observed, args.folder)
        elif cmd == "compose":
            if args.approve is None:
                result = compose_preview(args.blueprint, args.folder)
            else:
                result = compose(args.blueprint, args.folder, args.approve)
        elif cmd == "apply":
            result = apply(args.project, args.workbook, args.folder, args.approve)
        else:
            raise ValueError("Unknown operation")
        print(json.dumps(summary(result), ensure_ascii=False, indent=2))
        if cmd == "doctor" and args.native_required and not result["native_ready"]:
            return 3
        if result.get("status") in ("blocked", "failed") or result.get("blockers"):
            return 1
        return 0
    except ModuleNotFoundError:
        print(json.dumps({"error": "Run install.py and use its virtual environment."}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps(dict(error=str(exc), type=type(exc).__name__), ensure_ascii=False),
              file=sys.stderr)
        return 2
