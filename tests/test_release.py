import hashlib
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
