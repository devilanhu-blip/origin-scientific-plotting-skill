"""SIMULATED browser service verification. Never imports the native connector."""
from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.selection import ChoiceError,Studio
from studio.web import App, picker_page
from studio.result_index import caption, inverse_details
from studio.drafts import suggestions

EXAMPLE=ROOT/'examples/SIMULATED_inverse.csv'


class InverseWeb(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_p15_")
        self.addCleanup(temp.cleanup)
        self.q=json.loads(EXAMPLE.with_suffix('.json').read_text('utf8'))
        self.s=Studio(runs=Path(temp.name)/'runs')
        self.app=App(self.s)
        self.state=self.app.dispatch('inverse',{})

    def dispatch(self,method,choice,**extra):
        if method=="preview":extra.setdefault("known",[])
        return self.app.dispatch(method,dict(session=self.s.session_id,choice=choice,**extra))

    def test_one_explicit_method_and_four_sample_results(self):
        self.assertIsNone(self.s.current)
        self.assertEqual(self.state["source"]["row_count"],11)
        self.assertTrue(self.state["source"]["simulated"])
        initial=self.dispatch("offer",self.q)
        self.assertEqual(initial['plan_id'],self.state['proposal']['plan_id'])
        self.assertEqual(initial['inverse'],self.state['proposal']['inverse'])
        self.assertEqual([r[0] for r in initial['rows']],[2,4,6,9,11])
        self.assertEqual([r['x_original'] for r in initial["inverse"]["unknowns"]],[1.5,7.5,None,None])
        self.assertEqual(initial['inverse']['qc'][0]['abs_error'],.01)
        normal=deepcopy(self.q)
        normal.pop("inverse")
        plain=self.dispatch("preview",normal)
        self.assertNotIn("token",plain)
        self.assertNotIn("inverse",plain)
        self.assertEqual(initial['rows'],plain['rows'])
        self.assertNotEqual(initial['digests']['data_analysis'],plain['digests']['data_analysis'])
        self.assertEqual(initial["token"],self.s.current["token"])

    def test_known_and_changed_fields(self):
        initial=self.dispatch("offer",self.q)
        key=[initial["digests"][k] for k in ("data_analysis","chart_semantics")]
        for op in ("preview","refresh-look"):
            change=self.dispatch(op,dict(self.q,preset="talk",page="16:9",formats=["png"]),known=key)
            self.assertTrue(change["reuse_rows"])
            self.assertNotIn("rows",change)
            self.assertNotIn("inverse",change)
            self.assertEqual(key,[change["digests"][k] for k in ("data_analysis","chart_semantics")])
            self.assertEqual('token' in change,op=='refresh-look')
        q=deepcopy(self.q)
        q["inverse"]["x_range"]=[1,3]
        extra=self.dispatch("preview",q,known=key)
        self.assertFalse(extra.get("reuse_rows",False))
        self.assertEqual(extra["inverse"]["x_range"],[1,3])
        q["inverse"]["qc_tolerance"]=.0001
        with self.assertRaises(ChoiceError):
            self.dispatch("refresh-look",q,known=key)
        self.assertIsNone(self.s.current)

    def test_only_reviewed_plan_published(self):
        view=self.dispatch("offer",self.q)
        with redirect_stdout(StringIO()):
            self.app.dispatch("submit",dict(action="plan",token=view["token"],plan_id=view["plan_id"]))
            self.app.worker.join(timeout=12)
        self.assertFalse(self.app.worker.is_alive())
        result=self.app.job
        self.assertEqual(result["status"],"done")
        self.assertEqual(result["action"],"plan")
        self.assertEqual(result["native_execution"],"NOT_EXECUTED")
        self.assertEqual(len(result["files"]),3)
        folder=Path(result["folder"])
        title=caption(json.loads((folder/"plan.json").read_text('utf8')))
        self.assertIn('反算',title)
        index=(folder/'result.html').read_text('utf8')
        self.assertIn("范围内 2 份",index)
        self.assertIn("范围外 2 份",index)
        self.assertIn("查看逐样结果与质控",index)
        self.assertIn("原样 u",index)
        self.assertIn("data_analysis.inverse.unknowns",index)
        self.assertIn("data_analysis.inverse.qc",index)
        self.assertIn("0.0239095517872",index)
        self.assertIn("7.5",index)
        self.assertEqual(index.count("<tbody>"),2)
        self.assertEqual(index.count('data-title="样号"'),5)
        self.assertEqual(index.count('class="warn"'),2)
        self.assertNotIn('<script',index)
        self.assertFalse((folder/"inverse.txt").exists())
        self.assertFalse((folder/"project.opju").exists())

    def test_index_conditional_numbers_and_escaped_labels(self):
        from studio.agent_entry import prepare
        d=prepare(EXAMPLE,self.q)["plan"]["data_analysis"]
        text='<tag>\'"&</td><script>SIMULATED</script>'
        d["inverse"]["unknowns"][0]["id"]=text
        d["inverse"]["reason"]=text
        d["inverse"]["unknowns"][0].update(uncertainty_status="not_estimable",u_measured=None,u_original=None)
        html=inverse_details(d,True)
        self.assertNotIn("<script",html)
        self.assertNotIn(text,html)
        self.assertEqual(html.count("&lt;tag&gt;"),2)
        self.assertEqual(html.count(">不可估<"),2)
        self.assertIn("手工改图后",html)
        self.assertIn("绝对偏差",html)
        self.assertNotIn("0.0239095517872",html.split("<tr>")[2])
        d["inverse"]["qc"]=[]
        self.assertIn("未进行质控判定",inverse_details(d,False))

    def test_mixed_upload_never_preselects_prediction(self):
        result=suggestions(self.s.source)
        self.assertFalse(result["choice"])
        self.assertFalse(result["x"])
        self.assertEqual(result["evidence"][0]["kind"],"calibration_scope")
        self.assertIsNone(self.s.current)
        self.assertEqual(self.state["proposal"]["data_kind"],"SIMULATED")

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript checks need Node")
    def test_unknown_table_keeps_both_uncertainties_and_blank_values(self):
        text=(ROOT/"studio/inverse.js").read_text("utf8")
        def block(a,b):
            i=text.index("function "+a+"(")
            return text[i:text.index("function "+b+"(",i)]
        view=self.dispatch("preview",self.q)
        script=block('inverseNumber','resetInverse')+block('inverseIssue','reconsiderInverse')+block(
            'inverseRows','inverseTable')+block('calibrationHeadings','inverseSuggestion')
        script+=text[text.index('const intervalLabels'):text.index('function inverseNumber')]
        script+='const v='+json.dumps(view['inverse'],ensure_ascii=False)+';\n'
        script+='const src='+json.dumps(self.s.source,ensure_ascii=False)+';\n'
        script+='const hint='+json.dumps(suggestions(self.s.source),ensure_ascii=False)+';\n'
        script+=r"""
const assert=require('node:assert/strict');
const a=inverseRows(v,false);assert.equal(a[1][6],'7.5');
const isWorkbook=()=>false;
assert.equal(inverseLocation('降响应!C12 row[12].column[1]'),'降响应!C12');
assert.equal(inverseLocation('row[12].column[1]'),'原行 12 · 第 1 列');
assert.deepEqual(inverseDiagnostic({code:'INVERSE_QC',location:'降响应!C12 row[12].column[1]'}).source_rows,[12]);
assert.equal(a[1][4],'2.5');assert.ok(Math.abs(Number(a[1][5])*3-Number(a[1][7]))<1e-9);
assert.deepEqual(a[2].slice(4),['—','—','—','—','高于上限']);
assert.deepEqual(a[3].slice(4),['—','—','—','—','低于下限']);
assert.equal(inverseRows(v,true)[0][5],'0.01');
assert.equal(inverseIssue(v),'');assert.ok(inverseIssue({...v,independent:false}));
assert.equal(nearPrintedEdge(v),false);
const mixed=calibrationHeadings(src,hint);
assert.equal(mixed.standard,'标准');assert.equal(mixed.unknown,'未知样');
assert.equal(mixed.qc,'质控');assert.equal(mixed.dilution,'稀释倍数');
assert.ok(!calibrationHeadings(src,{evidence:[]}));
const extra={...src,columns:[...src.columns,{quantity:'响应电压',header:'响应电压 [mV]'}]};
assert.ok(!calibrationHeadings(extra,hint));
for(const x of ['','-','0.1.2','0x11','nan','-Infinity','1e400','1e-400'])assert.equal(inverseNumber(x),null);
assert.equal(inverseNumber('1.5e-2'),.015);
"""
        proc=subprocess.run([shutil.which('node'),'-'],input=script,text=True,encoding="utf8",
                            capture_output=True,timeout=20)
        self.assertEqual(proc.returncode,0,proc.stderr)

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript checks need Node")
    def test_axis_edit_dispatch_isolates_each_scientific_method(self):
        page=picker_page("SIMULATED_token").decode("utf8")
        def part(start,end):
            i=page.index(start)
            return page[i:page.index(end,i)]
        script=r"""
const assert=require('node:assert/strict');
const values={};const $=id=>values[id]??={value:'',checked:false,hidden:true};
function set(id,t){$(id).textContent=t}
"""+part("function changedAxis(","function setCount(")+part(
            "const inverseMode=","const intervalLabels=")+part(
            "function reconsiderInverse(","for(const id of ['roleColumn'")+part(
            "const kinetic=","const arrTransform=")+part(
            "function resetKinetics(","function syncKinetics(")+part(
            "function changedInput(","for(const id of ['sameReaction'")+r"""
$('analysis').value='calibration';assert.equal(changedAxis(),false);
for(const mode of ['arrhenius','inverse']){
 $('analysis').value=mode;$('fitReason').value='basis';$('inverseLow').value='0.5';
 $('inverseIndependent').checked=$('inverseEqual').checked=true;
 $('naturalLog').checked=true;$('inverseReason').value='one independent reading';
 assert.equal(changedAxis(),true);
 assert.equal($('fitReason').value,'');
 assert.equal($('analysis').value,mode);
 assert.equal($('naturalLog').checked,mode!=='arrhenius');
 assert.equal($('inverseLow').value,mode==='inverse'?'':'0.5');
 assert.equal($('inverseIndependent').checked,mode!=='inverse');
 assert.equal($('inverseEqual').checked,mode!=='inverse');
}
"""
        p=subprocess.run([shutil.which("node"),"-"],input=script,encoding="utf8",capture_output=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript checks need Node")
    def test_inline_bundle_parses(self):
        page=picker_page("SIMULATED_token").decode('utf8')
        self.assertNotIn("/*__INVERSE_",page)
        self.assertIn('未知样反算预览',page)
        script=page.split('<script>')[-1].split('</script>')[0]
        p=subprocess.run([shutil.which('node'),'--check'],input=script,encoding='utf8',capture_output=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
