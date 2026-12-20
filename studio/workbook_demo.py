"""Portable, deterministic XLSX examples and literal tables using the standard library."""
import csv
import io
from pathlib import Path
import zipfile
from xml.sax.saxutils import escape

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
BOOK_NAME = "SIMULATED_studio.xlsx"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
SML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
CONTENT = "application/vnd.openxmlformats-officedocument.spreadsheetml."
TABLES = (
    ("升降温", "SIMULATED_half_width.csv", {0}),
    ("标准曲线", "SIMULATED_calibration.csv", {0, 1}),
    ("传感器", "SIMULATED_sensor_channels.csv", {0}),
)
STYLES = f"""<styleSheet xmlns="{SML}">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>
<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF08665E"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>"""


def _from_examples(tables):
    for sheet,file,words in tables:
        with (EXAMPLES/file).open(encoding="utf-8-sig", newline="") as f:
            yield sheet, list(csv.reader(f, strict=True)), words, "SIMULATED  ·  "+sheet+"  /  模拟数据"


def example_workbook():
    return _workbook(_from_examples(TABLES))


def job_workbook(*, optical=False):
    readings = "SIMULATED_job_fraction.csv" if optical else "SIMULATED_job_readings.csv"
    tables = (("读数",readings,{0,1,4,5}),
              ("配方","SIMULATED_job_recipes.csv",{0,1}))
    return _workbook(_from_examples(tables))


def _letter(index):
    result = ""
    while index:
        index, digit = divmod(index-1,26)
        result = chr(65+digit)+result
    return result


def _workbook(tables):
    ranges, texts, bodies, names, targets, types = {}, {}, {}, [], [], []
    total = 0

    def string_cell(address, value, style=0):
        nonlocal total
        total += 1
        index = texts.setdefault(value, len(texts))
        return f'<c r="{address}" t="s" s="{style}"><v>{index}</v></c>'

    for i, (sheet, rows, words, caption) in enumerate(tables, 1):
        end = _letter(len(rows[0])+2) + str(3+len(rows))
        selection = ranges[sheet] = "C4:" + end
        header = string_cell("C1", caption)
        note = string_cell("C2", f"在选图台指定 {selection}，表头在第 4 行。")
        records = [f'<row r="1">{header}</row>', f'<row r="2">{note}</row>']
        for n, row in enumerate(rows, 4):
            cells = []
            for j, value in enumerate(row):
                if not value:
                    continue
                address = _letter(3+j)+str(n)
                if n == 4 or j in words:
                    cell = string_cell(address, value, int(n == 4))
                else:
                    cell = f'<c r="{address}" t="n"><v>{escape(value)}</v></c>'
                cells.append(cell)
            records.append(f'<row r="{n}">{"".join(cells)}</row>')
        part = f"worksheets/sheet{i}.xml"
        names.append(f'<sheet name="{sheet}" sheetId="{i}" r:id="rId{i}"/>')
        targets.append(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="{part}"/>')
        types.append(f'<Override PartName="/xl/{part}" ContentType="{CONTENT}worksheet+xml"/>')
        bodies['xl/'+part] = (
            f'<worksheet xmlns="{SML}"><dimension ref="C1:{end}"/>'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="4" topLeftCell="A5" '
            'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            '<cols><col min="1" max="2" width="3" customWidth="1"/>'
            f'<col min="3" max="{max(7,len(rows[0])+2)}" width="21" customWidth="1"/></cols>'
            f'<sheetData>{"".join(records)}</sheetData></worksheet>'
        )
    for part in ("sharedStrings", "styles"):
        types.append(f'<Override PartName="/xl/{part}.xml" ContentType="{CONTENT}{part}+xml"/>')
        targets.append(f'<Relationship Id="{part}" Type="{REL}/{part}" Target="{part}.xml"/>')
    bodies["[Content_Types].xml"] = (
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{CONTENT}sheet.main+xml"/>'
        f'{"".join(types)}</Types>'
    )
    bodies["_rels/.rels"] = (f'<Relationships xmlns="{RELS}"><Relationship Id="rId1" '
                            f'Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    bodies["xl/_rels/workbook.xml.rels"] = f'<Relationships xmlns="{RELS}">{"".join(targets)}</Relationships>'
    bodies["xl/workbook.xml"] = (f'<workbook xmlns="{SML}" xmlns:r="{REL}"><bookViews><workbookView/>'
                                 f'</bookViews><sheets>{"".join(names)}</sheets></workbook>')
    bodies["xl/styles.xml"] = STYLES
    bodies["xl/sharedStrings.xml"] = (
        f'<sst xmlns="{SML}" count="{total}" uniqueCount="{len(texts)}">'
        + "".join(('<si><t xml:space="preserve">' if t.strip()!=t else '<si><t>')
                  + escape(t).replace("\r","&#13;")+'</t></si>' for t in texts) + "</sst>"
    )
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as book:
        for name, content in sorted(bodies.items()):
            book.writestr(zipfile.ZipInfo(name), content.encode("utf8"))
    return output.getvalue(), ranges


if __name__ == "__main__":
    payload, areas = example_workbook()
    with Path(BOOK_NAME).open("xb") as stream:
        stream.write(payload)
    print(BOOK_NAME, areas)
