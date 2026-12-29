"""Small stdio-only MCP server. Paths are relative to a private, trusted workspace."""
from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
import re
import stat
import sys

from . import __version__
from .address import inspect_address, require
from .catalog import PATH_FIELDS, definitions

PROTOCOL = "2025-06-18"
LIMIT = 64 * 1024


def _mode(write, portable):
    return "portable" if portable else "allow-write" if write else "default"


def instructions(write, portable):
    mode = ("Portable edition. Spreadsheet and blueprint reviews only. No PRX access." if portable else
            "PRX creation enabled. Require human review of the exact plan before creating a copy." if write else
            "Default edition. Can read saved PRX copies with native support. PRX creation disabled.")
    return ("Offline Pro-face GP-Pro EX and PLC address review. " + mode +
            " Start with guard_doctor. Use only relative paths inside the private workspace. "
            "Use guard_import_map for ordinary point tables and guard_bulk_plan for offsets and names. "
            "Check issue_rows, needs_review and batch_errors. Review changes outside the reference. "
            "Follow guard_report next_offset until null even if results is empty. "
            "Reports and workbooks require new outputs. A spreadsheet match cannot verify a PRX. "
            "No connection to a PLC or panel.")


def workspace(root):
    path = Path(root)
    require(not str(path).startswith("\\\\") and path.is_dir(), "Use an existing local directory")
    path = path.resolve(strict=True)
    require(path != path.parent and not str(path).startswith("\\\\"), "Choose a dedicated folder")
    return path


def _link(path):
    # Python 3.11 on Windows lacks Path.is_junction(). Reject reparse points too.
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0)
                                             & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def relative(root, value):
    # Also reject Windows drive-relative, device, ADS and traversal paths on POSIX hosts.
    parts = value.replace("\\", "/").split("/")
    require(not PureWindowsPath(value).anchor, "Use a relative path")
    path = root
    for part in parts:
        require(part not in ("", ".", "..") and not part.endswith((".", " "))
                and not re.search(r'[<>:"|?*\x00-\x1f]', part)
                and not re.fullmatch(r"(con|aux|prn|nul|com[1-9]|lpt[1-9])(\..*)?", part, re.I),
                "Unsafe path component")
        path /= part
        require(not _link(path), "Links are not allowed")
    require(path.resolve().is_relative_to(root), "Outside workspace")
    return path


def invoke(name, args, root, write=False, *, portable=False):
    tools = {t["name"]: t["inputSchema"] for t in definitions(write, portable=portable)}
    require(isinstance(name, str) and name in tools, "Tool unavailable in this server mode")
    schema = tools[name]
    require(type(args) is dict and set(schema["required"]) <= args.keys() <= schema["properties"].keys(),
            "Missing or extra arguments")
    values = {}
    for key, value in args.items():
        prop = schema["properties"][key]
        expected = {"boolean": bool, "integer": int, "string": str, "array": list, "object": dict}[prop["type"]]
        require(type(value) is expected, f"Wrong type for {key}")
        if "enum" in prop:
            require(value in prop["enum"], f"Unsupported {key}")
        if expected is str:
            require(1 <= len(value) <= prop.get("maxLength", 512), f"Invalid {key} length")
            if "pattern" in prop:
                require(re.fullmatch(prop["pattern"], value), f"Invalid {key}")
        values[key] = relative(root, value) if key in PATH_FIELDS else value
    v = values
    if name == "guard_address":
        return dict(inspect_address(**v), mode=_mode(write, portable))

    from .workflow import compose_preview, demo, preview, summary, verify
    if name == "guard_report":
        from .workflow import report_page
        return dict(report_page(**v), mode=_mode(write, portable))
    if name == "guard_doctor":
        if portable:
            from .sheet import spreadsheet_info
            result = dict(spreadsheet_info(), native_ready=False, issues=["Portable mode excludes PRX access"])
        else:
            from .native import doctor
            result = doctor()
    elif name == "guard_demo":
        result = demo(v["folder"], v.get("zh", False))
    elif name == "guard_export":
        from .native import export_book
        result = export_book(v["project"], v["workbook"], v.get("zh", False))
    elif name == "guard_preview":
        result = preview(**v)
    elif name in ("guard_bulk_plan", "guard_import_map"):
        from .bulk import draft
        result = draft(**v)
    elif name == "guard_consistency_check":
        from .workflow import consistency_check
        result = consistency_check(**v)
    elif name == "guard_parts":
        from .properties import export_parts
        result = export_parts(**v)
    elif name == "guard_part_edit":
        from .properties import part_preview
        result = part_preview(**v)
    elif name == "guard_part_apply":
        from .properties import part_apply
        result = part_apply(**v)
    elif name == "guard_verify":
        result = verify(**v)
    elif name == "guard_blueprint":
        result = compose_preview(v["blueprint"], v["folder"])
    elif name == "guard_apply":
        from .native import apply
        result = apply(**v)
    elif name == "guard_compose":
        from .compose import compose
        result = compose(v["blueprint"], v["folder"], v["approval"])
    else:
        raise ValueError("Unknown tool")
    has_rows = "rows" in result
    result = summary(result)
    result["mode"] = _mode(write, portable)
    if "folder" in args:
        folder = args["folder"].replace("\\", "/") + "/"
        if has_rows:
            result.update(html=folder + "report.html", report=folder + "report.json")
        if "draft" in result:
            result["draft"] = folder + result["draft"]
        if result.get("native_verified"):
            result["verified_project"] = folder + "verified.prx"
        if name == "guard_demo":
            result["start_here"] = folder + result["start_here"]
            result["html"] = folder + "blocked/report.html"
            result["report"] = folder + "blocked/report.json"
            result["inventory"] = folder + "inventory.xlsx"
            result["mapping"] = folder + "address-map.xlsx"
        if name == "guard_blueprint":
            result["composition"] = folder + "composition-preview.json"
    for key in ("folder", "workbook"):
        if key in args:
            result[key] = args[key]
    return result


