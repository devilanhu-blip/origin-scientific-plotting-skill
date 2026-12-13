"""SIMULATED unit and exact-role regression tests. No browser or Origin calls."""
import argparse
from contextlib import redirect_stdout
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / "tests"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
OUTPUT = ROOT / "acceptance/P71"
RECORD = None
BLOCKED = []


def audit(event, args):
    if event == "import" and args[0].casefold().startswith((
            "studio.native", "studio.guard", "studio.web", "studio.diagnostics", "origin", "pyorigin",
            "win32com", "comtypes", "pythoncom", "openpyxl", "pypdf", "psutil")):
        BLOCKED.append([event, args[0]])
    elif event.startswith(("subprocess.", "socket.connect", "socket.bind", "os.startfile", "os.system",
                           "winreg.", "ctypes.dlopen")):
        BLOCKED.append([event])
    else:
        return
    raise AssertionError(BLOCKED[-1])


if __name__ == "__main__":
    sys.addaudithook(audit)

from studio import agent_entry, selection
from studio.agent_entry import prepare, revise_plan
from studio.review import prefill, read_request
from studio.selection import Studio, ChoiceError
from studio.source import describe, unit_key
from test_p6a_offline import workbook, parts, REGION, FIRST, BASE as BOOK_AXES

T = "时间 [s]"
UNITS = [
    ("mM", "μM", None, False), ("mM", "μM", "mM", False), ("mM", "µM", "mM", False),
    ("mmol/L", "μmol/L", "mmol/L", False), ("mV", "μV", "mV", False),
    ("mM", "mM", "mM", True), ("mmol/L", "mmol/L", None, True),
    ("mM", "mmol/L", "mmol/L", True), ("μM", "mmol/L", "mmol/L", False),
]
CAL = dict(data_kind="SIMULATED", x="浓度 [mg/L]", y="吸光度 [1]", fit="calibration",
           fit_reason="模拟方法规定在标准范围内采用线性校准", role_column="角色", standard_value="标准")


def write(path, obj):
    with path.open("x", encoding="utf8") as stream:
        json.dump(obj, stream, ensure_ascii=False, allow_nan=False, indent=2)


def read(path):
    return json.loads(path.read_text("utf8"))


def acknowledge(request, warning):
    return dict(request, acknowledge_similar_roles=True, similar_roles_sha256=warning["similar_roles_sha256"])


