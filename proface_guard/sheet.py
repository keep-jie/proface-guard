"""One explicit editable column. No macro support, formula evaluation or linked workbooks."""
from dataclasses import dataclass
from io import BytesIO
from itertools import islice
from pathlib import Path
import re
import sys
from zipfile import ZipFile, BadZipFile

from defusedxml import ElementTree
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from .files import output
from . import __version__
from .address import PROFILES, require
from .plan import Row, COLUMNS, digest

MAX_BYTES = 16 * 1024 * 1024
# Some spreadsheet applications store these empty ZIP directory records on Save.
XLSX_DIRS = {"_rels/", "docprops/", "xl/", "xl/_rels/", "xl/tables/", "xl/theme/",
             "xl/worksheets/", "xl/worksheets/_rels/", "xl/printersettings/"}
PRINT_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/printerSettings"
PRINT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.printerSettings"
HEADERS = ("画面", "部件", "字段", "驱动", "位宽", "旧值", "新值", "备注")
PART_HEADERS = ("画面", "部件", "属性", "部件类型", "索引", "旧值", "新值", "备注")
PART_COLUMNS = ("screen", "part", "property", "type", "index", "old", "new", "note")


def spreadsheet_info():
    import defusedxml
    import openpyxl
    return dict(version=__version__, python=sys.version.split()[0], excel=openpyxl.__version__,
                xml=defusedxml.__version__, profiles=list(PROFILES), offline=True)


def _print_settings(archive, parts, links):
    """Excel may persist opaque printer settings on save. Never read or extract the payload."""
    require(parts == links and len(parts) <= 2, "Unexpected printer settings relationship")
    if not parts:
        return
    types = ElementTree.fromstring(archive.read("[Content_Types].xml"))
    defaults = [t.get("ContentType") for t in types if t.get("Extension") == "bin"]
    for part in parts:
        declared = [t.get("ContentType") for t in types if t.get("PartName") == "/" + part]
        require((declared or defaults) == [PRINT_TYPE], "Unexpected printer settings type")


def _xlsx(raw, *, last_column="H"):
    require(len(raw) <= MAX_BYTES, "XLSX exceeds 16 MiB")
    try:
        with ZipFile(BytesIO(raw)) as z:
            members = z.infolist()
            names = [i.filename.lower() for i in members]
            require(0 < len(names) <= 150 and len(names) == len(set(names)),
                    "Invalid or duplicate workbook entries")
            require(sum(i.file_size for i in members) <= 48 * 1024 * 1024,
                    "Workbook expands above 48 MiB")
            print_parts, print_links = set(), set()
            for info, name in zip(members, names):
                require(not (info.flag_bits & 1) and ".." not in name and not name.startswith("/"),
                        "Encrypted or malformed XLSX")
                if info.is_dir():
                    require(info.file_size == 0 and name in XLSX_DIRS, "Unsupported workbook directory")
                    continue
                if re.fullmatch(r"xl/printerSettings/printerSettings[1-9][0-9]*\.bin", info.filename):
                    require(0 < info.file_size <= 1024 * 1024, "Unexpected printer settings size")
                    print_parts.add(info.filename)
                    continue
                require(name.endswith((".xml", ".rels")) and
                        not name.startswith(("xl/externallinks", "xl/embeddings", "xl/activex")),
                        "Use a plain XLSX workbook without links or embedded files")
                if name.endswith(".rels"):
                    root = ElementTree.fromstring(z.read(info))
                    require(all(x.get("TargetMode", "").casefold() != "external" for x in root),
                            "External links are not allowed")
                    for rel in root:
                        target = rel.get("Target", "")
                        if target.lower().endswith(".bin") or rel.get("Type") == PRINT_REL:
                            require(rel.get("Type") == PRINT_REL and
                                    re.fullmatch(r"xl/worksheets/_rels/sheet[12]\.xml\.rels", name) and
                                    re.fullmatch(r"(?:\.\.|/xl)/printerSettings/printerSettings[1-9][0-9]*\.bin",
                                                 target), "Unexpected binary relationship")
                            print_links.add("xl/printerSettings/" + target.rsplit("/", 1)[1])
                if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                    for _, element in ElementTree.iterparse(z.open(info), events=("end",)):
                        tag = element.tag.rsplit("}", 1)[-1]
                        require(tag not in ("f", "mergeCell"), "禁止公式或合并单元格，请复制后选择性粘贴为值 / use literal values")
                        if tag in ("row", "col"):
                            require(element.get("hidden", "0") not in ("true", "1"),
                                    "请取消筛选并显示所有行列 / Unhide all columns and rows first")
                        if tag == "c":
                            ref = re.fullmatch(r"([A-Z])([1-9][0-9]{0,4})", element.get("r", ""))
                            require(ref and ref[1] <= last_column and int(ref[2]) <= 50001,
                                    f"Data outside A1:{last_column}50001" +
                                    ("。普通点表用 guard_import_map，部件属性用 guard_part_edit"
                                     if last_column == "H" else ""))
                        element.clear()
            _print_settings(z, print_parts, print_links)
    except BadZipFile as exc:
        raise ValueError("Invalid Excel archive. Export an unencrypted .xlsx file.") from exc


