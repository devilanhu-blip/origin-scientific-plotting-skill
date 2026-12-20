"""SIMULATED offline checks for ordered plots, stage proposals and explicit row ranges."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUTPUT = ROOT / "acceptance/P3"
EXAMPLE = "examples/SIMULATED_cycle.csv"
FILES = (
    "studio/source.py", "studio/plan.py", "studio/agent_entry.py", "studio/selection.py",
    EXAMPLE, "tests/test_p3_offline.py", "tests/test_p1_offline.py", "tests/test_p2_offline.py",
)
RECORD = None
ATTEMPTS = []
CLI_COMMANDS = []


def guard(event, args):
    if event == "import" and args[0].lower().startswith((
        "studio.native", "studio.guard", "originpro", "originext", "origin_tools",
        "pyorigin", "win32com", "pythoncom", "comtypes", "psutil", "doctor",
    )):
        ATTEMPTS.append([event, args[0]])
    elif event == "subprocess.Popen":
        if CLI_COMMANDS and args[1] in (CLI_COMMANDS[-1], subprocess.list2cmdline(CLI_COMMANDS[-1])):
            return
        ATTEMPTS.append([event])
    elif event.startswith(("winreg.", "os.system", "os.startfile", "ctypes.dlopen", "socket.connect")):
        ATTEMPTS.append([event])
    else:
        return
    raise AssertionError(f"Unexpected system operation: {ATTEMPTS[-1]}")


if __name__ == "__main__":
    sys.addaudithook(guard)

from studio.agent_entry import prepare, revise_plan
from studio.selection import ChoiceError, Studio

X = "位移 [mm]"
Y = "载荷 [N]"
Y2 = "参照 [N]"
Y3 = "复测 [N]"
SAMPLE = (
    f"备注,{Y2},行程,{Y},{X},{Y3}\n"
    '"跨\n行",9,加载,0.00,0,1\n'
    ",8,加载,2.5,3,4\n"
    ",7,加载,2.9,3,5\n"
    ",6,加载,4,5,6\n"
    ",5,卸载,3.75,5,7\n"
    ",4,卸载,1.5,2,8\n"
    ",3,卸载,1.1,2,9\n"
    ",2,卸载,0.25,0,10\n"
)
# A physical source line, X and the three columns in requested order, independent of the planner.
ORACLE = [
    [2, "0", "0.00", "1", "9"], [4, "3", "2.5", "4", "8"],
    [5, "3", "2.9", "5", "7"], [6, "5", "4", "6", "6"],
    [7, "5", "3.75", "7", "5"], [8, "2", "1.5", "8", "4"],
    [9, "2", "1.1", "9", "3"], [10, "0", "0.25", "10", "2"],
]
TWO = [dict(start=2, end=6, label="加载"), dict(start=7, end=10, label="卸载")]
THREE = [dict(start=2, end=4, label="初始"), dict(start=5, end=6, label="转折"),
         dict(start=7, end=10, label="恢复")]
REASON = "连续采样，按采集顺序连接同一行程内的相邻读数"


def spec(count=1, kind="linesymbol", **edits):
    options = dict(x=X, y=Y, data_kind="SIMULATED")
    if count > 1:
        options.update(y=[Y, Y3, Y2][:count], labels=["主通道", "复测", "参照"][:count], y_quantity="载荷")
    if kind != "scatter":
        options.update(kind=kind, connect=True, connect_reason=REASON if edits.get("segments")
                       else "连续采样，按原始记录顺序相连，保留转向和重复位移。")
    return {**options, **edits}


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False, ensure_ascii=False)


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def manifest():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


class OrderedPlots(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        else:
            temp = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.folder = Path(temp.name)
        self.path = self.folder / "SIMULATED_位移与载荷.csv"
        self.path.write_text(SAMPLE, encoding="utf-8-sig")
        self.studio = Studio(self.path, runs=self.folder / "runs")

    def check_saved(self, request, count, tag):
        api = prepare(self.path, request)
        self.assertEqual(api["status"], "PLAN_READY", api["diagnostics"])
        self.assertEqual(api["native_execution"], "NOT_EXECUTED")
        plan = api["plan"]
        cli = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "studio.agent_entry",
               "--data-kind", "SIMULATED", "--x", X, "--preset", request["preset"]]
        if "kind" in request:
            cli.extend(["--kind", request["kind"], "--connect", "--connect-reason", request["connect_reason"]])
        if "segments" in request:
            cli.extend(["--segments", json.dumps(request["segments"], ensure_ascii=False)])
        if count > 1:
            cli.extend(["--y-quantity", "载荷", "--labels", *request["labels"], "--y", *request["y"]])
        else:
            cli.extend(["--y", Y])
        cli.append(str(self.path))
        CLI_COMMANDS.append(cli)
        command = subprocess.run(cli, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(command.returncode, 0, command.stdout + command.stderr)
        self.assertEqual(json.loads(command.stdout), api)
        offer = self.studio.offer(self.studio.session_id, request)
        self.assertEqual(offer["rows"], [[r[0], *map(float, r[1:count+2])] for r in ORACLE])
        self.assertEqual(offer["style"], plan["appearance"])
        chart = plan["chart_semantics"]
        self.assertEqual(offer["kind"], request.get("kind", "scatter"))
        self.assertEqual(offer["connect"], offer["kind"] != "scatter")
        self.assertEqual(offer["connect_reason"], request.get("connect_reason", ""))
        self.assertEqual(offer["segments"], chart.get("segments", []))
        self.assertEqual(offer.get("legend"), chart.get("legend"))
        folder = self.studio.confirm(offer["token"], offer["plan_id"], "plan")
        self.assertEqual(json.loads((folder / "plan.json").read_text("utf-8")), plan)
        self.assertEqual((folder / "input_snapshot.csv").read_bytes(), self.path.read_bytes())
        with (folder / "rows.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[0], ["source_row", "x", *(["y"] if count == 1 else ["y1","y2","y3"][:count])])
        self.assertEqual(rows[1:], [list(map(str, row[:count+2])) for row in ORACLE])
        save(self.folder / f"{tag}.json", dict(argv=cli[1:], cli_equals_api=True, api=api,
                                              offer={k:v for k,v in offer.items() if k != "token"}))
        return plan

    def test_matrix(self):
        save(self.folder / "oracle.json", ORACLE)
        for count in (1, 2, 3):
            for kind in ("scatter", "line", "linesymbol"):
                with self.subTest(count=count, kind=kind):
                    request = spec(count, kind, preset="mono")
                    plan = self.check_saved(request, count, f"{kind}-{count}")
                    chart = plan["chart_semantics"]
                    self.assertEqual(chart["series"], count)
                    self.assertEqual(chart["order"], "source")
                    self.assertEqual(chart["kind"], kind)
                    self.assertNotIn("segments", chart)
                    self.assertEqual(chart.get("y_columns", [4]), [4, 6, 2][:count])
                    if kind == "scatter":
                        self.assertEqual(plan["compiler_version"], "P1" if count == 1 else "P2")
                        self.assertNotIn("line", plan["appearance"])
                        self.assertEqual(plan, prepare(self.path, dict(request, kind="scatter", connect=False))["plan"])
                    else:
                        slots = plan["appearance"].get("series", [plan["appearance"]])
                        self.assertEqual([s["line"] for s in slots], ["solid", "dash", "dot"][:count])
                        self.assertTrue(all(s["color"] == "#000000" and s["line_width"] == 1.5 for s in slots))

    def test_segment_bindings(self):
        save(self.folder / "oracle.json", ORACLE)
        edges = []
        for parts, indices in ((TWO, [(1, 4), (5, 8)]), (THREE, [(1, 2), (3, 4), (5, 8)])):
            for kind in ("line", "linesymbol", "scatter"):
                with self.subTest(kind=kind, parts=len(parts)):
                    plan = self.check_saved(spec(kind=kind, segments=parts, preset="talk"), 1, f"{kind}-{len(parts)}")
                    chart = plan["chart_semantics"]
                    self.assertEqual(chart["series"], len(parts))
                    self.assertEqual([(s["first"],s["last"]) for s in chart["segments"]], indices)
                    pairs = []
                    for index, (part, item, legend, style) in enumerate(zip(
                            parts, chart["segments"], chart["legend"], plan["appearance"]["series"], strict=True)):
                        self.assertEqual({k:item[k] for k in part}, part)
                        self.assertEqual(legend, dict(id=f"s{index+1}", label=part["label"], column=4, header=Y))
                        self.assertEqual(item["id"], style["id"])
                        self.assertEqual(style["id"], legend["id"])
                        if chart["connect"]:
                            self.assertEqual(style["line_width"], 2.5)
                            pairs.extend((i, i+1) for i in range(item["first"], item["last"]))
                    expected = [(i, i+1) for i in range(1,8) if i not in {end for _,end in indices}]
                    self.assertEqual(pairs, expected if kind != "scatter" else [])
                    edges.append(dict(kind=kind, segments=parts, worksheet_pairs=pairs))
        save(self.folder / "expected-edges.json", edges)

    def test_candidates_and_bundled_example(self):
        source = self.studio.state()["source"]
        self.assertEqual(source["record_lines"], [r[0] for r in ORACLE])
        self.assertEqual(source["columns"][2]["segment_candidates"], TWO)
        for sequence, count in (("AABBCC",3), ("ABBB",0), ("AAA",0), ("AABBAA",0),
                                ("AABBCCDD",0), ("AABB  ",0), ("AABB",2)):
            path = self.folder / "SIMULATED_stage.csv"
            path.write_text("阶段,序号\n" + "".join(f"{s},{i}\n" for i,s in enumerate(sequence)), "utf8")
            columns = prepare(path)["source"]["columns"]
            self.assertEqual(len(columns[0]["segment_candidates"]), count)
            self.assertEqual(columns[1]["segment_candidates"], [])
        scan = prepare(ROOT / EXAMPLE)
        candidates = scan["source"]["columns"][0]["segment_candidates"]
        self.assertEqual(candidates, [dict(start=2,end=6,label="升温"), dict(start=7,end=11,label="降温")])
        result = prepare(ROOT / EXAMPLE, spec(x="温度 [K]", y="电压 [mV]", segments=candidates))
        self.assertEqual(result["status"], "PLAN_READY")
        rows = result["plan"]["data_analysis"]["rows"]
        self.assertEqual([(row["x"],row["y"]) for row in rows[4:6]], [(320,1.74), (320,1.59)])
        save(self.folder / "example.json", result)

    def test_rejected_requests(self):
        invalid = [
            (spec(connect=False), "connect"), (spec(connect=1), "connect"),
            (spec(connect_reason=None), "connect_reason"), (spec(connect_reason="  "), "connect_reason"),
            (spec(connect_reason="待确认"), "connect_reason"), (spec(kind="curve"), "kind"),
            (spec(kind="scatter", connect=True), "connect"),
            (spec(kind="scatter", connect_reason=REASON), "connect_reason"),
            (spec(2, segments=TWO), "segments"), (spec(segments=[]), "segments"),
            (spec(segments=TWO*2), "segments"), (spec(segments=TWO[::-1]), "segments[0].start"),
            (spec(sort=True), "sort"), (spec(fit="linear"), "fit"), (spec(error_bars=True), "error_bars"),
        ]
        for key in ("connect", "connect_reason"):
            request = spec()
            del request[key]
            invalid.append((request, "kind" if key == "connect" else key))
        for index, field, value in (
            (0,"start",1), (0,"start",True), (0,"end",3), (0,"end",6.0), (0,"end",2),
            (1,"start",8), (1,"start",6), (1,"end",9), (1,"end",11), (1,"end",5),
            (1,"label","加载"), (1,"label","  "), (1,"label",r"\l(1)"), (1,"label","长"*11),
        ):
            parts = [dict(p) for p in TWO]
            parts[index][field] = value
            invalid.append((spec(segments=parts), f"segments[{index}].{field}"))
        invalid.append((spec(segments=[dict(TWO[0], extra=True), TWO[1]]), "segments[0]"))
        records = []
        for request, location in invalid:
            with self.subTest(request=request):
                result = prepare(self.path, request)
                self.assertEqual(result["status"], "REJECTED")
                self.assertEqual(result["native_execution"], "NOT_EXECUTED")
                self.assertIsNone(result["plan"])
                self.assertIn(location, [d["location"] for d in result["diagnostics"]])
                with self.assertRaises(ChoiceError):
                    self.studio.offer(self.studio.session_id, request)
                records.append(dict(request=request, diagnostics=result["diagnostics"], status=result["status"]))
        self.assertFalse(self.studio.runs.exists())
        save(self.folder / "rejected.json", records)

    def test_connection_basis(self):
        conflicts = [
            "不连线", "禁止连线", "不要连接观测点", "false", "按 X 从小到大排序后连线",
            "请勿连接数据点。", "  TRUE  ", "０", "按Ｘ降序连接", "先按横坐标排序再画线",
        ]
        valid = [
            "按采集顺序连接，跨段不连线", "不排序，按相邻采样点连接",
            "不按 X 排序，只连接同一段的连续测量点", "按升温、降温各自的采集顺序连接，保留重复温度",
        ]
        results = []
        for kind in ("line", "linesymbol"):
            for reason in conflicts + valid:
                with self.subTest(kind=kind, reason=reason):
                    request = spec(kind=kind, connect_reason=reason, segments=TWO)
                    api = prepare(self.path, request)
                    command = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "studio.agent_entry",
                               str(self.path), "--request", json.dumps(request)]
                    CLI_COMMANDS.append(command)
                    cli = subprocess.run(command, capture_output=True, cwd=ROOT, encoding="utf8", timeout=20)
                    self.assertEqual(json.loads(cli.stdout), api)
                    self.assertEqual(api["native_execution"], "NOT_EXECUTED")
                    if reason in conflicts:
                        self.assertEqual(cli.returncode, 2)
                        self.assertEqual(api["status"], "REJECTED")
                        self.assertEqual(api["diagnostics"][0]["location"], "connect_reason")
                        self.assertIsNone(api["plan"])
                        with self.assertRaises(ChoiceError):
                            self.studio.offer(self.studio.session_id, request)
                        self.assertIsNone(self.studio.current)
                    else:
                        self.assertEqual(cli.returncode, 0)
                        self.assertEqual(api["status"], "PLAN_READY")
                        offer = self.studio.offer(self.studio.session_id, request)
                        self.assertEqual(offer["connect_reason"], reason)
                        folder = self.studio.confirm(offer["token"], offer["plan_id"], "plan")
                        self.assertEqual(json.loads((folder / "plan.json").read_text("utf8")), api["plan"])
                    results.append(dict(kind=kind, reason=reason, exit_code=cli.returncode, api_cli_match=True,
                                        status=api["status"], diagnostics=api["diagnostics"],
                                        offer="blocked" if reason in conflicts else "saved"))
        self.assertEqual(len(list(self.studio.runs.iterdir())), 2 * len(valid))
        save(self.folder / "reason-guard.json", results)

    def test_conflicting_stage_edits_cancel_prior_offer(self):
        moved = [dict(TWO[0], end=5), dict(TWO[1], start=6)]
        across = [THREE[0], dict(THREE[1], end=7), dict(THREE[2], start=8)]
        for request in (spec(segments=moved), spec(segments=across), spec(connect_reason=REASON)):
            old = self.studio.offer(self.studio.session_id, spec(segments=TWO))
            result = prepare(self.path, request)
            self.assertEqual(result["diagnostics"][0]["blocked_edges"], [[6, 7]])
            self.assertIsNone(result["plan"])
            with self.assertRaises(ChoiceError):
                self.studio.offer(self.studio.session_id, request)
            with self.assertRaises(ChoiceError):
                self.studio.confirm(old["token"], old["plan_id"], "plan")
            self.assertIsNone(self.studio.current)
        self.assertFalse(self.studio.runs.exists())

    def test_identity_and_confirmation(self):
        base = prepare(self.path, spec(segments=TWO))["plan"]
        renamed = [dict(TWO[0], label="第一段"), dict(TWO[1], label="第二段")]
        cases = [
            (dict(kind="line"), "chart_semantics"), (dict(connect_reason="独立记录本轮载荷随位移变化"), "chart_semantics"),
            (dict(segments=renamed), "chart_semantics"), (dict(preset="mono"), "appearance"),
            (dict(formats=["pdf"]), "delivery"),
        ]
        evidence = []
        for change, group in cases:
            old = self.studio.offer(self.studio.session_id, spec(segments=TWO))
            request = {**spec(segments=TWO), **change}
            new = self.studio.offer(self.studio.session_id, request)
            plan = prepare(self.path, request)["plan"]
            with self.assertRaises(ChoiceError):
                self.studio.confirm(old["token"], old["plan_id"], "plan")
            self.assertEqual(new["plan_id"], plan["plan_id"])
            self.assertNotEqual(base["plan_id"], plan["plan_id"])
            self.assertEqual({k for k in base["digests"] if base[k] != plan[k]}, {group})
            self.assertEqual(plan["digests"], {k:digest(plan[k]) for k in base["digests"]})
            self.assertEqual(plan["plan_id"], digest({k:v for k,v in plan.items() if k not in ("plan_id","digests")}))
            revised = revise_plan(base, change)
            if group == "chart_semantics":
                self.assertEqual(revised["status"], "REJECTED")
            else:
                self.assertEqual(revised["plan"], plan)
            evidence.append(dict(change=change, group=group, before=base["plan_id"], after=plan["plan_id"]))
        self.assertFalse(self.studio.runs.exists())
        save(self.folder / "differences.json", evidence)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    RECORD = args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a new acceptance/P3/SIMULATED_* directory.")
    RECORD.mkdir(parents=True, exist_ok=False)
    before = manifest()
    with (RECORD / "tests.log").open("x", encoding="utf-8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(OrderedPlots))
    summary = dict(version="P3", data_kind="SIMULATED", files=before, stable=before == manifest(),
                   tests=result.testsRun, failures=[test.id() for test, _ in result.failures],
                   errors=[test.id() for test, _ in result.errors], monitored_attempts=ATTEMPTS,
                   native_execution="NOT_EXECUTED", cli_invocations=len(CLI_COMMANDS))
    save(RECORD / "build.json", summary)
    print((RECORD / "tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and summary["stable"] and not ATTEMPTS else 1)
