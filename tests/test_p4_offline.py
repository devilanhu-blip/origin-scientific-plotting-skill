"""SIMULATED P4 standard selection, arithmetic and offline confirmation."""
import argparse
import csv
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / "acceptance/P4"
DEMO = "examples/SIMULATED_calibration.csv"
FILES = ("studio/source.py", "studio/plan.py", "studio/calibration.py", "studio/agent_entry.py",
         "studio/selection.py", DEMO, "tests/test_p4_offline.py",
         "tests/test_p1_offline.py", "tests/test_p2_offline.py", "tests/test_p3_offline.py")
RECORD = None
CLI = []
ATTEMPTS = []


def audit(event, args):
    if event == "import" and args[0].lower().startswith((
        "studio.native", "studio.guard", "originpro", "originext", "origin_tools", "pyorigin",
        "doctor", "psutil", "win32com", "comtypes", "pythoncom",
    )):
        ATTEMPTS.append([event, args[0]])
    elif event == "subprocess.Popen":
        if CLI and args[1] in (CLI[-1], subprocess.list2cmdline(CLI[-1])):
            return
        ATTEMPTS.append([event])
    elif event.startswith(("os.startfile", "os.system", "socket.connect", "ctypes.dlopen", "winreg.")):
        ATTEMPTS.append([event])
    else:
        return
    raise AssertionError(ATTEMPTS[-1])


if __name__ == "__main__":
    sys.addaudithook(audit)

from studio.agent_entry import prepare, revise_plan
from studio.selection import Studio, ChoiceError


X, Y = "浓度 [mg/L]", "吸光度 [1]"
WHY = "实验方法规定在标准范围内响应与浓度近似线性，使用全部标准点。"
BASIC = dict(x=X, y=Y, data_kind="SIMULATED")
MIXED = dict(**BASIC, fit="calibration", fit_reason=WHY, role_column="角色", standard_value="标准")
ALL = dict(**BASIC, fit="calibration", fit_reason=WHY, all_standards=True)
TABLE = (
    f"编号,{Y},角色,备注,{X}\n"
    'B,0.003,空白,"跨行\n备注",0\n'
    "A,0.020,标准,,0\n"
    "Q1,0.7,质控,,1.2\n"
    "B1,.39,标准,,+2\n"
    "U,0.31,未知样,,\n"
    "C,2.3e-1,标准,,1\n"
    "Q2,.51,质控,,2.7\n"
    "D,0.62,标准,,3\n"
    "T,0.48,标准 ,保留尾部空格,2.9\n"
)
STANDARDS = [[4, "0", "0.020"], [6, "+2", ".39"], [8, "1", "2.3e-1"], [10, "3", "0.62"]]


def read(path):
    return json.loads(path.read_text("utf8"))


