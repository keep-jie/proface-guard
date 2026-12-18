"""One explicit editable column. No macro support, formula evaluation or linked workbooks."""
from io import BytesIO
from pathlib import Path
import re
from zipfile import ZipFile, BadZipFile

from defusedxml import ElementTree
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from .files import output
from .address import require
from .plan import Row, COLUMNS

MAX_BYTES = 16 * 1024 * 1024
HEADERS = ("画面", "部件", "字段", "驱动", "位宽", "旧值", "新值", "备注")


def _xlsx(raw):
    require(len(raw) <= MAX_BYTES, "XLSX exceeds 16 MiB")
    try:
        with ZipFile(BytesIO(raw)) as z:
            members = z.infolist()
            names = [i.filename.lower() for i in members]
            require(0 < len(names) <= 150 and len(names) == len(set(names)),
                    "Invalid or duplicate workbook entries")
            require(sum(i.file_size for i in members) <= 48 * 1024 * 1024,
                    "Workbook expands above 48 MiB")
            for info, name in zip(members, names):
                require(not (info.flag_bits & 1) and ".." not in name and not name.startswith("/"),
                        "Encrypted or malformed XLSX")
                require(name.endswith((".xml", ".rels")) and
                        not name.startswith(("xl/externallinks", "xl/embeddings", "xl/activex")),
                        "Use a plain XLSX workbook without links or embedded files")
                if name.endswith(".rels"):
                    root = ElementTree.fromstring(z.read(info))
                    require(all(x.get("TargetMode", "").casefold() != "external" for x in root),
                            "External links are not allowed")
                if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                    for _, element in ElementTree.iterparse(z.open(info), events=("end",)):
                        tag = element.tag.rsplit("}", 1)[-1]
                        require(tag not in ("f", "mergeCell"), "禁止公式或合并单元格 / use literal values")
                        if tag in ("row", "col"):
                            require(element.get("hidden", "0") not in ("true", "1"),
                                    "Unhide all columns and rows first")
                        if tag == "c":
                            ref = re.fullmatch(r"([A-H])([1-9][0-9]{0,4})", element.get("r", ""))
                            require(ref and int(ref[2]) <= 50001, "Data outside A1:H50001")
                        element.clear()
    except BadZipFile as exc:
        raise ValueError("Invalid Excel archive. Export an unencrypted .xlsx file.") from exc


def read_book(path):
    path = Path(path)
    require(path.suffix.lower() == ".xlsx" and path.stat().st_size <= MAX_BYTES,
            "Expected a plain .xlsx file up to 16 MiB")
    raw = path.read_bytes()
    _xlsx(raw)
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        require(book.sheetnames in (["Changes"], ["Changes", "Source"]),
                "Expected Changes and optional Source sheets only")
        require(all(ws.sheet_state == "visible" for ws in book), "Unhide all sheets first")
        sheet = book["Changes"]
        sheet.reset_dimensions()
        records = sheet.iter_rows(max_col=len(COLUMNS))
        header = tuple(cell.value for cell in next(records, []))
        require(header in (COLUMNS, HEADERS), "Header mismatch: " + ", ".join(COLUMNS))
        rows = []
        for n, cells in enumerate(records, 2):
            values = [cell.value if cell.value is not None else "" for cell in cells]
            if all(v == "" for v in values):
                continue
            require(all(c.data_type not in ("f", "e") for c in cells),
                    f"Row {n}: use literal values only")
            require(n == len(rows)+2, f"Remove blank rows before row {n}")
            width = values[4]
            require(isinstance(width, (int, str)) and str(width) in ("0", "1", "16", "32"),
                    f"Row {n}: width must be 0/1/16/32")
            values[4] = int(width)
            require(all(isinstance(value, str) for i, value in enumerate(values) if i != 4),
                    f"Row {n}: text cells required. Do not lose leading zeroes.")
            rows.append(Row(*values))
        origin = ""
        if "Source" in book:
            meta = book["Source"]
            meta.reset_dimensions()
            records = list(meta.iter_rows(max_col=8, values_only=True))
            require(len(records) == 1 and records[0][0] == "project_sha256" and
                    not any(records[0][2:]), "Malformed Source sheet")
            origin = records[0][1] or ""
            require(isinstance(origin, str) and (not origin or re.fullmatch("[0-9a-f]{64}", origin)),
                    "Invalid source hash")
        require(rows, "No changes table rows")
        return rows, origin
    finally:
        book.close()


def write_book(path, rows, source="", chinese=False):
    require(Path(path).suffix.lower() == ".xlsx", "Expected .xlsx output")
    require(not source or re.fullmatch("[0-9a-f]{64}", source), "Invalid source hash")
    require(0 < len(rows) <= 50000, "No supported fields, or over 50000 rows")
    book = Workbook()
    book.properties.creator = "Proface Guard"
    sheet = book.active
    sheet.title = "Changes"
    sheet.freeze_panes = "C2"
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.sheet_properties.tabColor = "0D9488"
    sheet.row_dimensions[1].height = 26
    sheet.append(HEADERS if chinese else COLUMNS)
    for index, size in enumerate([14, 20, 26, 19, 12, 35, 35, 40], 1):
        sheet.column_dimensions[get_column_letter(index)].width = size
        c = sheet.cell(1, index)
        c.fill = PatternFill("solid", fgColor="087D72" if index == 7 else "15324B")
        c.font = Font(name="Calibri", bold=True, size=12, color="FFFFFF")
        c.alignment = Alignment(vertical="center")
    emphasis = PatternFill("solid", fgColor="D2F4EA")
    normal = PatternFill("solid", fgColor="F1F6FB")
    strong = Font(name="Calibri", bold=True, color="075D50")
    for r, row in enumerate(rows, 2):
        for j, key in enumerate(COLUMNS, 1):
            value = getattr(row, key)
            require(not isinstance(value, str) or len(value) <= 2048, "Cell text too long")
            cell = sheet.cell(r, j, value=value)
            if j != 5:
                cell.data_type = "s"  # Includes text beginning with "=" from an imported project.
                cell.number_format = "@"
            if j == 7:
                cell.fill, cell.font = emphasis, strong
            elif r % 2 == 0:
                cell.fill = normal
    table = Table(displayName="OfflineMap", ref=f"A1:H{len(rows) + 1}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    sheet.add_table(table)
    meta = book.create_sheet("Source")
    meta.append(["project_sha256", source])
    meta.column_dimensions["A"].width = 26
    meta.column_dimensions["B"].width = 78
    stream = BytesIO()
    book.save(stream)
    book.close()
    raw = stream.getvalue()
    _xlsx(raw)
    output(path, raw)
