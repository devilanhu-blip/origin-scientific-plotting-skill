"""SIMULATED tests for logical visual overrides and versioned local style storage."""
import argparse
from concurrent.futures import ThreadPoolExecutor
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUTPUT = ROOT / "acceptance/P6/6b"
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

from studio.agent_entry import prepare, revise_plan
from studio.selection import ChoiceError, Studio
from studio import selection

X = "时刻 [ms]"
Y = "第一个通道 [mV]"
Y2 = "另一个通道 [mV]"
H = "半宽 [mV]"
TABLE = (
    f"序列,{Y},阶段,{X},{H},{Y2}\n"
    "A,0.030,升温,0,0,0.52\n"
    "B,1.25,升温,4,0.25,0.74\n"
    "C,2.85,升温,4,0.1,0.87\n"
    "D,2.67,回扫,4,0.05,0.63\n"
    "E,0.4,回扫,1,0.04,0.12\n"
)
BASIC = dict(data_kind="SIMULATED", x=X, y=Y)
PAIR = dict(BASIC, y=[Y2,Y], y_quantity="电压", labels=["换序蓝片","换序红片"])
CONNECTED = dict(kind="linesymbol", connect=True, connect_reason="按各程记录次序连接相邻观测")
STAGES = [dict(start=2,end=4,label="升温"),dict(start=5,end=6,label="回扫")]
BRANCH = dict(BASIC, segments=STAGES)
ERROR = dict(error_column=H,error_source="模拟记录附表 A",error_definition="同单位对称绝对半宽")
FIT = dict(BASIC,fit="calibration",fit_reason="模拟方法规定全范围为线性",all_standards=True)
EDIT = dict(color="#93404E",symbol="triangle",fill="solid",symbol_size=9,line="dot",line_width=3.5)
NAME = "SIMULATED 本机预设"
OTHER = "测点,温度 [K],相对压力 [kPa]\n1,250,9.05\n2,280,7.42\n3,280,3.34\n4,250,1.98\n"
OTHER_CHOICE = dict(data_kind="SIMULATED", x="温度 [K]", y="相对压力 [kPa]",
                    segments=[dict(start=2,end=3,label="去"),dict(start=4,end=5,label="回")],
                    formats=["pdf"], **CONNECTED)