@dataclass(frozen=True)
class Book:
    rows: list[Row]
    source: str
    integrity: str
    problem: str = ""


def _inventory_hash(rows, source):
    # Bind exact A-F values, including the original spelling and leading zeros.
    # Sorting entire tuples permits whole-row sorts. G and H are not part of the baseline.
    fields = sorted((r.screen, r.part, r.field, r.driver, r.width, r.old) for r in rows)
    return digest({"inventory_v1": fields, "project_sha256": source})


def _inventory(book, rows):
    # A v0.1.0 sheet had one metadata row. A table-only file may have none.
    if "Source" not in book:
        return Book(rows, "", "unknown")
    meta = book["Source"]
    meta.reset_dimensions()
    records = list(islice(meta.iter_rows(max_col=8, values_only=True), 5))
    require(len(records) in (1, 4) and records[0][0] == "project_sha256" and
            all(v is None for record in records for v in record[2:]), "Malformed Source sheet")
    origin = records[0][1]
    if origin is None:
        origin = ""
    require(isinstance(origin, str) and (not origin or re.fullmatch("[0-9a-f]{64}", origin)),
            "Invalid source hash")
    if len(records) == 1:
        return Book(rows, origin, "unknown")
    require([r[0] for r in records[1:]] ==
            ["inventory_version", "inventory_count", "inventory_sha256"],
            "Malformed Source inventory")
    version, count, checksum = (r[1] for r in records[1:])
    require(type(version) is int and version == 1, "Unsupported Source inventory version")
    require(type(count) is int and 1 <= count <= 50000, "Invalid Source inventory count")
    require(isinstance(checksum, str) and re.fullmatch("[0-9a-f]{64}", checksum),
            "Invalid Source inventory hash")
    if count != len(rows):
        return Book(rows, origin, "mismatch",
                    f"清单原有 {count} 行，现有 {len(rows)} 行。请恢复整表。"
                    f" / Inventory expected {count} rows, found {len(rows)}. Restore all rows.")
    if checksum != _inventory_hash(rows, origin):
        return Book(rows, origin, "mismatch",
                    "清单不符。请恢复 A–F 列和 Source 页，只填写 G 列。"
                    " / Inventory mismatch. Restore A-F and Source. Edit only G.")
    return Book(rows, origin, "matched")


