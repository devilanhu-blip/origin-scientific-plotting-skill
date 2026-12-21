"""SIMULATED confirmation, receipt and static summary agree on what changed."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.drafts import draft
from studio.receipt_notes import changed_fields
from studio.selection import Studio
from studio.web import App, picker_page

EXAMPLES=ROOT/"examples"


def example(kind):
    return json.loads((EXAMPLES/f"SIMULATED_width_{kind}.json").read_bytes())


class ReceiptNotes(unittest.TestCase):
    def setUp(self):
        home=tempfile.TemporaryDirectory(prefix="SIMULATED_review_")
        self.addCleanup(home.cleanup)
        self.root=Path(home.name)

    def choose(self,*,both=False,reverse=False,change=False):
        s=Studio(EXAMPLES/"SIMULATED_dual_width.csv",runs=self.root)
        incomplete=example("draft")
        if both:
            incomplete["error_columns"][0]={"header":incomplete["error_columns"][0]["header"]}
        draft(s,incomplete)
        app=App(s)
        q=example("request")
        goal=q["requirements"]
        q["requirements"]=dict(goal,origin="user",previous=deepcopy(goal))
        if reverse:
            for key in ["labels","y","error_columns"]:q[key].reverse()
        if change:
            q.update(preset="talk",page="16:9",formats=["png"])
            q["requirements"].pop("next_edition")
            q["requirements"].update(page="16:9",formats=["png"],black=False)
        approved=app.dispatch("offer",dict(session=s.session_id,choice=q))
        with redirect_stdout(io.StringIO()):
            app.dispatch("submit",dict(plan_id=approved["plan_id"],token=approved["token"],action="plan"))
            app.worker.join(14)
        self.assertEqual(app.job["status"],"done")
        self.assertEqual(app.job["native_execution"],"NOT_EXECUTED")
        self.assertEqual(app.job["width_additions"],approved["width_additions"])
        self.assertEqual(app.job.get("requirement_changes"),approved.get("requirement_changes"))
        plan=json.loads((app.folder/"plan.json").read_bytes())
        self.assertEqual(plan["plan_id"],approved["plan_id"])
        self.assertNotIn("width_additions",plan)
        self.assertNotIn("collection",app.job)
        return approved,app.job,(app.folder/"result.html").read_text("utf8")

    def test_only_evidence_changed_or_reordered(self):
        for flipped in (False,True):
            with self.subTest(flipped=flipped):
                offer,r,page=self.choose(reverse=flipped)
                index=1 if flipped else 2
                self.assertEqual(offer["width_additions"],[dict(slot=index,fields=["source","definition"])])
                self.assertNotIn("调整前",page)
                self.assertNotIn("requirement_changes",r)
                self.assertIn(f"补齐草稿　第 {index} 组来源和定义",page)
                self.assertIn("未生成工程或图件",page)
                self.assertIn("还需生成 OPJU",page)

    def test_real_change_is_not_hidden_by_supplements(self):
        _,r,page=self.choose(both=True,change=True)
        self.assertIn("补齐草稿　第 1 组来源和定义，第 2 组来源和定义",page)
        self.assertEqual(page.count("调整前"),1)
        for title in ("图幅","用色","图件格式","另版要求"):
            self.assertIn(title,r["requirement_changes"])
        self.assertIn("生效颜色",page)
        self.assertIn("85 mm",page)
        self.assertIn("16",page)

    def test_compare_only_effective_requirement_values(self):
        a=dict(formats=["pdf","png"],black=False,origin="agent")
        b=dict(a,formats=["png","pdf"],origin="user",previous=a)
        self.assertEqual(changed_fields(b),[])
        self.assertEqual(changed_fields(dict(b,black=True)),["black"])
        self.assertEqual(changed_fields(dict(origin="user",previous=a)),["black","formats"])
        self.assertEqual(a["formats"],["pdf","png"])

    @unittest.skipUnless(shutil.which("node"),"requires Node to exercise the shipped pair decision")
    def test_filling_a_bound_pair_preserves_sparse_goals_and_style(self):
        page=picker_page("SIMULATED").decode("utf8")
        def part(begin,end):
            start=page.index(begin)
            return page[start:page.index(end,start)]
        source=part("function goalCopy(","function reviseGoal(")
        source+=part("function assignShape(","function setDesiredPage(")
        source+=part("function requestGoals(","function widthTaskName(")
        source+=part("function pairDecision(","$('acceptPairs').onclick=")
        source+=r"""