def save(path, data):
    with path.open("x", encoding="utf8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2, allow_nan=False)


def digest(data):
    return sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def manifest():
    return {f: sha256((ROOT / f).read_bytes()).hexdigest() for f in FILES}


def oracle(rows):
    """Pairwise differences for a small independent exact reference."""
    x = [Fraction(row[1]) for row in rows]
    y = [Fraction(row[2]) for row in rows]
    pairs = [(i, j) for i in range(len(rows)) for j in range(i)]
    slope = sum((x[i]-x[j])*(y[i]-y[j]) for i, j in pairs) / sum((x[i]-x[j])**2 for i, j in pairs)
    intercept = (sum(y) - slope * sum(x)) / len(rows)
    fitted = [slope * value + intercept for value in x]
    errors = [a-b for a, b in zip(y, fitted, strict=True)]
    total = sum((v-sum(y)/len(y))**2 for v in y)
    score = 1 - sum(e*e for e in errors)/total if total else None
    return dict(slope=float(slope), intercept=float(intercept), fitted=list(map(float, fitted)),
                residuals=list(map(float, errors)), r_squared=float(score) if score is not None else None)


class Calibration(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD is None:
            temp = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.folder = Path(temp.name)
        else:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        self.path = self.folder / "SIMULATED_混合表 β.csv"
        self.path.write_text(TABLE, "utf-8-sig")
        self.runs = self.folder / "runs"

    def compare_cli(self, path, request, tag, options=None):
        if options is None:
            options = ["--request", json.dumps(request)]
        cmd = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "studio.agent_entry", str(path), *options]
        CLI.append(cmd)
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf8", timeout=15)
        api = prepare(path, request)
        self.assertEqual(json.loads(result.stdout), api)
        self.assertEqual(result.returncode, 2 if api["status"] == "REJECTED" else 0)
        self.assertEqual(api["native_execution"], "NOT_EXECUTED")
        save(self.folder / f"{tag}.json", dict(argv=cmd[1:], status=result.returncode, receipt=api))
        return api

    def keep_similar_excluded(self, path, request):
        pending = prepare(path, request)
        self.assertEqual(pending["status"], "NEEDS_CONFIRMATION")
        self.assertIsNone(pending["plan"])
        warning = pending["diagnostics"][0]
        self.assertEqual(warning["code"], "SIMILAR_ROLES")
        return dict(request, acknowledge_similar_roles=True,
                    similar_roles_sha256=warning["similar_roles_sha256"])

    def check_arithmetic(self, fit, standards):
        reference = oracle(standards)
        for key, value in reference.items():
            self.assertEqual(fit[key], value, key)
        self.assertEqual(fit["n"], len(standards))
        self.assertEqual(fit["degrees_of_freedom"], fit["n"]-2)
        self.assertEqual(fit["standard_rows"], [line for line, *_ in standards])
        self.assertTrue(fit["recheck"]["passed"])
        self.assertEqual(fit["weights"], "none")
        self.assertFalse(fit["fixed_intercept"])
        self.assertEqual((fit["slope_unit"], fit["intercept_unit"]), ("L/mg", "1"))
        return reference

    def test_mixed_table(self):
        reviewed = self.keep_similar_excluded(self.path, MIXED)
        api = self.compare_cli(self.path, reviewed, "mixed", [
            "--x", X, "--y", Y, "--data-kind", "SIMULATED", "--fit", "calibration",
            "--fit-reason", WHY, "--role-column", "角色", "--standard-value", "标准",
            "--acknowledge-similar-roles", "--similar-roles-sha256", reviewed["similar_roles_sha256"]])
        self.assertEqual(api["status"], "PLAN_READY")
        plan = api["plan"]
        data = plan["data_analysis"]
        self.assertEqual((data["model"], data["row_count"]), ("linear", 9))
        self.assertEqual([r["source_row"] for r in data["source_rows"]], [2,4,5,6,7,8,9,10,11])
        with self.path.open(encoding="utf-8-sig", newline="") as stream:
            original = list(csv.reader(stream))
        self.assertEqual(data["headers"], original[0])
        self.assertEqual([r["cells"] for r in data["source_rows"]], original[1:])
        self.assertEqual(data["source_rows"][4]["cells"][4], "")
        self.assertEqual([[r["source_row"],r["x_text"],r["y_text"]] for r in data["rows"]], STANDARDS)
        fit = data["calibration"]
        self.assertEqual([r["source_row"] for r in fit["excluded_rows"]], [2,5,7,9,11])
        for row in data["source_rows"]:
            self.assertEqual(row["included"], row["role"] == "标准")
            self.assertEqual(bool(row["exclusion_reason"]), not row["included"])
        self.assertEqual(fit["x_range"], [0,3])
        self.assertEqual(fit["slope"], .196)
        self.assertEqual(fit["intercept"], .021)
        self.assertEqual(fit["r_squared"], 9604/9645)
        self.assertEqual(fit["residuals"], [-.001,-.023,.013,.011])
        save(self.folder / "oracle.json", self.check_arithmetic(fit, STANDARDS))
        self.assertEqual(plan["chart_semantics"]["standard_rows"], [4,6,8,10])
        self.assertEqual(plan["chart_semantics"]["series"], 1)
        self.assertFalse(plan["chart_semantics"]["connect"])
        self.assertFalse(plan["execution"]["native_authorized"])
        studio = Studio(self.path, runs=self.runs)
        offer = studio.offer(studio.session_id, reviewed)
        self.assertEqual(offer["calibration"], fit)
        self.assertEqual(offer["rows"], [[line,float(x),float(y)] for line,x,y in STANDARDS])
        self.assertEqual(offer["style"]["fit_line"], plan["appearance"]["fit_line"])
        folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
        self.assertEqual(read(folder/"plan.json"), plan)
        self.assertFalse(read(folder/"confirmation.json")["native_authorized"])
        self.assertEqual((folder/"input_snapshot.csv").read_bytes(), self.path.read_bytes())
        with (folder/"rows.csv").open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(list(csv.reader(stream)), [["source_row","x","y"]] +
                             [[str(n),x,y] for n,x,y in STANDARDS])

    def test_all_standards_and_repeated_x(self):
        rows = [[2,"2","4"],[3,"1","2"],[4,"2","4.5"],[5,"0","1"]]
        self.path.write_text(f"{X},{Y}\n" + "".join(f"{x},{y}\n" for _,x,y in rows), "utf8")
        api = self.compare_cli(self.path, ALL, "all", [
            "--x", X, "--y", Y, "--data-kind", "SIMULATED", "--fit", "calibration",
            "--fit-reason", WHY, "--all-standards"])
        data = api["plan"]["data_analysis"]
        fit = data["calibration"]
        self.assertTrue(fit["all_standards"])
        self.assertIsNone(fit["role_column"])
        self.assertEqual(fit["excluded_rows"], [])
        self.assertTrue(all(r["included"] for r in data["source_rows"]))
        save(self.folder / "oracle.json", self.check_arithmetic(fit, rows))
        plain = prepare(self.path, BASIC)["plan"]
        self.assertEqual(plain["compiler_version"], "P1")
        self.assertEqual(plain["data_analysis"]["model"], "none")
        self.assertNotIn("calibration", plain["data_analysis"])
        self.assertEqual(plain["data_analysis"]["rows"], data["rows"])
        self.assertNotEqual(plain["plan_id"], api["plan"]["plan_id"])

    def test_bundled_calibration(self):
        result = self.compare_cli(ROOT / DEMO, MIXED, "demo")
        data = result["plan"]["data_analysis"]
        fit = data["calibration"]
        self.assertEqual(fit["standard_rows"], [3,4,6,8,9,10,11])
        rows = [[r["source_row"], r["x_text"], r["y_text"]] for r in data["rows"]]
        save(self.folder / "oracle.json", self.check_arithmetic(fit, rows))

    def test_constant_and_shifted_values(self):
        cases = {
            "constant": [(1,4),(2,4),(4,4)],
            "zero": [(0,0),(1,0),(2,0)],
            "offset": [(10**14,1),(10**14+1,3),(10**14+2,5)],
            "flat": [(-1,2),(0,1),(1,2)],
            "tiny": [("1e-180","2e-180"),("2e-180","4e-180"),("3e-180","6e-180")],
        }
        for tag, values in cases.items():
            with self.subTest(tag=tag):
                self.path.write_text(f"{X},{Y}\n" + "".join(f"{x},{y}\n" for x,y in values), "utf8")
                api = self.compare_cli(self.path, ALL, tag)
                fit = api["plan"]["data_analysis"]["calibration"]
                self.check_arithmetic(fit, [[line,str(x),str(y)] for line,(x,y) in enumerate(values,2)])
                if tag in ("constant","zero"):
                    self.assertEqual(api["status"], "OFFLINE_ONLY")
                    self.assertIsNone(fit["r_squared"])
                    self.assertTrue(fit["r_squared_reason"])
                    studio = Studio(self.path, runs=self.runs, allow_native=True)
                    offer = studio.offer(studio.session_id, ALL)
                    self.assertIn("R²", offer["native_issue"])
                    with self.assertRaises(ChoiceError):
                        studio.confirm(offer["token"], offer["plan_id"], "native")
                    self.assertFalse(self.runs.exists())

    def test_reject_unconfirmed_or_unsupported(self):
        options = [
            dict(all_standards=True), dict(all_standards=1), dict(all_standards=False),
            dict(fit_reason=""), dict(fit_reason=False), dict(fit_reason="不拟合"),
            dict(fit_reason="固定截距为零"), dict(fit_reason="采用加权回归"),
            dict(standard_value=""), dict(standard_value="不存在"), dict(role_column=X), dict(role_column=Y),
            dict(role_column="不存在"), dict(fit="linear"), dict(fit="none"), dict(kind="line",connect=True,
                 connect_reason="原始采集顺序"), dict(y=[X,Y]), dict(segments=[]), dict(connect=True),
            dict(weight=1), dict(fix_intercept=True), dict(intercept=0), dict(extrapolate=True),
            dict(inverse=True), dict(exclude=[4]), dict(x_range=[0,1]), dict(error_bars=True),
            dict(fit={"model":"calibration","weight":1}), dict(extra=True),
        ]
        requests = [{**MIXED, **change} for change in options]
        for field in ("fit","fit_reason","standard_value","role_column"):
            requests.append({k:v for k,v in MIXED.items() if k!=field})
        for i, request in enumerate(requests):
            with self.subTest(request=request):
                result = self.compare_cli(self.path, request, f"no-{i:02}")
                self.assertEqual(result["status"], "REJECTED")
                self.assertIsNone(result["plan"])
                self.assertTrue(result["diagnostics"][0]["location"])
                studio = Studio(self.path, runs=self.runs)
                with self.assertRaises(ChoiceError):
                    studio.offer(studio.session_id, request)
        self.assertFalse(self.runs.exists())

    def test_reject_invalid_observations(self):
        for i, (old, new, field) in enumerate((
            ("B1,.39,标准,,+2","B1,.39,标准,,","row[6].column[5]"),
            ("B1,.39,标准,,+2","B1,,标准,,+2","row[6].column[2]"),
            ("B1,.39,标准,,+2","B1,NaN,标准,,+2","row[6].column[2]"),
            ("U,0.31,未知样,,","U,0.31,,,","row[7].column[3]"),
            ("U,0.31,未知样,,","U,0.31,待确认,,","row[7].column[3]"),
        )):
            self.path.write_text(TABLE.replace(old,new),"utf8")
            result = self.compare_cli(self.path, MIXED, f"invalid-{i}")
            self.assertEqual(result["status"], "REJECTED")
            self.assertIn(field, result["diagnostics"][0]["location"])
        for i,(rows,code) in enumerate((("1,4\n2,5\n","INSUFFICIENT_STANDARDS"),
                                       ("2,7\n2,4\n2,3\n","RANK_DEFICIENT"),
                                       ("0,0\n1e-307,900\n2e-307,1800\n","FIT_NUMERIC"))):
            self.path.write_text(f"{X},{Y}\n"+rows, "utf8")
            result = self.compare_cli(self.path, ALL, f"reject-{i}")
            self.assertEqual(result["diagnostics"][0]["code"], code)
            self.assertIsNone(result["plan"])

    def test_revisions_and_confirmation(self):
        studio = Studio(self.path, runs=self.runs)
        reviewed = self.keep_similar_excluded(self.path, MIXED)
        base = prepare(self.path, reviewed)["plan"]
        for field, change in (("appearance", dict(preset="mono")), ("delivery", dict(formats=["pdf"]))):
            plan = revise_plan(base, change)["plan"]
            self.assertEqual(plan["data_analysis"], base["data_analysis"])
            self.assertEqual({k for k in base if base[k]!=plan[k]}, {field,"digests","plan_id"})
            self.assertEqual(plan["digests"], {k:digest(plan[k]) for k in base["digests"]})
            self.assertEqual(plan["plan_id"], digest({k:v for k,v in plan.items() if k not in ("plan_id","digests")}))
            save(self.folder / f"{field}.json", plan)
        prior = studio.offer(studio.session_id, reviewed)
        for change in (dict(fit_reason="方法明确指定线性响应"), dict(standard_value="质控"), dict(role_column="编号")):
            self.assertEqual(revise_plan(base, change)["status"], "REJECTED")
        other = studio.offer(studio.session_id, self.keep_similar_excluded(
            self.path, {**MIXED, "fit_reason":"方法明确指定线性响应"}))
        self.assertNotEqual(prior["plan_id"], other["plan_id"])
        with self.assertRaises(ChoiceError):
            studio.confirm(prior["token"], prior["plan_id"], "plan")
        self.path.write_text(TABLE.replace("U,0.31,未知样,,","U,0.31,标准,,1.5"),"utf8")
        with self.assertRaises(ChoiceError):
            studio.confirm(other["token"], other["plan_id"], "plan")
        studio.load(self.path)
        fresh = studio.offer(studio.session_id, self.keep_similar_excluded(self.path, MIXED))
        self.assertNotEqual(fresh["plan_id"], prior["plan_id"])
        self.assertEqual(fresh["calibration"]["standard_rows"], [4,6,7,8,10])
        with self.assertRaises(ChoiceError):
            studio.confirm(fresh["token"], fresh["plan_id"], "native")
        self.assertFalse(self.runs.exists())

    def test_explicit_fit_reason_conflicts(self):
        reject = [
            "No fit", "do not fit", "use weighted least squares",
            "Explicitly force intercept through the origin", "仅画散点，不允许拟合",
            "线性方法需要固定截距为零", "方法要求加权最小二乘", "本方法不支持线性模型",
            "按实验要求进行线性拟合并外推", "未提供依据", "只作散点",
            "线性拟合后反算未知样", "由标准曲线计算并反算样本", "强制通过原点", "无截距回归",
            "Use inverse prediction", "Use a zero intercept", "linear regression with weights",
            "fit and extrapolate", "no linear regression", "No justification provided",
            "calibration followed by back-calculation", "ｎｏ　ｆｉｔ", "不加权拟合但要求固定截距",
            "No model fit", "未经确认", "不拟合标准样",
        ]
        valid = [
            "不加权拟合，截距自由", "方法要求使用自由截距线性拟合，禁止外推",
            "unweighted linear fit with free intercept, no extrapolation",
            "不强制过原点，不进行加权或外推", "不使用加权最小二乘，要求自由截距直线拟合",
            "采用非加权直线，不固定截距，禁止外推和反算", "按方法进行线性拟合，不允许反算未知样",
            "Linear calibration without a fixed intercept", "Use OLS, do not force intercept through the origin",
            "Linear fit, no weights or extrapolation", "Use linear OLS, extrapolation is not allowed",
            "仅拟合标准点，不拟合未知样", "按标准方法拟合标准样，质控样不拟合",
            "do not fit unknown samples, use standards only", "No fitting of the unknown samples",
            "unweighted linear regression without weights and a fixed intercept",
        ]
        studio = Studio(ROOT / DEMO, runs=self.runs)
        cases = []
        for i, reason in enumerate(reject + valid):
            with self.subTest(reason=reason):
                request = {**MIXED, "fit_reason": reason}
                result = self.compare_cli(ROOT / DEMO, request, f"reason-{i:02}")
                if reason in reject:
                    self.assertEqual(result["status"], "REJECTED")
                    self.assertIsNone(result["plan"])
                    self.assertEqual(result["diagnostics"][0]["location"], "fit_reason")
                    with self.assertRaises(ChoiceError):
                        studio.offer(studio.session_id, request)
                    self.assertIsNone(studio.current)
                else:
                    self.assertEqual(result["status"], "PLAN_READY")
                    offer = studio.offer(studio.session_id, request)
                    self.assertEqual(offer["calibration"]["reason"], reason)
                    folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
                    self.assertEqual(read(folder / "plan.json"), result["plan"])
                cases.append(dict(reason=reason, status=result["status"], diagnostics=result["diagnostics"]))
        self.assertEqual(len(list(self.runs.iterdir())), len(valid))
        save(self.folder / "reasons.json", cases)

    def test_unresolved_role_is_not_an_exclusion(self):
        pending = ["待确认", "待补充", "待填写", "未确定", "角色不明", "？", "?", "TBD", "  ",
                   "未分类", " ＴＢＤ ", "未 确 定", "？ ？", "待核实", "未标注", "未分配"]
        known = ["未知样", "未知", "质控", "空白", "unknown", "STD ", "std", "ＳＴＤ"]
        options = dict(MIXED, x="质量 [mg]", y="电压 [mV]", standard_value="STD")
        cases = []
        for i, role in enumerate(pending + known):
            with self.subTest(role=role):
                path = self.folder / f"SIMULATED_role_{i:02}.csv"
                path.write_text("角色,质量 [mg],电压 [mV]\nSTD,0,0.02\nSTD,1,2.4\n"
                                f"{role},2,40\nSTD,3,6\nSTD,4,8\n", "utf8")
                request = options
                if role in ("STD ", "std", "ＳＴＤ"):
                    request = self.keep_similar_excluded(path, options)
                result = self.compare_cli(path, request, f"role-{i:02}")
                studio = Studio(path, runs=self.runs)
                if role in pending:
                    self.assertEqual(result["status"], "REJECTED")
                    self.assertIsNone(result["plan"])
                    diagnostic = result["diagnostics"][0]
                    self.assertEqual(diagnostic["code"], "ROLE_MISSING")
                    self.assertIn("row[4].column[1]", diagnostic["location"])
                    with self.assertRaises(ChoiceError):
                        studio.offer(studio.session_id, options)
                    self.assertIsNone(studio.current)
                else:
                    self.assertEqual(result["status"], "PLAN_READY")
                    offer = studio.offer(studio.session_id, request)
                    self.assertEqual(offer["calibration"]["standard_rows"], [2, 3, 5, 6])
                    folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
                    row = read(folder / "plan.json")["data_analysis"]["source_rows"][2]
                    self.assertEqual(row["role"], role)
                    self.assertFalse(row["included"])
                    self.assertTrue(row["exclusion_reason"])
                cases.append(dict(role=role, status=result["status"], diagnostics=result["diagnostics"]))
        self.assertEqual(len(list(self.runs.iterdir())), len(known))
        save(self.folder / "roles.json", cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    RECORD = args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a new acceptance/P4/SIMULATED_* directory.")
    RECORD.mkdir(parents=True, exist_ok=False)
    before = manifest()
    with (RECORD / "tests.log").open("x", encoding="utf8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Calibration))
    summary = dict(version="P4", data_kind="SIMULATED", files=before, stable=before == manifest(),
                   tests=result.testsRun, failures=[test.id() for test, _ in result.failures],
                   errors=[test.id() for test, _ in result.errors], monitored_attempts=ATTEMPTS,
                   native_execution="NOT_EXECUTED", cli_invocations=len(CLI))
    save(RECORD / "build.json", summary)
    print((RECORD / "tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and summary["stable"] and not ATTEMPTS else 1)