def read_inventory(path, *, properties=False):
    """Read one snapshot, retaining a mismatch for structured preview diagnostics."""
    path = Path(path)
    require(path.suffix.lower() == ".xlsx" and path.stat().st_size <= MAX_BYTES,
            "Expected a plain .xlsx file up to 16 MiB")
    raw = path.read_bytes()
    _xlsx(raw)
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        if properties:
            require(book.sheetnames == ["Parts", "Source"], "请先导出部件属性表 / use guard_parts")
        else:
            require(book.sheetnames in (["Changes"], ["Changes", "Source"]),
                    "普通点表请配合导出清单使用 guard_import_map / Expected Changes and optional Source sheets only")
        require(all(ws.sheet_state == "visible" for ws in book), "Unhide all sheets first")
        sheet = book["Parts" if properties else "Changes"]
        sheet.reset_dimensions()
        records = sheet.iter_rows(max_col=len(COLUMNS))
        header = tuple(cell.value for cell in next(records, []))
        require(header in ((PART_COLUMNS, PART_HEADERS) if properties else (COLUMNS, HEADERS)),
                "Header mismatch. 普通点表请使用 guard_import_map / keep original headers")
        rows = []
        for n, cells in enumerate(records, 2):
            values = [cell.value if cell.value is not None else "" for cell in cells]
            if all(v == "" for v in values):
                continue
            require(all(c.data_type not in ("f", "e") for c in cells),
                    f"Row {n}: use literal values only")
            require(n == len(rows)+2, f"Remove blank rows before row {n}")
            width = values[4]
            if properties:
                require(type(width) is int and 0 <= width <= 1000000, f"Row {n}: invalid part index")
                if type(values[6]) is int:
                    values[6] = str(values[6])
            else:
                require(isinstance(width, (int, str)) and str(width) in ("0", "1", "16", "32"),
                        f"Row {n}: width must be 0/1/16/32")
            values[4] = int(width)
            require(all(isinstance(value, str) for i, value in enumerate(values) if i != 4),
                    f"Row {n}: text cells required. Do not lose leading zeroes.")
            rows.append(Row(*values))
        require(rows, "No changes table rows")
        return _inventory(book, rows)
    finally:
        book.close()


def read_book(path):
    """Keep the two-value API for existing scripts, fail closed on a damaged export."""
    book = read_inventory(path)
    require(not book.problem, book.problem)
    return book.rows, book.source


def write_example_map(path, chinese=False, *, detailed=False):
    """Independent, literal targets. Never copy expected values out of a draft."""
    book = Workbook()
    book.properties.creator = "Proface Guard"
    sheet = book.active
    sheet.title = "Mapping"
    sheet.freeze_panes = "A2"
    if detailed:
        sheet.append(["画面", "部件", "字段", "旧值", "新值"] if chinese else
                     ["screen", "part", "field", "old", "new"])
        sheet.append(["B1", "DD_0000", "word_address", "[PLC1]D100", "[PLC1]D220"])
        sheet.append(["B1", "SL_0001", "word_address", "[PLC1]D110", "[PLC1]D230"])
        sheet.append(["B1", "SL_0002", "label_1", "OK", "Ready"])
    else:
        sheet.append(["原地址", "新地址"] if chinese else ["old", "new"])
        sheet.append(["D100", "D220"])
        sheet.append(["D110", "D230"])
    for i in range(1, sheet.max_column + 1):
        color = "087D72" if i == sheet.max_column else "15324B"
        sheet.column_dimensions[get_column_letter(i)].width = 21 if detailed else 28
        sheet.cell(1, i).font = Font(bold=True, color="FFFFFF")
        sheet.cell(1, i).fill = PatternFill("solid", fgColor=color)
        for n in range(2, sheet.max_row + 1):
            sheet.cell(n, i).number_format = "@"
    stream = BytesIO()
    book.save(stream)
    book.close()
    raw = stream.getvalue()
    _xlsx(raw)
    output(path, raw)


def write_book(path, rows, source="", chinese=False, *, properties=False):
    require(Path(path).suffix.lower() == ".xlsx", "Expected .xlsx output")
    require(not source or re.fullmatch("[0-9a-f]{64}", source), "Invalid source hash")
    require(0 < len(rows) <= 50000, "No supported fields, or over 50000 rows")
    book = Workbook()
    book.properties.creator = "Proface Guard"
    sheet = book.active
    sheet.title = "Parts" if properties else "Changes"
    sheet.freeze_panes = "C2"
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.tabColor = "0D9488"
    sheet.row_dimensions[1].height = 26
    sheet.append((PART_HEADERS if chinese else PART_COLUMNS) if properties else
                 (HEADERS if chinese else COLUMNS))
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
    meta.append(["inventory_version", 1])
    meta.append(["inventory_count", len(rows)])
    meta.append(["inventory_sha256", _inventory_hash(rows, source)])
    meta.column_dimensions["A"].width = 26
    meta.column_dimensions["B"].width = 78
    stream = BytesIO()
    book.save(stream)
    book.close()
    raw = stream.getvalue()
    _xlsx(raw)
    output(path, raw)
