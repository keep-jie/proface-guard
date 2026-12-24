import hashlib
from io import BytesIO
import json
from zipfile import ZipFile
from pathlib import Path
from unittest import TestCase

from tools.check_release import ASSETS, inspect

ROOT = Path(__file__).resolve().parents[1]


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
                        "inventory.xlsx", "address-map.xlsx"}
            expected.update(f"{name}/report.{ext}" for name in ("blocked", "preview", "comparison")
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
