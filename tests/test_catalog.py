"""Public listings must agree with the actual stdio server in every mode."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
from types import SimpleNamespace
from unittest.mock import patch
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from proface_guard import __version__
from proface_guard.catalog import PATH_FIELDS, definitions
from proface_guard.mcp import PROTOCOL, Server, invoke, relative
from tools.build_mcpb import build, metadata
from tools.sync_catalog import catalogs

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(ROOT / "guard.py")]
MODES = [((), "tools.json", 13), (("--portable",), "docs/tools-portable.json", 10),
         (("--allow-write",), "docs/tools-with-write.json", 16)]
WHEELS = os.environ.get("GUARD_WHEELHOUSE")


def load(name):
    return json.loads((ROOT / name).read_bytes())


def session(command, folder, calls):
    frames = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": PROTOCOL, "capabilities": {},
                    "clientInfo": {"name": "acceptance", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    for index, (name, args) in enumerate(calls, 3):
        frames.append({"jsonrpc": "2.0", "id": index, "method": "tools/call",
                       "params": {"name": name, "arguments": args}})
    result = subprocess.run(command, cwd=folder, capture_output=True, timeout=45, check=True,
                            input=b"".join(json.dumps(f).encode() + b"\n" for f in frames))
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    if [r["id"] for r in responses] != list(range(1, len(calls) + 3)):
        raise AssertionError("Unexpected JSON-RPC stream or notification response")
    return responses


class Catalog(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()

    def test_catalog_matches_cli_and_live_stdio_without_site_packages(self):
        for options, file, count in MODES:
            with self.subTest(options=options):
                expected = load(file)
                self.assertEqual(len(expected["tools"]), count)
                printed = subprocess.check_output([*CLI, "tools", *options], cwd=self.root)
                self.assertEqual(json.loads(printed), expected)
                init, live, first, second = session(
                    [*CLI, "serve", "--root", str(self.root), *options], self.root,
                    [("guard_address", dict(raw="[PLC1]X10", driver=driver, width=1))
                     for driver in ("MIT_SLMP", "MITFXETH")])
                self.assertEqual(init["result"]["serverInfo"]["version"], __version__)
                self.assertEqual(live["result"], expected)
                self.assertEqual([r["result"]["structuredContent"]["decimal"] for r in (first, second)],
                                 [16, 8])
                self.assertEqual(list(self.root.iterdir()), [])

    def test_documented_session_on_portable_server(self):
        doc = (ROOT / "docs/mcp.md").read_text(encoding="utf-8")
        frames = doc.split("~~~jsonl\n", 1)[1].split("~~~", 1)[0]
        server = Server(self.root, portable=True)
        replies = [server.request(json.loads(line)) for line in frames.splitlines()]
        self.assertIsNone(replies[1])
        self.assertEqual(replies[2]["result"], load("docs/tools-portable.json"))
        info, addr, demo, blocked, match = [r["result"]["structuredContent"] for r in replies[3:]]
        self.assertEqual(info["mode"], "portable")
        self.assertEqual((addr["radix"], addr["decimal"], addr["normalized"]), (8, 8, "[PLC1]X010"))
        self.assertEqual((demo["changes"], blocked["blocked"], match["mismatches"]), (6, 3, 0))
        self.assertTrue(replies[6]["result"]["isError"])
        self.assertFalse(match["native_verified"])

    def test_reparse_points_are_not_output_parents(self):
        info = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, "lstat", return_value=info):
            with self.assertRaisesRegex(ValueError, "Links"):
                relative(self.root, "alias/output")

    def test_standalone_address_examples(self):
        for driver, expected in (("MITFXETH", 8), ("MIT_SLMP", 16)):
            result = subprocess.check_output([*CLI, "address", driver, "[PLC1]X10", "1"], cwd=self.root)
            self.assertEqual(json.loads(result)["decimal"], expected)

    def test_catalog_integrity_and_names(self):
        for name, data in catalogs().items():
            self.assertEqual(load(name), data, name)
        for options, file, count in MODES:
            tools = load(file)["tools"]
            self.assertEqual(len({t["name"] for t in tools}), count)
            for t in tools:
                with self.subTest(mode=options, name=t["name"]):
                    self.assertRegex(t["name"], r"^guard_[a-z]+(?:_[a-z]+)*$")
                    self.assertTrue(t["title"] and t["description"])
                    schema = t["inputSchema"]
                    self.assertEqual(schema["type"], "object")
                    self.assertFalse(schema["additionalProperties"])
                    self.assertLessEqual(set(schema["required"]), schema["properties"].keys())
                    for prop in schema["properties"].values():
                        self.assertTrue(prop["description"])
                    read = t["name"] in {"guard_address", "guard_doctor", "guard_consistency_check", "guard_report"}
                    self.assertEqual(t["annotations"], dict(readOnlyHint=read, idempotentHint=read,
                                                             openWorldHint=False, destructiveHint=False))
        for readme in ("README.md", "README.en.md", "docs/setup.md"):
            content = (ROOT / readme).read_text(encoding="utf-8")
            for tool in definitions(write=True):
                self.assertIn(tool["name"], content, (readme, tool["name"]))

    def test_portable_documentation_matches_live_edition(self):
        doc = (ROOT / "docs/portable.md").read_text(encoding="utf-8")
        for tool in definitions(portable=True):
            self.assertIn(tool["name"], doc)

    def test_schema_objects_do_not_leak_mutations_between_sessions(self):
        schema = definitions()[1]["inputSchema"]
        schema["properties"]["driver"]["enum"].clear()
        self.assertEqual({"tools": definitions()}, load("tools.json"))

    def test_all_path_arguments_are_checked_before_io(self):
        found = set()
        for tool in definitions(write=True):
            schema = tool["inputSchema"]
            for key, field in schema["properties"].items():
                if field["type"] != "string" or key in {"driver", "raw", "approval", "conflict_policy", "view"}:
                    continue
                found.add(key)
                args = {k: "inside" for k in schema["required"]}
                if "approval" in args:
                    args["approval"] = "0" * 64
                args[key] = "../outside"
                with self.subTest(name=tool["name"], key=key), self.assertRaisesRegex(ValueError, "Unsafe"):
                    invoke(tool["name"], args, self.root, write=True)
        self.assertEqual(found, PATH_FIELDS)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_portable_mode_rejects_prx_paths_and_write_flags(self):
        for name in ["guard_export", "guard_apply", "guard_compose", "guard_parts",
                     "guard_part_edit", "guard_part_apply"]:
            with self.assertRaisesRegex(ValueError, "unavailable"):
                invoke(name, {}, self.root, portable=True)
        with self.assertRaisesRegex(ValueError, "extra"):
            invoke("guard_preview", dict(project="sample.prx", workbook="edits.xlsx", folder="result"),
                   self.root, portable=True)
        with self.assertRaises(ValueError):
            Server(self.root, write=True, portable=True)
        for args in [["tools"], ["serve", "--root", str(self.root)]]:
            run = subprocess.run([*CLI, *args, "--portable", "--allow-write"], capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 2)
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(WHEELS, "set GUARD_WHEELHOUSE to the pinned wheel directory")
    def test_rebuild_and_exercise_extracted_portable_extension(self):
        data = build(Path(WHEELS))
        self.assertEqual(load("server.json"), metadata(sha256(data).hexdigest()))
        extracted = self.root / "Portable sample"
        work = self.root / "工作目录"
        work.mkdir()
        with ZipFile(BytesIO(data)) as bundle:
            self.assertIsNone(bundle.testzip())
            self.assertNotIn("proface_guard/native.py", bundle.namelist())
            self.assertFalse(any(name.endswith((".prx", ".dll", ".exe", ".xlsx")) for name in bundle.namelist()))
            bundle.extractall(extracted)
        manifest = json.loads((extracted / "manifest.json").read_bytes())
        self.assertEqual(manifest["version"], __version__)
        args = manifest["server"]["mcp_config"]["args"]
        args = [arg.replace("${__dirname}", str(extracted)).replace("${user_config.workspace}", str(work))
                for arg in args]
        shutil.copyfile(extracted / "examples/starter.json", work / "starter.json")
        init, live, *calls = session([sys.executable, *args], self.root, [
            ("guard_doctor", {}),
            ("guard_address", dict(driver="MITFXETH", raw="[PLC1]X10", width=1)),
            ("guard_demo", dict(folder="trial", zh=True)),
            ("guard_preview", dict(workbook="trial/conflicts.xlsx", folder="blocked")),
            ("guard_verify", dict(workbook="trial/changes.xlsx", observed="trial/sample-readback.xlsx",
                                  folder="compared")),
            ("guard_blueprint", dict(blueprint="starter.json", folder="preview")),
            ("guard_import_map", dict(workbook="trial/inventory.xlsx", mapping="trial/address-map.xlsx",
                                      folder="via-map")),
            ("guard_bulk_plan", dict(workbook="trial/inventory.xlsx", folder="via-rules",
                                     rules={"node": "PLC1", "offsets": {"D": 120},
                                            "replacements": {"OK": "Ready"}})),
            ("guard_consistency_check", dict(workbook="via-rules/draft.xlsx", reference="trial/address-map.xlsx")),
            ("guard_report", dict(report="via-map/report.json", view="changes", limit=1)),
            ("guard_export", {}), ("guard_apply", {}), ("guard_compose", {}),
            ("guard_parts", {}), ("guard_part_edit", {}), ("guard_part_apply", {}),
        ])
        self.assertEqual(init["result"]["serverInfo"]["version"], __version__)
        self.assertEqual(live["result"], load("docs/tools-portable.json"))
        self.assertEqual(manifest["tools"], [{k: t[k] for k in ("name", "description")}
                                            for t in live["result"]["tools"]])
        self.assertEqual([r["result"]["isError"] for r in calls[:6]], [False] * 3 + [True, False, False])
        info, addr, sample, rejected, compared, plan = [r["result"]["structuredContent"] for r in calls[:6]]
        self.assertEqual(info["mode"], "portable")
        self.assertFalse(info["native_ready"])
        self.assertEqual((addr["decimal"], sample["changes"], rejected["blocked"]), (8, 6, 3))
        self.assertEqual(sample["start_here"], "trial/index.html")
        self.assertTrue((work / sample["start_here"]).is_file())
        self.assertFalse(compared["native_verified"])
        self.assertEqual((compared["mismatches"], plan["count"]), (0, 10))
        self.assertTrue((work / "blocked/report.html").is_file())
        self.assertFalse(any(r["result"]["isError"] for r in calls[6:10]))
        by_map, by_rules, checked, page = [r["result"]["structuredContent"] for r in calls[6:10]]
        self.assertEqual((by_map["changes"], by_rules["changes"], checked["blocked"]), (2, 3, 0))
        self.assertFalse(by_map["reference_checked"])
        self.assertTrue(checked["reference_checked"])
        self.assertTrue(checked["needs_review"])
        self.assertEqual(checked["reference"]["uncovered_changes"], 1)
        self.assertEqual(checked["issue_count"], 1)
        self.assertEqual(checked["issue_rows"][0]["cell"], "G5")
        self.assertEqual(checked["issue_rows"][0]["review"][0]["code"], "missing_reference")
        self.assertEqual(page["results"][0]["width"], 32)
        self.assertEqual((page["total"], page["next_offset"]), (2, 1))
        self.assertEqual((sample["inventory"], sample["mapping"]),
                         ("trial/inventory.xlsx", "trial/address-map.xlsx"))
        self.assertEqual([r["error"]["code"] for r in calls[10:]], [-32602] * 6)

    @unittest.skipUnless(WHEELS, "set GUARD_WHEELHOUSE to the pinned wheel directory")
    def test_bundle_rejects_modified_wheel(self):
        source = Path(WHEELS)
        for wheel in source.glob("*.whl"):
            (self.root / wheel.name).write_bytes(b"wrong contents")
        with self.assertRaisesRegex(ValueError, "digest"):
            build(self.root)
