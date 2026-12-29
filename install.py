"""Reproducible local install. No elevation, no machine-wide package changes."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent
VENV = BASE / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
ENTRY = [str(PYTHON), "-I", "-X", "utf8", str(BASE / "guard.py")]


def run(*args, **opts):
    return subprocess.run(list(args), check=True, **opts)


SKILL_FILES = (Path("SKILL.md"), Path("agents/openai.yaml"))
PREVIOUS_SKILLS = {
    ("60e410039d20b3ac0413796adb502c3f22469f1e6c527cf2cac0a3dbda0ec96b",
     "bf36597df8aca9b6f4ebe4f2d11c996824ab893cd306ab1297c7cdfed6b643c6"): "v0.1.2",
    ("2e5482de88abc945c4ff8a3e1c66f1dfc7332db79e2f05a928527f0c094b3eb4",
     "d4f44aa39fd087e260b1188c8eb5688d5282eebd270f363070f907b88039a092"): "v0.2.0",
}


def install_skill(home, skill, upgrade=False):
    """Upgrade only known, unmodified releases. Keep the backup outside discovery."""
    dest = home / "skills" / "proface-guard"
    files = SKILL_FILES
    if dest.is_symlink() or dest.resolve() != home.resolve() / "skills" / "proface-guard":
        raise RuntimeError("Refusing linked Skill directory")
    if not dest.exists():
        dest.mkdir(parents=True)
        (dest / "agents").mkdir()
        for f in files:
            shutil.copyfile(skill / f, dest / f)
        return
    if any(not (dest / f).is_file() or (dest / f).is_symlink() or
           (dest / f).resolve() != dest.resolve() / f for f in files):
        raise RuntimeError("Incomplete or linked Skill. Kept unchanged.")
    original = [(dest / f).read_bytes() for f in files]
    updated = [(skill / f).read_bytes() for f in files]
    if original == updated:
        return
    hashes = tuple(hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest() for b in original)
    previous = PREVIOUS_SKILLS.get(hashes)
    if not upgrade or not previous:
        raise RuntimeError("Existing proface-guard Skill differs. Kept unchanged. "
                           "Use --codex --upgrade-skill for unmodified v0.1.2 or v0.2.0 Skills only.")
    backup = Path(tempfile.mkdtemp(prefix=f"proface-guard-{previous}-", dir=home))
    (backup / "agents").mkdir()
    for f, raw in zip(files, original):
        (backup / f).write_bytes(raw)
    print("Previous Skill backup", backup)
    with tempfile.TemporaryDirectory(dir=dest, prefix=".upgrade-") as temp:
        staging = Path(temp)
        replaced = []
        try:
            for f, before, after in zip(files, original, updated):
                if (dest / f).read_bytes() != before:
                    raise RuntimeError("Skill changed during upgrade")
                (staging / f.name).write_bytes(after)
                os.replace(staging / f.name, dest / f)
                replaced.append(f)
        except Exception:
            for f in replaced:
                shutil.copyfile(backup / f, staging / f.name)
                os.replace(staging / f.name, dest / f)
            raise


def codex_setup(upgrade=False):
    import tomllib
    command = shutil.which("codex")
    if not command:
        raise RuntimeError("Codex CLI not found. Install the CLI or use the manual MCP example.")
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    config = home / "config.toml"
    name = "proface_guard"
    root = BASE / "workspace"
    root.mkdir(exist_ok=True)
    if root.is_symlink() or root.resolve().parent != BASE:
        raise RuntimeError("Use a dedicated local workspace")
    current = {}
    if config.is_file():
        current = tomllib.loads(config.read_text(encoding="utf-8-sig")).get("mcp_servers", {})
    args = [*ENTRY, "serve", "--root", str(root)]
    if name in current:
        server = current[name]
        if server.get("command") != args[0] or server.get("args") != args[1:]:
            raise RuntimeError("A different proface_guard configuration already exists. Kept unchanged.")
    skill = BASE / "skills" / "proface-guard"
    install_skill(home, skill, upgrade)
    if name not in current:
        run(command, "mcp", "add", name, "--", *args)
    blueprint = root / "starter.json"
    if not blueprint.exists():
        with blueprint.open("xb") as stream:
            stream.write((BASE / "examples" / "starter.json").read_bytes())
    print("Codex workspace", root)
    print("Restart the client to discover the Skill and MCP tools. PRX writing remains disabled.")


def main():
    if sys.version_info < (3, 11):
        raise RuntimeError("Python 3.11+ required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path, help="install offline from an existing wheel directory")
    parser.add_argument("--no-native", action="store_true", help="spreadsheet-only installation")
    parser.add_argument("--codex", action="store_true", help="also register the Skill and restricted MCP")
    parser.add_argument("--upgrade-skill", action="store_true", help="back up and replace a stock v0.1.2 or v0.2.0 Skill")
    args = parser.parse_args()
    if args.upgrade_skill and not args.codex:
        parser.error("--upgrade-skill requires --codex")
    if VENV.is_symlink() or VENV.resolve().parent != BASE:
        raise RuntimeError("Refusing linked environment")
    if not VENV.exists():
        run(sys.executable, "-I", "-m", "venv", str(VENV))
    if not PYTHON.is_file() or not (VENV / "pyvenv.cfg").is_file():
        raise RuntimeError("Existing .venv is incomplete. Use a clean checkout.")
    install = [str(PYTHON), "-I", "-m", "pip", "--isolated", "--disable-pip-version-check",
               "install", "--no-cache-dir", "--require-hashes", "--only-binary=:all:",
               "-r", str(BASE / "requirements.txt")]
    if args.wheelhouse:
        install.extend(["--no-index", "--find-links", str(args.wheelhouse.resolve(strict=True))])
    run(*install)
    run(str(PYTHON), "-I", "-m", "pip", "--disable-pip-version-check", "check")
    if os.name == "nt" and not args.no_native and shutil.which("pwsh"):
        run("pwsh", "-NoProfile", "-NonInteractive", "-File", str(BASE / "native" / "build.ps1"))
    run(*ENTRY, "doctor")
    with tempfile.TemporaryDirectory(prefix="guard-install-") as temp:
        run(*ENTRY, "demo", str(Path(temp) / "test"))
    if args.codex:
        codex_setup(args.upgrade_skill)
    print("Ready. Try guard.cmd demo review --zh" if os.name == "nt"
          else "Ready. Try .venv/bin/python -I guard.py demo review")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Setup failed. {exc}", file=sys.stderr)
        raise SystemExit(1)
