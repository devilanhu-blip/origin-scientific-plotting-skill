"""SIMULATED review messages, identity changes and honest terminal outcomes."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from http.client import HTTPConnection
from threading import Thread
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch
from studio import web
from studio.selection import Studio, ChoiceError

SOURCE = ROOT / "examples" / "SIMULATED_sensor_channels.csv"
REQUEST = dict(data_kind="SIMULATED", x="时间 [s]", y="通道 A [mV]")
NODE = shutil.which("node")


class Checkout(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory(prefix="SIMULATED_checkout_")
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        self.studio = Studio(SOURCE, runs=self.base / "runs", allow_native=True)
        self.app = web.App(self.studio, once=True)

    def attempt(self, action):
        offer = self.studio.offer(self.studio.session_id, REQUEST)
        folder = self.studio.confirm(offer["token"], offer["plan_id"], action)
        self.app.job = dict(status="running", plan_id=offer["plan_id"], folder=str(folder))
        output = StringIO()
        with redirect_stdout(output):
            self.app.work(folder, action)
        result = json.loads(output.getvalue())
        self.assertEqual(result, self.app.job)
        self.assertEqual(result["action"], action)
        self.assertEqual(result["plan_id"], offer["plan_id"])
        self.assertTrue(self.app.complete)
        if result["status"] == "failed":
            self.assertEqual(result["files"], [])
            self.assertFalse(self.app.files)
        return result

    def test_failure_before_handoff(self):
        with patch.object(web, "launch") as worker, patch.object(
                self.studio, "verify_publication", side_effect=ChoiceError("SIMULATED stale source")):
            result = self.attempt("native")
        self.assertEqual(result["stage"], "verify_confirmation")
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")
        worker.assert_not_called()

    def test_unknown_worker_outcome_is_never_called_a_success(self):
        with patch.object(web, "launch", side_effect=OSError("SIMULATED interruption")):
            result = self.attempt("native")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["stage"], "native_worker")
        self.assertEqual(result["native_execution"], "UNKNOWN")

    def test_failed_offline_publication(self):
        with patch.object(web, "seal_publication", side_effect=OSError("SIMULATED failure")):
            result = self.attempt("plan")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["stage"], "publish")
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")

    def test_offline_published_but_not_drawn(self):
        result = self.attempt("plan")
        self.assertEqual((result["status"],result["stage"]), ("done","published"))
        self.assertEqual(result["native_execution"], "NOT_EXECUTED")
        self.assertEqual({d["purpose"] for d in result["files"]}, {"record"})

    def test_blocked_setup_reports_non_execution(self):
        request = self.base / "SIMULATED_review.json"
        request.write_text(json.dumps(dict(REQUEST, x="absent")), encoding="utf8")
        for args, stage in ((["--native"],"environment"), (["--review", str(request), str(SOURCE)], "prepare")):
            with self.subTest(stage=stage):
                stream = StringIO()
                with redirect_stderr(StringIO()), redirect_stdout(stream), patch.object(
                        launch, "native_issue", return_value="SIMULATED missing module"), patch.object(
                        web, "serve") as serve, self.assertRaises(SystemExit) as exc:
                    launch.main(["--once","--no-browser",*args])
                self.assertEqual(exc.exception.code, 2)
                packet = json.loads(stream.getvalue())
                self.assertEqual((packet["status"],packet["stage"]), ("blocked",stage))
                self.assertIsNone(packet["plan_id"])
                self.assertEqual(packet["native_execution"], "NOT_EXECUTED")
                self.assertEqual(packet["files"], [])
                self.assertNotIn("pending_seed", stream.getvalue())
                serve.assert_not_called()

    def test_conflicts_are_actionable_and_recoverable_on_the_loopback(self):
        p=self.base/"SIMULATED_roles.csv"
        p.write_text("备注,角色,浓度 [mg/L],吸光度 [1]\nfirst,标准,0,0.015\n"
                     '"a\nb",质控,2,0.62\nA,标准,1,0.115\nB,标准,2,0.215\n'
                     "U,未知样,4,0.901\nC,标准,3,0.315\n",encoding="utf8")
        self.studio.load(p)
        query=dict(data_kind="SIMULATED",x="浓度 [mg/L]",y="吸光度 [1]",fit="calibration",
                   fit_reason="按模拟方案限定的标准浓度范围进行无权线性校准")
        with web.LocalServer(self.app) as server, patch.object(web,"launch") as worker:
            thr=Thread(target=server.serve_forever,kwargs={"poll_interval":0.02})
            thr.start()
            def send(key,**args):
                conn=HTTPConnection("127.0.0.1",server.server_port,timeout=8)
                try:
                    conn.request("POST",self.app.prefix+key,json.dumps(args).encode(),
                                 {"Origin":server.origin,"X-Studio":self.app.token,"Content-Type":"application/json"})
                    response=conn.getresponse()
                    return response.status,json.loads(response.read())
                finally:
                    conn.close()
            try:
                session=self.studio.session_id
                good=dict(query,role_column="角色",standard_value="标准")
                code,first=send("offer",session=session,choice=good)
                self.assertEqual(code,200)
                for key in ["preview","refresh-look","offer"]:
                    body={} if key=="offer" else dict(known=[])
                    status,body=send(key,session=session,choice=dict(query,all_standards=True),**body)
                    self.assertEqual(status,400)
                    self.assertNotIn("token",body)
                    issue=next(item for item in body["diagnostics"] if item["code"]=="STANDARD_ROLE_CONFLICT")
                    self.assertEqual(issue["source_rows"],[3,7])
                    self.assertTrue(issue["recovery"])
                    self.assertNotIn("pending_seed",issue)
                self.assertIsNone(self.studio.current)
                self.assertEqual(send("submit",action="native",token=first["token"],plan_id=first["plan_id"])[0],400)
                code,packet=send("offer",session=session,choice=good)
                self.assertEqual(code,200)
                self.assertNotEqual(packet["token"],first["token"])
                self.assertEqual(packet["calibration"]["standard_rows"],[2,5,6,8])
                self.assertAlmostEqual(packet["calibration"]["slope"],0.1)
                self.assertEqual(send("list-styles")[1],dict(styles=[],issues=[]))
                worker.assert_not_called()
            finally:
                server.shutdown()
                thr.join(5)

    @unittest.skipUnless(NODE, "optional Node.js check")
    def test_only_the_same_binding_keeps_a_pen(self):
        script = (ROOT/"studio/checks.js").read_text("utf8")
        case = r"""
