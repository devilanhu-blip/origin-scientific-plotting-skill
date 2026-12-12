"""SIMULATED literal XLSX fixtures, generated with the standard library only."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / "acceptance/P6/6a"
RECORD = None
COMMANDS = []
ATTEMPTS = []


def audit(event, args):
    if event == "import" and args[0].lower().startswith((
        "studio.native", "studio.guard", "originpro", "originext", "origin_tools",
        "pyorigin", "doctor", "psutil", "win32com", "comtypes", "pythoncom", "openpyxl", "pandas",
    )):
        ATTEMPTS.append([event, args[0]])
    elif event == "subprocess.Popen":
        if COMMANDS and args[1] in (COMMANDS[-1], subprocess.list2cmdline(COMMANDS[-1])):
            return
        ATTEMPTS.append([event])
    elif event.startswith(("winreg.", "os.startfile", "os.system", "socket.connect", "ctypes.dlopen")):
        ATTEMPTS.append([event])
    else:
        return
    raise AssertionError(ATTEMPTS[-1])


if __name__ == "__main__":
    sys.addaudithook(audit)

from studio import selection
from studio.agent_entry import prepare, revise_plan
from studio.selection import ChoiceError, Studio
from studio.xlsx_loader import inspect_xlsx, sheet_reader


NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT = "http://schemas.openxmlformats.org/package/2006/content-types"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml"
X, Y, Y2, H = "位移 [mm]", "力 [N]", "复测 [N]", "半宽 [N]"
HEADERS = ["阶段", X, "备注", Y, Y2, H, "角色"]
VALUES = [
    ["前进", "0", "", "1.0300", "2.00", "0", "标准"],
    ["前进", "2", "保留 & 核对", "-0.0", "1.25", "0.04", "质控"],
    ["前进", "2", "", "2e-2", "3", "0.1", "标准"],
    ["返回", "2", "", "-1.5", "4.2", "0.3", "标准"],
    ["返回", "1.5", "  留白  ", "0.25", "5", ".01", "未知样"],
    ["返回", "1", "", "0.5", "6", ".02", "标准"],
]
SHEET = "读数 α"
REGION = dict(sheet=SHEET, cell_range="C4:I10")
BASE = dict(data_kind="SIMULATED", x=X, y=Y)
REQUEST = {**BASE, **REGION}
FIRST = "xl/worksheets/sheet1.xml"


def inline(ref, value):
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>'


def sheet_xml(other=False):
    rows = ['<row r="1"><c r="A1" t="inlineStr"><is><t>SIMULATED</t></is></c></row>',
            '<row r="2"><c r="B2"><f>1+2</f><v>3</v></c></row>']
    header = [f'<c r="{col}4" t="s"><v>{i}</v></c>' for i, col in enumerate("CDEFGHI")]
    rows.append('<row r="4">' + "".join(header) + '</row>')
    for line, values in enumerate(VALUES, 5):
        cells = []
        for column, text in zip("CDEFGHI", values, strict=True):
            ref = column + str(line)
            if column in "CEI":
                if text:
                    cells.append(inline(ref, text))
            else:
                raw = "32.125" if other and ref == "F5" else text
                style = {"D":1, "F":2, "G":3}.get(column,0)
                cells.append(f'<c r="{ref}" s="{style}"><v>{raw}</v></c>')
        rows.append(f'<row r="{line}">' + "".join(cells) + "</row>")
    return f'<worksheet xmlns="{NS}"><sheetData>{"".join(rows)}</sheetData></worksheet>'


def parts():
    headers = "".join(f'<si><t>{escape(h)}</t></si>' for h in HEADERS)
    headers = headers.replace("<t>力 [N]</t>", "<r><t>力</t></r><r><t> [N]</t></r>")
    entries = []
    links = []
    overrides = []
    package = {}
    for i, name in enumerate((SHEET, "读数 β", "不可见"), 1):
        state = "hidden" if i == 3 else "visible"
        entries.append(f'<sheet name="{name}" sheetId="{i}" state="{state}" r:id="s{i}"/>')
        target = f"worksheets/sheet{i}.xml"
        links.append(f'<Relationship Id="s{i}" Type="{REL}/worksheet" Target="{target}"/>')
        overrides.append(f'<Override PartName="/xl/{target}" ContentType="{MIME}.worksheet+xml"/>')
        package["xl/"+target] = sheet_xml(other=i == 2)
    for kind in ("styles","sharedStrings"):
        links.append(f'<Relationship Id="{kind}" Type="{REL}/{kind}" Target="{kind}.xml"/>')
        overrides.append(f'<Override PartName="/xl/{kind}.xml" ContentType="{MIME}.{kind}+xml"/>')
    package.update({
        "[Content_Types].xml": f'<Types xmlns="{CONTENT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{MIME}.sheet.main+xml"/>{"".join(overrides)}</Types>',
        "_rels/.rels": f'<Relationships xmlns="{PKG}"><Relationship Id="root" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>{"".join(entries)}</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PKG}">{"".join(links)}</Relationships>',
        "xl/sharedStrings.xml": f'<sst xmlns="{NS}">{headers}</sst>',
        "xl/styles.xml": f'<styleSheet xmlns="{NS}"><numFmts count="2">'
            '<numFmt numFmtId="164" formatCode="0.0000"/><numFmt numFmtId="165" formatCode="yyyy-mm-dd"/>'
            '</numFmts><cellXfs count="7"><xf numFmtId="0"/><xf numFmtId="2"/><xf numFmtId="164"/>'
            '<xf numFmtId="11"/><xf numFmtId="14"/><xf numFmtId="10"/><xf numFmtId="165"/></cellXfs></styleSheet>',
    })
    return package


def workbook(entries=None):
    stream = io.BytesIO()
    with ZipFile(stream, mode="w", compression=ZIP_DEFLATED) as book:
        for name, content in (entries or parts()).items():
            book.writestr(name, content)
    return stream.getvalue()


def save(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)


class ExcelRange(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        else:
            temp = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.folder = Path(temp.name)
        self.path = self.folder / "SIMULATED_偏移 β.xlsx"
        self.raw = workbook()
        self.path.write_bytes(self.raw)
        self.runs = self.folder / "runs"

    def cli(self, request, flags=None):
        if flags is None:
            flags = ["--request", json.dumps(request)]
        command = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "studio.agent_entry", *flags, str(self.path)]
        COMMANDS.append(command)
        cli = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf8", timeout=20)
        api = prepare(self.path, request)
        self.assertEqual(json.loads(cli.stdout), api)
        self.assertEqual(cli.returncode, 2 if api["status"] == "REJECTED" else 0)
        self.assertEqual(api["native_execution"], "NOT_EXECUTED")
        return api

    def test_summary_selection_and_snapshot(self):
        summary = self.cli({}, [])
        self.assertEqual(summary["status"], "NEEDS_CONFIRMATION")
        self.assertIsNone(summary["plan"])
        self.assertEqual(summary["source"]["sha256"], sha256(self.raw).hexdigest())
        self.assertEqual(summary["source"]["sheets"], [
            dict(name=SHEET, range="A1:I10", hidden=False),
            dict(name="读数 β", range="A1:I10", hidden=False),
            dict(name="不可见", range="A1:I10", hidden=True),
        ])
        save(self.folder/"workbook.json", summary)
        selected = self.cli(REQUEST, ["--data-kind","SIMULATED","--sheet",SHEET,
                                      "--cell-range","C4:I10","--x",X,"--y",Y])
        self.assertEqual(selected["status"], "PLAN_READY")
        save(self.folder/"selected.json", selected)
        data = selected["plan"]["data_analysis"]
        self.assertEqual(data["column_letters"], list("CDEFGHI"))
        self.assertEqual(data["header_row"], 4)
        self.assertEqual(data["x"]["header_cell"], "D4")
        self.assertEqual(data["y"]["excel_column"], "F")
        self.assertEqual(data["y"]["column"], 4)
        self.assertEqual(data["x"]["unit"], "mm")
        self.assertEqual(data["y"]["unit"], "N")
        self.assertEqual(data["headers"], HEADERS)
        self.assertEqual(selected["source"]["preview"], VALUES[:3])
        studio = Studio(self.path, runs=self.runs)
        initial = studio.state()
        self.assertNotIn("source_ref", initial["source"])
        with self.assertRaises(ChoiceError):
            studio.offer(initial["session"], BASE)
        state = studio.select_range(initial["session"], SHEET, "$c$4:$i$10")
        self.assertEqual(state["source"]["sheets"], summary["source"]["sheets"])
        self.assertEqual(state["source"]["cell_range"], "C4:I10")
        offer = studio.offer(state["session"], BASE)
        self.assertEqual(offer["plan_id"], selected["plan"]["plan_id"])
        folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
        original = folder/"input_snapshot.xlsx"
        self.assertEqual(original.read_bytes(), self.raw)
        snap = inspect_xlsx(original, SHEET, "C4:I10")
        self.assertEqual(snap.source["range_sha256"], data["range_sha256"])
        self.assertEqual(snap.records, list(enumerate(VALUES, 5)))
        reader = sheet_reader(snap)
        self.assertEqual(reader.line_num, 4)
        with (folder/"rows.csv").open(encoding="utf-8-sig", newline="") as stream:
            saved = list(csv.reader(stream))
        self.assertEqual(saved[0], ["source_row","x","y"])
        for line, (cells, row) in enumerate(zip(VALUES,data["rows"],strict=True),5):
            self.assertEqual(next(reader), cells)
            self.assertEqual(reader.line_num, line)
            self.assertEqual(row["source_row"], line)
            self.assertEqual(row["cell_refs"], [f"{c}{line}" for c in "CDEFGHI"])
            self.assertEqual(offer["cell_refs"][line-5], row["cell_refs"])
            self.assertEqual([row["x_text"],row["y_text"]], [cells[1],cells[3]])
            self.assertEqual(saved[line-4], [str(line),cells[1],cells[3]])
        self.assertIsNone(next(reader,None))
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(json.loads((folder/"plan.json").read_text("utf8")), selected["plan"])
        save(self.folder/"expected.json", dict(headers=HEADERS, values=VALUES))

    def test_switch_sheet_range_and_digest(self):
        studio = Studio(self.path, runs=self.runs)
        a = studio.select_range(studio.session_id, SHEET, "C4:I10")
        first = studio.offer(a["session"], BASE)
        with self.assertRaises(ChoiceError):
            studio.select_range("stale", SHEET, "D4:F10")
        b = studio.select_range(a["session"], "读数 β", "C4:I10")
        with self.assertRaises(ChoiceError):
            studio.confirm(first["token"],first["plan_id"],"plan")
        with self.assertRaises(ChoiceError):
            studio.offer(a["session"], BASE)
        second = studio.offer(b["session"], BASE)
        self.assertNotEqual(first["plan_id"], second["plan_id"])
        self.assertEqual((first["rows"][0][2], second["rows"][0][2]), (1.03,32.125))
        short = studio.select_range(b["session"], "读数 β", "D4:F10")
        with self.assertRaises(ChoiceError):
            studio.confirm(second["token"],second["plan_id"],"plan")
        third = studio.offer(short["session"], BASE)
        self.assertNotEqual(third["plan_id"],second["plan_id"])
        self.assertNotEqual(first["range_sha256"], second["range_sha256"])
        self.assertNotEqual(second["range_sha256"], third["range_sha256"])
        self.assertEqual(third["x"]["column"],1)
        self.assertEqual(third["x"]["header_cell"],"D4")
        studio.cancel()
        with self.assertRaises(ChoiceError):
            studio.confirm(third["token"],third["plan_id"],"plan")
        for key, value in (("sheet",SHEET), ("cell_range","C4:I10"), ("path",str(self.path))):
            with self.assertRaises(ChoiceError):
                studio.offer(short["session"], dict(BASE, **{key:value}))
        for key in ("expected_sha256", "expected_range_sha256"):
            bad = self.cli(dict(REQUEST, **{key:"0"*64}))
            self.assertEqual(bad["status"], "REJECTED")
            self.assertEqual(bad["diagnostics"][0]["location"], key)
        self.assertFalse(self.runs.exists())
        save(self.folder/"identities.json", [
            {k:offer[k] for k in ("sheet","cell_range","range_sha256","plan_id","rows")}
            for offer in (first,second,third)
        ])

    def test_import_and_replay(self):
        studio = Studio(runs=self.runs)
        state = studio.load(self.path, browser_import=True)
        studio.select_range(state["session"], SHEET, "C4:I10")
        for wrong in (None, "1"*64):
            offer = studio.offer(studio.session_id, BASE)
            with self.assertRaises(ChoiceError):
                studio.confirm(offer["token"], offer["plan_id"], "plan", wrong)
        offer = studio.offer(studio.session_id, BASE)
        folder = studio.confirm(offer["token"], offer["plan_id"], "plan", sha256(self.raw).hexdigest())
        with self.assertRaises(ChoiceError):
            studio.confirm(offer["token"],offer["plan_id"],"plan",sha256(self.raw).hexdigest())
        receipt = json.loads((folder/"confirmation.json").read_text("utf8"))
        self.assertEqual(receipt["source_mode"], "browser")
        self.assertEqual(receipt["request"]["expected_range_sha256"], offer["range_sha256"])
        self.assertEqual(receipt["request"]["sheet"], SHEET)
        self.assertFalse(receipt["native_authorized"])
        current = studio.offer(studio.session_id, BASE)
        entries = parts()
        entries["xl/worksheets/sheet2.xml"] = sheet_xml()
        self.path.write_bytes(workbook(entries))
        with self.assertRaises(ChoiceError):
            studio.confirm(current["token"], current["plan_id"], "plan", sha256(self.raw).hexdigest())
        with self.assertRaises(ChoiceError):
            studio.select_range(studio.session_id, SHEET, "C4:I10")
        with self.assertRaises(ChoiceError):
            studio.offer(studio.session_id, BASE)

    def test_offline_preflight_rechecks_snapshot(self):
        studio = Studio(self.path, runs=self.runs, allow_native=True)
        studio.select_range(studio.session_id, SHEET, "C4:I10")
        offer = studio.offer(studio.session_id, BASE)
        with patch.object(selection, "RUNS", self.runs):
            folder = studio.confirm(offer["token"],offer["plan_id"],"native")
            plan = selection.revalidate(folder)
            self.assertEqual(plan["plan_id"],offer["plan_id"])
            (folder/"input_snapshot.xlsx").write_bytes(b"SIMULATED replacement")
            with self.assertRaises(ChoiceError):
                selection.revalidate(folder)

    def test_range_rejections(self):
        for sheet, area in (("不可见","C4:I10"), ("不存在","C4:I10"), (SHEET,"A4:I10"),
                            (SHEET,"C4:D4"),(SHEET,"C4:C10"),(SHEET,"C4:I11"),
                            (SHEET,"C4:I10,D5:F8"),(SHEET,"Sheet1!C4:I10"),
                            (SHEET,"I10:C4"),(SHEET,"A1:XFD1048576"),(SHEET,"A1:XFE2"),
                            (SHEET,"D0:F4"),(SHEET,"D4...F8"),(SHEET,None),(None,"C4:I10")):
            with self.subTest(sheet=sheet, area=area):
                result = prepare(self.path, dict(BASE,sheet=sheet,cell_range=area))
                self.assertEqual(result["status"], "REJECTED")
                self.assertIsNone(result["plan"])

    def test_ambiguous_cells(self):
        target = '<c r="F7" s="2"><v>2e-2</v></c>'
        mutations = [
            (target, "", "MISSING_VALUE"),
            (target, '<c r="F7"><f>1+2</f><v>3</v></c>', "XLSX_FORMULA"),
            (target, '<c r="F7" t="e"><v>#N/A</v></c>', "XLSX_ERROR"),
            (target, '<c r="F7" t="d"><v>2026-12-12</v></c>', "XLSX_DATE"),
            (target, '<c r="F7" t="b"><v>1</v></c>', "XLSX_TYPE"),
            (target, '<c r="F7" s="4"><v>42000</v></c>', "XLSX_STYLE"),
            (target, '<c r="F7" s="5"><v>0.5</v></c>', "XLSX_STYLE"),
            (target, '<c r="F7" s="6"><v>42001</v></c>', "XLSX_STYLE"),
            (target, '<c r="F7" t="s"><v>900</v></c>', "XLSX_STRING"),
            (target, target+target,"XLSX_ADDRESS"),
            ('<row r="7">','<row r="7" hidden="1">',"XLSX_HIDDEN_ROW"),
            ("<sheetData>",'<cols><col min="5" max="8" hidden="true"/></cols><sheetData>',"XLSX_HIDDEN_COLUMN"),
            ("</worksheet>",'<mergeCells><mergeCell ref="B5:C5"/></mergeCells></worksheet>',"XLSX_MERGED"),
            ("<f>1+2</f>",'<f t="array" ref="B2:F7">1+2</f>',"XLSX_FORMULA"),
        ]
        outcomes = []
        for i,(old,new,code) in enumerate(mutations):
            with self.subTest(code=code, case=i):
                entries = parts()
                self.assertIn(old, entries[FIRST])
                entries[FIRST] = entries[FIRST].replace(old,new)
                path = self.folder/f"SIMULATED_bad_{i}.xlsx"
                path.write_bytes(workbook(entries))
                result = prepare(path, REQUEST)
                self.assertIsNone(result["plan"])
                issue = result["diagnostics"][0]
                self.assertEqual(issue["code"],code)
                self.assertIn(SHEET,issue["location"])
                if i < 10:
                    self.assertIn("F7",issue["location"])
                outcomes.append(issue)
        save(self.folder/"issues.json",outcomes)

    def test_numeric_format_sections(self):
        cases = [
            (";;;", False), ("0.00;;", False), ("0.00, ;(0.00, )", False),
            ("0.00;[Red](0.00,);0.00", False), ("0.0,", False), ("###", False),
            ("#,##0.00;[Red](#,##0.00)", True), ("0.00E+00", True),
            ("#,##0.00;[Red]-#,##0.00;0.00;@", True),
        ]
        outcomes = []
        for index, (code, permitted) in enumerate(cases):
            with self.subTest(code=code):
                entries = parts()
                entries["xl/styles.xml"] = entries["xl/styles.xml"].replace('formatCode="0.0000"',
                                                                            f'formatCode="{code}"')
                path = self.folder / f"SIMULATED_style_{index}.xlsx"
                path.write_bytes(workbook(entries))
                result = prepare(path, REQUEST)
                self.assertEqual(result["status"], "PLAN_READY" if permitted else "REJECTED")
                if permitted:
                    self.assertEqual(result["plan"]["data_analysis"]["rows"][0]["y_text"], "1.0300")
                else:
                    self.assertEqual(result["diagnostics"][0]["code"], "XLSX_STYLE")
                    self.assertIn("F5", result["diagnostics"][0]["location"])
                outcomes.append(dict(code=code, status=result["status"], diagnostics=result["diagnostics"]))
        save(self.folder / "numeric-styles.json", outcomes)

    def test_invalid_packages(self):
        outcomes = []
        for suffix in ("macro", "external", "bad-xml", "doctype", "missing", "extra", "large", "broken"):
            with self.subTest(case=suffix):
                data = parts()
                if suffix=="macro":
                    data["xl/vbaProject.bin"] = b"SIMULATED"
                elif suffix=="external":
                    key="xl/_rels/workbook.xml.rels"
                    data[key]=data[key].replace('Id="s1"','Id="s1" TargetMode="External"')
                elif suffix=="bad-xml":
                    data[FIRST]="<broken>"
                elif suffix=="doctype":
                    data[FIRST]='<!DOCTYPE worksheet [<!ENTITY note "SIMULATED">]>'+data[FIRST]
                elif suffix=="missing":
                    del data["xl/workbook.xml"]
                elif suffix=="extra":
                    data.update({f"part-{n}":b"" for n in range(513)})
                elif suffix=="large":
                    data["xl/extra.xml"]=b"0"*(16*1024*1024+1)
                self.path.write_bytes(workbook(data) if suffix!="broken" else b"SIMULATED invalid")
                result=prepare(self.path, REQUEST)
                self.assertEqual(result["status"],"REJECTED")
                self.assertTrue(result["diagnostics"][0]["code"].startswith("XLSX_"))
                outcomes.append(dict(case=suffix, diagnostics=result["diagnostics"]))
        save(self.folder/"issues.json",outcomes)

    def test_same_csv_values_and_features(self):
        path = self.folder/"SIMULATED_same.csv"
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows([HEADERS, *VALUES])
        choices = {
            "scatter": BASE,
            "shared": dict(BASE, y=[Y2,Y], labels=["复测","初测"], y_quantity="力"),
            "ordered": dict(BASE, kind="line",connect=True,connect_reason="按原始采集次序连接"),
            "branches": dict(BASE, kind="linesymbol",connect=True,connect_reason="按各自采集顺序连接"),
            "standards": dict(BASE,fit="calibration",fit_reason="模拟仪器在线性范围按标准样拟合",
                              role_column="角色",standard_value="标准"),
            "errors": dict(BASE,error_column=H,error_source="模拟记录附表",error_definition="同单位对称绝对半宽"),
        }
        for tag, options in choices.items():
            with self.subTest(feature=tag):
                excel_req, csv_req = {**REGION, **options}, dict(options)
                if tag in ("branches","errors"):
                    excel_req["segments"]=prepare(self.path,REGION)["source"]["columns"][0]["segment_candidates"]
                    csv_req["segments"]=prepare(path)["source"]["columns"][0]["segment_candidates"]
                excel = self.cli(excel_req)
                original = prepare(path,csv_req)
                self.assertEqual(excel["status"], "PLAN_READY", excel["diagnostics"])
                self.assertEqual(original["status"], "PLAN_READY")
                plan = excel["plan"]
                data = plan["data_analysis"]
                other = original["plan"]["data_analysis"]
                for row, previous in zip(data["rows"], other["rows"], strict=True):
                    raw = {k:v for k,v in row.items() if k!="cell_refs"}
                    raw["source_row"] -= 3
                    self.assertEqual(raw, previous)
                self.assertEqual(plan["appearance"],original["plan"]["appearance"])
                if tag == "standards":
                    self.assertEqual(data["calibration"]["standard_rows"],[5,7,8,10])
                    self.assertEqual(data["source_rows"][1]["cell_refs"][6],"I6")
                    for key in ("slope","intercept","residuals","r_squared"):
                        self.assertEqual(data["calibration"][key],other["calibration"][key])
                if tag == "errors":
                    self.assertEqual(data["error"]["header_cell"],"H4")
                    self.assertEqual([b["source_rows"] for b in data["error_bindings"]],[[5,6,7],[8,9,10]])
                revised = revise_plan(plan, {"preset":"mono"})
                self.assertEqual(revised["status"],"PLAN_READY")
                self.assertEqual(revised["plan"]["data_analysis"],data)
                save(self.folder/f"{tag}.json",dict(xlsx=plan,csv=original["plan"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    RECORD = args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a new acceptance/P6/6a/SIMULATED_* directory")
    RECORD.mkdir(parents=True, exist_ok=False)
    with (RECORD/"tests.log").open("x", encoding="utf8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(ExcelRange))
    save(RECORD/"result.json", dict(kind="SIMULATED", native_execution="NOT_EXECUTED",
                                     monitored_attempts=ATTEMPTS, cli_invocations=len(COMMANDS),
                                     tests=result.testsRun, failures=[test.id() for test, _ in result.failures],
                                     errors=[test.id() for test, _ in result.errors]))
    print((RECORD/"tests.log").read_text("utf-8"))
    sys.exit(0 if result.wasSuccessful() and not ATTEMPTS else 1)
