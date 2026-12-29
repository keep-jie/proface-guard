"""Build the portable MCPB offline from reviewed files and exact pure-Python wheels."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proface_guard import __version__
from proface_guard.files import json_bytes
from tools.sync_catalog import catalogs, REPO

NAME = f"proface-guard-portable-v{__version__}.mcpb"
MODULES = ("__init__", "address", "bulk", "catalog", "compose", "diagnostics", "files", "mapping",
           "mcp", "plan", "report", "sheet", "tutorial", "workflow")
FILES = ("portable.py", "manifest.json", "LICENSE", "NOTICE.md", "SECURITY.md", "requirements.txt",
         "docs/tools-portable.json", "docs/portable.md", "examples/starter.json")
WHEELS = {"defusedxml", "et_xmlfile", "openpyxl"}


def wheel_files(wheelhouse):
    """Use the exact downloaded distribution bytes, never the local site-packages directory."""
    seen = set()
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        spec, expected = line.split(" --hash=sha256:")
        package, version = spec.split("==")
        package = package.replace("-", "_")
        if package not in WHEELS or package in seen:
            raise ValueError(f"Unexpected distribution {spec}")
        seen.add(package)
        matches = list(wheelhouse.glob(f"{package}-{version}-*-none-any.whl"))
        if len(matches) != 1:
            raise ValueError(f"Supply exactly one pinned wheel for {spec}")
        raw = matches[0].read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"Wrong wheel digest for {spec}")
        with ZipFile(BytesIO(raw)) as archive:
            metadata = f"{package}-{version}.dist-info/"
            if not any(name.startswith(metadata + "LICEN") for name in archive.namelist()):
                raise ValueError(f"Missing license for {spec}")
            for item in archive.infolist():
                name = item.filename
                source = name.startswith(package + "/") and name.endswith(".py")
                if (not (source or name.startswith(metadata)) or ".." in name
                        or not re.fullmatch(r"[\w./-]+", name)):
                    raise ValueError(f"Unexpected wheel member {name}")
                yield "lib/" + name, archive.read(item)
    if seen != WHEELS:
        raise ValueError("Incomplete dependency list")


def build(wheelhouse):
    for name, data in catalogs().items():
        if (ROOT / name).read_bytes() != json_bytes(data):
            raise ValueError(f"Stale catalog {name}. Run tools/sync_catalog.py --write")
    files = {name: (ROOT / name).read_bytes() for name in FILES}
    for module in MODULES:
        name = f"proface_guard/{module}.py"
        files[name] = (ROOT / name).read_bytes()
    for name, data in wheel_files(wheelhouse):
        if name in files:
            raise ValueError(f"Duplicate file {name}")
        files[name] = data
    # Fix timestamps, order and permissions. ZIP_STORED avoids zlib version differences.
    bundle = BytesIO()
    with ZipFile(bundle, "w", compression=ZIP_STORED) as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return bundle.getvalue()


def metadata(digest):
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
        "name": "io.github.keep-jie/proface-guard",
        "title": "Proface Guard Portable",
        "description": "Draft PLC address and label changes, import Excel maps and flag HMI conflicts offline.",
        "version": __version__,
        "repository": {"url": REPO, "source": "github"},
        "websiteUrl": REPO + "/blob/v" + __version__ + "/docs/portable.md",
        "packages": [{
            "registryType": "mcpb",
            "identifier": f"{REPO}/releases/download/v{__version__}/{NAME}",
            "fileSha256": digest,
            "transport": {"type": "stdio"},
        }],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path, help="directory of pinned .whl files")
    parser.add_argument("--out", type=Path, help="output directory for a new .mcpb")
    parser.add_argument("--update-metadata", action="store_true", help="refresh server.json before release")
    args = parser.parse_args()
    data = build(args.wheelhouse)
    digest = sha256(data).hexdigest()
    server = ROOT / "server.json"
    expected = json_bytes(metadata(digest))
    if args.update_metadata:
        server.write_bytes(expected)
    elif not server.is_file() or server.read_bytes() != expected:
        raise SystemExit("Bundle or metadata changed. Review inputs, then use --update-metadata.")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        with (args.out / NAME).open("xb") as output:
            output.write(data)
    print(f"{digest}  {NAME}")


if __name__ == "__main__":
    main()
