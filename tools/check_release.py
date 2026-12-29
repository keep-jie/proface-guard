"""Check the exact staged blobs, not the surrounding workstation. No network access."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FILES = {
    ".gitattributes", ".gitignore", "LICENSE", "NOTICE.md", "README.md", "README.en.md",
    "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "requirements.txt", "guard.cmd",
    "guard.py", "install.cmd", "install.py", "native/4.09.450.json", "native/build.ps1",
    "native/Worker.config", "native/engine/LICENSE", "examples/starter.json", "examples/changes.json",
    "tools.json", "docs/tools-portable.json", "docs/tools-with-write.json", "portable.py",
    "manifest.json", "server.json", "docs/portable.md",
    "skills/proface-guard/SKILL.md", "skills/proface-guard/agents/openai.yaml",
    ".github/workflows/ci.yml", ".github/PULL_REQUEST_TEMPLATE.md",
    "CODE_OF_CONDUCT.md", ".github/ISSUE_TEMPLATE/mcp.md", "docs/mcp.md",
    ".github/ISSUE_TEMPLATE/bug.md", ".github/ISSUE_TEMPLATE/driver.md", ".github/ISSUE_TEMPLATE/trial.md",
}
SOURCE = re.compile(r"(?:(?:proface_guard|tests|tools)/[a-z_0-9]+\.py|"
                    r"native/engine/[A-Za-z0-9]+\.cs|docs/[A-Za-z0-9_.-]+\.md)")
# Only a reviewed screenshot generated from the built-in spreadsheet demo.
ASSETS = {"docs/demo.png": "5de2b5cbc9b26bc50fd68ae366155f42a315efe39e1b0580180064a81a211e2a"}
PATTERNS = {
    "drive/path": r"(?i)(?<![a-z0-9])[a-z]:[\\/](?![\\/])",
    "home path": r"(?i)(?:[\\/](?:Users|home|Documents and Settings)[\\/][\w.-]+[\\/])",
    "network share": r"\\\\[A-Za-z0-9_.-]+\\[A-Za-z0-9_.-]+\\",
    "private key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----",
    "credential": r"(?:gh[pousr]_[A-Za-z0-9]{28,}|github_pat_[\w]{35,}|sk-[\w-]{24,}|AKIA[A-Z0-9]{16})",
    "credential in URL": r"https?://\S+:\S+@",
    "email address": r"(?i)[a-z0-9_.+-]+@[a-z0-9.-]+\.[a-z]{2,}",
    "private IPv4": r"(?<![\w.])(?:10\.\d+|192\.168|172\.(?:1[6-9]|2[0-9]|3[01]))\.\d+\.\d+(?![\w.])",
    "opaque payload": r"[A-Za-z0-9+/]{400,}={0,2}",
}
MANDATORY = FILES | set(ASSETS) | {"proface_guard/__init__.py", "tools/check_release.py",
                                  "tests/test_native.py", "tools/native_demo.py",
                                  "proface_guard/catalog.py", "tools/sync_catalog.py",
                                  "tools/build_mcpb.py", "tools/sample_pack.py", "tests/test_catalog.py",
                                  "proface_guard/bulk.py", "proface_guard/diagnostics.py",
                                  "proface_guard/mapping.py", "proface_guard/properties.py",
                                  "native/engine/GuardProperties.cs", "docs/batch.md",
                                  "tests/test_bulk.py", "tests/test_properties.py", "tests/test_install.py",
                                  "proface_guard/tutorial.py", "tests/test_review.py", "tests/test_release.py"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def inspect(name, raw):
    if name in ASSETS:
        return [] if hashlib.sha256(raw).hexdigest() == ASSETS[name] else ["unreviewed image"]
    if name not in FILES and not SOURCE.fullmatch(name):
        return ["file outside public allowlist"]
    if len(raw) > 180_000 or b"\0" in raw:
        return ["large or binary payload"]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return ["non-UTF8 text"]
    issues = []
    for category, pattern in PATTERNS.items():
        for match in re.finditer(pattern, text):
            issues.append(f"{category} at line {text.count(chr(10), 0, match.start()) + 1}")
    if name.endswith(".json"):
        try:
            json.loads(text)
        except ValueError:
            issues.append("invalid JSON")
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tag", help="check the expected vX.Y.Z release identifier")
    args = ap.parse_args()
    blobs = {}
    issues = []
    for item in git("ls-files", "--stage", "-z").split(b"\0"):
        if not item:
            continue
        meta, name = item.decode("utf-8").split("\t", 1)
        mode, key, stage = meta.split()
        if stage != "0" or mode not in ("100644", "100755"):
            issues.append(f"{name} unexpected Git mode or merge conflict")
            continue
        payload = git("cat-file", "blob", key)
        blobs[name] = payload
        issues.extend(f"{name} {msg}" for msg in inspect(name, payload))
    for name in sorted(MANDATORY - blobs.keys()):
        issues.append(f"{name} missing")
    version = re.search(rb'__version__ = "(\d+\.\d+\.\d+)"', blobs.get("proface_guard/__init__.py", b""))
    if version:
        tag = "v" + version[1].decode()
        if args.tag and args.tag != tag:
            issues.append("Tag and version differ")
        for path in ("CHANGELOG.md", "README.md", "README.en.md"):
            if tag.encode() not in blobs.get(path, b""):
                issues.append(f"{path} missing release version")
    else:
        issues.append("Missing version")
    for perm in blobs.get("requirements.txt", b"").decode().splitlines():
        if not re.fullmatch(r"[\w.-]+==[\w.]+ --hash=sha256:[a-f0-9]{64}", perm):
            issues.append("Dependency must have an exact version and wheel hash")
    if issues:
        print("\n".join(issues), file=sys.stderr)
        return 1
    print(f"Checked {len(blobs)} tracked files for {tag}. Review the staged diff and media manually too.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