const assert=require("node:assert/strict"), copyValue=x=>JSON.parse(JSON.stringify(x));
let implicitPairGoal=true,userGoal={errors:"dual"};
const c={x:"Time",y:["East","West"],error_columns:[{header:"h1"},{header:"h2"}]},
 choice={x:c.x,y:c.y,errors:c.error_columns},base={errors:"dual",origin:"user"},
 paper={...base,page:"85mm",formats:["pdf"],black:true,opju:false},
 state={paper:true,hadPaper:true,project:false,talk:false};
assert.equal(requestGoals({...c}).requirements,undefined);
assert.equal(requestGoals({}).requirements.errors,"dual");
implicitPairGoal=false;
assert.equal(requestGoals({...c}).requirements.errors,"dual");
implicitPairGoal=true;
userGoal={errors:"dual",black:true};
assert.deepEqual(requestGoals({...c}).requirements,userGoal);
for (const g of [base,{...base,origin:"agent"},paper,{black:true},null]){
 const before=copyValue(g);
 const o=g===paper?state:{};
 const k=pairDecision(c,choice,g,o);
 assert.ok(k.same&&!k.selectPaper);
 assert.deepEqual(k.req,g||{});
 assert.deepEqual(g,before)
}
for(const kind of ["line","linesymbol"]){
 const source={...c,kind,connect:true,connect_reason:"SIMULATED source order"};
 for (const goal of [null,base,{kind,connect:true,errors:"dual",origin:"user"}]){
  const existing=pairDecision(source,choice,goal,{});
  assert.ok(existing.sameAxes&&existing.same);
  assert.deepEqual(existing.req,goal||{});
  const first=pairDecision({...source,error_columns:undefined},choice,goal,{});
  assert.ok(first.sameAxes&&!first.same);
  assert.deepEqual(first.req,{...(goal||{}),structure:'shared',series:2,kind,connect:true,errors:'dual'});
  assert.equal(source.kind,kind);
  assert.equal(source.connect_reason,"SIMULATED source order")
 }
}
const fresh=pairDecision({},choice,null,{paper:true,project:true});
assert.ok(!fresh.same&&fresh.selectPaper);
assert.deepEqual(fresh.req,{structure:"shared",series:2,kind:"scatter",connect:false,
 errors:"dual",page:"85mm",formats:["pdf"],black:true,opju:true});
const previous={errors:"none",origin:"user"};
assert.equal(pairDecision(c,choice,previous,{}).req.errors,"dual");
const newer=pairDecision(c,choice,{...paper,opju:true},{hadPaper:true,talk:true});
assert.deepEqual(newer.req,{errors:"dual",origin:"user",next_edition:"talk"});
const changed=pairDecision({...c,error_columns:[{},{}]},choice,base,{});
assert.ok(!changed.same);
assert.equal(changed.req.series,2);
"""
        subprocess.run(["node","-"],input=source,encoding="utf8",check=True,timeout=25)

    @unittest.skipUnless(shutil.which("node"),"requires Node to exercise the shipped apply handler")
    def test_error_plots_do_not_reset_the_parent_pens(self):
        page=picker_page("SIMULATED").decode("utf8")
        def part(begin,end):
            start=page.index(begin)
            return page[start:page.index(end,start)]
        code=part("function goalCopy(","function resetRequirements(")
        code+=part("function lookContext(","function slotId(")
        code+=part("function assignShape(","function setDesiredPage(")
        code+="function update(){"+part("const context=lookContext();if(context!==styleScope)","marking();updateLabState();")+"}\n"
        code+=r"""