def failure(rid, code, message):
    return dict(jsonrpc="2.0", id=rid, error=dict(code=code, message=message))


class Server:
    def __init__(self, root, write=False, *, portable=False):
        require(not (write and portable), "Portable mode cannot create PRX files")
        self.root = workspace(root)
        self.write = write
        self.portable = portable
        self.initialized = False

    def request(self, req):
        if (not isinstance(req, dict) or req.get("jsonrpc") != "2.0"
                or not isinstance(req.get("method"), str)
                or ("id" in req and type(req["id"]) not in (int, str))):
            return failure(None, -32600, "Invalid request")
        if "id" not in req:
            return None
        rid, method = req["id"], req["method"]
        params = req.get("params", {})
        if not isinstance(params, dict):
            return failure(rid, -32602, "Invalid parameters")
        if method == "initialize":
            self.initialized = True
            result = dict(protocolVersion=PROTOCOL, capabilities=dict(tools={"listChanged": False}),
                          serverInfo=dict(name="proface-guard", version=__version__,
                                          title="Proface Guard Portable" if self.portable else "Proface Guard"),
                          instructions=instructions(self.write, self.portable))
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return failure(rid, -32002, "Initialize first")
        elif method == "tools/list":
            result = {"tools": definitions(self.write, portable=self.portable)}
        elif method == "tools/call":
            available = definitions(self.write, portable=self.portable)
            if params.get("name") not in [t["name"] for t in available]:
                return failure(rid, -32602, "Tool not available")
            try:
                data = invoke(params["name"], params.get("arguments", {}), self.root, self.write,
                              portable=self.portable)
                error = data.get("status") in ("failed", "blocked") or bool(data.get("blockers_count"))
            except Exception as exc:
                # Don't expose traces or absolute workspace paths via the protocol.
                reason = str(exc).replace(str(self.root), "<workspace>")[:480]
                if isinstance(exc, ModuleNotFoundError):
                    reason = "Missing components. Use the installed virtual environment or a complete MCPB."
                if isinstance(exc, FileExistsError):
                    reason = "输出已存在，请换一个新名称 / choose a new output path"
                elif isinstance(exc, FileNotFoundError):
                    reason = "找不到输入文件，请核对工作区相对路径 / check the input path"
                elif isinstance(exc, OSError):
                    reason = "Check that inputs exist, outputs are new and local storage is available."
                data = {"error": reason, "type": type(exc).__name__, "mode": _mode(self.write, self.portable)}
                error = True
            result = dict(content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))],
                          structuredContent=data, isError=error)
        else:
            return failure(rid, -32601, "Method not found")
        return dict(jsonrpc="2.0", id=rid, result=result)


def serve(root, write=False, *, portable=False):
    server = Server(root, write, portable=portable)
    stream = sys.stdin.buffer
    while line := stream.readline(LIMIT + 1):
        if len(line) > LIMIT:
            while line and not line.endswith(b"\n"):
                line = stream.readline(LIMIT + 1)
            response = failure(None, -32600, "Message too large")
        else:
            try:
                response = server.request(json.loads(line.decode("utf-8")))
            except (ValueError, RecursionError):
                response = failure(None, -32700, "Invalid JSON")
        if response is not None:
            sys.stdout.buffer.write(json.dumps(response, ensure_ascii=True).encode("ascii") + b"\n")
            sys.stdout.buffer.flush()
    return 0
