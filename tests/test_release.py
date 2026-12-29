import hashlib
from html.parser import HTMLParser
from io import BytesIO
import json
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from pathlib import Path
from unittest import TestCase

from tools.check_release import ASSETS, inspect
from proface_guard import __version__

ROOT = Path(__file__).resolve().parents[1]


class TutorialLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.targets.append(dict(attrs)["href"])


class ReleaseChecks(TestCase):
    def test_allowlist(self):
        for name in ("private.prx", "sheet.xlsx", "logo.png", "native/bin/Example.exe",
                     "native/engine/vendor.dll", "docs/notes.csv", "examples/secret.json",
                     "workspace/config.toml", "report.html"):
            self.assertTrue(inspect(name, b"not included"))
        self.assertEqual(inspect("tests/test_example.py", b"pass"), [])

    def test_binary_and_large(self):
        for data in (b"\0", b"\xff", b"a" * 180001):
            self.assertTrue(inspect("README.md", data))

    def test_embedded_values(self):
        for text in ("Z" + ":/" + "private", "gh" + "p_" + "X" * 42,
                     "person" + "@example.org", "192" + ".168.0.1",
                     "-----BE" + "GIN PRIVATE KEY-----", "A" * 512):
            self.assertTrue(inspect("docs/guide.md", text.encode()))

    def test_image_digest(self):
        for name, digest in ASSETS.items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest)
            self.assertTrue(inspect(name, b"altered"))

    def test_downloadable_tutorial_uses_only_synthetic_data(self):
        from tools.sample_pack import make_samples
        with ZipFile(BytesIO(make_samples())) as archive:
            self.assertIsNone(archive.testzip())
            expected = {"START-HERE.txt", "changes.xlsx", "conflicts.xlsx", "sample-readback.xlsx",
                        "inventory.xlsx", "address-map.xlsx", "field-map.xlsx", "label-wrong.xlsx",
                        "label-blank.xlsx", "label-ready.xlsx", "index.html", "index.en.html", "feedback.txt"}
            reports = ("blocked", "preview", "comparison", "uncovered", "wrong", "omitted", "matched")
            expected.update(f"{name}/report.{ext}" for name in reports
                            for ext in ("json", "html"))
            self.assertCountEqual(archive.namelist(), expected)
            for name in archive.namelist():
                raw = archive.read(name)
                if name.endswith(".html"):
                    self.assertNotRegex(raw.lower(), rb"<(script|iframe|link|object|img|form)\b")
                elif name.endswith(".xlsx"):
                    with ZipFile(BytesIO(raw)) as book:
                        self.assertIn(b"Proface Guard", book.read("docProps/core.xml"))
                        for part in book.namelist():
                            self.assertNotRegex(part.lower(), r"macro|vbaproject|externallinks")
                            self.assertNotIn(b'TargetMode="External"', book.read(part))
                            if part.startswith("xl/worksheets/"):
                                self.assertNotRegex(book.read(part), rb"<f[ >]")
                elif name.endswith(".json"):
                    result = json.loads(raw)
                    self.assertFalse(result["native_verified"])
                    self.assertEqual(result["approval_scope"], "spreadsheet_only")
            self.assertEqual(json.loads(archive.read("blocked/report.json"))["blocked"], 3)
            self.assertEqual(json.loads(archive.read("preview/report.json"))["changes"], 6)
            self.assertEqual(json.loads(archive.read("comparison/report.json"))["mismatches"], 0)
            for guide in ("index.html", "index.en.html"):
                html = archive.read(guide).decode()
                self.assertIn(__version__, html)
                self.assertIn("default-src 'none'", html)
                parser = TutorialLinks()
                parser.feed(html)
                for href in parser.targets:
                    file, _, anchor = href.partition("#")
                    self.assertIn(file, expected)
                    if anchor:
                        self.assertIn(f'id="{anchor}"', archive.read(file).decode())
                self.assertTrue({f"{r}/report.html" for r in reports} <=
                                {s.split("#")[0] for s in parser.targets})
            self.assertIn("template=trial.md", archive.read("feedback.txt").decode())
            self.assertTrue((ROOT / ".github/ISSUE_TEMPLATE/trial.md").is_file())
            self.assertIn("目标 / Target <code>Ready</code>", archive.read("wrong/report.html").decode())
            self.assertIn("留空保留", archive.read("omitted/report.html").decode())
            self.assertIn("缺依据 / Uncovered", archive.read("uncovered/report.html").decode())

    def test_sample_drafts_reproduce_all_four_g5_outcomes(self):
        from proface_guard.workflow import consistency_check
        from tools.sample_pack import make_samples
        with TemporaryDirectory() as temp, ZipFile(BytesIO(make_samples())) as archive:
            folder = Path(temp)
            for name in ("label-wrong", "label-blank", "label-ready", "address-map", "field-map"):
                (folder / f"{name}.xlsx").write_bytes(archive.read(f"{name}.xlsx"))
            for status, draft, table, flags in (
                ("uncovered", "wrong", "address", (0, 1, 1)),
                ("wrong", "wrong", "field", (1, 0, 1)),
                ("omitted", "blank", "field", (1, 0, 1)),
                ("matched", "ready", "field", (0, 0, 0)),
            ):
                with self.subTest(status=status):
                    doc = json.loads(archive.read(f"{status}/report.json"))
                    fresh = consistency_check(folder / f"label-{draft}.xlsx", folder / f"{table}-map.xlsx")
                    self.assertEqual(fresh["rows"], doc["rows"])
                    self.assertEqual(fresh["reference"], doc["reference"])
                    self.assertEqual((doc["blocked"], doc["review_count"], doc["issue_count"]), flags)
                    self.assertEqual([r["reference_status"] for r in doc["rows"]],
                                     ["matched", "matched", "kept", status, "kept", "kept", "kept"])
                    self.assertFalse(fresh["native_verified"])
                    self.assertNotIn("approval", fresh)
