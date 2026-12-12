"""SIMULATED PDF page requests. No rendering or third-party packages."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
OUTPUT = ROOT / "acceptance/P6/6c"
RECORD = None
COMMANDS = []
ATTEMPTS = []


def audit(event, args):
    if event == "import" and args[0].lower().startswith((
        "studio.native", "studio.guard", "pypdf", "originpro", "originext", "origin_tools",
        "pyorigin", "doctor", "psutil", "win32com", "comtypes", "pythoncom", "openpyxl",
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

from studio.agent_entry import prepare, revise_plan
from studio import selection
from studio.selection import Studio, ChoiceError
from test_p6a_offline import workbook, REGION, BASE as EXCEL

BASE = dict(data_kind="SIMULATED", x="温度 [K]", y="电压 [mV]")
PAGE = dict(width_mm=85, tolerance_mm=0.1, min_font_pt=7.0, purpose="tested single-column request")


def save(path, value):
    with path.open("x", encoding="utf8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)


def read(path):
    return json.loads(path.read_text("utf8"))


def digest(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


class PageRequest(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        else:
            temp = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temp.cleanup)
            self.folder = Path(temp.name)
        self.path = ROOT / "examples/SIMULATED_half_width.csv"
        self.runs = self.folder / "runs"
        self.studio = Studio(self.path, runs=self.runs)

    def check_request(self, options, flags):
        cmd = [sys.executable, "-B", "-S", "-X", "utf8", "-m", "studio.agent_entry", str(self.path), *flags]
        COMMANDS.append(cmd)
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf8", timeout=20)
        api = prepare(self.path, options)
        self.assertEqual(result.returncode, 2 if api["status"] == "REJECTED" else 0)
        self.assertEqual(json.loads(result.stdout), api)
        self.assertEqual(api["native_execution"], "NOT_EXECUTED")
        return api

    def test_delivery_only(self):
        for formats in (None, ["pdf"], ["png", "pdf"]):
            with self.subTest(formats=formats):
                request = dict(BASE)
                cli = ["--data-kind", "SIMULATED", "--x", BASE["x"], "--y", BASE["y"]]
                if formats:
                    request["formats"] = formats
                    cli.extend(["--formats", *formats])
                default = self.check_request(request, cli)["plan"]
                self.assertEqual(default["delivery"]["page"], "origin_default")
                self.assertNotIn("layout", default["delivery"])
                selected = self.check_request(dict(request,page="85mm"), cli+["--page","85mm"])["plan"]
                self.assertEqual(selected["delivery"]["layout"], PAGE)
                self.assertEqual(selected["delivery"]["page"], "85mm")
                self.assertEqual(selected["delivery"]["files"], default["delivery"]["files"])
                self.assertEqual({key for key in selected if selected[key] != default[key]},
                                 {"delivery","digests","plan_id"})
                self.assertEqual([key for key in default["digests"] if default["digests"][key]!=selected["digests"][key]],
                                 ["delivery"])
                self.assertEqual(selected["digests"]["delivery"],digest(selected["delivery"]))
                self.assertEqual(selected["plan_id"],digest({key:value for key,value in selected.items()
                                                          if key not in ("digests","plan_id")}))
                self.assertEqual(revise_plan(default, dict(page="85mm"))["plan"],selected)
                save(self.folder/("default.json" if formats is None else "-".join(formats)+".json"),
                     dict(before=default, after=selected))

    def test_rejections(self):
        cases = [dict(page=v) for v in ("85 mm","85MM","origin_default",85,True,None,{},[85],"90mm")]
        cases.extend([dict(page="85mm",formats=["png"]),dict(layout=PAGE),dict(page="85mm",layout=PAGE),
                      dict(page="85mm",tolerance_mm=0.3),dict(page="85mm",width_mm=100),
                      dict(template="arbitrary"),dict(page="85mm",min_font_pt=5)])
        errors = []
        for changes in cases:
            with self.subTest(changes=changes):
                request = {**BASE,**changes}
                result = self.check_request(request, ["--request",json.dumps(request)])
                self.assertEqual(result["status"], "REJECTED")
                self.assertIsNone(result["plan"])
                with self.assertRaises(ChoiceError):
                    self.studio.offer(self.studio.session_id,request)
                errors.append(dict(changes=changes,diagnostics=result["diagnostics"]))
        self.assertFalse(self.runs.exists())
        save(self.folder/"invalid.json",errors)

    def test_choice_and_revalidation(self):
        self.studio.allow_native = True  # Confirmation metadata only. No worker is created.
        old = self.studio.offer(self.studio.session_id,BASE)
        current = self.studio.offer(self.studio.session_id,dict(BASE,page="85mm"))
        self.assertNotEqual(old["plan_id"],current["plan_id"])
        with self.assertRaises(ChoiceError):
            self.studio.confirm(old["token"],old["plan_id"],"plan")
        with patch.object(selection, "RUNS", self.runs):
            folder = self.studio.confirm(current["token"],current["plan_id"],"native")
            checked = selection.revalidate(folder)
            self.assertEqual(checked["delivery"],current["delivery"])
            self.assertEqual(checked["delivery"]["layout"],PAGE)
            self.assertEqual(read(folder/"confirmation.json")["request"]["page"],"85mm")
            altered = deepcopy(checked)
            altered["delivery"]["layout"]["tolerance_mm"] = 99
            (folder/"plan.json").write_text(json.dumps(altered),"utf8")
            with self.assertRaises(ChoiceError):
                selection.revalidate(folder)
        self.assertFalse((folder/"graph.pdf").exists())

    def test_presets_and_revisions(self):
        request = dict(BASE, page="85mm", error_column="半宽 [mV]", error_source="模拟仪器记录",
                       error_definition="同单位对称绝对半宽", preset="mono")
        offer = self.studio.offer(self.studio.session_id,request)
        info = self.studio.save_style(self.studio.session_id, offer["plan_id"], "SIMULATED 版式隔离")
        version = self.studio.read_style(info["ref"])
        version_file, = (self.runs/"styles").glob("*/*.json")
        for body in (info,version,read(version_file)):
            for key in ("page","layout","width_mm","85mm","formats","tolerance_mm","min_font_pt"):
                self.assertNotIn(key,json.dumps(body))
        folder = self.studio.confirm(offer["token"],offer["plan_id"],"plan")
        plan = read(folder/"plan.json")
        self.assertEqual(read(folder/"evidence.json")["native_execution"], "NOT_EXECUTED")
        self.assertFalse((folder/"graph.pdf").exists())
        self.assertEqual(plan["delivery"],offer["delivery"])
        self.assertEqual(plan["delivery"]["layout"],PAGE)
        for changes in (dict(formats=["pdf"]),dict(preset="talk"),dict(style_ref=info["ref"]),
                        dict(style_overrides={"y1":{"color":"#226611"}})):
            changed = revise_plan(plan,changes,runs=self.runs)["plan"]
            self.assertEqual(changed["delivery"]["layout"],PAGE)
            self.assertEqual(changed["data_analysis"],plan["data_analysis"])
        for changes in (dict(formats=["png"]),dict(page="A4"),dict(layout={}),dict(style_overrides={"y1":{"page":"85mm"}})):
            self.assertEqual(revise_plan(plan,changes,runs=self.runs)["status"], "REJECTED")
        request.pop("page")
        restored = self.studio.offer(self.studio.session_id,dict(request,style_ref=info["ref"]))
        self.assertEqual(restored["delivery"]["page"],"origin_default")
        self.assertNotIn("layout",restored["delivery"])

    def test_workbook(self):
        path = self.folder/"SIMULATED_版式.xlsx"
        path.write_bytes(workbook())
        initial = self.studio.load(path)
        state = self.studio.select_range(initial["session"],REGION["sheet"],REGION["cell_range"])
        offer = self.studio.offer(state["session"],dict(EXCEL,page="85mm",formats=["pdf"]))
        self.assertEqual(offer["delivery"]["layout"],PAGE)
        folder = self.studio.confirm(offer["token"],offer["plan_id"],"plan")
        original = read(folder/"plan.json")
        changed = revise_plan(original,dict(preset="mono"))["plan"]
        self.assertEqual(changed["delivery"],original["delivery"])
        self.assertEqual(changed["data_analysis"]["range_sha256"],state["source"]["range_sha256"])
        self.assertEqual(changed["delivery"]["files"],["project.opju","graph.pdf"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    RECORD = args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a new acceptance/P6/6c/SIMULATED_* directory")
    RECORD.mkdir(parents=True,exist_ok=False)
    with (RECORD/"tests.log").open("x", encoding="utf8") as log:
        result = unittest.TextTestRunner(stream=log,verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(PageRequest))
    save(RECORD/"result.json", dict(kind="SIMULATED", native_execution="NOT_EXECUTED",
                                     monitored_attempts=ATTEMPTS, cli_invocations=len(COMMANDS),
                                     tests=result.testsRun, failures=[t.id() for t,_ in result.failures],
                                     errors=[t.id() for t,_ in result.errors]))
    print((RECORD/"tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and not ATTEMPTS else 1)