const assert=require('node:assert/strict'),copyValue=x=>JSON.parse(JSON.stringify(x));
const els={dataShape:{value:"shared"},pairsDialog:{close(){}},useWidth:{checked:false},moveDecision:{}};
const $=id=>(els[id]??={}), segments=()=>[],fitEnabled=()=>false,statError=()=>false,sampleCount=()=>2;
const announce=()=>{},guideVisible=()=>{},showPanel=()=>{},missingPairParts=()=>[],clearBindings=()=>{};
const restoreErrors=errors=>{assert.equal(errors.length,2);els.useWidth.checked=true};
const resetLook=()=>{overrides={}};
const st={session:'test',source:{sha256:'hash'}},anchor=false,busy=false,confirmedSeries={},inherited=false;
let userGoal=null,seedGoal=null,styleScope='',chartKind='',overrides,openedPair,refStyle=null,styleOrder=null;
const choose=()=>({x:'t',y:['North','South'],kind:chartKind,connect:chartKind!=='scatter',connect_reason:'given'});
"""
        code+=part("function pairDecision(","$('tryPairs').onclick")
        code+=r"""
for(const kind of ['line','linesymbol','scatter']){
 chartKind=kind;
 userGoal=seedGoal=null;
 overrides={y1:{color:'#784BB7'}};
 els.useWidth.checked=false;
 styleScope=lookContext();
 openedPair={checked:true,session:st.session,sha:'hash',choice:{...choose(),errors:[{},{}]},
  controls:[1,2].map(n=>({source:{value:'SIMULATED'},definition:{value:'half width'}}))};
 $('acceptPairs').onclick();
 assert.deepEqual(overrides,{y1:{color:'#784BB7'}});
 assert.equal(userGoal.kind,kind);
 assert.equal(userGoal.connect,kind!=='scatter');
 assert.equal(userGoal.errors,'dual');
 assert.equal(els.useWidth.checked,true);
 assert.equal(chartKind,kind);
 assert.equal(styleScope,lookContext())
}
"""
        subprocess.run(["node","-"],input=code,encoding="utf8",check=True,timeout=25)

    @unittest.skipUnless(shutil.which("node"),"requires Node to check shipped view functions")
    def test_same_confirmation_and_receipt_wording(self):
        samples=[]
        for change in [False,True]:
            offer,r,_=self.choose(both=True,change=change)
            samples.append([offer,r,change])
        page=picker_page("SIMULATED").decode("utf8")

        def part(begin,end):
            start=page.index(begin)
            return page[start:page.index(end,start)]

        src="const samples="+json.dumps(samples)+";\n"
        src+=part("const errorCaption=","function goalCopy(")
        src+=part("function briefApproval(","function rememberExchange(")
        src+=r"""
const assert=require("node:assert/strict");
const kinds={scatter:"散点"},layoutName=s=>s,formatName=f=>f,fromFormats=fs=>Array.from(fs).sort().join(","),
 element=(k,s)=>s,holder={rows:[],append(s){this.rows.push(s)},replaceChildren(){this.rows=[]}},$=()=>holder;
const before={kind:"scatter"},after={kind:"scatter",connect:false};
assert.ok(goalDescription(after,before).includes("仅点"));
assert.equal(goalDescription(after,after),"散点");
for (const [offer,r,changed] of samples){
 const lines=[];briefApproval(offer,lines);goalReceipt(r,offer);
 const approval=lines.flat().join(" "),published=holder.rows.join(" ");
 for(const text of [approval,published]){
  assert.equal(text.includes("调整前"),changed);
  assert.equal(text.includes("已调整"),changed);
  assert.ok(text.includes("第 1 组来源和定义，第 2 组来源和定义"));
  assert.ok(!text.includes("undefined"))
 }
 assert.ok(published.includes("生效颜色"));
 assert.ok(published.includes("仍需生成 OPJU"))
}
"""
        subprocess.run(["node","-"],input=src,encoding="utf8",check=True,timeout=25)


if __name__=="__main__":
    unittest.main()
