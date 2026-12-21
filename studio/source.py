"""Read one UTF-8 CSV snapshot, preserving source tokens and physical row numbers."""
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import re
import unicodedata

from .choices import table_facts

# The limits, reserved value and decimal round-trip check follow Alpha planner.py.
CSV_LIMIT = 16 * 1024 * 1024
MAX_ROWS = 100_000
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
MISSING_VALUE = -1.23456789e-300
UNIT_ALIASES = {"无量纲": "1", "dimensionless": "1", "℃": "°C", "degC": "°C"}
# M alone is ambiguous. Only explicit prefixed concentration notation is
# recognized here. These are spelling comparisons, never conversion factors.
MOLAR = {"mM": "mmol/L", "μM": "μmol/L", "µM": "μmol/L", "uM": "μmol/L",
         "nM": "nmol/L", "pM": "pmol/L"}
# One-to-one width folding keeps offsets, superscripts and original tokens intact.
WIDTH = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
WIDTH[0x3000] = ord(" ")
MOLAR_TOKEN = r"[mμµunp](?:M|mol\s*/\s*[Ll])"
MOLAR_END = re.compile(rf"(?<=\s)({MOLAR_TOKEN})$")
MOLAR_HINT = re.compile(
    rf"(?<![A-Za-z0-9])(?:{MOLAR_TOKEN}|[mμµunp]Μ|[毫微纳皮]?摩尔\s*/\s*升|[毫微纳皮]摩尔(?=\s|$))(?![A-Za-z0-9])"
)
UNIT_LABEL = re.compile(r"(?:单位|units?)\s*:\s*", re.IGNORECASE)
UNKNOWN_UNITS = {
    "",
    "?",
    "未知",
    "不详",
    "待定",
    "待确认",
    "未确认",
    "待核实",
    "待补充",
    "unknown",
    "n/a",
    "none",
    "null",
    "-",
    "nan",
    "tbd",
    "pending",
}
# A conservative vocabulary for automatic recognition. Other units need explicit confirmation.
UNIT_FACTOR = re.compile(
    r"(?:[fpnuµμmcdhkMGT]?(?:mol|Hz|Pa|Wb|eV|ohm|[sgmAVKJWLlNCFTSHΩ])"
    r"|min|h|d|bar|atm|rad|rpm|count|counts|Å|°[CF]?|%)"
    r"(?:\^?[+−-]?[0-9]+|[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?"
)
BRACKETS = {"(": ")", "（": "）", "[": "]"}

# Fingerprint parsed cells rather than paths, quoting, a BOM or line endings.
# The offline runtime must also recognize copies without the examples directory.
SIMULATED_TABLES = {
    "2775291fbe68fdaedc6414281a11d9ee94b387692c35f8dbb2e49f235e0f5520",
    "bd25e4dd138b14e050c447351c8654229c19246e081c60f81dfed8546801551d",
    "fae950bc4bb8643f8b358bd5ab55cd6670f4faa6e399da51e7b1423cc74fef73",
    "7df280b4317770f30036bf51bf58cdbfb2232f0a05c80ba539f8a390be9e9f3c",
    "df4aa506bf80a576273ad2cd052539f89a23002ea6b63c6e0bedaee3c0436220",
    "2368d6895ac815703f1e51ded8404147e7aebc4a841ff75d242c4fcdbf4c1abe",
    "c69935f10f8c4fbf85fab03409f1e07d7c421762aa2d50d2d96ed8559560a303",
    "afd01abeb984e1d47e9bcd27e1ccd34c518641b21a7a9579d1fb774289ff2b3b",
    "5dcc0668ac20fab3d483ebb17b4c493572b2aa4dcd0a412afac883a23663c1a3",
    "6c2846f8525342d7b5bebef22e4a8236de057d93da57dda489c6869c446411ea",
    "a93ac5c26584b9a184ef60da6f7fdb39e9842e74b0823c8b8f7837a7016cd255",
    "99fd8d4661eedf3abc10eacca751b0b08425b310d0e254d210607d37a6a4a488",
    "4224ef063d8681b26e35735122937263d37bff5af12401bdc29c728cb44fbc57",
    "69b559b261cde73adbcf51b20b9f8293a111189decb7c3ae8910c064fc258548",
}
SIMULATION_MARKER = re.compile(
    r"(?<![a-z0-9])simulated(?![a-z0-9])|(?<!非)(?<!不是)模拟(?:实验|测试|测量)?数据",
    re.ASCII | re.I,
)


