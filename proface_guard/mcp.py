"""Small stdio-only MCP server. Paths are relative to a private, trusted workspace."""
from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
import re
import sys

from . import __version__
from .address import inspect_address, PROFILES, require
from .compose import compose
from .native import apply, doctor, export_book
from .workflow import compose_preview, demo, preview, summary, verify

PROTOCOL = "2025-06-18"
LIMIT = 64 * 1024
PATH = {"type": "string", "minLength": 1, "maxLength": 512,
        "description": "Relative path under the server root. Outputs must be new."}
APPROVAL = {"type": "string", "pattern": "^[0-9a-f]{64}$",
            "description": "Digest from a reviewed preview of this exact operation."}
ZH = {"type": "boolean", "description": "Use Chinese column headers."}


def definitions(write=False):
    tools = []

    def add(name, note, props, optional=(), read=False):
        schema = dict(type="object", additionalProperties=False, properties=props,
                      required=[k for k in props if k not in optional])
        tools.append(dict(name="guard_" + name, description=note, inputSchema=schema,
                          annotations=dict(readOnlyHint=read, destructiveHint=False,
                                           idempotentHint=read, openWorldHint=False)))

    add("doctor", "Check offline spreadsheet and optional native support.", {}, read=True)
    add("address", "Inspect a PLC address with an explicit driver. Does not connect to a PLC.",
        {"driver": {"type": "string", "enum": list(PROFILES)},
         "raw": {"type": "string", "maxLength": 90, "description": "Example [PLC1]X10"},
         "width": {"type": "integer", "enum": [1, 16, 32]},
         "offset": {"type": "integer", "description": "Decimal displacement in device numbers"}},
        ["offset"], read=True)
    add("demo", "Generate synthetic Excel examples and HTML comparisons. No native files.",
        dict(folder=PATH, zh=ZH), ["zh"])
    add("export", "Export supported fields from a saved, local PRX into a new review workbook.",
        dict(project=PATH, workbook=PATH, zh=ZH), ["zh"])
    add("preview", "Check inventory_integrity and edits. Pass project for the digest required by apply.",
        dict(workbook=PATH, folder=PATH, project=PATH), ["project"])
    add("verify", "Compare two tables. Inspect inventory_integrity. A table match always has native_verified=false.",
        dict(workbook=PATH, observed=PATH, folder=PATH))
    add("blueprint", "Review a synthetic GP-4601T blueprint. Save expected read-back as JSON.",
        dict(blueprint=PATH, folder=PATH))
    if write:
        add("apply", "After user review, create a fresh verified PRX copy. Never transfer to a device.",
            dict(project=PATH, workbook=PATH, folder=PATH, approval=APPROVAL))
        add("compose", "After user review, build and reopen a new PRX from the exact approved blueprint.",
            dict(blueprint=PATH, folder=PATH, approval=APPROVAL))
    return tools


def workspace(root):
    path = Path(root)
    require(not str(path).startswith("\\\\") and path.is_dir(), "Use an existing local directory")
    path = path.resolve(strict=True)
    require(path != path.parent and not str(path).startswith("\\\\"), "Choose a dedicated folder")
    return path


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
        require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
                "Links are not allowed")
    require(path.resolve().is_relative_to(root), "Outside workspace")
    return path


def invoke(name, args, root, write=False):
    tools = {t["name"]: t["inputSchema"] for t in definitions(write)}
    require(isinstance(name, str) and name in tools, "Tool unavailable in this server mode")
    schema = tools[name]
    require(type(args) is dict and set(schema["required"]) <= args.keys() <= schema["properties"].keys(),
            "Missing or extra arguments")
    values = {}
    for key, value in args.items():
        prop = schema["properties"][key]
        expected = {"boolean": bool, "integer": int, "string": str}[prop["type"]]
        require(type(value) is expected, f"Wrong type for {key}")
        if "enum" in prop:
            require(value in prop["enum"], f"Unsupported {key}")
        if expected is str:
            require(1 <= len(value) <= prop.get("maxLength", 512), f"Invalid {key} length")
            if "pattern" in prop:
                require(re.fullmatch(prop["pattern"], value), f"Invalid {key}")
        values[key] = relative(root, value) if prop is PATH else value
    v = values
    if name == "guard_doctor":
        result = doctor()
    elif name == "guard_address":
        result = inspect_address(**v)
    elif name == "guard_demo":
        result = demo(v["folder"], v.get("zh", False))
    elif name == "guard_export":
        result = export_book(v["project"], v["workbook"], v.get("zh", False))
    elif name == "guard_preview":
        result = preview(**v)
    elif name == "guard_verify":
        result = verify(**v)
    elif name == "guard_blueprint":
        result = compose_preview(v["blueprint"], v["folder"])
    elif name == "guard_apply":
        result = apply(**v)
    elif name == "guard_compose":
        result = compose(v["blueprint"], v["folder"], v["approval"])
    else:
        raise ValueError("Unknown tool")
    result = summary(result)
    for key in ("folder", "workbook"):
        if key in args:
            result[key] = args[key]
    return result


def failure(rid, code, message):
    return dict(jsonrpc="2.0", id=rid, error=dict(code=code, message=message))


class Server:
    def __init__(self, root, write=False):
        self.root = workspace(root)
        self.write = write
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
                          serverInfo=dict(name="proface-guard", version=__version__),
                          instructions="Use relative paths. Inspect local reports with the user before PRX creation.")
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return failure(rid, -32002, "Initialize first")
        elif method == "tools/list":
            result = {"tools": definitions(self.write)}
        elif method == "tools/call":
            if params.get("name") not in [t["name"] for t in definitions(self.write)]:
                return failure(rid, -32602, "Tool not available")
            try:
                data = invoke(params["name"], params.get("arguments", {}), self.root, self.write)
                error = data.get("status") in ("failed", "blocked") or bool(data.get("blockers_count"))
            except Exception as exc:
                # Don't expose traces or absolute workspace paths via the protocol.
                reason = str(exc).replace(str(self.root), "<workspace>")[:480]
                if isinstance(exc, OSError):
                    reason = "Check that inputs exist, outputs are new and local storage is available."
                data = {"error": reason, "type": type(exc).__name__}
                error = True
            result = dict(content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))],
                          structuredContent=data, isError=error)
        else:
            return failure(rid, -32601, "Method not found")
        return dict(jsonrpc="2.0", id=rid, result=result)


def serve(root, write=False):
    server = Server(root, write)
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
