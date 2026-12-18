"""Exercise a fixed synthetic blueprint only. Never opens a user project or sends data."""
from pathlib import Path
import argparse
import json
from dataclasses import replace
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proface_guard.address import require
from proface_guard.compose import compose
from proface_guard.files import json_input
from proface_guard.native import apply, doctor, export_book
from proface_guard.sheet import read_book, write_book
from proface_guard.workflow import compose_preview, preview, summary


def run(folder):
    source = ROOT / "examples" / "starter.json"
    edits = json_input(ROOT / "examples" / "changes.json")
    require(doctor()["native_ready"], "Run doctor and review native support first")
    folder.mkdir(parents=True, exist_ok=False)
    template = compose_preview(source, folder / "01-blueprint")
    made = compose(source, folder / "02-original", template["approval"])
    print(json.dumps(summary(made)), flush=True)
    original = folder / "02-original" / "verified.prx"
    export_book(original, folder / "03-inventory.xlsx", chinese=True)
    rows, source_hash = read_book(folder / "03-inventory.xlsx")
    require(set(edits) <= {row.key for row in rows}, "Unexpected native field names")
    changes = [replace(row, new=edits.get(row.key, "")) for row in rows]
    book = folder / "04-changes.xlsx"
    write_book(book, changes, source_hash, chinese=True)
    review = preview(book, folder / "05-review", original)
    print(json.dumps(summary(review)), flush=True)
    require(review["status"] == "preview" and review["changes"] == len(edits) == 13
            and len(rows) == 24 and not review["excluded"], "Unexpected synthetic preview")
    result = apply(original, book, folder / "06-verified", review["approval"])
    print(json.dumps(summary(result)), flush=True)
    require(result["status"] == "verified" and not result["mismatches"], "Verification failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="new output directory for the fixed tutorial")
    run(parser.parse_args().folder)
