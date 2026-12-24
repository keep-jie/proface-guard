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
from proface_guard.properties import export_parts, part_apply, part_preview
from proface_guard.sheet import read_book, read_inventory, write_book
from proface_guard.workflow import compose_preview, preview, summary, verify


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
            and len(rows) == 24 and not review["excluded"] and not review["needs_review"],
            "Unexpected synthetic preview")
    result = apply(original, book, folder / "06-verified", review["approval"])
    print(json.dumps(summary(result)), flush=True)
    require(result["status"] == "verified" and not result["mismatches"], "Verification failed")

    # Only the just-created synthetic project is a valid input to this second pass.
    changed = folder / "06-verified" / "verified.prx"
    properties = folder / "07-parts.xlsx"
    export_parts(changed, properties, zh=True)
    demo_rules = [
        dict(parts=["B1/SL_0000"], field="word_constant", old=12, new=15),
        dict(parts=["B1/SL_0004"], field="frame_1", old="#FF0000", new="#0000FF"),
        dict(parts=["B1/SL_0005"], field="x", old=412, new=418),
        dict(parts=["B1/SL_0005"], field="width", old=160, new=152),
    ]
    review = part_preview(changed, folder / "08-part-review", edits=demo_rules)
    require(review["status"] == "preview" and not review["needs_review"] and
            review["changes"] == len(demo_rules), "Unexpected synthetic component preview")
    result = part_apply(changed, folder / "09-verified-parts", review["approval"], edits=demo_rules)
    require(result["native_verified"] and not result["mismatches"], "Property verification failed")
    final = folder / "09-verified-parts" / "verified.prx"
    export_parts(final, folder / "10-observed-parts.xlsx", zh=True)
    found = {r.key: r.old for r in read_inventory(folder / "10-observed-parts.xlsx", properties=True).rows}
    before = {r.key: r.old for r in read_inventory(properties, properties=True).rows}
    for rule in demo_rules:
        before[rule["parts"][0] + "/" + rule["field"]] = str(rule["new"])
    require(before == found, "Unexpected property after a second export")
    export_book(final, folder / "11-observed.xlsx", chinese=True)
    check = verify(book, folder / "11-observed.xlsx", folder / "12-comparison")
    require(check["status"] == "verified" and not check["mismatches"], "Address pass was not preserved")
    print(json.dumps(summary(result)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="new output directory for the fixed tutorial")
    run(parser.parse_args().folder)