def raw(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()


def digest(obj):
    return sha256(raw(obj)).hexdigest()


def read(path):
    return json.loads(path.read_text("utf8"))


def save(path, obj):
    with path.open("x",encoding="utf8") as out:
        json.dump(obj,out,ensure_ascii=False,indent=2,allow_nan=False)


class LocalStyles(unittest.TestCase):
    def setUp(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        if RECORD:
            self.folder = RECORD / self._testMethodName
            self.folder.mkdir()
        else:
            temporary = tempfile.TemporaryDirectory(prefix="SIMULATED_", dir=OUTPUT)
            self.addCleanup(temporary.cleanup)
            self.folder = Path(temporary.name)
        self.source = self.folder / "SIMULATED_系列.csv"
        self.source.write_text(TABLE, "utf-8-sig")
        self.runs = self.folder / "runs"
        self.app = Studio(self.source, runs=self.runs)

    def plan(self, choice):
        result = prepare(self.source, choice, runs=self.runs)
        self.assertEqual(result["status"], "PLAN_READY", result["diagnostics"])
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")
        return result["plan"]

    def record(self, choice=PAIR, name=NAME):
        preview = self.app.offer(self.app.session_id, choice)
        return self.app.save_style(self.app.session_id, preview["plan_id"], name)

    def file(self, ref):
        return self.runs / "styles" / ref["id"] / f"{ref['version']:08d}.json"

    def assert_visual_change(self, before, after):
        self.assertNotEqual(before["plan_id"], after["plan_id"])
        self.assertEqual({k for k in before if before[k] != after[k]}, {"appearance","digests","plan_id"})
        self.assertEqual([k for k in before["digests"] if before["digests"][k] != after["digests"][k]],
                         ["appearance"])
        self.assertEqual(after["digests"], {k:digest(after[k]) for k in before["digests"]})
        self.assertEqual(after["plan_id"], digest({k:v for k,v in after.items() if k not in ("plan_id","digests")}))

    def test_second_series_or_phase(self):
        for target, base in (("y2", PAIR), ("s2", {**BRANCH, **ERROR})):
            with self.subTest(target=target):
                request = {**base, **CONNECTED}
                before = self.plan(request)
                edits = {target:EDIT}
                after = self.plan(dict(request,style_overrides=edits))
                self.assert_visual_change(before,after)
                old, new = before["appearance"]["series"], after["appearance"]["series"]
                self.assertEqual(old[0],new[0])
                self.assertEqual(new[1]["id"],target)
                self.assertEqual({k:new[1][k] for k in EDIT}, EDIT)
                if target == "s2":
                    self.assertEqual(new[1]["error_color"], EDIT["color"])
                    self.assertEqual(after["data_analysis"]["error_bindings"][1]["parent_plot"], 3)
                else:
                    self.assertEqual(after["chart_semantics"]["y_columns"], [6,2])
                revision = revise_plan(before, {"style_overrides":edits}, runs=self.runs)
                self.assertEqual(revision["plan"],after)
                first = target[0]+"1"
                again = revise_plan(after, {"style_overrides":{first:{"color":"#046b72"}}}, runs=self.runs)["plan"]
                self.assertEqual(again["appearance"]["series"][1],new[1])
                self.assertEqual(again["appearance"]["color"], "#046B72")
                self.assertEqual(again["appearance"]["series"][0]["color"], "#046B72")
                save(self.folder / f"{target}.json",dict(before=before,after=after,again=again))

    def test_single_and_fit(self):
        for choice, edits in [
            (BASIC, {"y1":{"color":"#008171","symbol_size":4}}),
            ({**BASIC,**ERROR}, {"y1":{"color":"#AE270C","fill":"open"}}),
            (FIT, {"fit_line":{"line":"solid","line_width":2.5,"color":"#993355"}}),
        ]:
            before = self.plan(choice)
            new = dict(choice,style_overrides=edits)
            after = self.plan(new)
            self.assert_visual_change(before,after)
            meta = self.record(new)
            loaded = self.plan(dict(choice,style_ref=meta["ref"]))
            style = loaded["appearance"]
            if "fit_line" in edits:
                self.assertEqual(style["fit_line"],edits["fit_line"])
                self.assertEqual(style["color"],before["appearance"]["color"])
                self.assertTrue(meta["has_fit"])
            else:
                self.assertEqual(style["color"],edits["y1"]["color"])
                if meta["has_error"]:
                    self.assertEqual(style["error_color"],style["color"])

    def test_three_versions_and_confirmation(self):
        snapshots, editions = {}, []
        self.assertEqual(self.app.list_styles(), [])
        for i, color in enumerate(("#913050","#126895","#49753A"),1):
            choice = dict(PAIR, style_overrides={"y2":{"color":color}})
            offer = self.app.offer(self.app.session_id,choice)
            entry = self.app.save_style(self.app.session_id,offer["plan_id"],NAME)
            ref = entry["ref"]
            self.assertEqual(ref["version"],i)
            self.assertNotIn(NAME,str(self.file(ref)))
            self.assertEqual(sha256(self.file(ref).read_bytes()).hexdigest(),ref["sha256"])
            self.assertEqual(self.app.read_style(ref)["slots"][1]["color"],color)
            folder = self.app.confirm(offer["token"],offer["plan_id"],"plan")
            self.assertEqual(read(folder/"plan.json"),self.plan(choice))
            self.assertEqual(read(folder/"evidence.json")["native_execution"],"NOT_EXECUTED")
            snapshots.update({p:p.read_bytes() for p in [self.file(ref),*folder.iterdir()]})
            self.assertTrue(all(p.read_bytes()==content for p,content in snapshots.items()))
            editions.append(entry)
        self.assertEqual(self.app.list_styles(),editions)
        self.assertEqual(len({e["ref"]["id"] for e in editions}),1)
        saved = self.app.read_style(editions[0]["ref"])
        old = self.app.offer(self.app.session_id,dict(PAIR,style_ref=editions[0]["ref"]))
        self.assertEqual(old["style"]["series"][1]["color"],saved["slots"][1]["color"])
        changed = self.app.offer(self.app.session_id,dict(PAIR,style_ref=editions[1]["ref"]))
        with self.assertRaises(ChoiceError):
            self.app.confirm(old["token"],old["plan_id"],"plan")
        self.assertNotEqual(changed["plan_id"],old["plan_id"])
        save(self.folder/"versions.json",editions)

    def test_cross_table_and_capabilities(self):
        choice = dict(PAIR, **CONNECTED, preset="talk", style_overrides={"y2":EDIT})
        meta = self.record(choice)
        ref = meta["ref"]
        stored = read(self.file(ref))
        self.assertEqual(set(stored), {"schema","id","name","version","preset","kind","count",
                                      "has_fit","has_error","slots","content_sha256"})
        for slot in stored["slots"]:
            self.assertEqual(set(slot),set(EDIT))
        self.assertEqual(stored["slots"][1],EDIT)
        for text in [X,Y,Y2,H,self.source.name, str(self.source), *PAIR["labels"],CONNECTED["connect_reason"]]:
            self.assertNotIn(text,raw(stored).decode())
        second = self.folder/"SIMULATED_不同实验.csv"
        second.write_text(OTHER,"utf8")
        state = self.app.load(second)
        plain = self.app.offer(state["session"],OTHER_CHOICE)
        self.assertNotIn("style_ref",plain["style"])
        self.assertEqual(plain["style"]["preset"],"clean")
        before = prepare(second,OTHER_CHOICE,runs=self.runs)["plan"]
        request = dict(OTHER_CHOICE,style_ref=ref)
        revised = self.app.offer(state["session"],request)
        self.assertEqual(revised["style"]["series"][1]["id"],"s2")
        self.assertEqual(revised["style"]["series"][1]["color"],EDIT["color"])
        self.assertEqual(revised["legend"],plain["legend"])
        folder = self.app.confirm(revised["token"],revised["plan_id"],"plan")
        after = read(folder/"plan.json")
        self.assert_visual_change(before,after)
        self.assertEqual(prepare(second,request,runs=self.runs)["plan"],after)
        self.assertEqual(revise_plan(before,{"style_ref":ref},runs=self.runs)["plan"],after)
        self.assertEqual(after["delivery"]["formats"],["pdf"])
        for invalid in (dict(PAIR,style_ref=ref),dict(BASIC,**CONNECTED,style_ref=ref),
                        dict(BRANCH,**CONNECTED,**ERROR,style_ref=ref),
                        dict(choice,style_ref=ref,preset="mono")):
            self.assertEqual(prepare(self.source,invalid,runs=self.runs)["status"],"REJECTED")
        save(self.folder/"comparison.json",dict(before=before,after=after,metadata=meta))

    def test_invalid_target_fields_and_values(self):
        cases = [
            (PAIR,{"s2":{"color":"#004455"}}), (PAIR,{"y3":{"fill":"solid"}}),
            (BASIC,{"fit_line":{"color":"#001122"}}), (BASIC,{"y1":{"line":"dash"}}),
            (dict(BASIC,kind="line",connect=True,connect_reason="按采集顺序"),{"y1":{"fill":"solid"}}),
            (FIT,{"fit_line":{"line":"dot"}}),(FIT,{"fit_line":{"symbol_size":5}}),
            (dict(BASIC,**ERROR),{"e1":{"color":"#000000"}}),
            (dict(BASIC,**ERROR),{"y1":{"error_color":"#445566"}}),
            (PAIR,{"y1":{"x":"other"}}),(PAIR,{"y1":{}}),(PAIR,{}),
        ]
        for key, bad in (("color","red"),("color","#FEFEFE"),("color","#fff"),("color","#FFFFFF"),
                         ("color","#00000Z"),("fill","half"),("symbol","star"),("symbol_size",True),
                         ("symbol_size",1),("symbol_size",20.5),("symbol_size",7.2),
                         ("line","curve"),("line_width",1.1),("line_width",-1),("line_width",5.5),
                         ("line_width",False)):
            cases.append((dict(PAIR,**CONNECTED), {"y2":{key:bad}}))
        outcomes = []
        for choice, edits in cases:
            with self.subTest(edits=edits):
                request = dict(choice,style_overrides=edits)
                result = prepare(self.source,request,runs=self.runs)
                self.assertEqual(result["status"],"REJECTED")
                self.assertIsNone(result["plan"])
                self.assertIn("style_overrides",result["diagnostics"][0]["location"])
                with self.assertRaises(ChoiceError):
                    self.app.offer(self.app.session_id,request)
                outcomes.append(dict(edits=edits,diagnostic=result["diagnostics"][0]))
        self.assertFalse(self.runs.exists())
        save(self.folder/"invalid.json",outcomes)

    def test_bad_refs_and_tampering(self):
        meta = self.record()
        ref = meta["ref"]
        for bad in (None, {}, dict(ref,name=NAME), dict(ref,id="../etc"),dict(ref,version=0),
                    dict(ref,version=True),dict(ref,version=99),dict(ref,sha256="0"*64)):
            result = prepare(self.source,dict(PAIR,style_ref=bad),runs=self.runs)
            self.assertEqual(result["status"],"REJECTED")
            self.assertIsNone(result["plan"])
            with self.assertRaises(ChoiceError):
                self.app.read_style(bad)
        active = self.app.offer(self.app.session_id,dict(PAIR,style_ref=ref))
        file = self.file(ref)
        original = read(file)
        changed = deepcopy(original)
        changed["slots"][1]["color"]="#113355"
        file.write_bytes(raw(changed))
        with self.assertRaises(ChoiceError):
            self.app.confirm(active["token"],active["plan_id"],"plan")
        self.assertEqual(self.app.list_styles(), [])
        self.assertTrue(self.app.style_issues())
        with self.assertRaises(ChoiceError):
            self.app.read_style(dict(ref,sha256=sha256(file.read_bytes()).hexdigest()))
        for key, value in (("units","mV"),("headers",["secret"]),("version",123)):
            injected = deepcopy(original)
            injected.pop("content_sha256")
            injected[key] = value
            injected["content_sha256"] = digest(injected)
            file.write_bytes(raw(injected))
            with self.assertRaises(ChoiceError):
                self.app.read_style(dict(ref,sha256=sha256(file.read_bytes()).hexdigest()))
        self.assertEqual(list(self.runs.iterdir()),[self.runs/"styles"])

    def test_rendered_series_must_be_distinct(self):
        cases = [
            (dict(PAIR, **{**CONNECTED, "kind":"line"}), "y2",
             {"line":"solid"}, [{"line":"dot"}, {"line":"solid","line_width":2}]),
            (PAIR, "y2", {"symbol":"circle","fill":"solid"},
             [{"symbol":"triangle","fill":"solid"}, {"symbol":"circle","fill":"open"}]),
            ({**BRANCH, **CONNECTED, **ERROR}, "s2",
             {"line":"solid","symbol":"circle","fill":"solid"},
             [{"line":"solid"}, {"symbol":"circle","fill":"solid"}]),
        ]
        results = []
        for base, target, collision, valid in cases:
            mono = dict(base, preset="mono")
            saved = self.record(mono)
            for reference in ({}, {"style_ref":saved["ref"]}):
                with self.subTest(target=target, kind=base.get("kind","scatter"), saved=bool(reference)):
                    original = {**mono, **reference}
                    before = self.plan(original)
                    edited = {"style_overrides":{target:collision}}
                    bad = {**original, **edited}
                    result = prepare(self.source,bad,runs=self.runs)
                    self.assertEqual(result["status"],"REJECTED")
                    self.assertIsNone(result["plan"])
                    diagnostic = result["diagnostics"][0]
                    self.assertEqual(diagnostic["code"], "STYLE_COLLISION")
                    for slot in (target[0]+"1",target):
                        self.assertIn(slot, diagnostic["reason"])
                    self.assertEqual(revise_plan(before,edited,runs=self.runs)["status"],"REJECTED")
                    old = self.app.offer(self.app.session_id,original)
                    with self.assertRaises(ChoiceError):
                        self.app.offer(self.app.session_id,bad)
                    with self.assertRaises(ChoiceError):
                        self.app.save_style(self.app.session_id,old["plan_id"],NAME)
                    with self.assertRaises(ChoiceError):
                        self.app.confirm(old["token"],old["plan_id"],"plan")
                    for properties in [*valid, {**collision,"color":"#0072B2"}]:
                        fixed = {**original,"style_overrides":{target:properties}}
                        offer = self.app.offer(self.app.session_id,fixed)
                        self.assertEqual(offer["plan_id"], self.plan(fixed)["plan_id"])
                    results.append(dict(request=bad,diagnostic=diagnostic,valid_controls=len(valid)+1))
        save(self.folder/"collisions.json", results)

    def test_ambiguous_stored_slots_are_rejected(self):
        meta = self.record(dict(PAIR, preset="mono"))
        path = self.file(meta["ref"])
        entry = read(path)
        entry["slots"][1] = deepcopy(entry["slots"][0])
        entry.pop("content_sha256")
        entry["content_sha256"] = digest(entry)
        path.write_bytes(raw(entry))
        reference = dict(meta["ref"], sha256=sha256(path.read_bytes()).hexdigest())
        with self.assertRaises(ChoiceError):
            self.app.read_style(reference)
        result = prepare(self.source, dict(PAIR, style_ref=reference), runs=self.runs)
        self.assertEqual(result["diagnostics"][0]["code"],"STYLE_COLLISION")
        self.assertIsNone(result["plan"])

    def test_expired_cancelled_and_modified_source(self):
        offer = self.app.offer(self.app.session_id,PAIR)
        for session, identity, name in (("old",offer["plan_id"],NAME), (self.app.session_id,"old",NAME),
                                        (self.app.session_id,offer["plan_id"],"../bad")):
            with self.assertRaises(ChoiceError):
                self.app.save_style(session,identity,name)
        with patch.object(selection.time, "monotonic",return_value=self.app.current["until"]):
            with self.assertRaises(ChoiceError):
                self.app.save_style(self.app.session_id,offer["plan_id"],NAME)
        self.app.cancel()
        with self.assertRaises(ChoiceError):
            self.app.save_style(self.app.session_id,offer["plan_id"],NAME)
        offer=self.app.offer(self.app.session_id, PAIR)
        self.source.write_text(TABLE.replace("2.85","0.25"),"utf8")
        with self.assertRaises(ChoiceError):
            self.app.save_style(self.app.session_id,offer["plan_id"],NAME)
        self.assertFalse(self.runs.exists())

    def test_parallel_append(self):
        def append_one(index):
            studio = Studio(self.source, runs=self.runs)
            choice = dict(PAIR,style_overrides={"y1":{"symbol_size":index+3}})
            offer = studio.offer(studio.session_id,choice)
            return studio.save_style(studio.session_id,offer["plan_id"],NAME)
        with ThreadPoolExecutor(max_workers=3) as pool:
            saved = list(pool.map(append_one,range(3)))
        self.assertEqual(sorted(item["ref"]["version"] for item in saved),[1,2,3])
        for i,item in enumerate(saved):
            self.assertEqual(self.app.read_style(item["ref"])["slots"][0]["symbol_size"],i+3)
        self.assertEqual(len(self.app.list_styles()),3)

    def test_cli(self):
        edits = {"y2":EDIT}
        cmd = [sys.executable,"-B","-S","-X","utf8","-m","studio.agent_entry",str(self.source),
               "--data-kind","SIMULATED","--x",X,"--y",Y2,Y,"--labels",*PAIR["labels"],
               "--y-quantity","电压","--kind","linesymbol","--connect","--connect-reason",
               CONNECTED["connect_reason"],"--style-overrides",json.dumps(edits)]
        COMMANDS.append(cmd)
        result = subprocess.run(cmd,cwd=ROOT,capture_output=True,encoding="utf8",timeout=20)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        self.assertEqual(json.loads(result.stdout),prepare(self.source,dict(PAIR,**CONNECTED,style_overrides=edits)))
        save(self.folder/"cli.json",json.loads(result.stdout))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record",type=Path)
    args=parser.parse_args()
    if args.record is None:
        unittest.main(argv=[sys.argv[0]],verbosity=2)
    RECORD=args.record.resolve()
    if RECORD.parent != OUTPUT.resolve() or not RECORD.name.startswith("SIMULATED_"):
        parser.error("Choose a new acceptance/P6/6b/SIMULATED_* directory")
    RECORD.mkdir(parents=True,exist_ok=False)
    with (RECORD/"tests.log").open("x",encoding="utf8") as stream:
        result=unittest.TextTestRunner(stream=stream,verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(LocalStyles))
    save(RECORD/"result.json",dict(kind="SIMULATED",native_execution="NOT_EXECUTED",monitored_attempts=ATTEMPTS,
        tests=result.testsRun,failures=[t.id() for t,_ in result.failures],errors=[t.id() for t,_ in result.errors]))
    print((RECORD/"tests.log").read_text("utf8"))
    sys.exit(0 if result.wasSuccessful() and not ATTEMPTS else 1)
