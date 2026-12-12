"""SIMULATED P5 tests for absolute Y half-widths and ordered parent series."""
import argparse
from contextlib import redirect_stdout
import csv
from decimal import Decimal
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / "acceptance/P5"
DEMO = "examples/SIMULATED_half_width.csv"
FILES = (
    "studio/source.py", "studio/plan.py", "studio/half_width.py", "studio/agent_entry.py",
    "studio/selection.py", "studio/calibration.py", DEMO, "tests/test_p5_offline.py",
    "tests/test_p1_offline.py", "tests/test_p2_offline.py", "tests/test_p3_offline.py",
    "tests/test_p4_offline.py",
)
RECORD = None
COMMANDS = []
ATTEMPTS = []


def audit(event, args):
    if event == "import" and args[0].lower().startswith((
        "studio.native", "studio.guard", "originpro", "originext", "origin_tools",
        "pyorigin", "doctor", "psutil", "win32com", "comtypes", "pythoncom",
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

from studio.agent_entry import main, prepare, revise_plan
from studio.selection import ChoiceError, Studio

X, Y, H = "位移 [mm]", "载荷 [N]", "容差半宽 [N]"
SOURCE = "SIMULATED 逐点仪器读数附表，容差列"
DEFINITION = "载荷的同单位对称绝对半宽，端点为 Y±h"
BASE = dict(data_kind="SIMULATED", x=X, y=Y)
WIDTH = dict(**BASE, error_column=H, error_source=SOURCE, error_definition=DEFINITION)
HEADER = f"序号,{H},备注,{Y},复核半宽 [N],{X}\n"
TABLE = HEADER + (
    'A,0.00,"跨行\n备注",-1.25,0.03,0\n'
    "B,0.08,,0,0.05,3\n"
    "C,.125,,1.2,0.04,3\n"
    "D,1e-2,,+2.50,0.03,5\n"
    "E,0.4,,1.50,0.02,5\n"
    "F,+0.25,,0.05,0.01,3\n"
    "G,0.03,,-.1,0.04,2\n"
    "H,0.06,,-2,0.00,0\n"
)
ORACLE = [
    [2, "0", "-1.25", "0.00"], [4, "3", "0", "0.08"], [5, "3", "1.2", ".125"],
    [6, "5", "+2.50", "1e-2"], [7, "5", "1.50", "0.4"], [8, "3", "0.05", "+0.25"],
    [9, "2", "-.1", "0.03"], [10, "0", "-2", "0.06"],
]
TWO = [dict(start=2, end=6, label="加载"), dict(start=7, end=10, label="卸载")]
THREE = [dict(start=2, end=4, label="阶段甲"), dict(start=5, end=7, label="阶段乙"),
         dict(start=8, end=10, label="阶段丙")]
REASON = "按记录顺序连接同一阶段的相邻读数"


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def read(path):
    return json.loads(path.read_text("utf-8"))


def digest(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()


def manifest():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


class HalfWidths(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        else:
            temp = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.folder = Path(temp.name)
        self.path = self.folder / "SIMULATED_载荷回扫.csv"
        self.path.write_text(TABLE, "utf-8-sig")
        self.runs = self.folder / "runs"

    def compare_cli(self, request, args):
        command = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "studio.agent_entry",
                   str(self.path), *args]
        COMMANDS.append(command)
        command_result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf8", timeout=20)
        self.assertEqual(command_result.returncode, 0, command_result.stdout + command_result.stderr)
        result = prepare(self.path, request)
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")
        self.assertEqual(json.loads(command_result.stdout), result)
        self.assertEqual(result["status"], "PLAN_READY")
        return result

    def check_rows(self, rows, offer):
        self.assertEqual(len(rows), len(ORACLE))
        for index, (row, expected) in enumerate(zip(rows, ORACLE, strict=True)):
            self.assertEqual([row["source_row"], row["x_text"], row["y_text"], row["h_text"]], expected)
            line, x, y, h = expected
            self.assertEqual([row["x"], row["y"], row["h"]], [float(x), float(y), float(h)])
            for key, actual in (("lower", Decimal(y)-Decimal(h)), ("upper", Decimal(y)+Decimal(h))):
                self.assertTrue(math.isclose(row[key], float(actual), abs_tol=1e-15, rel_tol=1e-15))
            self.assertEqual(offer["rows"][index], [line, float(x), float(y), float(h), row["lower"], row["upper"]])

    def test_all_bindings(self):
        save(self.folder / "oracle.json", ORACLE)
        studio = Studio(self.path, runs=self.runs)
        for parts, ranges, preset in ((None, [(1,8)], "clean"), (TWO, [(1,4),(5,8)], "mono"),
                                      (THREE, [(1,2),(3,5),(6,8)], "talk")):
            for kind in ("scatter", "line", "linesymbol"):
                with self.subTest(kind=kind, count=len(ranges)):
                    choice = dict(WIDTH, kind=kind, preset=preset)
                    args = ["--data-kind", "SIMULATED", "--x", X, "--y", Y, "--kind", kind,
                            "--error-column", H, "--error-source", SOURCE,
                            "--error-definition", DEFINITION, "--preset", preset]
                    if parts:
                        choice["segments"] = parts
                        args.extend(["--segments", json.dumps(parts)])
                    if kind != "scatter":
                        choice.update(connect=True, connect_reason=REASON)
                        args.extend(["--connect", "--connect-reason", REASON])
                    api = self.compare_cli(choice, args)
                    plan = api["plan"]
                    data, chart = plan["data_analysis"], plan["chart_semantics"]
                    self.assertEqual(data["model"], "none")
                    self.assertEqual(chart["error_column"], 2)
                    self.assertEqual(chart["kind"], kind)
                    self.assertEqual(chart["connect"], kind != "scatter")
                    self.assertEqual(chart["series"], len(ranges))
                    self.assertEqual(data["error"]["header"], H)
                    self.assertEqual(data["error"]["unit"], data["y"]["unit"])
                    self.assertEqual(data["error"]["unit_source"], "header")
                    self.assertEqual(data["error"]["source"], SOURCE)
                    self.assertEqual(data["error"]["definition"], DEFINITION)
                    self.assertEqual(data["error"]["kind"], "symmetric_absolute_y_half_width")
                    offer = studio.offer(studio.session_id, choice)
                    self.check_rows(data["rows"], offer)
                    self.assertEqual(offer["error"], data["error"])
                    self.assertEqual(offer["error_bindings"], data["error_bindings"])
                    slots = offer["style"].get("series", [offer["style"]])
                    for i, (binding, bounds, style) in enumerate(zip(data["error_bindings"], ranges, slots,
                                                                     strict=True), 1):
                        first, last = bounds
                        lines = [row[0] for row in ORACLE[first-1:last]]
                        parent = f"s{i}" if parts else "y1"
                        self.assertEqual(binding, dict(id=f"e{i}", parent_id=parent, parent_plot=2*i-1,
                                                       error_plot=2*i, y_column=4, error_column=2,
                                                       first=first, last=last, start=lines[0], end=lines[-1],
                                                       source_rows=lines))
                        if parts:
                            self.assertEqual(chart["legend"][i-1]["id"], parent)
                            self.assertEqual(style["id"], parent)
                        self.assertEqual(style["color"], style["error_color"])
                    folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
                    self.assertEqual(read(folder/"plan.json"), plan)
                    self.assertEqual(read(folder/"evidence.json")["native_execution"], "NOT_EXECUTED")
                    self.assertEqual((folder/"input_snapshot.csv").read_bytes(), self.path.read_bytes())
                    with (folder/"rows.csv").open(encoding="utf-8-sig", newline="") as stream:
                        self.assertEqual(list(csv.reader(stream)), [["source_row","x","y","h"]] +
                                         [[str(n), x, y, h] for n,x,y,h in ORACLE])
                    save(self.folder / f"{kind}-{len(ranges)}.json", dict(
                        argv=args, cli_equals_api=True, api=api, offer={k:v for k,v in offer.items() if k!="token"}))

    def rejected(self, request, location, code=None):
        result = prepare(self.path, request)
        output = io.StringIO()
        with redirect_stdout(output):
            exit_code = main([str(self.path), "--request", json.dumps(request)])
        self.assertEqual(json.loads(output.getvalue()), result)
        self.assertEqual(exit_code, 2)
        self.assertEqual(result["status"], "REJECTED")
        self.assertIsNone(result["plan"])
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")
        self.assertTrue(any(location in issue["location"] for issue in result["diagnostics"]), result)
        if code:
            self.assertIn(code, [issue["code"] for issue in result["diagnostics"]])
        studio = Studio(self.path, runs=self.runs)
        with self.assertRaises(ChoiceError):
            studio.offer(studio.session_id, request)
        self.assertIsNone(studio.current)
        return dict(request=request, diagnostics=result["diagnostics"], status=result["status"])

    def test_semantic_rejections(self):
        invalid = []
        for key in ("error_source", "error_definition", "error_column"):
            invalid.append(({k:v for k,v in WIDTH.items() if k!=key}, key))
        for changes, field in (
            (dict(error_column=X),"error_column"), (dict(error_column=Y),"error_column"),
            (dict(error_column="Other"),"error_column"), (dict(error_source="待补充"),"error_source"),
            (dict(error_source="　"),"error_source"), (dict(error_source="未知来源"),"error_source"),
            (dict(error_definition="half-width"),"error_definition"), (dict(error_unit="mN"),"error_unit"),
            (dict(y=[Y,"复核半宽 [N]"], y_quantity="载荷", labels=["A","B"]),"y"),
            (dict(fit="calibration", fit_reason="线性响应", all_standards=True),"fit"),
            (dict(weight=H),"weight"), (dict(segments=TWO[::-1]),"segments"),
            (dict(kind="line"),"kind"), (dict(kind="linesymbol",connect=True),"connect_reason"),
            (dict(connect=True),"connect"), (dict(error_bars=True),"error_bars"),
            (dict(error_mode="relative"),"error_mode"), (dict(x_error=H),"x_error"),
        ):
            invalid.append(({**WIDTH, **changes}, field))
        for name in ("标准差", "SEM", "95% CI", "SD", "权重", "相对误差", "非对称半宽",
                     "全宽", "相对百分比", "relative uncertainty", "标准误差", "Y 读数的 2%"):
            invalid.append((dict(WIDTH, error_definition=f"{name} 作为绝对半宽"), "error_definition"))
        for key in ("error_source","error_definition"):
            invalid.append((dict(WIDTH, **{key:"？"}), key))
        outcomes = []
        for request, location in invalid:
            with self.subTest(request=request):
                outcomes.append(self.rejected(request, location))
        save(self.folder/"semantic.json", outcomes)
        self.assertFalse(self.runs.exists())

    def test_bad_cells_and_headers(self):
        results = []
        for value, code in (("", "MISSING_VALUE"), ("-0.01", "ERROR_NEGATIVE"), ("NaN","NUMBER"),
                            ("inf","NUMBER"), ("1e400","NUMBER_PRECISION")):
            with self.subTest(value=value):
                self.path.write_text(TABLE.replace("E,0.4,", f"E,{value},"), "utf8")
                results.append(self.rejected(WIDTH, "row[7].column[2]", code))
        for y in ("1e308","-1e308"):
            self.path.write_text(TABLE.replace("E,0.4,,1.50,", f"E,1e308,,{y},"), "utf8")
            results.append(self.rejected(WIDTH, "row[7].column[2]", "ERROR_BOUNDS"))
        for header in ("相对误差 [N]", "SD [N]", "标准误 [N]", "上界 [N]", "置信区间 [N]",
                       "半宽 [mN]", "半宽 [N] (kN)", "半宽 [%]"):
            with self.subTest(header=header):
                self.path.write_text(TABLE.replace(H, header), "utf8")
                result = self.rejected(dict(WIDTH, error_column=header), "column[2]")
                results.append(result)
        save(self.folder/"invalid.json", results)

    def test_incomplete_and_one_sided_descriptions(self):
        definitions = (
            "只显示正向半宽", "未知半宽", "只画负方向的半宽", "positive half-width only",
            "相对 Y 半宽", "相对标准不确定度作为 Y 半宽", "相对的误差半宽",
            "半宽定义未知", "半宽含义待确认", "未定义的半宽", "不是绝对 Y 半宽", "不采用半宽",
            "这列不是半宽，是上下限之差", "not a half-width", "not an absolute Y half-width",
            "undefined half-width", "half-width not specified", "upper bound, not symmetric half-width",
            "上下半宽不同", "正负半宽不等", "单侧半宽", "仅上侧半宽", "one-sided half-width",
            "用作半宽的正负误差不同", "single sided Y half-width", "负向半宽", "仅下侧半宽",
        )
        sources = (
            "半宽来源不明", "来源不明", "半宽来源待补充", "未说明来源", "source unknown",
            "not supplied", "unknown", "数据来源暂缺", "来源待确认", "仅给出负方向", "one-sided",
        )
        results = []
        for key, values in (("error_source", sources), ("error_definition", definitions)):
            for value in values:
                with self.subTest(field=key, value=value):
                    request = {**WIDTH, "segments": TWO, key: value}
                    results.append(self.rejected(request, key))
        for name in ("单向误差", "仅下侧半宽", "h_undefined", "one-sided", "正向半宽", "相对 Y 半宽"):
            with self.subTest(header=name):
                header = name + " [N]"
                self.path.write_text(TABLE.replace(H, header), "utf-8")
                results.append(self.rejected(dict(WIDTH, error_column=header), "error_column"))
        self.assertFalse(self.runs.exists())
        save(self.folder/"conflicts.json", results)

    def test_symmetric_and_negated_controls(self):
        valid = [
            "正负双向对称绝对半宽", "已给定对称绝对半宽，不作权重", "h 是绝对半宽，不是相对误差",
            "symmetric absolute Y half-width, not SD or SEM", "上下边界按 Y±h 计算",
            "absolute half-width with the same unit as Y", "对称绝对半宽，不是单侧半宽",
            "equal positive and negative half-widths", "仪器提供的对称绝对半宽，非相对误差",
        ]
        studio = Studio(self.path, runs=self.runs)
        results = []
        for definition in valid:
            with self.subTest(definition=definition):
                request = dict(WIDTH, segments=TWO, error_definition=definition)
                receipt = self.compare_cli(request, ["--request", json.dumps(request)])
                offer = studio.offer(studio.session_id, request)
                folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
                self.assertEqual(read(folder/"plan.json"), receipt["plan"])
                self.assertEqual(offer["error"]["definition"], definition)
                results.append(dict(definition=definition, plan_id=offer["plan_id"], folder=folder.name))
        save(self.folder/"controls.json", results)

    def test_half_width_resolution(self):
        cases = [
            ("1e14", "1e-12", True, True),
            ("-1e14", "1e-12", True, True),
            ("1", "1e-16", False, True),
            ("-1", "1e-16", True, False),
            ("1e14", "0", True, True),
            ("-1", "0", True, True),
            ("1", "1.2e-16", False, False),
            ("-1", "1.2e-16", False, False),
        ]
        observations = []
        for y_text, h_text, lower_equal, upper_equal in cases:
            with self.subTest(y=y_text, h=h_text):
                self.path.write_text(HEADER + f"A,{h_text},,{y_text},0,0\nB,0.1,,2,0,1\n", "utf8")
                y, h = float(y_text), float(h_text)
                self.assertEqual((y-h == y, y+h == y), (lower_equal, upper_equal))
                if h > 0 and (lower_equal or upper_equal):
                    result = self.rejected(WIDTH, "row[2].column[2]", "ERROR_RESOLUTION")
                else:
                    api = self.compare_cli(WIDTH, ["--request", json.dumps(WIDTH)])
                    row = api["plan"]["data_analysis"]["rows"][0]
                    self.assertEqual((row["h_text"], row["y_text"]), (h_text, y_text))
                    self.assertEqual((row["lower"], row["upper"]), (y-h, y+h))
                    result = dict(status=api["status"], row=row)
                observations.append(dict(y_text=y_text, h_text=h_text, lower_equal=lower_equal,
                                         upper_equal=upper_equal, result=result))
        save(self.folder/"resolution.json", observations)

    def test_explicit_units_and_zero(self):
        self.path.write_text(TABLE.replace(H, "h"), "utf8")
        missing = prepare(self.path, dict(WIDTH, error_column="h"))
        self.assertEqual(missing["status"], "NEEDS_CONFIRMATION")
        self.assertIsNone(missing["plan"])
        request = dict(WIDTH, error_column="h", error_unit="N",
                       error_definition="同单位绝对半宽，不是标准差或权重")
        result = prepare(self.path, request)
        self.assertEqual(result["status"], "PLAN_READY", result["diagnostics"])
        plan = result["plan"]
        self.assertEqual(plan["data_analysis"]["error"]["unit_source"], "request")
        self.assertEqual(revise_plan(plan, {"preset":"talk"})["status"], "PLAN_READY")
        self.path.write_text(HEADER + "A,0,,0,0,0\n", "utf8")
        one = prepare(self.path, WIDTH)
        self.assertEqual(one["status"], "OFFLINE_ONLY")
        row = one["plan"]["data_analysis"]["rows"][0]
        self.assertEqual((row["h"],row["lower"],row["upper"]), (0,0,0))
        self.path.write_text(TABLE.replace(H,"幅度 [℃]").replace(Y,"温度 [°C]"),"utf8")
        aliases = prepare(self.path, dict(WIDTH, error_column="幅度 [℃]", y="温度 [°C]"))
        self.assertEqual(aliases["plan"]["data_analysis"]["error"]["unit"], "°C")
        save(self.folder/"explicit.json", dict(missing=missing, confirmed=result, one=one, aliases=aliases))

    def test_preservation_and_revisions(self):
        studio = Studio(self.path, runs=self.runs)
        base = dict(WIDTH, segments=TWO)
        plan = prepare(self.path, base)["plan"]
        changes = []
        for key, value in (("error_source","模拟仪器证书 B"), ("error_definition","仪器给出的绝对半宽"),
                           ("error_column","复核半宽 [N]"), ("segments",THREE),
                           ("preset","mono"), ("formats",["pdf"])):
            with self.subTest(key=key):
                original = studio.offer(studio.session_id, base)
                choice = {**base, key:value}
                offered = studio.offer(studio.session_id, choice)
                with self.assertRaises(ChoiceError):
                    studio.confirm(original["token"], original["plan_id"], "plan")
                next_plan = prepare(self.path, choice)["plan"]
                self.assertNotEqual(next_plan["plan_id"], plan["plan_id"])
                self.assertEqual(next_plan["plan_id"], offered["plan_id"])
                self.assertEqual(next_plan["plan_id"], digest({
                    k:v for k,v in next_plan.items() if k not in ("plan_id","digests")}))
                self.assertEqual(next_plan["digests"], {k:digest(next_plan[k]) for k in plan["digests"]})
                groups = [k for k in plan["digests"] if plan[k] != next_plan[k]]
                revision = revise_plan(plan, {key:value})
                if key in ("preset","formats"):
                    self.assertEqual(groups, ["appearance" if key=="preset" else "delivery"])
                    self.assertEqual(revision["plan"], next_plan)
                else:
                    self.assertEqual(revision["status"], "REJECTED")
                changes.append(dict(key=key, groups=groups, old=plan["plan_id"], new=next_plan["plan_id"]))
        self.path.write_text(TABLE.replace("C,.125","C,.222"),"utf8")
        with self.assertRaises(ChoiceError):
            studio.confirm(offered["token"],offered["plan_id"],"plan")
        self.assertEqual(revise_plan(plan, {"preset":"talk"})["status"], "REJECTED")
        self.assertFalse(self.runs.exists())
        save(self.folder/"changes.json", changes)

    def test_demo_and_no_error_path(self):
        path = ROOT / DEMO
        info = prepare(path)["source"]
        request = dict(data_kind="SIMULATED", x="温度 [K]", y="电压 [mV]",
                       segments=info["columns"][0]["segment_candidates"])
        plain = prepare(path, request)["plan"]
        self.assertEqual(plain["compiler_version"], "P3")
        self.assertEqual(plain["data_analysis"]["error_bindings"], [])
        self.assertNotIn("h", plain["data_analysis"]["rows"][0])
        paired = prepare(path, dict(request, error_column="半宽 [mV]", error_source=SOURCE,
                                    error_definition="与电压同单位的对称绝对半宽"))["plan"]
        self.assertEqual(paired["compiler_version"], "P5")
        self.assertEqual(paired["data_analysis"]["rows"][4]["h"], .07)
        self.assertEqual(paired["data_analysis"]["rows"][5]["h"], .08)
        save(self.folder/"demo.json", dict(plain=plain, paired=paired))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    RECORD = args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a fresh acceptance/P5/SIMULATED_* directory")
    RECORD.mkdir(parents=True, exist_ok=False)
    before = manifest()
    with (RECORD / "tests.log").open("x", encoding="utf8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(HalfWidths))
    summary = dict(version="P5", data_kind="SIMULATED", files=before, stable=before == manifest(),
                   tests=result.testsRun, failures=[test.id() for test, _ in result.failures],
                   errors=[test.id() for test, _ in result.errors], monitored_attempts=ATTEMPTS,
                   native_execution="NOT_EXECUTED", cli_invocations=len(COMMANDS))
    save(RECORD / "build.json", summary)
    print((RECORD / "tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and summary["stable"] and not ATTEMPTS else 1)