def simulation_marker(value):
    return bool(SIMULATION_MARKER.search(unicodedata.normalize("NFKC", value)))


def simulated_table(name, headers, records):
    if name.upper().startswith("SIMULATED") or simulation_marker(name):
        return True
    if any(simulation_marker(header) for header in headers):
        return True
    if any(simulation_marker(cell) for _, values in records for cell in values):
        return True
    if len(records) <= 100:
        table = [headers, *(values for _, values in records)]
        text = json.dumps(table, ensure_ascii=False, separators=(",", ":"))
        return sha256(text.encode("utf8")).hexdigest() in SIMULATED_TABLES
    return False


def issue(code, location, reason):
    return {"code": code, "location": location, "reason": reason}


class SourceError(ValueError):
    def __init__(self, code, location, reason):
        super().__init__(reason)
        self.diagnostic = issue(code, location, reason)


@dataclass
class Snapshot:
    source: dict
    records: list[tuple[int, list[str]]]


def recognized_unit(text):
    text = text.translate(WIDTH)
    if text in UNIT_ALIASES or text in MOLAR or text in {"a.u.", "a. u.", "AU"}:
        return True
    # Parentheses here delimit a denominator inside the unit, e.g. W/(m·K).
    expression = re.sub(r"/\s*\(([^()]+)\)$", r"/\1", text)
    factors = re.split(r"\s*[/·*⋅]\s*|\s+", expression)
    return all(factor == "1" or UNIT_FACTOR.fullmatch(factor) for factor in factors)


def unit_key(text):
    if not text:
        return None
    text = text.translate(WIDTH)
    unit = UNIT_ALIASES.get(text, MOLAR.get(text, text))
    if recognized_unit(unit):
        unit = re.sub(r"(?<![A-Za-z])[µu](?=mol|Hz|Pa|Wb|eV|ohm|[sgmAVKJWLlNCFTSHΩ])", "μ", unit)
        if unit in ("mmol/l", "μmol/l", "nmol/l", "pmol/l"):
            unit = unit[:-1] + "L"
    return unit


def possible_unit(text):
    """Keep short unresolved unit-like terms separate from ordinary sample annotations."""
    text = text.translate(WIDTH)
    if MOLAR_HINT.search(text):
        return True
    return (
        bool(re.fullmatch(r"(?:M|[A-Za-zµμΩ°%]{2,10})(?:/[A-Za-zµμΩ]{1,8})?", text))
        and text.casefold() not in UNKNOWN_UNITS | {"sample", "batch", "lot", "run", "dry", "wet"}
    )


def unit_suffixes(original):
    """Collect outer annotations without splitting a bracketed compound unit."""
    text = original.translate(WIDTH)
    groups = []
    stack = []
    slash = None
    for index, char in enumerate(text):
        if char in BRACKETS:
            if not stack:
                start = index
            stack.append(BRACKETS[char])
        elif char in BRACKETS.values():
            if not stack or stack.pop() != char:
                return []
            if not stack:
                raw = original[start + 1 : index].strip()
                label = UNIT_LABEL.match(raw.translate(WIDTH))
                groups.append((start, index + 1, raw[label.end():] if label else raw))
        elif not stack and char == "/" and slash is None:
            slash = index
    if stack:
        return []
    # Only a bounded concentration vocabulary is unambiguous as a bare
    # whitespace suffix. Never split a sample identifier such as "LotM12".
    suffixes = []
    cursor = 0
    for start, end, _ in [*groups, (len(text), len(text), "")]:
        chunk = text[cursor:start].rstrip()
        label = UNIT_LABEL.search(chunk)
        if label:
            pos = cursor + label.end()
            suffixes.append((cursor + label.start(), start, original[pos:start].strip()))
        elif match := MOLAR_END.search(chunk):
            prefix = chunk[:match.start(1)].rstrip()
            if not prefix.endswith(("/", "批号", "编号", "样品编号")):
                pos = cursor + match.start(1)
                stop = cursor + match.end(1)
                suffixes.append((pos, stop, original[pos:stop]))
        cursor = end
    if slash is not None and not any(start <= slash < end for start, end, _ in suffixes):
        # In "k / W/(m·K) [dry]" the parenthesized denominator belongs to
        # the unit. Only a subsequent independent annotation ends that unit.
        stop = len(text)
        for start, _, _ in sorted(groups + suffixes):
            if start > slash and not text[slash + 1 : start].rstrip().endswith("/"):
                stop = start
                break
        candidate = original[slash + 1 : stop].strip()
        if recognized_unit(candidate) or possible_unit(candidate):
            before = [group for group in groups if group[0] < slash]
            after = [group for group in groups if group[0] >= stop]
            groups = before + [(slash, stop, candidate)] + after
    return sorted(groups + suffixes)


