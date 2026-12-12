"""Bounded, read-only SpreadsheetML intake. Only literal values from one rectangle."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import io
import json
import posixpath
import re
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

from .source import CSV_LIMIT, MAX_ROWS, SourceError, simulation_marker, table_snapshot

XLSX_LIMIT = CSV_LIMIT
MAX_PARTS = 512
MAX_UNPACKED = 48 * 1024 * 1024
MAX_PART = 16 * 1024 * 1024
MAX_SHEETS = 64
MAX_CELLS = 250_000
XML = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PACKAGE = "{http://schemas.openxmlformats.org/package/2006/relationships}"
TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
ADDRESS = re.compile(r"\$?([A-Za-z]{1,3})\$?([1-9][0-9]{0,6})")


def require(condition, code, where, message):
    if not condition:
        raise SourceError("XLSX_" + code, where, message)


def letter(number):
    result = ""
    while number:
        number, digit = divmod(number - 1, 26)
        result = chr(65 + digit) + result
    return result


def address(value, where):
    match = ADDRESS.fullmatch(value)
    require(match, "ADDRESS", where, "需要 A1 格式的有效单元格坐标。")
    column = 0
    for symbol in match[1].upper():
        column = column * 26 + ord(symbol) - 64
    row = int(match[2])
    require(column <= 16384 and row <= 1048576, "ADDRESS", where, "超出工作表坐标范围。")
    return column, row


@dataclass(frozen=True)
class Rectangle:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def name(self):
        return f"{letter(self.left)}{self.top}:{letter(self.right)}{self.bottom}"

    def contains(self, col, row):
        return self.left <= col <= self.right and self.top <= row <= self.bottom

    def intersects(self, other):
        return (self.left <= other.right and other.left <= self.right
                and self.top <= other.bottom and other.top <= self.bottom)


def rectangle(value, where, *, selection=False):
    require(isinstance(value, str), "RANGE", where, "请明确选择一个矩形区域。")
    pieces = value.strip().split(":")
    require(len(pieces) == 2 or (not selection and len(pieces) == 1),
            "RANGE", where, "请选择一个连续区域，如 C4:F12。")
    left, top = address(pieces[0], where)
    right, bottom = address(pieces[-1], where)
    require(left <= right and top <= bottom, "RANGE", where, "起点须在区域左上角。")
    if selection:
        width, height = right - left + 1, bottom - top + 1
        require(width >= 2 and height >= 2, "RANGE", where, "选区须含表头、至少一行数据和两列。")
        require(width <= 128 and height <= MAX_ROWS + 1 and width * height <= MAX_CELLS,
                "LIMIT", where, "选区超出 128 列、100000 条记录或 250000 个单元格。")
    return Rectangle(left, top, right, bottom)


class BoundedXML(ET.TreeBuilder):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.count = self.depth = 0

    def doctype(self, name, pubid, system):
        raise SourceError("XLSX_XML", self.name, "工作簿 XML 禁止 DTD 与外部实体。")

    def start(self, tag, attrs):
        self.count += 1
        self.depth += 1
        require(self.count <= 800_000 and self.depth <= 64, "LIMIT", self.name, "XML 节点或深度超限。")
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def xml_part(book, name, tag):
    require(name in book.namelist(), "PART", name, "工作簿缺少必需的组件。")
    try:
        root = ET.fromstring(book.read(name), parser=ET.XMLParser(target=BoundedXML(name)))
    except (ET.ParseError, LookupError, UnicodeError) as exc:
        raise SourceError("XLSX_XML", name, "工作簿 XML 格式无效。") from exc
    require(root.tag == tag, "PART", name, "不支持的 OOXML 类型或命名空间。")
    return root


def relationships(book, name):
    root = xml_part(book, name, PACKAGE + "Relationships")
    result = {}
    for item in root:
        key = item.get("Id")
        kind = item.get("Type", "").rsplit("/", 1)[-1]
        target = item.get("Target", "")
        require(key and key not in result and target and kind, "RELATION", name, "引用缺失或重复。")
        require(item.get("TargetMode", "Internal") == "Internal" and not re.search(r"[:\\?#]", target)
                and not target.startswith("//") and kind != "externalLink",
                "EXTERNAL", name, "不支持外部链接或外部数据。")
        require("vba" not in kind.casefold() and "macro" not in kind.casefold(),
                "MACRO", name, "不支持宏工作簿。")
        result[key] = (kind, target)
    return result


def check_package(book):
    members = book.infolist()
    require(0 < len(members) <= MAX_PARTS, "LIMIT", "source", "工作簿组件数量异常或超过 512。")
    total = 0
    seen = set()
    for item in members:
        name = item.filename
        key = name.casefold()
        require(key not in seen and name == item.orig_filename and not name.startswith("/")
                and not re.search(r"[:\\]", name) and not set(name.rstrip("/").split("/")) & {"", ".", ".."},
                "PART", name, "文件包中有重复或非法组件名。")
        seen.add(key)
        total += item.file_size
        require(item.file_size <= MAX_PART and total <= MAX_UNPACKED, "LIMIT", name,
                "组件展开后超过 16 MiB 或工作簿展开后超过 48 MiB。")
        require(not item.flag_bits & 1 and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                "PACKAGE", name, "不支持加密或该压缩方式。")
        require(not re.search(r"vbaproject|macrosheets|activex|/embeddings/|\.bin$", key),
                "MACRO", name, "不支持宏、嵌入对象或二进制工作簿。")
        require(not key.startswith(("xl/externallinks/", "xl/querytables/", "xl/connections.")),
                "EXTERNAL", name, "不支持外部取数或连接。")
    require(book.testzip() is None, "PACKAGE", "source", "工作簿校验失败。")
    types = xml_part(book, "[Content_Types].xml", TYPES + "Types")
    workbook_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    for part in types:
        content = part.get("ContentType", "").lower()
        require("macro" not in content and "vba" not in content, "MACRO", "[Content_Types].xml",
                "不支持启用宏的文件类型。")
    require(any(p.get("PartName") == "/xl/workbook.xml" and p.get("ContentType") == workbook_type
                for p in types), "PACKAGE", "source", "需要常规 XLSX 工作簿。")
    refs = {}
    for item in members:
        if item.filename.endswith(".rels"):
            refs[item.filename] = relationships(book, item.filename)
    office = [target.lstrip("/") for kind,target in refs.get("_rels/.rels", {}).values()
              if kind == "officeDocument"]
    require(office == ["xl/workbook.xml"], "RELATION", "_rels/.rels", "工作簿主引用不明确。")
    targets = {}
    for key, (kind, target) in refs.get("xl/_rels/workbook.xml.rels", {}).items():
        path = posixpath.normpath(posixpath.join("xl", target)).lstrip("/")
        require(path.startswith("xl/") and path in book.namelist(), "RELATION", target, "工作簿引用无效。")
        targets[key] = (kind, path)
    return targets


def rich_text(node):
    chunks = []
    for part in node:
        if part.tag == XML + "t":
            chunks.append(part.text or "")
        elif part.tag == XML + "r":
            chunks.extend(text.text or "" for text in part.findall(XML + "t"))
    return "".join(chunks)


def ordinary_number_format(code):
    """Accept only visible numeric sections, with commas inside integer groups."""
    sections = code.split(";")
    if len(sections) > 4 or (len(sections) == 4 and sections[3].strip() != "@"):
        return False
    for index, section in enumerate(sections[:3]):
        section = re.sub(r"^\[(?:red|blue|black|green|yellow|cyan|magenta)\]", "",
                         section.strip(), flags=re.I)
        if section.casefold() == "general":
            continue
        if section.startswith("(") and section.endswith(")"):
            section = section[1:-1].strip()
        elif section.startswith("-"):
            section = section[1:].strip()
        elif index == 1:
            return False
        # A comma following the last numeric placeholder scales the display.
        # A missing section or a section of optional digits can hide the value.
        match = re.fullmatch(
            r"((?:[0#?]{1,3}(?:,[0#?]{3})+|[0#?]+)(?:\.[0#?]+)?)(?:[Ee][+-]?0+)?", section
        )
        if not match or "0" not in match[1]:
            return False
    return True


def read_styles(book, name):
    root = xml_part(book, name, XML + "styleSheet")
    custom = {}
    for fmt in root.findall(f"{XML}numFmts/{XML}numFmt"):
        number = int(fmt.get("numFmtId"))
        require(number not in custom, "STYLE", name, "数字格式编号重复。")
        custom[number] = fmt.get("formatCode", "")
    styles = []
    for xf in root.findall(f"{XML}cellXfs/{XML}xf"):
        number = int(xf.get("numFmtId", "0"))
        code = custom.get(number)
        if code is not None:
            safe = ordinary_number_format(code)
        else:
            safe = number in {0,1,2,3,4,11,12,13,37,38,39,40,48,49}
        styles.append(safe)
    return styles or [True]


def value_of(cell, strings, styles, location, default_style):
    require(cell.find(XML + "f") is None, "FORMULA", location, "选区含公式，拒绝使用缓存结果。")
    kind = cell.get("t", "n")
    require(kind != "e", "ERROR", location, "选区含 Excel 错误值。")
    require(kind != "d", "DATE", location, "日期需要先明确转换为科学数值。")
    raw_style = cell.get("s", default_style)
    require(raw_style.isascii() and raw_style.isdecimal() and len(raw_style) <= 8,
            "STYLE", location, "单元格样式索引无效。")
    style = int(raw_style)
    require(0 <= style < len(styles) and styles[style], "STYLE", location,
            "请核对日期、百分比、隐藏或缩放数值等不支持的单元格格式。")
    require(len(cell.findall(XML+"v")) <= 1 and len(cell.findall(XML+"is")) <= 1,
            "TYPE", location, "单元格包含多个值。")
    if kind == "inlineStr":
        require(cell.find(XML+"v") is None, "TYPE", location, "内联文本含多种值。")
        node = cell.find(XML+"is")
        return rich_text(node) if node is not None else ""
    require(cell.find(XML+"is") is None, "TYPE", location, "单元格类型与存储值不一致。")
    value = cell.findtext(XML+"v", default="")
    if kind == "s":
        require(value.isascii() and value.isdecimal() and len(value) <= 8 and int(value) < len(strings),
                "STRING", location, "共享字符串索引无效。")
        return strings[int(value)]
    require(kind == "n", "TYPE", location, "仅支持数值及普通文本单元格。")
    return value


def worksheet(book, name, title, area, strings, styles):
    root = xml_part(book, name, XML + "worksheet")
    rows = root.find(XML+"sheetData")
    require(rows is not None, "SHEET", title, "缺少工作表数据。")
    values, column_styles = {}, {}
    if area:
        for merge in root.findall(f"{XML}mergeCells/{XML}mergeCell"):
            ref = merge.get("ref", "")
            require(not area.intersects(rectangle(ref, title)), "MERGED", f"{title}!{ref}", "选区与合并单元格相交。")
        for col in root.findall(f"{XML}cols/{XML}col"):
            first, last = int(col.get("min")), int(col.get("max"))
            require(1 <= first <= last <= 16384, "ADDRESS", title, "列范围无效。")
            if first <= area.right and last >= area.left:
                require(col.get("hidden","0") in ("0","false") and float(col.get("width","1")) > 0,
                        "HIDDEN_COLUMN", f"{title}!{letter(max(first,area.left))}{area.top}", "选区含隐藏列。")
                for index in range(max(first,area.left), min(last,area.right)+1):
                    column_styles[index] = col.get("style", "0")
        defaults = root.find(XML+"sheetFormatPr")
        require(defaults is None or defaults.get("zeroHeight") not in ("1","true"),
                "HIDDEN_ROW", title, "工作表默认隐藏行，请另用可见数据。")
    left, top, right, bottom = 16385, 1048577, 0, 0
    count = text_size = previous_row = 0
    for row in rows.findall(XML+"row"):
        line = int(row.get("r", "0"))
        require(previous_row < line <= 1048576, "ROW", title, "行号缺失、重复或顺序错误。")
        previous_row = line
        if area and area.top <= line <= area.bottom:
            require(row.get("hidden","0") in ("0","false") and float(row.get("ht","1")) > 0,
                    "HIDDEN_ROW", f"{title}!{letter(area.left)}{line}", "选区含隐藏行。")
        previous_col = 0
        for cell in row.findall(XML+"c"):
            count += 1
            ref = cell.get("r", "")
            where = f"{title}!{ref}"
            require(count <= MAX_CELLS, "LIMIT", title, "单张表超过 250000 个已存单元格。")
            col, physical = address(ref, where)
            require(line == physical and col > previous_col, "ADDRESS", where, "单元格行列冲突、重复或顺序错误。")
            previous_col = col
            left, top, right, bottom = min(left,col), min(top,line), max(right,col), max(bottom,line)
            if not area:
                continue
            formula = cell.find(XML+"f")
            if formula is not None and formula.get("ref"):
                require(not area.intersects(rectangle(formula.get("ref"), where)),
                        "FORMULA", where, "选区与公式结果区域相交。")
            if area.contains(col,line):
                text = value_of(cell, strings, styles, where, row.get("s", column_styles.get(col,"0")))
                text_size += len(text)
                require(text_size <= MAX_PART, "LIMIT", where, "选区文本过长。")
                values[col,line] = text
    bounds = Rectangle(left,top,right,bottom) if right else None
    # Markers may span formatting runs in a single cell, including above the
    # selected rectangle. Never join text from different cells.
    marked = any(simulation_marker(rich_text(node)) for node in root.iter(XML + "is"))
    return bounds, values, marked


def build_table(path, raw, metadata, area, values):
    sheet = metadata["sheet"]
    letters = [letter(col) for col in range(area.left, area.right+1)]
    def row_values(line):
        return [values.get((col,line),"") for col in range(area.left, area.right+1)]

    headers = row_values(area.top)
    seen = {}
    for col, header in zip(letters, headers, strict=True):
        where = f"{sheet}!{col}{area.top}"
        key = header.strip()
        require(key and "\r" not in header and "\n" not in header, "HEADER", where, "表头需要非空的单行文字。")
        require(key not in seen, "HEADER", where, f"表头「{key}」与 {seen.get(key)} 重名。")
        seen[key] = where
    records = [(line, row_values(line)) for line in range(area.top+1,area.bottom+1)]
    snapshot = table_snapshot(path, raw, headers, records)
    for column, col in zip(snapshot.source["columns"], letters, strict=True):
        column.update(excel_column=col, header_cell=f"{col}{area.top}")
    layout = [sheet, area.name, headers, records]
    key = sha256(json.dumps(layout,ensure_ascii=False,separators=(",",":")).encode("utf8")).hexdigest()
    snapshot.source.update(metadata, cell_range=area.name, range_sha256=key, header_row=area.top,
                           column_letters=letters)
    return snapshot


def read_workbook(book, path, raw, sheet, cell_range):
    targets = check_package(book)
    workbook = xml_part(book, "xl/workbook.xml", XML+"workbook")
    nodes = workbook.findall(f"{XML}sheets/{XML}sheet")
    require(1 <= len(nodes) <= MAX_SHEETS, "LIMIT", "workbook", "需包含 1 到 64 张工作表。")
    names, paths, sheets = set(), set(), []
    strings, styles = [], [True]
    for kind, target in targets.values():
        if kind == "sharedStrings":
            root = xml_part(book, target, XML+"sst")
            strings = [rich_text(si) for si in root.findall(XML+"si")]
        if kind == "styles" and sheet is not None:
            styles = read_styles(book, target)
    simulated = any(simulation_marker(text) for text in strings)
    selected = None
    for node in nodes:
        title = node.get("name", "")
        require(title.strip() and title.casefold() not in names, "SHEET", title, "工作表名称为空或重名。")
        names.add(title.casefold())
        kind, name = targets.get(node.get(REL+"id"), (None, None))
        require(kind == "worksheet" and name not in paths, "SHEET", title, "工作表引用缺失、重复或类型不支持。")
        paths.add(name)
        hidden = node.get("state","visible") != "visible"
        area = None
        if title == sheet:
            require(not hidden, "HIDDEN_SHEET", title, "不能选择隐藏工作表。")
            area = rectangle(cell_range, f"{title}!{cell_range}", selection=True)
        bounds, values, marked = worksheet(book, name, title, area, strings, styles)
        simulated = simulated or marked or simulation_marker(title)
        sheets.append(dict(name=title, range=bounds.name if bounds else None, hidden=hidden))
        if area:
            require(bounds and bounds.contains(area.left, area.top) and bounds.contains(area.right, area.bottom),
                    "RANGE", f"{sheet}!{area.name}", "选区超出已存单元格范围。")
            selected = area, values
    metadata = dict(format="xlsx", sheets=sheets, sheet=sheet, encoding="OOXML")
    if simulated:
        metadata["simulated"] = True
    if sheet is None:
        snapshot = table_snapshot(path, raw, [], [])
        snapshot.source.update(metadata, cell_range=None, range_sha256=None, header_row=None, column_letters=[])
        return snapshot
    require(selected, "SHEET", "sheet", "请选择工作簿中存在的工作表名称。")
    return build_table(path, raw, metadata, *selected)


def inspect_xlsx(path, sheet=None, cell_range=None):
    """Read a workbook summary, or one explicitly selected, visible, rectangular area."""
    require((sheet is None) == (cell_range is None), "RANGE", "sheet/cell_range", "表名与区域须同时提供。")
    path = Path(path)
    require(path.suffix.lower() == ".xlsx", "FORMAT", "source", "需要 XLSX 工作簿。")
    with path.open("rb") as stream:
        raw = stream.read(XLSX_LIMIT + 1)
    require(len(raw) <= XLSX_LIMIT, "LIMIT", "source", "工作簿超过 16 MiB。")
    require(raw.startswith(b"PK\x03\x04"), "PACKAGE", "source", "需要合法的 XLSX 文件包。")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as book:
            return read_workbook(book, path, raw, sheet, cell_range)
    except SourceError:
        raise
    except (zipfile.BadZipFile, KeyError, OSError, RuntimeError, ValueError, TypeError, OverflowError,
            EOFError, zlib.error) as exc:
        raise SourceError("XLSX_PACKAGE", "source", "无效或不受支持的 XLSX 文件包。") from exc


class sheet_reader:
    """CSV-compatible iteration over an explicit range after its header has been consumed."""

    def __init__(self, snapshot):
        self.line_num = snapshot.source["header_row"]
        self._rows = iter(snapshot.records)

    def __iter__(self):
        return self

    def __next__(self):
        line, cells = next(self._rows)
        self.line_num = line
        return cells
