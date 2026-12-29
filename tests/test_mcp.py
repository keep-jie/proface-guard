import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from proface_guard.mcp import Server, definitions, invoke, relative, workspace, LIMIT

HERE = Path(__file__).resolve().parents[1]


class Protocol(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.root = Path(self.d.name).resolve()

    def test_tools_are_gated(self):
        tools = {t["name"] for t in definitions()}
        enabled = {t["name"] for t in definitions(True)}
        self.assertEqual(len(tools), 13)
        self.assertEqual(enabled - tools, {"guard_apply", "guard_compose", "guard_part_apply"})
        with self.assertRaises(ValueError):
            invoke("guard_apply", {}, self.root)
        with self.assertRaises(ValueError):
            invoke("guard_compose", {"approval": "bad", "folder": "new",
                                     "blueprint": "a.json"}, self.root, True)
        self.assertFalse((self.root / "new").exists())

    def test_path_boundary(self):
        for path in ["/absolute", "../outside", r"..\outside", r"Z:relative", "name:stream",
                     "NUL", "sub/con.doc", "space. ", "sub/../bad", r"\\example\share", ""]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                relative(self.root, path)
        self.assertEqual(relative(self.root, "table/离线.xlsx"), self.root / "table" / "离线.xlsx")
        with self.assertRaises(ValueError):
            workspace(self.root.anchor)

    def test_directory_link_or_windows_junction(self):
        folder = self.root / "folder"
        folder.mkdir()
        link = self.root / "link"
        try:
            link.symlink_to(folder, target_is_directory=True)
        except OSError as exc:
            if sys.platform != "win32" or getattr(exc, "winerror", None) != 1314:
                raise
            # A real junction exercises directory reparse checks on Windows without Developer Mode.
            import _winapi
            _winapi.CreateJunction(str(folder), str(link))
        self.assertTrue(link.samefile(folder))
        with self.assertRaisesRegex(ValueError, "Links"):
            relative(self.root, "link/file")

    def test_strict_arguments(self):
        args = dict(driver="MIT_SLMP", raw="[P]X10", width=1)
        self.assertEqual(invoke("guard_address", args, self.root)["decimal"], 16)
        self.assertEqual(invoke("guard_address", args, self.root, portable=True)["mode"], "portable")
        for case in [dict(args, width=True), dict(args, foo=1), dict(args, driver="XYZ"), {}]:
            with self.assertRaises(ValueError):
                invoke("guard_address", case, self.root)
        with self.assertRaises(ValueError):
            invoke("guard_demo", dict(folder="out", zh="yes"), self.root)

    def test_notifications_and_error_paths(self):
        server = Server(self.root)
        def request(method, **params):
            return server.request(dict(jsonrpc="2.0", id="a", method=method, params=params))
        self.assertIn("error", request("tools/list"))
        self.assertIn("result", request("initialize"))
        self.assertIsNone(server.request(dict(jsonrpc="2.0", method="notifications/initialized")))
        self.assertEqual(request("tools/call", name="guard_apply")["error"]["code"], -32602)
        self.assertEqual(request("unknown")["error"]["code"], -32601)
        err = request("tools/call", name="guard_demo", arguments={"folder": "../escape"})
        self.assertTrue(err["result"]["isError"])
        self.assertNotIn(str(self.root), str(err))

    def test_real_stdio(self):
        calls = [("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "1"}}),
                 ("notifications/initialized", {}), ("ping", {}), ("tools/list", {}),
                 ("tools/call", {"name": "guard_demo", "arguments": {"folder": "review", "zh": True}}),
                 ("tools/call", {"name": "guard_preview", "arguments":
                                 {"workbook": "review/conflicts.xlsx", "folder": "retry"}})]
        frames = [b"{invalid", b"x" * (LIMIT + 32)]
        for i, (method, params) in enumerate(calls):
            req = dict(jsonrpc="2.0", method=method, params=params)
            if i != 1:
                req["id"] = i
            frames.append(json.dumps(req).encode())
        proc = subprocess.run([sys.executable, str(HERE / "guard.py"), "serve", "--root", str(self.root)],
                              input=b"\n".join(frames) + b"\n", cwd=HERE, check=True,
                              capture_output=True, timeout=30)
        responses = [json.loads(raw) for raw in proc.stdout.splitlines()]
        self.assertEqual([s["id"] for s in responses], [None, None, 0, 2, 3, 4, 5])
        self.assertEqual([s["error"]["code"] for s in responses[:2]], [-32700, -32600])
        self.assertEqual(len(responses[4]["result"]["tools"]), 13)
        self.assertEqual(responses[5]["result"]["structuredContent"]["changes"], 6)
        demo = responses[5]["result"]["structuredContent"]
        self.assertEqual(demo["start_here"], "review/index.html")
        self.assertEqual(demo["html"], "review/blocked/report.html")
        self.assertTrue((self.root / demo["start_here"]).is_file())
        self.assertTrue(responses[6]["result"]["isError"])
        self.assertEqual(responses[6]["result"]["structuredContent"]["blocked"], 3)
        self.assertTrue((self.root / "retry" / "report.html").exists())
