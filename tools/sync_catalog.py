"""Refresh or check the public MCP discovery files using only the standard library."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proface_guard import __version__
from proface_guard.catalog import definitions

REPO = "https://github.com/keep-jie/proface-guard"


def manifest():
    """MCPB publishes the portable subset only. Paths are resolved by the client."""
    return {
        "manifest_version": "0.3",
        "name": "proface-guard-portable",
        "display_name": "Proface Guard · Offline PLC and Excel review",
        "version": __version__,
        "description": "Plan offline Pro-face GP-Pro EX batch changes from Excel point lists.",
        "long_description": (
            "Import address pairs and axis maps, draft offsets and captions, detect split references, "
            "decode Mitsubishi and Modbus addresses, flag overlapping words and compare Guard "
            "workbooks. Generate a synthetic tutorial or preview a GP-4601T blueprint. "
            "Requires Python 3.11+ and a private local folder. Creates new files in that folder. "
            "No PRX access, vendor software, network service or PLC connection."
        ),
        "author": {"name": "keep-jie", "url": "https://github.com/keep-jie"},
        "repository": {"type": "git", "url": REPO + ".git"},
        "homepage": REPO,
        "documentation": REPO + "/blob/v" + __version__ + "/docs/portable.md",
        "support": REPO + "/issues",
        "license": "MIT",
        "keywords": ["Pro-face", "GP-Pro EX", "HMI", "PLC", "Mitsubishi", "Modbus", "Excel"],
        "compatibility": {"platforms": ["win32", "darwin", "linux"], "runtimes": {"python": ">=3.11"}},
        "server": {
            "type": "python",
            "entry_point": "portable.py",
            "mcp_config": {
                "command": "python3",
                "platform_overrides": {"win32": {"command": "python"}},
                "args": ["-I", "-S", "-B", "-X", "utf8", "${__dirname}/portable.py",
                         "--root", "${user_config.workspace}"],
            },
        },
        "user_config": {
            "workspace": {
                "type": "directory",
                "title": "Private local workspace",
                "description": "Choose an existing, dedicated local folder for input files and new reports.",
                "required": True,
            },
        },
        "tools": [{"name": t["name"], "description": t["description"]} for t in definitions(portable=True)],
        "tools_generated": False,
    }


def catalogs():
    return {
        "tools.json": {"tools": definitions()},
        "docs/tools-portable.json": {"tools": definitions(portable=True)},
        "docs/tools-with-write.json": {"tools": definitions(write=True)},
        "manifest.json": manifest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="update the four generated files")
    args = parser.parse_args()
    stale = []
    for name, data in catalogs().items():
        path = ROOT / name
        expected = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
        if args.write:
            path.write_bytes(expected)
        elif not path.is_file() or path.read_bytes() != expected:
            stale.append(name)
    if stale:
        raise SystemExit("Run python -I tools/sync_catalog.py --write to update " + ", ".join(stale))
    print("MCP catalogs match the server and portable manifest.")


if __name__ == "__main__":
    main()