def annotation_hints(text, groups, spans):
    """A named sample beside a known unit is not a second unit declaration."""
    molar = any(unit_key(unit) in MOLAR.values() for _, _, unit in spans)
    hints = []
    for start, end, value in groups:
        if recognized_unit(value):
            continue
        annotation = text[start:end].translate(WIDTH).lstrip("([/ ")
        token = value.translate(WIDTH)
        if (UNIT_LABEL.match(annotation) or MOLAR_HINT.search(token)
                or re.fullmatch(r"[fpnuμµmcdhkMGT](?:M|Μ)|[A-Za-zμµ]*mol\s*/\s*[Ll]", token)
                or (token == "M" and molar)
                or (not spans and possible_unit(value))):
            hints.append(value)
    return hints


def describe(header, number):
    text = header.strip()
    groups = unit_suffixes(text)
    # Unrecognized qualifiers remain in the original quantity. A bracketed
    # unit-like token is a reason to ask, not a license to relabel its values.
    spans = [(start, end, value) for start, end, value in groups if recognized_unit(value)]
    hints = annotation_hints(text, groups, spans)
    # Keep unparsed concentration markers visible, even next to a known unit.
    # A Greek capital Mu or a Chinese amount name is not a conversion rule.
    cursor = 0
    for start, end, _ in [*groups, (len(text), len(text), "")]:
        outside = text[cursor:start]
        for match in MOLAR_HINT.finditer(outside.translate(WIDTH)):
            hints.append(outside[match.start():match.end()])
        cursor = end
    column = dict(column=number, header=header, quantity=text, unit=None, unit_hints=hints, unit_key=None)
    if not spans:
        return column
    units = [value for _, _, value in spans]
    column["header_units"] = units
    if len({unit_key(value) for value in units}) > 1:
        column["unit_conflict"] = units
        return column
    # All recognized units agree. Remove only their spans and preserve
    # qualifiers before, between and after them as part of the quantity.
    parts = []
    cursor = 0
    for start, end, _ in spans:
        parts.append(text[cursor:start].strip())
        cursor = end
    parts.append(text[cursor:].strip())
    quantity = " ".join(part for part in parts if part)
    if quantity:
        column.update(quantity=quantity, unit=units[0], unit_key=unit_key(units[0]))
    return column


def segment_candidates(records, column):
    """Suggest complete runs of two or three distinct, nonempty stage values."""
    runs = []
    for line, cells in records:
        value = cells[column].strip()
        if not value:
            return []
        if runs and runs[-1]["label"] == value:
            runs[-1]["end"] = line
            continue
        if len(runs) == 3 or any(run["label"] == value for run in runs):
            return []
        runs.append(dict(start=line, end=line, label=value))
    if len(runs) < 2 or any(run["start"] == run["end"] for run in runs):
        return []
    return runs


def table_snapshot(path, raw, headers, records):
    """Build identical table metadata from physically numbered CSV or sheet records."""
    columns = [describe(h, i) for i, h in enumerate(headers, 1)]
    for index, column in enumerate(columns):
        column["segment_candidates"] = segment_candidates(records, index)
    source = dict(
        name=path.name,
        simulated=simulated_table(path.name, headers, records),
        source_ref=str(path.resolve()),
        sha256=sha256(raw).hexdigest(),
        encoding="UTF-8",
        headers=headers,
        row_count=len(records),
        columns=columns,
        selection_facts=table_facts(columns,records),
        numeric_columns=[i+1 for i in range(len(headers)) if records and all(
            NUMBER.fullmatch(cells[i].strip()) for _, cells in records
        )],
        record_lines=[line for line, _ in records],
        preview=[row for _, row in records[:3]],
        preview_rows=[line for line, _ in records[:3]],
        row_range=[records[0][0], records[-1][0]] if records else [],
    )
    snapshot=Snapshot(source,records)
    from .structure_advice import structure_facts
    facts=structure_facts(snapshot)
    if facts:
        source["structure_facts"]=facts
    from .width_advice import facts as width_facts
    widths=width_facts(snapshot)
    if widths:
        source["width_facts"]=widths
    return snapshot