const assert=require("node:assert/strict");
const elements={};
function set(id,value){$(id).textContent=value}
function $(id){
 if(!elements[id])elements[id]={replaceChildren(){},append(){},value:''};
 return elements[id]
}
function element(t,v){return {textContent:v,append(){},add(){}}}
function Option(text,value){return {text,value}}
let overrides,refStyle,savedMap,inherited,historyBefore,announced,activePen,styleOrder;
function clearHistory(){historyBefore=[]}
function resetLook(){overrides={};refStyle=null}
function announce(msg){announced=msg}
const copyValue=x=>JSON.parse(JSON.stringify(x));
let c;
const choose=()=>c;
const ink=color=>({color,symbol:'square',symbol_size:6,fill:'open',role:'data_points'});
const paints={kind:"scatter",style:{series:["#0072B2","#6348B8","#009E73"].map(ink)},
 legend:[{label:"east"},{label:"south"},{label:"west"}]};
let boundSlots="";
for(const source of ["draft","review","gallery","history"]){
 clearBindings();styleOrder=null;
 c={x:"time",y:["E","S","W"],labels:["east","south","west"],style_overrides:{y2:{color:"#6348B8"}}};
 inherited=source==="gallery"?"mono":"";
 refStyle=c.style_ref=source==="history"?{version:1}:null;
 historyBefore=[{}];overrides=c.style_overrides;announced="";activePen="y2";
 boundSlots=protectLook(c);rememberSeries(paints);
 assert.equal(protectLook({...c,formats:["pdf"]}),committedBindings);
 assert.equal(overrides.y2.color,"#6348B8");
 c.y=["E","W","W"];protectLook(c);
 assert.ok(mappingWait);assert.equal(overrides.y2.color,"#6348B8");
 c.y=["E","W","S"];c.labels=c.y.slice();protectLook(c);
 assert.ok(!mappingWait);assert.equal(overrides.y3.color,"#6348B8");
 assert.equal(overrides.y2,undefined);assert.equal(activePen,"y3");
 assert.deepEqual(styleOrder,[1,3,2]);assert.deepEqual(c.style_order,[1,3,2]);
 assert.equal(remapBase(styleOrder,[0,2,1]),null);
 assert.deepEqual(remapBase(styleOrder,[2,0,1]),[2,1,3]);
 assert.deepEqual(c.labels,["east","west","south"]);
 assert.equal(inherited,"");assert.equal(historyBefore.length,0);
 assert.deepEqual(c.style_overrides,overrides);
 c.y=["E","W","B"];protectLook(c);assert.ok(mappingWait);
}
for(const change of [{segments:[{start:2,end:4}]},{group_values:["B","A"],group_by:"col"},
 {x:["t1","t2"],y:["W","S"]}]){
 assert.equal(slotOrder(sampleKeys({x:"t",y:["S","W"]}),sampleKeys(change)),null)
}
assert.deepEqual(slotOrder(sampleKeys({x:"t",y:"v",group_by:"id",group_values:["1","01"]}),
                           sampleKeys({x:"t",y:"v",group_by:"id",group_values:["01","1"]})),[1,0]);
assert.equal(slotOrder(["a","b"],["a","a"]),null);
assert.deepEqual(transferablePen({...ink("#332299"),line:"dash",line_width:2},"line"),
                 {color:"#332299",line:"dash",line_width:2});
"""
        subprocess.run([NODE,"-"],input=script+case,encoding="utf8",check=True,timeout=15)

    @unittest.skipUnless(NODE, "optional Node.js check")
    def test_complete_page_script(self):
        script = self.app.page.decode().split("<script>")[-1].split("</script>")[0]
        self.assertIn("function protectLook(",script)
        self.assertIn("function scientificIssues(",script)
        self.assertNotIn("/*__CHECKS_JS__*/",script)
        subprocess.run([NODE,"--check","-"],input=script,encoding="utf8",check=True,timeout=15)


if __name__ == "__main__":
    unittest.main()
