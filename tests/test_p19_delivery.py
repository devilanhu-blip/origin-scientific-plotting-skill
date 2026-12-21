"""SIMULATED independent edition, snapshot and visual-review tests. Never launch Origin."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from html import escape
from io import StringIO
import json
from pathlib import Path
import sys
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio import visual_review
from studio.history import inspect_run
from studio.result_index import width_details,goal_details
from studio.drafts import draft
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from studio.web import App,picker_page

EX=ROOT/"examples"/"SIMULATED_dual_width.csv"


def read(path):
    return json.loads(path.read_bytes())


def digest(folder):
    return {p.name:sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}


class EditionWorkflow(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(prefix="SIMULATED_paired_")
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.file=self.home/EX.name
        self.file.write_bytes(EX.read_bytes())
        self.runs=self.home/"work"
        self.q=read(EX.with_suffix(".json"))
        self.q.update(page="85mm",preset="mono",formats=["pdf"],
                      requirements=dict(errors="dual",black=True,page="85mm",formats=["pdf"],
                                        opju=True,next_edition="talk",origin="user"))
        self.studio=Studio(self.file,runs=self.runs)
        self.app=App(self.studio)

    def finish(self,key,**kw):
        with redirect_stdout(StringIO()):
            self.app.dispatch(key,kw)
            self.app.worker.join(15)
        self.assertFalse(self.app.worker.is_alive())
        return self.app.job

    def start(self):
        s=self.studio
        seed=prefill(s,self.q)
        self.first_choice=self.app.dispatch("offer",dict(session=s.session_id,choice=self.q))
        self.assertEqual(self.first_choice["plan_id"],seed["plan_id"])
        self.first_receipt=self.finish("submit",token=self.first_choice["token"],plan_id=seed["plan_id"],action="plan")
        self.assertEqual(self.first_receipt["status"],"done")
        self.first=self.app.folder
        self.unchanged=digest(self.first)
        self.original=read(self.first/"plan.json")
        self.query=dict(session=s.session_id,run_id=self.first.name,plan_id=seed["plan_id"],edition="talk")

    def prepare_second(self):
        result=self.app.dispatch("edition-preview",self.query)
        self.assertIsNone(self.studio.current)
        p=result["preview"]
        self.assertNotIn("token",p)
        self.assertNotIn("target",p)
        self.assertTrue(p["requirement_check"]["matched"])
        self.assertFalse(p["requirement_check"]["actual"]["black"])
        self.assertEqual(p["requirements"]["previous"],self.q["requirements"])
        self.assertEqual(len(list(self.runs.glob("*/confirmation.json"))),1)
        return dict(self.query,second_id=p["plan_id"],preview_id=result["preview_id"],action="plan")

    def test_explicit_two_plans_and_separate_receipts(self):
        self.start()
        args=self.prepare_second()
        previous=self.first_choice
        with self.assertRaises(ChoiceError):
            self.studio.confirm(previous["token"],previous["plan_id"],"plan")
        result=self.finish("edition-confirm",**args)
        self.assertEqual(result["status"],"done")
        second=self.app.folder
        self.assertNotEqual(second,self.first)
        self.assertEqual(result["edition_of"],self.first.name)
        self.assertEqual(result["parent"]["changed"],["appearance","delivery"])
        self.assertEqual((self.first/"rows.csv").read_bytes(),(second/"rows.csv").read_bytes())
        other=read(second/"plan.json")
        for key in ("data_analysis","chart_semantics"):
            self.assertEqual(other[key],self.original[key])
        for key in ("appearance","delivery"):
            self.assertNotEqual(other["digests"][key],self.original["digests"][key])
        self.assertEqual(other["delivery"]["page"],"16:9")
        self.assertEqual(other["delivery"]["formats"],["png"])
        for folder in (self.first,second):
            self.assertTrue(inspect_run(self.runs,folder.name)["can_view"])
            text=(folder/"result.html").read_text("utf8")
            self.assertIn("还需生成 OPJU",text)
            self.assertIn("未生成工程或图件",text)
            self.assertFalse((folder/"project.opju").exists())
            self.assertNotIn("<script",text)
        self.assertEqual(digest(self.first),self.unchanged)
        with self.assertRaises(ChoiceError):
            self.app.dispatch("edition-confirm",args)

    def test_example_draft_keeps_first_pair_without_authorizing(self):
        pending=read(EX.with_name("SIMULATED_width_draft.json"))
        ready=read(EX.with_name("SIMULATED_width_request.json"))
        saved=draft(self.studio,pending)
        self.assertEqual(saved["choice"]["error_columns"][0],ready["error_columns"][0])
        self.assertEqual(set(saved["missing"]),{"error_columns[1].source","error_columns[1].definition"})
        self.assertIsNone(self.studio.current)
        self.assertNotIn("token",saved)
        self.assertIsNone(saved["plan_id"])
        self.q=ready
        self.start()
        self.assertTrue(self.first_choice["requirement_check"]["matched"])
        self.assertEqual(self.first_receipt["next_edition"],"talk")
        self.assertEqual(self.first_receipt["native_execution"],"NOT_EXECUTED")
        self.assertEqual(self.prepare_second()["action"],"plan")

    def test_reload_with_other_goals_still_requires_explicit_withdrawal(self):
        s=self.studio
        pending=deepcopy(self.q)
        goal=pending["requirements"]={"black":True,"opju":True,"origin":"agent"}
        del pending["error_columns"][1]["source"]
        draft(s,pending)
        session=s.session_id
        state=self.app.dispatch("reload",{})
        self.assertNotEqual(s.session_id,session)
        self.assertEqual(state["retained_requirements"],goal)
        self.assertTrue(state["pending_widths"])
        self.assertIsNone(s.current)
        self.assertNotIn("proposal",state)
        request=deepcopy(pending)
        del request["error_columns"]
        args=dict(session=s.session_id,choice=request)
        with self.assertRaises(ChoiceError):
            self.app.dispatch("offer",args)
        self.assertIsNone(s.current)
        request["requirements"]=dict(goal,errors="none",previous=goal,origin="user")
        chosen=self.app.dispatch("offer",args)
        self.assertEqual(chosen["requirement_check"]["actual"]["errors"],"none")
        self.assertNotIn("errors",chosen)
        self.assertNotIn("error_rows",chosen)
        self.assertFalse(s.pending_widths())

    def test_browser_import_requires_fresh_original_for_both_requests(self):
        s=self.studio
        s.load(self.file,browser_import=True)
        expected=sha256(self.file.read_bytes()).hexdigest()
        req=dict(session=s.session_id,choice=self.q)
        one=self.app.dispatch("offer",req)
        result=self.finish("submit",token=one["token"],plan_id=one["plan_id"],action="plan",browser_sha256=expected)
        self.assertEqual(result["status"],"done")
        folder=self.app.folder
        frozen=digest(folder)
        query=dict(session=s.session_id,run_id=folder.name,plan_id=result["plan_id"],edition="talk")
        for stage in ("edition-preview","edition-confirm"):
            wrong=dict(query,browser_sha256="0"*64)
            if stage=="edition-confirm":
                valid=self.app.dispatch("edition-preview",dict(query,browser_sha256=expected))
                wrong.update(action="plan",preview_id=valid["preview_id"],second_id=valid["preview"]["plan_id"])
            with self.assertRaises(ChoiceError):
                self.app.dispatch(stage,wrong)
            self.assertIsNone(s.current)
            self.assertEqual(digest(folder),frozen)
        self.assertEqual(len(list(self.runs.glob("*/plan.json"))),1)

    def test_second_preview_expires_without_changing_the_first(self):
        self.start()
        args=self.prepare_second()
        with patch("studio.second_edition.time.monotonic",return_value=10**12):
            with self.assertRaises(ChoiceError):
                self.app.dispatch("edition-confirm",args)
        self.assertIsNone(self.studio.current)
        self.assertIsNone(self.app.pending_edition)
        self.assertEqual(self.unchanged,digest(self.first))
        self.assertNotEqual(args["preview_id"],self.prepare_second()["preview_id"])

    def test_preview_cancel_replay_and_wrong_confirmation(self):
        self.start()
        prior=self.prepare_second()
        self.app.dispatch("edition-cancel",dict(session=self.studio.session_id))
        with self.assertRaises(ChoiceError):
            self.app.dispatch("edition-confirm",prior)
        self.assertNotEqual(prior["preview_id"],self.prepare_second()["preview_id"])
        with self.assertRaises(ChoiceError):
            self.app.dispatch("edition-confirm",prior)
        for field,bad in (("action","native"),("second_id","0"*64),("edition","paper"),
                          ("run_id","SIMULATED_invalid"),("plan_id","0"*64)):
            args=self.prepare_second()
            with self.assertRaises(ChoiceError):
                self.app.dispatch("edition-confirm",dict(args,**{field:bad}))
            self.assertIsNone(self.studio.current)
        self.assertEqual(self.unchanged,digest(self.first))
        self.assertEqual(len(list(self.runs.glob("*/plan.json"))),1)

    def test_change_in_original_or_first_index_blocks_new_edition(self):
        self.start()
        for path in (self.file,self.first/"result.html",self.first/"rows.csv",
                     self.first/"plan.json",self.first/"confirmation.json",self.first/"published.json"):
            args=self.prepare_second()
            raw=path.read_bytes()
            path.write_bytes(raw+b" ")
            with self.assertRaises(ChoiceError):
                self.app.dispatch("edition-confirm",args)
            self.assertIsNone(self.studio.current)
            path.write_bytes(raw)
        self.assertEqual(self.unchanged,digest(self.first))
        self.assertEqual(len(list(self.runs.glob("*/plan.json"))),1)

    def test_failed_second_publish_keeps_first_and_returns_no_files(self):
        self.start()
        args=self.prepare_second()
        with patch("studio.web.seal_publication",side_effect=ChoiceError("SIMULATED test interruption")):
            result=self.finish("edition-confirm",**args)
        self.assertEqual(result["status"],"failed")
        self.assertEqual(result["files"],[])
        self.assertNotIn("index",result)
        self.assertNotEqual(Path(result["folder"]),self.first)
        self.assertFalse((self.app.folder/"published.json").exists())
        self.assertTrue(inspect_run(self.runs,self.first.name)["can_view"])
        self.assertEqual(self.unchanged,digest(self.first))

    def test_one_shot_and_single_delivery_never_enable_a_second(self):
        self.app.once=True
        self.start()
        self.assertTrue(self.app.complete)
        self.assertNotIn("next_edition",self.first_receipt)
        with self.assertRaises(ChoiceError):
            self.app.dispatch("edition-preview",self.query)
        self.app=App(self.studio)
        self.app.folder=self.first
        self.app.job=self.first_receipt
        with self.assertRaises(ChoiceError):
            self.app.dispatch("edition-preview",self.query)

    def test_error_table_preserves_all_values_and_escapes_source(self):
        self.start()
        plan=deepcopy(self.original)
        raw='</summary><script>SIMULATED</script> & "'
        plan["data_analysis"]["errors"][1]["source"]=raw
        content=width_details(plan)
        self.assertEqual(content.count("<tr>"),2+len(plan["data_analysis"]["rows"])*2)
        self.assertIn(escape(raw),content)
        self.assertNotIn("<script",content)
        self.assertIn("0.25",content)
        self.assertIn("乙半宽 [mV]",content)
        self.assertIn("甲半宽 [mV]",content)
        changed=plan["data_analysis"]["error_bindings"]
        changed[0]["error_column"]=changed[1]["error_column"]
        with self.assertRaises(ChoiceError):width_details(plan)
        self.assertIn("另一版",goal_details(self.original,False))
        self.assertNotIn("还需生成 OPJU",goal_details(self.original,True))

    def test_partial_crossed_sources_cannot_preview_or_authorize(self):
        s=self.studio
        self.app.dispatch("offer",dict(session=s.session_id,choice=self.q))
        pending=deepcopy(self.q)
        pending["error_columns"][1]={"source":"仪器给定乙半宽"}
        with self.assertRaises(ChoiceError):
            self.app.dispatch("check-widths",dict(session=s.session_id,choice=pending))
        self.assertIsNone(s.current)
        pending["error_columns"][1]={}
        result=self.app.dispatch("check-widths",dict(session=s.session_id,choice=pending))
        self.assertIn("error_columns[1].header",result["missing"])
        self.assertNotIn("token",result)
        self.assertIsNone(s.current)

    @unittest.skipUnless(shutil.which("node"),"requires Node for shipped JavaScript")
    def test_render_confirmed_dual_receipt_without_losing_the_next_action(self):
        self.start()
        page=picker_page("SIMULATED").decode("utf8")

        def block(start,end):
            index=page.index(start)
            return page[index:page.index(end,index)]

        src="const offer="+json.dumps(self.first_choice)+";\nconst result="+json.dumps(self.first_receipt)+";\n"
        src+=block("function pairBound(","function pairPoint(")
        src+=block("function timeText(","function versionChanges(")
        src+=block("function goalReceipt(","function rememberExchange(")
        src+=block("let editionBase=","function editionFacts(")
        src+=block("function editionMessage(","async function editionParams(")
        src+=block("async function submit(action,second=null)","$('go').onclick=()=>submit(")
        src+=r"""
