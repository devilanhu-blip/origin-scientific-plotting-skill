"""SIMULATED shared-X tests. Optional --record keeps the run in acceptance/P2/."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "acceptance/P2"
SAMPLE = "examples/SIMULATED_sensor_channels.csv"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

AUDIT = []
CLI_CALLS = []
RECORD = None
FILES = (
    "studio/source.py",
    "studio/plan.py",
    "studio/selection.py",
    "studio/agent_entry.py",
    "tests/test_p2_offline.py",
    "tests/test_p1_offline.py",
    SAMPLE,
)


def guard(event, args):
    """Monitor the recording process. Permit only the independent CLI smoke test."""
    if event == "import" and args[0].lower().startswith(
        (
            "originpro",
            "originext",
            "origin_tools",
            "studio.guard",
            "studio.native",
            "win32com",
            "pythoncom",
            "comtypes",
            "psutil",
            "doctor",
            "pyorigin",
        )
    ):
        AUDIT.append([event, args[0]])
    elif event == "subprocess.Popen":
        # Windows reports a quoted command line. POSIX reports the argv list.
        if CLI_CALLS and args[1] in (CLI_CALLS[-1], subprocess.list2cmdline(CLI_CALLS[-1])):
            return
        AUDIT.append([event])
    elif event.startswith(("winreg.", "os.startfile", "os.system", "ctypes.dlopen")):
        AUDIT.append([event])
    else:
        return
    raise RuntimeError(f"Unexpected native call: {AUDIT[-1]}")


if __name__ == "__main__":
    sys.addaudithook(guard)

from studio.agent_entry import prepare, revise_plan
from studio.selection import ChoiceError, Studio

X = "循环时间 [ms]"
YS = ["通道乙（mV）", "通道丙 [mV]", "通道甲 (mV)"]
LABELS = ["蓝片", "参比", "橙片"]
HEADER = f"编号,{YS[2]},备注,{YS[0]},{X},{YS[1]}\n"
TABLE = HEADER + (
    'P0,0.00,"物理\n换行",3.01,0,8\n'
    "P1,-0.5,,+4.1,4,7.00\n"
    "P2,2.60,,0,1,6\n"
    "P3,2.60,,0,1,6\n"
    "P4,9e-3,,4,2,5\n"
)
# Independent source-line oracle, ordered as X, second channel, third channel, first channel.
ORACLE = [
    [2, "0", "3.01", "8", "0.00"],
    [4, "4", "+4.1", "7.00", "-0.5"],
    [5, "1", "0", "6", "2.60"],
    [6, "1", "0", "6", "2.60"],
    [7, "2", "4", "5", "9e-3"],
]
COLORS = {
    "clean": ["#0072B2", "#D55E00", "#009E73"],
    "mono": ["#000000"] * 3,
    "talk": ["#174C80", "#B54E12", "#49753A"],
}


def request(count=3, **edits):
    return {
        **dict(x=X, y=YS[:count], y_quantity="电压", labels=LABELS[:count], data_kind="SIMULATED"),
        **edits,
    }


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def manifest():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}


class SharedX(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        else:
            temp = TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.folder = Path(temp.name)
        self.path = self.folder / "SIMULATED_错列 β.csv"
        self.path.write_text(TABLE, encoding="utf-8-sig")
        self.runs = self.folder / "runs"

    def test_bundled_sensor_channels(self):
        path = ROOT / SAMPLE
        channels = [f"通道 {letter} [mV]" for letter in "ABC"]
        result = prepare(path, request(x="时间 [s]", y=channels, labels=["样品甲", "样品乙", "样品丙"]))
        self.assertEqual(result["status"], "PLAN_READY")
        data = result["plan"]["data_analysis"]
        self.assertEqual(data["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual([a["header"] for a in data["ys"]], channels)
        self.assertEqual(data["y"]["unit"], "mV")
        self.assertEqual(data["rows"][0]["ys_text"], ["0.00", "1.25", "2.50"])
        self.assertEqual(len(data["rows"]), 12)
        save(self.folder / "sample.json", result)

    def test_cli_and_physical_rows(self):
        save(self.folder / "oracle.json", ORACLE)
        for count in (2, 3):
            path = self.folder / f"SIMULATED_{count}组.csv"
            path.write_bytes(self.path.read_bytes())
            argv = [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                "-m",
                "studio.agent_entry",
                str(path),
                "--data-kind",
                "SIMULATED",
                "--x",
                X,
                "--y",
                *YS[:count],
                "--labels",
                *LABELS[:count],
                "--y-quantity",
                "电压",
            ]
            CLI_CALLS.append(argv)
            result = subprocess.run(argv, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            api = prepare(path, request(count))
            save(self.folder / f"api-{count}.json", api)
            save(
                self.folder / f"cli-{count}.json",
                dict(argv=argv[1:], code=result.returncode, receipt=json.loads(result.stdout)),
            )
            self.assertEqual(json.loads(result.stdout), api)
            self.assertEqual(api["status"], "PLAN_READY")
            self.assertEqual(api["native_execution"], "NOT_EXECUTED")
            data = api["plan"]["data_analysis"]
            self.assertEqual(data["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(data["x"]["column"], 5)
            self.assertEqual([a["column"] for a in data["ys"]], [4, 6, 2][:count])
            self.assertEqual([a["header"] for a in data["ys"]], YS[:count])
            self.assertTrue(all(a["unit_source"] == "header" and a["unit"] == "mV" for a in data["ys"]))
            self.assertEqual((data["y"]["quantity"], data["y"]["unit"]), ("电压", "mV"))
            for row, expected in zip(data["rows"], ORACLE, strict=True):
                self.assertEqual(
                    [row["source_row"], row["x_text"], *row["ys_text"]], expected[: 2 + count]
                )
                self.assertEqual([row["x"], *row["ys"]], list(map(float, expected[1 : 2 + count])))

    def test_p1_cli_positional_compatibility(self):
        path = str(self.path.with_suffix(".CSV"))
        if not Path(path).exists():
            Path(path).write_bytes(self.path.read_bytes())
        common = ["--data-kind", "SIMULATED", "--x", X]
        single = [*common, "--y", YS[0]]
        pair = [*common, "--y", *YS[:2], "--y-quantity", "电压", "--labels", *LABELS[:2]]
        single_plan = prepare(path, dict(x=X, y=YS[0], data_kind="SIMULATED"))
        two_plan = prepare(path, request(2))
        cases = [
            ("path-first", [path, *single], single_plan),
            ("path-last", [*single, path], single_plan),
            ("separator", [*single, "--", path], single_plan),
            ("y-equals", [*common, "--y=" + YS[0], path], single_plan),
            ("two-y-first", [path, *pair], two_plan),
            ("two-y-last", [*pair, path], two_plan),
            ("two-y-before-path", [*common, "--labels", *LABELS[:2], "--y-quantity", "电压",
                                   "--y", *YS[:2], path], two_plan),
            ("missing-path", single, None),
            ("missing-path-multi", pair, None),
            ("repeated-y", [*single, "--y", YS[1], path], None),
            ("repeated-x", [path, *single, "--x", X], None),
            ("missing-one-label", [path, *pair[:-1]], None),
        ]
        results = {}
        for name, args, expected in cases:
            with self.subTest(case=name):
                command = [sys.executable, "-B", "-X", "utf8", "-m", "studio.agent_entry", *args]
                CLI_CALLS.append(command)
                run = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf8", timeout=20)
                self.assertEqual(run.stderr, "")
                result = json.loads(run.stdout)
                self.assertEqual(result["native_execution"], "NOT_EXECUTED")
                self.assertEqual(run.returncode, 0 if expected else 2)
                if expected:
                    self.assertEqual(result, expected)
                    self.assertEqual(result["status"], "PLAN_READY")
                else:
                    self.assertEqual(result["status"], "REJECTED")
                    self.assertIsNone(result["plan"])
                    self.assertEqual(result["diagnostics"][0]["code"],
                                     "LABEL_COUNT" if name == "missing-one-label" else "CLI_ARGUMENT")
                results[name] = dict(argv=args, exit_code=run.returncode, status=result["status"],
                                     plan_id=(result["plan"] or {}).get("plan_id"),
                                     diagnostics=result["diagnostics"])
        save(self.folder / "compatibility.json", results)

    def test_options_and_legend_rejections(self):
        cases = [
            (dict(y=[X, YS[0]]), "SAME_COLUMN"),
            (dict(y=[YS[0], YS[0], YS[2]]), "DUPLICATE_Y"),
            (dict(y=[*YS, X]), "SERIES_COUNT"),
            (dict(y=[YS[0], None, YS[2]]), "INVALID_COLUMN"),
            (dict(y_quantity="电压 [V]"), "Y_QUANTITY_UNIT"),
            (dict(y_unit="V"), "UNIT_CONFLICT"),
            (dict(labels=["甲", "乙", " 甲 "]), "DUPLICATE_LABEL"),
            (dict(labels=["甲", "乙", " "]), "INVALID_LABEL"),
            (dict(labels=["甲", "乙", "待确认"]), "INVALID_LABEL"),
            (dict(labels=["甲", "乙"]), "LABEL_COUNT"),
            (dict(labels=["甲", "乙", "丙" * 11]), "LABEL_WIDTH"),
            (dict(labels=["甲", "乙", "A" * 21]), "LABEL_WIDTH"),
            (dict(labels=["甲", "乙", r"\l(3)"]), "INVALID_LABEL"),
            (dict(labels=["甲", "乙", "%(1)"]), "INVALID_LABEL"),
            (dict(labels=["甲", "乙", "$(x)"]), "INVALID_LABEL"),
            (dict(labels=["甲", "乙", "A\nB"]), "INVALID_LABEL"),
            (dict(smooth=True), "UNKNOWN_FIELD"),
        ]
        cases.extend(
            ({key: True}, "UNSUPPORTED_OPTION")
            for key in ("sort", "segments", "connect", "fit", "error_bars", "weight", "x_range")
        )
        results = []
        for changes, code in cases:
            with self.subTest(changes=changes):
                receipt = prepare(self.path, request(**changes))
                self.assertIsNone(receipt["plan"])
                self.assertEqual(receipt["status"], "REJECTED")
                self.assertEqual(receipt["native_execution"], "NOT_EXECUTED")
                self.assertIn(code, [item["code"] for item in receipt["diagnostics"]])
                results.append(dict(changes=changes, expected=code, receipt=receipt))
        for key in ("y_quantity", "labels"):
            candidate = request()
            del candidate[key]
            receipt = prepare(self.path, candidate)
            self.assertEqual(receipt["status"], "NEEDS_CONFIRMATION")
            self.assertEqual(receipt["diagnostics"][0]["location"], key)
            self.assertIsNone(receipt["plan"])
            results.append(dict(missing=key, expected="NEEDS_CONFIRMATION", receipt=receipt))
        save(self.folder / "diagnostics.json", results)
        valid = prepare(self.path, request(labels=["甲" * 10, "B" * 20, "3% 浓度"]))
        self.assertEqual(valid["status"], "PLAN_READY")

    def test_bad_final_series_and_units(self):
        results = []
        for value in ("", "NaN", "bad", "1e901"):
            path = self.folder / f"SIMULATED_cell_{len(results)}.csv"
            path.write_text(TABLE.replace("P2,2.60", "P2," + value), "utf-8")
            result = prepare(path, request())
            self.assertEqual(result["status"], "REJECTED")
            self.assertIn("row[5].column[2]", result["diagnostics"][0]["location"])
            self.assertIsNone(result["plan"])
            results.append(result)
        for name in ("甲 (V)", "甲 [K]", "甲 [mV] (V)", "甲 [mV]（回扫）"):
            path = self.folder / f"SIMULATED_unit_{len(results)}.csv"
            path.write_text(TABLE.replace(YS[2], name), "utf-8")
            candidate = request(y=[*YS[:2], name])
            if "回扫" in name:
                candidate["y_unit"] = "V"
            result = prepare(path, candidate)
            self.assertEqual(result["status"], "REJECTED")
            self.assertIn("column[2]", str(result["diagnostics"]))
            results.append(result)
        self.path.write_text(TABLE.replace(YS[2], "甲"), "utf-8")
        pending = request(y=[*YS[:2], "甲"])
        result = prepare(self.path, pending)
        self.assertEqual(result["status"], "NEEDS_CONFIRMATION")
        results.append(result)
        confirmed = prepare(self.path, {**pending, "y_unit": "mV"})
        self.assertEqual(confirmed["status"], "PLAN_READY")
        self.assertEqual(confirmed["plan"]["data_analysis"]["ys"][2]["unit_source"], "request")
        self.assertEqual(revise_plan(confirmed["plan"], {"preset": "mono"})["status"], "PLAN_READY")
        save(self.folder / "unit-and-cell.json", results + [confirmed])

    def test_row_limits(self):
        for count, expected in enumerate(("REJECTED", "OFFLINE_ONLY", "PLAN_READY")):
            self.path.write_text(HEADER + "P0,1,,2,0,3\n" * count, "utf-8")
            result = prepare(self.path, request())
            save(self.folder / f"rows-{count}.json", result)
            self.assertEqual(result["status"], expected)
            if count:
                self.assertEqual(
                    [row["x"] for row in result["plan"]["data_analysis"]["rows"]], [0] * count
                )

    def test_six_style_mappings_and_saved_rows(self):
        studio = Studio(self.path, runs=self.runs)
        offers = []
        for count in (2, 3):
            for preset, colors in COLORS.items():
                with self.subTest(count=count, preset=preset):
                    offer = studio.offer(studio.session_id, request(count, preset=preset))
                    folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
                    plan = json.loads((folder / "plan.json").read_text("utf-8"))
                    expected = prepare(self.path, request(count, preset=preset))["plan"]
                    self.assertEqual(plan, expected)
                    self.assertEqual(plan["plan_id"], offer["plan_id"])
                    self.assertEqual(plan["data_analysis"]["ys"], offer["ys"])
                    self.assertEqual(plan["data_analysis"]["y"], offer["y"])
                    self.assertEqual(plan["chart_semantics"]["legend"], offer["legend"])
                    self.assertEqual(plan["appearance"], offer["style"])
                    self.assertEqual(
                        offer["rows"], [[r[0], *map(float, r[1 : count + 2])] for r in ORACLE]
                    )
                    self.assertFalse(plan["chart_semantics"]["connect"])
                    self.assertEqual(plan["data_analysis"]["model"], "none")
                    self.assertEqual(plan["data_analysis"]["error_bindings"], [])
                    for i, (entry, style) in enumerate(
                        zip(offer["legend"], offer["style"]["series"], strict=True)
                    ):
                        self.assertEqual(
                            entry, dict(id=f"y{i+1}", label=LABELS[i], header=YS[i], column=[4, 6, 2][i])
                        )
                        self.assertEqual(
                            style,
                            dict(
                                id=entry["id"],
                                role="data_points",
                                color=colors[i],
                                symbol=["circle", "square", "triangle"][i],
                                fill=["solid", "open", "solid"][i],
                                symbol_size=8.0 if preset == "talk" else 5.0,
                            ),
                        )
                    with (folder / "rows.csv").open(encoding="utf-8-sig", newline="") as stream:
                        rows = list(csv.reader(stream))
                    self.assertEqual(rows[0], ["source_row", "x", "y1", "y2", "y3"][: count + 2])
                    self.assertEqual(rows[1:], [list(map(str, r[: count + 2])) for r in ORACLE])
                    self.assertEqual((folder / "input_snapshot.csv").read_bytes(), self.path.read_bytes())
                    offers.append({k: v for k, v in offer.items() if k != "token"})
        save(self.folder / "offers.json", offers)

    def test_identity_and_revisions(self):
        base = prepare(self.path, request())["plan"]
        save(self.folder / "base.json", base)
        differences = {}
        for key, change in (
            ("appearance", dict(preset="mono")),
            ("delivery", dict(formats=["pdf"])),
            ("order", dict(y=YS[::-1], labels=LABELS[::-1])),
            ("quantity", dict(y_quantity="端电压")),
            ("legend", dict(labels=LABELS[::-1])),
            ("select", dict(y=YS[1:], labels=LABELS[1:])),
        ):
            revision = revise_plan(base, change)
            if key in ("appearance", "delivery"):
                self.assertEqual(revision["status"], "PLAN_READY")
                plan = revision["plan"]
                self.assertEqual({k for k in plan if plan[k] != base[k]}, {key, "digests", "plan_id"})
            else:
                self.assertEqual(revision["status"], "REJECTED")
                plan = prepare(self.path, request(**change))["plan"]
            self.assertNotEqual(base["plan_id"], plan["plan_id"])
            self.assertEqual(
                plan["plan_id"],
                digest({k: v for k, v in plan.items() if k not in ("plan_id", "digests")}),
            )
            self.assertEqual(plan["digests"], {k: digest(plan[k]) for k in base["digests"]})
            differences[key] = dict(
                revision=revision,
                plan_id=plan["plan_id"],
                changed=[k for k in plan if plan[k] != base[k]],
            )
        save(self.folder / "differences.json", differences)

    def test_confirmation_lifecycle(self):
        studio = Studio(self.path, runs=self.runs)

        def offer(**changes):
            return studio.offer(studio.session_id, request(**changes))

        def confirm(candidate):
            return studio.confirm(candidate["token"], candidate["plan_id"], "plan")

        old = offer()
        current = offer(labels=LABELS[::-1])
        with self.assertRaises(ChoiceError):
            confirm(old)
        confirm(current)
        with self.assertRaises(ChoiceError):
            confirm(current)
        revoked = offer()
        studio.cancel()
        with self.assertRaises(ChoiceError):
            confirm(revoked)
        expired = offer()
        with patch("studio.selection.time.monotonic", return_value=studio.current["until"]):
            with self.assertRaises(ChoiceError):
                confirm(expired)
        changed = offer()
        self.path.write_text(TABLE.replace("3.01", "3.02"), "utf-8")
        with self.assertRaises(ChoiceError):
            confirm(changed)
        previous_session = studio.session_id
        studio.load(self.path)
        with self.assertRaises(ChoiceError):
            studio.offer(previous_session, request())
        self.assertEqual(len(list(self.runs.iterdir())), 1)

    def test_single_series_saved_contract_and_replay(self):
        studio = Studio(self.path, runs=self.runs)
        choice = dict(x=X, y=YS[0], data_kind="SIMULATED")
        offer = studio.offer(studio.session_id, choice)
        self.assertNotIn("ys", offer)
        self.assertEqual(offer["rows"], [[line, float(x), float(y)] for line, x, y, *_ in ORACLE])
        folder = studio.confirm(offer["token"], offer["plan_id"], "plan")
        plan = json.loads((folder / "plan.json").read_text("utf-8"))
        self.assertEqual(plan["schema_version"], "studio.plan/1")
        self.assertEqual(plan["chart_semantics"]["y_column"], 4)
        self.assertNotIn("series", plan["appearance"])
        self.assertEqual(revise_plan(plan, {"preset": "mono"})["status"], "PLAN_READY")
        with (folder / "rows.csv").open(encoding="utf-8-sig", newline="") as stream:
            self.assertEqual(
                list(csv.reader(stream)),
                [["source_row", "x", "y"]] + [[str(line), x, y] for line, x, y, *_ in ORACLE],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    RECORD = args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a fresh acceptance/P2/SIMULATED_* folder")
    RECORD.mkdir(parents=True, exist_ok=False)
    before = manifest()
    with (RECORD / "tests.log").open("x", encoding="utf-8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(SharedX)
        )
    summary = dict(
        version="P2",
        files=before,
        stable=before == manifest(),
        data_kind="SIMULATED",
        native_execution="NOT_EXECUTED",
        cli_invocations=len(CLI_CALLS),
        monitored_attempts=AUDIT,
        tests=result.testsRun,
        failures=[case.id() for case, _ in result.failures],
        errors=[case.id() for case, _ in result.errors],
    )
    save(RECORD / "build.json", summary)
    print((RECORD / "tests.log").read_text("utf-8"))
    sys.exit(0 if result.wasSuccessful() and summary["stable"] and not AUDIT else 1)
