"""Exercise the Skill update with a temporary home and no Codex registration."""
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import install


class Upgrade(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Match the resolved BASE used by install.py, including short Windows paths.
        root = Path(tmp.name).resolve(strict=True)
        self.home = root / "local"
        self.package = root / "package"
        self.dest = self.home / "skills" / "proface-guard"
        (self.package / "agents").mkdir(parents=True)
        for f in install.SKILL_FILES:
            (self.package / f).write_bytes(b"old " + f.name.encode() + b"\r\n")
        install.install_skill(self.home, self.package)
        self.original = self.read(self.dest)
        hashes = tuple(hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest() for b in self.original)
        target = patch.dict(install.PREVIOUS_SKILLS, {hashes: "v0.1.2"})
        target.start()
        self.addCleanup(target.stop)
        for f in install.SKILL_FILES:
            (self.package / f).write_bytes(b"new " + f.name.encode() + b"\n")

    def read(self, folder):
        return [(folder / f).read_bytes() for f in install.SKILL_FILES]

    def test_upgrade_is_explicit_and_idempotent(self):
        with self.assertRaisesRegex(RuntimeError, "Kept unchanged"):
            install.install_skill(self.home, self.package)
        self.assertEqual(self.read(self.dest), self.original)
        install.install_skill(self.home, self.package, upgrade=True)
        install.install_skill(self.home, self.package)
        backup, = self.home.glob("proface-guard-v0.1.2-*")
        self.assertEqual(self.read(backup), self.original)
        self.assertEqual(self.read(self.dest), self.read(self.package))
        self.assertFalse((self.home / "config.toml").exists())

    def test_reject_customized_or_incomplete_files(self):
        path = self.dest / install.SKILL_FILES[-1]
        path.write_bytes(b"custom preferences")
        with self.assertRaisesRegex(RuntimeError, "Kept unchanged"):
            install.install_skill(self.home, self.package, upgrade=True)
        self.assertEqual(path.read_bytes(), b"custom preferences")
        path.unlink()
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            install.install_skill(self.home, self.package, upgrade=True)
        self.assertFalse(list(self.home.glob("proface-guard-v0.1.2-*")))

    def test_backup_names_the_actual_previous_version(self):
        hashes = tuple(hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest() for b in self.original)
        with patch.dict(install.PREVIOUS_SKILLS, {hashes: "v0.2.0"}):
            install.install_skill(self.home, self.package, upgrade=True)
        backup, = self.home.glob("proface-guard-v0.2.0-*")
        self.assertEqual(self.read(backup), self.original)
        self.assertEqual(self.read(self.dest), self.read(self.package))

    def test_rollback_on_second_file_failure(self):
        replace_one = os.replace

        def fail_on_yaml(src, dst):
            if Path(dst).name == "openai.yaml":
                raise PermissionError("locked by editor")
            return replace_one(src, dst)

        with patch.object(install.os, "replace", side_effect=fail_on_yaml), self.assertRaises(PermissionError):
            install.install_skill(self.home, self.package, upgrade=True)
        self.assertEqual(self.read(self.dest), self.original)

    def test_keep_another_server_configuration(self):
        path = self.home / "config.toml"
        previous = '[mcp_servers.proface_guard]\ncommand = "other"\nargs = []\n'
        path.write_text(previous, encoding="utf8")
        with (patch.dict(os.environ, CODEX_HOME=str(self.home)),
              patch.object(install, "BASE", self.package.parent),
              patch.object(install.shutil, "which", return_value="codex"),
              patch.object(install, "run") as run,
              self.assertRaisesRegex(RuntimeError, "different proface_guard")):
            install.codex_setup(upgrade=True)
        run.assert_not_called()
        self.assertEqual(path.read_text(encoding="utf8"), previous)
        self.assertEqual(self.read(self.dest), self.original)