const assert=require("node:assert/strict");
const empty=()=>{},nodes=new Map();
function element(tag,textContent=""){
 return {tag,textContent,children:[],dataset:{},append(...xs){this.children.push(...xs)},
  replaceChildren(...xs){this.children=xs},close:empty,removeAttribute:empty,scrollIntoView:empty,
  classList:{toggle:empty,add:empty},querySelectorAll:()=>[]}
}
const $=id=>{if(!nodes.has(id))nodes.set(id,element(id));return nodes.get(id)};
const set=(id,value)=>{$(id).textContent=value};
const document={querySelectorAll:()=>[]},st={session:"SIMULATED",proposal:{}},anchor=null;
let plan,once=false,busy=false,answer=result,problem=empty,displayFailure=false;
const numberLabel=x=>String(Number(x.toPrecision(7)));
const api=async()=>answer,lock=v=>{busy=v};
const goalDescription=()=>"SIMULATED",lastRun="SIMULATED_first";
const clearLightReview=empty,clearSavedInverse=empty,showChecks=empty,presentResult=empty;
const showDelivery=()=>{if(displayFailure)throw Error("SIMULATED rendering error")};
const savedInverse=empty,savedOptical=empty,updateLabState=empty;
const cells=row=>row.children.map(x=>String(x.textContent));
(async()=>{
 for(once of [false,true]){
  answer={...result};
  if(once)delete answer.next_edition;
  plan=offer;
  await submit("plan");
  assert.equal($("status").textContent,"离线计划已保存",$("msg").textContent);
  assert.equal($("savedWidths").hidden,false);
  const tables=$("savedWidthsData").children.filter(x=>x.tag==="div").map(x=>x.children[0]);
  assert.equal(tables.length,2);
  assert.equal(tables[0].children.length,7);
  assert.equal(tables[1].children.length,7);
  assert.deepEqual(cells(tables[0].children[1]).slice(-2),["-0.35","0.15"]);
  assert.deepEqual(cells(tables[1].children[2]).slice(-2),["0.3","0.3"]);
  assert.equal($("nextBlock").hidden,false);
  assert.equal($("previewSecond").hidden,once);
  assert.equal(editionBase?.run_id,once?undefined:lastRun);
  assert.equal(busy,false);
 }
 once=false;
 answer=result;
 displayFailure=true;
 plan=offer;
 await submit("plan");
 assert.equal($("status").textContent,"离线计划已保存");
 assert.equal($("path").textContent,result.folder);
 assert.match($("msg").textContent,/result\.html/);
 assert.equal($("nextBlock").hidden,true);
 displayFailure=false;
 for(const bad of [{plan_id:"SIMULATED_other"},{action:"native"}]){
  plan=offer;answer={...result,...bad};
  await submit("plan");
  assert.equal($("status").textContent,"未完成提交");
  assert.equal($("nextBlock").hidden,true);
  assert.match($("msg").textContent,/回执未对应/);
 }
 assert.equal(timeText("2026-12-21T07:28:49.468761+00:00"),timeText("2026-12-21T15:28:49.468761+08:00"));
 assert.equal(timeText("2026-12-21T15:28:49"),"2026-12-21 15:28");
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-"],input=src,encoding="utf8",check=True,timeout=25)

    def test_review_unavailable_for_plan_even_when_requested(self):
        self.start()
        marker=self.unchanged["published.json"]
        req=dict(run_id=self.first.name,published_sha256=marker,scope="current",
                 plan_id=self.original["plan_id"],source=True,graphics=True,files=True)
        with self.assertRaises(ChoiceError):
            self.app.dispatch("review-delivery",req)
        self.assertFalse((self.runs/"reviews").exists())

    def test_failed_last_check_cannot_leave_a_success_marker(self):
        self.runs.mkdir()
        item=dict(status="verified",action="native",can_view=True,run_id="SIMULATED_20260101_123456_abcdef90",
                  plan_id="1"*64,published_sha256="2"*64)
        args=dict(scope="current",run_id=item["run_id"],plan_id=item["plan_id"],
                  published_sha256=item["published_sha256"],source=True,graphics=True,files=True)
        for invalid in [dict(item,published_sha256="3"*64),dict(item,status="invalid",can_view=False)]:
            with patch("studio.history.inspect_run",side_effect=[item,item,invalid]):
                with self.assertRaises(ChoiceError):
                    self.app.dispatch("review-delivery",args)
            self.assertFalse(visual_review.status(self.runs,item)["complete"])
            self.assertEqual(list((self.runs/"reviews").iterdir()),[])
        with patch("studio.history.inspect_run",return_value=item):
            self.assertTrue(self.app.dispatch("review-delivery",args)["complete"])

    def test_separate_explicit_review_receipt_and_change_detection(self):
        self.runs.mkdir()
        item=dict(status="verified",action="native",can_view=True,run_id="SIMULATED_20260101_123456_abcdef90",
                  plan_id="1"*64,published_sha256="2"*64)
        def now():return dict(item)
        fields=dict(plan_id=item["plan_id"],source=True,graphics=True,files=True)
        for key in ("source","graphics","files"):
            with self.assertRaises(ChoiceError):
                visual_review.confirm(self.runs,item,dict(fields,**{key:False}),now)
        self.assertFalse(visual_review.status(self.runs,item)["complete"])
        with self.assertRaises(ChoiceError):
            visual_review.confirm(self.runs,item,fields,lambda:dict(item,published_sha256="3"*64))
        result=visual_review.confirm(self.runs,item,fields,now)
        self.assertEqual(result,visual_review.confirm(self.runs,item,fields,now))
        self.assertTrue(result["complete"])
        self.assertFalse(visual_review.status(self.runs,dict(item,plan_id="4"*64))["complete"])
        path,=(self.runs/"reviews").glob("*.json")
        path.write_bytes(path.read_bytes()+b"INVALID")
        self.assertFalse(visual_review.status(self.runs,item)["complete"])


if __name__=="__main__":
    unittest.main()