class TrustChecks(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.directory = RECORD / self._testMethodName
            self.directory.mkdir()
        else:
            temp = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.directory = Path(temp.name)
        self.runs = self.directory / "runs"

    def table(self, name, headers, rows):
        path = self.directory / ("SIMULATED_" + name + ".csv")
        with path.open("x", encoding="utf8", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows([headers, *rows])
        return path

    def cli(self, path, request, args=None):
        output = io.StringIO()
        with redirect_stdout(output):
            rc = agent_entry.main([str(path), *(args or ["--request", json.dumps(request)])])
        api = prepare(path, request)
        self.assertEqual(json.loads(output.getvalue()), api)
        self.assertEqual(rc, 2 if api["status"] == "REJECTED" else 0)
        self.assertEqual(api["native_execution"], "NOT_EXECUTED")
        return api

    def blocked(self, path, request):
        api = self.cli(path, request)
        self.assertIn(api["status"], ("REJECTED","NEEDS_CONFIRMATION"))
        self.assertIsNone(api["plan"])
        studio = Studio(path, runs=self.runs)
        with self.assertRaises(ChoiceError):
            prefill(studio, request)
        if "sheet" in request:
            studio.select_range(studio.session_id, request["sheet"], request["cell_range"])
        choice = {k:v for k,v in request.items() if k not in ("sheet","cell_range")}
        with self.assertRaises(ChoiceError) as error:
            studio.offer(studio.session_id, choice)
        self.assertEqual(error.exception.diagnostics, api["diagnostics"])
        self.assertIsNone(studio.current)
        return api["diagnostics"]

    def test_u1_to_u9(self):
        results = {}
        for i, (first, second, manual, valid) in enumerate(UNITS, 1):
            with self.subTest(case=i):
                a, b = f"甲 [{first}]", f"乙 [{second}]"
                factor = 1 if valid else (.001 if first == "μM" else 1000)
                path = self.table(f"U{i}", [T,a,b], [[n,n+1,(n+1)*factor] for n in range(3)])
                request = dict(data_kind="SIMULATED", x=T, y=[a,b], labels=["甲","乙"],
                               y_quantity="电压" if first == "mV" else "浓度")
                if manual:
                    request["y_unit"] = manual
                if valid:
                    result = self.cli(path, request)
                    self.assertEqual(result["status"], "PLAN_READY")
                    data = result["plan"]["data_analysis"]
                    self.assertEqual([r["ys"] for r in data["rows"]], [[1,1],[2,2],[3,3]])
                    self.assertEqual([c["header"] for c in data["ys"]], [a,b])
                    seed = prefill(Studio(path, runs=self.runs), request)
                    self.assertEqual(seed["plan_id"], result["plan"]["plan_id"])
                else:
                    issues = self.blocked(path, request)
                    self.assertIn(issues[0]["code"], ("UNIT_CONFLICT","UNIT_MISMATCH"))
                    self.assertEqual([c["unit"] for c in issues[0]["columns"]], [first,second])
                    self.assertEqual(issues[0]["requested_unit"], manual)
                    reverse = dict(request, y=[b,a], labels=["乙","甲"], y_unit=second)
                    self.blocked(path, reverse)
                    result = dict(diagnostics=issues, reverse_rejected=True)
                results[f"U{i}"] = dict(request=request, result=result)
        write(self.directory/"matrix.json", results)

    def test_aliases_and_qualifiers(self):
        cases = []
        for i, micro in enumerate(("μM","µM","uM","μmol/L","µmol/L","umol/L")):
            a, b = f"甲（批号 M） [{micro}]", "乙 [μM] (回扫)"
            path = self.table(f"micro{i}", [T,a,b], [[0,"1.20",1],[1,3,4]])
            request = dict(data_kind="SIMULATED",x=T,y=[a,b],y_quantity="浓度",labels=["甲","乙"],y_unit="µM")
            accepted = self.cli(path, request)
            self.assertEqual(accepted["status"], "PLAN_READY")
            data = accepted["plan"]["data_analysis"]
            self.assertEqual(data["rows"][0]["ys_text"], ["1.20","1"])
            self.assertEqual(data["ys"][0]["header_units"], [micro])
            self.assertEqual(unit_key(micro), "μmol/L")
            rejected = self.blocked(path, dict(request,y_unit="mM"))
            cases.append(dict(header=a,unit_key=unit_key(micro),rejected=rejected))
        for text in ("M","变量 M","批次（样品甲）","样本（批号M）","样品 [M]","批次 (M12)"):
            self.assertIsNone(describe(text,1)["unit"])
        self.assertEqual(describe("M [V]",1)["quantity"], "M")
        self.assertEqual(describe("试样 / nM",1)["unit_key"], "nmol/L")
        self.assertEqual(describe("甲 [mM]（µM）",1)["unit_conflict"], ["mM","µM"])
        path = self.table("pending", [T,"甲 [mM]","乙 [nM]"], [[0,1,1000],[1,2,2000]])
        request = dict(data_kind="SIMULATED", x=T, y=["甲 [mM]","乙 [nM]"], labels=["甲","乙"],
                       y_quantity="浓度",y_unit="mM")
        issues = self.blocked(path,request)
        self.assertEqual(issues[0]["code"], "UNIT_CONFLICT")
        self.assertEqual(issues[0]["columns"][1]["header_units"], ["nM"])
        write(self.directory/"aliases.json",cases)

    def test_width_and_mixed_evidence(self):
        results = []
        first = "甲 [mM]"
        conflicts = ("乙 [μM]", "乙［μM］", "乙 [μＭ]", "乙 μM", "乙 [nM]", "乙 [mM] (nM)",
                     "乙 [nM] (mM)", "乙　ｕＭ", "乙　μｍｏｌ／Ｌ", "乙［ｍＭ］ μM", "乙 μM [mM]",
                     "乙 / ｐＭ", "乙 (pM) ［ｍＭ］", "乙［μmol／L］", "乙［μＭ］（回扫）",
                     "乙（单位：μM）", "乙 [单位: μM]", "乙 单位：μM", "乙（单位：μM）[mM]",
                     "乙 μM (回扫)", "乙 / μＭ [回扫]", "乙 [μmol·L⁻¹]", "乙 [μmol L-1]",
                     "乙 [μmol L⁻¹]", "乙 [μmol / L]")
        unresolved = ("乙 [mM] (fM)", "乙 [M] (mM)", "乙 [mM] (M)", "乙 (fM) [mM]",
                      "乙 [mM/μM]", "乙 [mM, μM]", "乙 [M]", "乙 [mΜ]", "乙（微摩尔/升）",
                      "乙 [mM] 纳摩尔", "乙 批号 μM")
        for i, right in enumerate(conflicts + unresolved):
            with self.subTest(header=right):
                path = self.table(f"wide{i}", [T,first,right], [[0,1,1000],[1,2,2000]])
                request = dict(data_kind="SIMULATED", x=T, y=[first,right], labels=["甲","乙"],
                               y_quantity="浓度", y_unit="mM")
                diagnostics = self.blocked(path,request)
                self.assertEqual(diagnostics[0]["code"], "UNIT_CONFLICT" if right in conflicts
                                 else "UNIT_UNCONFIRMED")
                self.assertEqual(diagnostics[0]["columns"][1]["header"],right)
                self.blocked(path, {k:v for k,v in request.items() if k!="y_unit"})
                results.append(dict(header=right,diagnostics=diagnostics))
        write(self.directory/"mixed.json",results)

    def test_width_preserves_spelling_and_quantities(self):
        for unit, canonical in (("ｐＭ","pmol/L"),("ｎＭ","nmol/L"),("μＭ","μmol/L"),
                                ("ｕＭ","μmol/L"),("µＭ","μmol/L"),("ｍＭ","mmol/L"),
                                ("μｍｏｌ／Ｌ","μmol/L"),("ｍ²","m²"),("ｍ·ｓ⁻²","m·s⁻²")):
            column = describe(f"浓度［{unit}］",2)
            self.assertEqual(column["unit_key"],canonical)
            self.assertEqual(column["header_units"],[unit])
            self.assertEqual(column["quantity"],"浓度")
        for text in ("Ｍ","变量 Ｍ","样品 (批号 M)","批号［Ｍ１２］","试样M12","样品mM01"):
            self.assertIsNone(describe(text,1)["unit"])
        self.assertEqual(describe("摩尔质量 [g/mol]",1)["unit_hints"],[])
        for i, header in enumerate(("乙 (批号 M) [mM]", "乙 [mM]", "乙［批号 M12］ ｍＭ", "乙（M12）［ｍＭ］",
                                    "变量 M [mM]", "Ｍ [ｍＭ]", "乙 [mM] mmol/L")):
            path = self.table(f"control{i}",[T,header],[[0,"1.20"],[1,"3.45"]])
            request = dict(data_kind="SIMULATED",x=T,y=header,y_unit="ｍＭ")
            result = self.cli(path,request)
            self.assertEqual(result["status"],"PLAN_READY",header)
            data = result["plan"]["data_analysis"]
            self.assertEqual(data["y"]["header"],header)
            self.assertEqual(data["rows"][0]["y_text"],"1.20")
            app = Studio(path,runs=self.runs)
            prefill(app,request)
            offer = app.offer(app.session_id,request)
            saved = app.confirm(offer["token"],offer["plan_id"],"plan")
            self.assertEqual(read(saved/"plan.json"),result["plan"])

    def test_identifiers_beside_units(self):
        controls = (("磁矩 (M) [A·m²]", "A·m²"), ("磁矩 [A·m²] (M)", "A·m²"),
                    ("溶液 (NaCl) [mM]", "mM"), ("电压 (Cu) [mV]", "mV"),
                    ("吸光度 (Blank) [1]", "1"), ("电压 (AgCl) [mV]", "mV"),
                    ("溶液［ｍＭ］（ＮａＣｌ）", "mmol/L"), ("响应 (Control) [V]", "V"))
        results = []
        for i, (header, unit) in enumerate(controls):
            self.assertFalse(describe(header, 2)["unit_hints"])
            csv_path = self.table(f"id{i}", [T,header], [[0,"1.000"],[1,"2.000"]])
            entries = parts()
            key = "xl/sharedStrings.xml"
            entries[key] = entries[key].replace("复测 [N]",header)
            book = self.directory/f"SIMULATED_id{i}.xlsx"
            book.write_bytes(workbook(entries))
            for path, axes in ((csv_path,{"x":T}),(book,dict(**REGION,x=BOOK_AXES["x"]))):
                request = dict(data_kind="SIMULATED",**axes,y=header,y_unit=unit)
                result = self.cli(path, request)
                self.assertEqual(result["status"],"PLAN_READY",header)
                axis = result["plan"]["data_analysis"]["y"]
                self.assertEqual(axis["header"],header)
                qualifier = header.replace("（","(").replace("）",")").split("(")[1].split(")")[0]
                self.assertIn(qualifier,axis["quantity"])
                self.assertEqual(prefill(Studio(path,runs=self.runs),request)["plan_id"],
                                 result["plan"]["plan_id"])
                self.blocked(path,dict(request,y_unit="s"))
                results.append(dict(source=path.name,axis=axis,status=result["status"]))
        for i, header in enumerate(("磁矩 (M)", "乙 (fM) [mM]", "乙 (单位：XYZ) [mM]", "乙 (M) [mM]")):
            path = self.table(f"doubt{i}",[T,header],[[0,1],[1,2]])
            self.blocked(path,dict(data_kind="SIMULATED",x=T,y=header,y_unit="mM"))
        write(self.directory/"controls.json",results)

    def test_single_axes_and_errors(self):
        cases = []
        for i, micro in enumerate(("μM","µM","uM","μＭ")):
            x, y, h = f"横坐标 [{micro}]", f"纵坐标 [{micro}]", "半宽 [mM]"
            path = self.table(f"axis{i}", [x,y,h], [[0,1,.1],[2,3,.2]])
            request = dict(data_kind="SIMULATED", x=x, y=y)
            for key in ("x_unit", "y_unit"):
                issues = self.blocked(path, dict(request, **{key:"mM"}))
                self.assertEqual(issues[0]["code"], "UNIT_CONFLICT")
                self.assertIn(key, issues[0]["location"])
                cases.append(issues)
            error = dict(request, error_column=h, error_source="模拟仪器记录", error_definition="逐点绝对半宽")
            issues = self.blocked(path,error)
            self.assertEqual(issues[0]["code"], "ERROR_UNIT")
            self.assertEqual(len(issues[0]["columns"]),2)
            self.blocked(path,dict(error,error_unit=micro))
            self.blocked(path,dict(error,y_unit="mM",error_unit="mM"))
            wide_h = "半宽［μM］"
            wide = self.table(f"wide_h{i}",[x,"响应 [mM]",wide_h], [[0,1,.1],[2,3,.2]])
            issues = self.blocked(wide,dict(error,y="响应 [mM]",error_column=wide_h,error_unit="mM"))
            self.assertEqual(issues[0]["code"],"UNIT_CONFLICT")
            self.assertEqual(issues[0]["columns"][-1]["header"],wide_h)
            good_h = "半宽 [uM]"
            other = self.table(f"ok{i}",[x,y,good_h],[[0,1,.1],[2,3,.2]])
            result = self.cli(other,dict(error,error_column=good_h))
            self.assertEqual(result["status"], "PLAN_READY")
            self.assertEqual(result["plan"]["data_analysis"]["rows"][1]["h"],.2)
        write(self.directory/"single-axes.json",cases)

    def test_workbook_units(self):
        entries = parts()
        key="xl/sharedStrings.xml"
        entries[key]=entries[key].replace(" [N]</t></r>", " [mM]</t></r>").replace(
            "复测 [N]","复测 [µM]").replace("半宽 [N]","半宽 [uM]")
        path=self.directory/"SIMULATED_nonA1.xlsx"
        path.write_bytes(workbook(entries))
        base = dict(**REGION, data_kind="SIMULATED",x=BOOK_AXES["x"],y="力 [mM]")
        scan = prepare(path,REGION)["source"]
        self.assertEqual(scan["headers"][3],"力 [mM]")
        req = dict(base,y=["力 [mM]","复测 [µM]"],y_quantity="浓度",labels=["一","二"],y_unit="mM")
        issues = self.blocked(path,req)
        self.assertIn("G4",issues[0]["location"])
        self.assertEqual([c["header_cell"] for c in issues[0]["columns"]],["F4","G4"])
        self.blocked(path,dict(base,x="复测 [µM]",x_unit="mM"))
        self.blocked(path,dict(base,y_unit="uM"))
        self.blocked(path,dict(base,error_column="半宽 [uM]",error_source="模拟记录",error_definition="同单位绝对半宽"))
        write(self.directory/"unit-issues.json",issues)

    def test_c4_c5_and_prefill(self):
        plain=(ROOT/"examples/SIMULATED_calibration.csv").read_text("utf8")
        c4=self.directory/"SIMULATED_C4.csv"
        c5=self.directory/"SIMULATED_C5.csv"
        c4.write_text(plain.replace("S3,标准,3,0.249","S3,标准 ,3,0.349"),"utf8")
        c5.write_text(plain.replace("S3,标准,3,0.249","S3,标准,3,0.349"),"utf8")
        original=self.cli(c4,CAL)
        self.assertIsNone(original["plan"])
        self.assertEqual(original["status"],"NEEDS_CONFIRMATION")
        warning=original["diagnostics"][0]
        self.assertEqual(warning["similar_roles"],[dict(role="标准 ",count=1,source_rows=[8])])
        self.assertEqual(warning["standard_rows"],[3,4,6,9,10,11])
        self.assertEqual([r["source_row"] for r in warning["excluded_rows"]],[2,5,7,8])
        studio=Studio(c4,runs=self.runs)
        seed=prefill(studio,CAL)
        self.assertIsNone(seed["plan_id"])
        self.assertTrue(seed["pending_roles"])
        self.assertIsNone(studio.current)
        with self.assertRaises(ChoiceError) as exc:
            studio.offer(studio.session_id,CAL)
        self.assertEqual(exc.exception.diagnostics,[warning])
        with self.assertRaises(ChoiceError):
            studio.save_style(studio.session_id,None,"模拟未确认")
        with self.assertRaises(ChoiceError):
            studio.confirm("wrong",None,"plan")
        self.assertFalse(self.runs.exists())
        accepted=acknowledge(CAL,warning)
        spec_file=self.directory/"SIMULATED_injected.json"
        write(spec_file,accepted)
        with self.assertRaises(ChoiceError):
            read_request(spec_file)
        with self.assertRaises(ChoiceError):
            prefill(studio,accepted)
        self.assertIsNone(studio.current)
        api=self.cli(c4,accepted,["--data-kind","SIMULATED","--x",CAL["x"],"--y",CAL["y"],
            "--fit","calibration","--fit-reason",CAL["fit_reason"],"--role-column","角色",
            "--standard-value","标准","--acknowledge-similar-roles","--similar-roles-sha256",accepted["similar_roles_sha256"]])
        control=self.cli(c5,CAL)
        for result,rows,intercept,score in ((api,[3,4,6,9,10,11],.0122857143,.99979195),
                                            (control,[3,4,6,8,9,10,11],.0260714286,.95723947)):
            fit=result["plan"]["data_analysis"]["calibration"]
            self.assertEqual(fit["standard_rows"],rows)
            self.assertAlmostEqual(fit["intercept"],intercept,places=9)
            self.assertAlmostEqual(fit["r_squared"],score,places=7)
        self.assertNotIn("similar_roles",control["plan"]["data_analysis"]["calibration"])
        current=studio.offer(studio.session_id,accepted)
        self.assertTrue(current["calibration"]["acknowledge_similar_roles"])
        folder=studio.confirm(current["token"],current["plan_id"],"plan")
        self.assertEqual(read(folder/"plan.json"),api["plan"])
        self.assertEqual(read(folder/"confirmation.json")["request"]["similar_roles_sha256"],
                         accepted["similar_roles_sha256"])
        self.assertEqual(revise_plan(api["plan"],dict(preset="mono"))["plan"]["data_analysis"],
                         api["plan"]["data_analysis"])
        self.assertEqual(prepare(c5,accepted)["diagnostics"][0]["code"],"ROLE_ACK_UNUSED")
        write(self.directory/"roles.json",dict(pending=original,accepted=api,control=control,seed=seed))

    def test_row_five_and_stale_acknowledgement(self):
        rows=[["STD",0,1],["STD",1,2],["QC",4,8],["std ",2,100],["STD",3,4],
              ["ＳＴＤ",4,200],["std ",3,100],["S\u200bTD",4,1]]
        path=self.table("physical",["角色","时间 [s]","响应 [V]"],rows)
        request=dict(CAL,x="时间 [s]",y="响应 [V]",standard_value="STD")
        warning=self.cli(path,request)["diagnostics"][0]
        self.assertEqual(warning["similar_roles"],[
            dict(role="std ",count=2,source_rows=[5,8]),dict(role="ＳＴＤ",count=1,source_rows=[7]),
            dict(role="S\u200bTD",count=1,source_rows=[9])])
        approved=acknowledge(request,warning)
        for edit in ({"acknowledge_similar_roles":1},{"acknowledge_similar_roles":False},
                     {"similar_roles_sha256":"0"*64},{"fit_reason":"新的线性依据"},
                     {"x":"响应 [V]","y":"时间 [s]"}):
            self.assertEqual(self.cli(path,{**approved,**edit})["status"],"REJECTED")
        for key in ("acknowledge_similar_roles","similar_roles_sha256"):
            self.assertEqual(self.cli(path,{k:v for k,v in approved.items() if k!=key})["status"],"REJECTED")
        other=self.directory/"SIMULATED_copy.csv"
        other.write_bytes(path.read_bytes())
        self.assertEqual(self.cli(other,approved)["status"],"REJECTED")
        studio=Studio(path,runs=self.runs,allow_native=True)
        current=studio.offer(studio.session_id,approved)
        folder=studio.confirm(current["token"],current["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(folder)["plan_id"],current["plan_id"])
            receipt=read(folder/"confirmation.json")
            del receipt["request"]["similar_roles_sha256"]
            (folder/"confirmation.json").write_text(json.dumps(receipt),"utf8")
            with self.assertRaises(ChoiceError):
                selection.revalidate(folder)
        path.write_bytes(path.read_bytes().replace(b"100",b"110"))
        self.assertEqual(self.cli(path,approved)["status"],"REJECTED")
        write(self.directory/"role-evidence.json",warning)

    def test_role_range_binding(self):
        entries=parts()
        entries[FIRST]=entries[FIRST].replace(">质控<",">标准 <")
        path=self.directory/"SIMULATED_range.xlsx"
        path.write_bytes(workbook(entries))
        request={**CAL,**BOOK_AXES,**REGION}
        warning=self.cli(path,request)["diagnostics"][0]
        self.assertEqual(warning["similar_roles"],[dict(role="标准 ",count=1,source_rows=[6])])
        approved=acknowledge(request,warning)
        self.assertEqual(self.cli(path,approved)["status"],"PLAN_READY")
        self.assertEqual(self.cli(path,dict(approved,cell_range="D4:I10"))["status"],"REJECTED")
        self.assertEqual(self.cli(path,dict(approved,sheet="读数 β"))["status"],"REJECTED")

    def test_confirmation_does_not_supply_missing_standards(self):
        for count in (0, 2):
            path = self.table(f"few{count}", ["角色",CAL["x"],CAL["y"]],
                              [["标准" if i<count else "标准 ",i,i+1] for i in range(4)])
            pending = self.cli(path,CAL)
            self.assertEqual(pending["status"],"NEEDS_CONFIRMATION")
            warning = pending["diagnostics"][0]
            self.assertEqual(len(warning["standard_rows"]),count)
            self.assertEqual(warning["similar_roles"][0]["count"],4-count)
            blocked = self.cli(path,acknowledge(CAL,warning))
            self.assertIsNone(blocked["plan"])
            self.assertEqual(blocked["diagnostics"][0]["code"],"INSUFFICIENT_STANDARDS")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record",type=Path)
    args=parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]],verbosity=2)
    RECORD=args.record.resolve()
    if RECORD.parent!=OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a fresh acceptance/P71/SIMULATED_* directory")
    RECORD.mkdir(parents=True,exist_ok=False)
    with (RECORD/"tests.log").open("x",encoding="utf8") as out:
        result=unittest.TextTestRunner(stream=out,verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(TrustChecks))
    write(RECORD/"result.json",dict(kind="SIMULATED",tests=result.testsRun,blocked=BLOCKED,
                                  native_execution="NOT_EXECUTED",errors=len(result.errors),failures=len(result.failures)))
    print((RECORD/"tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and not BLOCKED else 1)
