"""Synthetic offline selection and browser display checks. Never starts Origin."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.selection import Studio
from studio.web import App
from studio.result_index import caption


class Study(unittest.TestCase):
    def setUp(self):
        self.area=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(self.area.cleanup)
        self.runs=Path(self.area.name)/"runs"

    def test_bundled_experiment_carries_display_mode(self):
        for key,mode in (("cycles",None),("repeat-wide","mean_sd"),("repeat-long","mean_sem")):
            s=Studio(runs=self.runs)
            app=App(s)
            state=app.dispatch(key,{})
            seed=state["proposal"]
            self.assertIsNone(s.current)
            q=json.loads(s.path.with_suffix(".json").read_text("utf8"))
            view=app.dispatch("offer",dict(session=s.session_id,choice=q))
            self.assertEqual(seed["plan_id"],view["plan_id"])
            self.assertEqual(view["data_kind"],"SIMULATED")
            if mode:
                self.assertEqual(view["replicates"]["mode"],mode)
                self.assertEqual(view["replicates"],seed["replicates"])
                self.assertFalse("header" in view["error"])
            else:
                self.assertEqual(view["trace_mode"],"partitioned")
                self.assertEqual(len(view["style"]["series"]),4)
            known=[view["digests"][k] for k in ("data_analysis","chart_semantics")]
            carry=app.dispatch("preview",dict(session=s.session_id,choice=dict(q,preset="mono"),known=known))
            self.assertNotIn("token",carry)
            self.assertNotIn("rows",carry)
            self.assertNotIn("replicates",carry)
            self.assertTrue(carry["reuse_rows"])
            self.assertEqual(s.current["token"],view["token"])

    def test_index_distinguishes_summary_from_input_width(self):
        path=ROOT/"examples"/"SIMULATED_replicates_long.csv"
        q=json.loads(path.with_suffix(".json").read_text("utf8"))
        s=Studio(path,runs=self.runs)
        view=s.offer(s.session_id,q)
        job=s.confirm(view["token"],view["plan_id"],"plan")
        plan=json.loads((job/"plan.json").read_text("utf8"))
        self.assertEqual(caption(plan),"均值与 SEM")
        self.assertIn("半宽",caption(dict(data_analysis={"error":{}},chart_semantics={"kind":"scatter"})))


@unittest.skipUnless(shutil.which("node"),"optional browser script checks need Node")
class StudyView(unittest.TestCase):
    def test_switch_levels_clears_stale_card_and_selection(self):
        self.evaluate("function markReading(","function selectLevel(",r"""
const list={children:[0,1,2].map(i=>{
 const el={dataset:{level:String(i)},classList:{toggle(_,on){el.active=on}},
  setAttribute(k,v){el[k]=v},removeAttribute(k){delete el[k]}};
 return el
})};
for(const i of [0,1,null,2,8,null]){
 markReading(list,i);
 for(const [p,child] of list.children.entries()){
  assert.equal(child.active,p===i);
  assert.equal(child['aria-current'],p===i?'true':undefined);
 }
}
""")

    def evaluate(self,begin,end,body):
        js=(ROOT/"studio"/"study.js").read_text("utf8")
        start=js.index(begin)
        code="const assert=require('node:assert/strict');\n"+js[start:js.index(end,start)]+body
        p=subprocess.run([shutil.which("node"),"-"],input=code,encoding="utf8",capture_output=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)

    def test_explicit_headings_only(self):
        self.evaluate("function readingLayouts(","function suggestReadings(",r"""
const layouts=(...words)=>readingLayouts(words.map((q,i)=>({quantity:q,header:q+i,unit:"mV"})));
assert.deepEqual(layouts("时间","电压","电压","循环"),[]);
assert.deepEqual(layouts("样品","时间","电压"),[]);
assert.deepEqual(layouts("水平","独立编号","独立单元"),[]);
assert.equal(layouts("样品","条件","循环")[0].fields.cycleKey,"循环2");
assert.equal(layouts("水平","独立编号")[0].shape,"long-readings");
assert.equal(layouts("重复 1","重复 2","重复 3")[0].columns.length,3);
assert.deepEqual(layouts("重复次数","重复号"),[]);
assert.deepEqual(readingLayouts([{quantity:"重复 1",unit:"K"},{quantity:"重复 2",unit:"mV"}]),[]);
""")

    def test_mean_reports_all_original_rows_and_raw_reports_column(self):
        self.evaluate("function levelName(","function cursorText(",r"""
const groupText=String,numberLabel=String;
const p={y:{unit:"mV"},rows:[[2,2,4.1,.4],[3,2,4.2,0]],
 replicates:{layout:"long",mode:"mean_sem",levels:[
  {level:"01",source_rows:[2,6,12],n:3,x_text:"2",mean:4.1},
  {level:"1",source_rows:[3,7],n:2,x_text:"2",mean:4.2}]}};
assert.equal(levelCaption(p,0),"水平「01」 · X = 2 · n = 3 · 均值 4.1 mV · SEM 0.4 mV · 来源原行 2、6、12");
assert.match(levelCaption(p,1),/「1」.*SEM 0 mV（零宽）.*3、7/);
const raw={rows:[[8,0,1],[8,0,2],[9,2,4]],replicates:{layout:"wide",mode:"raw",axes:[
 {column:5,excel_column:"H",header:"甲"},{column:2,excel_column:"E",header:"乙"}]}};
assert.match(observationCaption(raw,1),/^E8 · 乙.*Y = 2$/);
assert.match(observationCaption(raw,2),/^H9 · 甲.*Y = 4$/);
delete raw.replicates.axes[0].excel_column;
assert.match(observationCaption(raw,2),/^原行 9 列 5/);
""")