def is_managed_csv(path):
    return (path.parent.parent.name.casefold()=="prepared"
            and re.fullmatch(r"values_[0-9a-f]{16}",path.parent.name,re.I) is not None)


def inspect_csv(source_ref):
    path = Path(source_ref)
    if path.suffix.casefold() != ".csv":
        raise SourceError("CSV_FORMAT", "source", "请选择 UTF-8 CSV 或 XLSX 文件。")
    with path.open("rb") as stream:
        raw = stream.read(CSV_LIMIT + 1)
    if len(raw) > CSV_LIMIT:
        raise SourceError("CSV_LIMIT", "source", "单份 CSV 上限为 16 MiB。")
    if is_managed_csv(path):
        from .import_table import verify_managed
        verify_managed(path,raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SourceError("ENCODING", f"byte[{exc.start}]", "CSV 需使用 UTF-8 编码。") from exc
    if "\0" in text:
        raise SourceError("CSV_FORMAT", "source", "CSV 含空字符。")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    records = []
    try:
        headers = next(reader, [])
        if not 1 <= len(headers) <= 128:
            raise SourceError("CSV_HEADER", "row[1]", "首行需要 1–128 个表头。")
        seen = {}
        for column, header in enumerate(headers, 1):
            key = header.strip()
            location = f"row[1].column[{column}]"
            if not key or "\n" in header or "\r" in header:
                raise SourceError("CSV_HEADER", location, "表头需要非空单行文字。")
            if key in seen:
                raise SourceError(
                    "DUPLICATE_HEADER", location, f"第 1 行第 {seen[key]} 和 {column} 列表头「{key}」重名。"
                )
            seen[key] = column
        previous_end = reader.line_num
        for row in reader:
            line = previous_end + 1
            previous_end = reader.line_num
            if len(row) != len(headers):
                raise SourceError("CSV_ROW", f"row[{line}]", f"需要 {len(headers)} 列，实际 {len(row)} 列。")
            if len(records) >= MAX_ROWS:
                raise SourceError("ROW_LIMIT", f"row[{line}]", "单份 CSV 最多 100000 条观测。")
            records.append((line, row))
    except csv.Error as exc:
        raise SourceError("CSV_FORMAT", f"row[{reader.line_num}]", f"CSV 格式错误，{exc}") from exc
    return table_snapshot(path, raw, headers, records)


def read_number(token, line, axis):
    location = f"row[{line}].column[{axis['column']}] {axis['header']}"
    text = token.strip()
    if not text:
        raise SourceError("MISSING_VALUE", location, "缺少观测值，需核对原表。")
    if not NUMBER.fullmatch(text):
        raise SourceError("NUMBER", location, f"需要有限十进制数，读到「{text[:64]}」。")
    try:
        value = float(text)
        exact = Decimal(text)
    except (InvalidOperation, OverflowError, ValueError) as exc:
        raise SourceError("NUMBER", location, "超出支持的数字范围。") from exc
    if not math.isfinite(value) or exact != Decimal(str(value)):
        raise SourceError("NUMBER_PRECISION", location, "双精度无法往返保留原始读数。")
    if value == MISSING_VALUE:
        raise SourceError("ORIGIN_MISSING_VALUE", location, "此数值是 Origin 保留的缺测标记。")
    return value


def selected_rows(snapshot, x, ys):
    """Read all bound columns on the same physical row, in selection order."""
    for line, cells in snapshot.records:
        x_text = cells[x["column"] - 1]
        row = dict(source_row=line, x_text=x_text, x=read_number(x_text, line, x))
        tokens = [cells[axis["column"] - 1] for axis in ys]
        values = [read_number(token, line, axis) for token, axis in zip(tokens, ys, strict=True)]
        if len(ys) == 1:
            row.update(y_text=tokens[0], y=values[0])
        else:
            row.update(ys_text=tokens, ys=values)
        yield row
