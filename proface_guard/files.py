"""New outputs only. A hard link exposes a complete file or fails without overwriting."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .address import require


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def output(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".guard-", delete=False)
    try:
        with temp:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
        os.link(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def json_input(path):
    require(Path(path).suffix.lower() == ".json", "Expected JSON")
    require(Path(path).stat().st_size <= 2_000_000, "JSON too large")

    def unique(items):
        data = dict(items)
        require(len(data) == len(items), "Duplicate JSON key")
        return data

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "Invalid JSON number"))
