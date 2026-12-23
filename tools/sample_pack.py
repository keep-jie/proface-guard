"""Package only the built-in synthetic Excel tutorial. No user inputs."""
import argparse
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proface_guard import __version__
from proface_guard.address import require
from proface_guard.files import json_input, output
from proface_guard.workflow import demo

NAME = f"proface-guard-samples-v{__version__}.zip"
BOOKS = ("conflicts.xlsx", "changes.xlsx", "sample-readback.xlsx")
REPORTS = ("blocked", "preview", "comparison")
START = f"""Proface Guard v{__version__}  |  Offline tutorial  |  虚构点表示例

解压到新文件夹，先用浏览器打开 blocked/report.html。
第 2、3 行同时占用 D221，第 6 行的 X8 超出了 FX 八进制范围。
打开 preview/report.html 看修正后的 6 项修改和 1 项保留。
comparison/report.html 比较两份表。这里的回读值是模拟的，没有重开 PRX。

如需练习，复制 conflicts.xlsx，在 Changes 页把 G3 改成 [PLC1]D230，
G6 改成 [PLC2]X10。保留其余行。保存后用 guard_preview 生成新报告。
现有 HTML 为静态结果，编辑表格后不会自动更新。

Extract first. Open blocked/report.html in a browser.
Rows 2 and 3 both use D221. Row 6 contains X8, invalid in FX octal.
Open preview/report.html for the corrected six edits and one retained field.
comparison/report.html compares two spreadsheets. The observed data is synthetic.
No GP-Pro EX project has been opened or verified.

Try editing a copy of conflicts.xlsx. In Changes, set G3 to [PLC1]D230 and
G6 to [PLC2]X10. Save and run guard_preview to create a new report.
The supplied HTML files are static snapshots.

https://github.com/keep-jie/proface-guard
"""


def make_samples():
    data = BytesIO()
    with TemporaryDirectory() as directory, ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
        folder = Path(directory) / "tutorial"
        demo(folder, chinese=True)
        archive.writestr("START-HERE.txt", START.encode("utf-8-sig"))
        for name in BOOKS:
            archive.writestr(name, (folder / name).read_bytes())
        for sub in REPORTS:
            result = json_input(folder / sub / "report.json")
            require(result["native_verified"] is False and result["approval_scope"] == "spreadsheet_only",
                    "Expected a spreadsheet-only sample")
            for fmt in ("html", "json"):
                name = f"{sub}/report.{fmt}"
                archive.writestr(name, (folder / name).read_bytes())
    return data.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="destination directory for the new sample ZIP")
    path = parser.parse_args().out / NAME
    output(path, make_samples())
    print(path.name)
