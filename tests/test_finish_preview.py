"""SIMULATED end-to-end delivery proposals. No Origin or live browser is needed here."""
from pathlib import Path
import json
import subprocess
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio.web import App
from studio.selection import Studio,ChoiceError
from studio.drafts import draft
from studio.choices import catalog
from studio.review import prefill
from studio.result_index import caption


class FinishPreview(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(prefix="SIMULATED_pages_")
        self.addCleanup(folder.cleanup)
        self.runs=Path(folder.name)/"runs"
        self.data=ROOT/'examples/SIMULATED_phased.csv'
        self.q=json.loads(self.data.with_suffix('.json').read_text('utf8'))
        self.studio=Studio(self.data,runs=self.runs)
        self.app=App(self.studio)

    def choose(self,method,q,**extra):
        return self.app.dispatch(method,dict(session=self.studio.session_id,choice=q,**extra))

    def test_whole_source_lookup_respects_actual_stage_boundaries(self):
        s=self.studio
        args={"session":s.session_id,"header":"阶段"}
        p=self.app.dispatch("phase-options",args)
        self.assertEqual(p["phases"],[dict(value="升温",first=2,last=5,count=4),
                                     dict(value="降温",first=6,last=9,count=4)])
        self.assertIsNone(s.current)
        for header in ["记录号",None,1,"阶段 "]:
            with self.assertRaises(ChoiceError):
                self.app.dispatch("phase-options",dict(args,header=header))
        example=self.app.dispatch("phased",{})
        self.assertEqual(example["proposal"]["phases"]["samples"],["甲","乙"])
        self.assertEqual([t['y']['column'] for t in example['proposal']['traces']],[5,5,2,2])
        with self.assertRaises(ChoiceError):
            self.app.dispatch("phase-options",args)
        self.assertIsNone(s.current)

    def test_candidate_intent_never_chooses_lines_or_issues_token(self):
        seed=draft(self.studio,{"purpose":"paper","data_kind":"SIMULATED"})
        entries=seed["suggestions"]["structures"]
        self.assertEqual([e['mode'] for e in entries[:2]],["phased","raw"])
        for rec,number in zip(entries[:2],[4,2]):
            q={**seed["choice"],**rec["choice"]}
            self.assertNotIn("connect",q)
            self.assertNotIn("fit",q)
            f=self.choose('preview',q,known=[])
            self.assertEqual(f['kind'],'scatter')
            self.assertNotIn("token",f)
            self.assertEqual(len(f['legend']),number)
            self.assertEqual(f['delivery']['page'],'85mm')
            self.assertIsNone(self.studio.current)
        self.assertFalse(self.runs.exists())

    def test_previewing_outputs_cannot_bridge_a_changed_source(self):
        p=self.runs.parent/"SIMULATED_new.csv"
        p.write_bytes(self.data.read_bytes())
        studio=Studio(p,runs=self.runs)
        app=App(studio)
        old=app.dispatch('offer',dict(session=studio.session_id,choice=self.q))
        app.dispatch('cancel',{})
        preview=dict(session=studio.session_id,choice=dict(self.q,page="85mm",formats=['pdf']),
                     known=[old['digests'][k] for k in ('data_analysis','chart_semantics')])
        earlier=app.dispatch('preview',preview)
        self.assertTrue(earlier["reuse_rows"])
        self.assertNotIn("token",earlier)
        changed=p.read_bytes().replace(b"0.74",b"0.72")
        self.assertNotEqual(changed,self.data.read_bytes())
        p.write_bytes(changed)
        with self.assertRaises(ChoiceError):
            app.dispatch("preview",preview)
        with self.assertRaises(ChoiceError):
            app.dispatch("offer",dict(session=studio.session_id,choice=preview['choice']))
        self.assertIsNone(studio.current)
        self.assertFalse(self.runs.exists())

    def test_location_and_column_labels_are_explicit(self):
        page=self.app.page.decode("utf8")
        for term in ("重合的 Y 原格","接至值表行","仪器原行另列","如何继续生成可编辑的 Origin 工程",
                     "用本表选成品","已带入坐标和分组。请核对原表","$('continueRoot').disabled=false",
                     "2–3","整理仪器 CSV"):
            self.assertTrue(term in page,term)

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript checks need Node")
    def test_structure_button_checks_current_controls_before_adopting(self):
        seed=draft(self.studio,{"data_kind":"SIMULATED"})
        text=(ROOT/'studio/finish.js').read_text('utf8')
        script=text[:text.index("function proposalForPurpose(")]
        script+="\nconst src="+json.dumps(self.studio.source,ensure_ascii=False)+";\n"
        script+="const choices="+json.dumps(seed["suggestions"],ensure_ascii=False)+";\n"
        script+=r"""
const assert=require('node:assert/strict');
const buttons=[],elements={};
function element(tag,label) {
 const el={value:'',isConnected:true,append(){},replaceChildren(){}};
 if(tag==='button')buttons.push(el);
 return el;
}
const $=id=>(elements[id]??=element('div'));
const st={source:src,session:'unit'},chartKind='scatter',plan=null,anchor=null,
  refStyle=null,busy=false,explicitUnits={},copyValue=o=>JSON.parse(JSON.stringify(o));
const ys=()=>[$('y')],segments=()=>[],rowList=x=>x.join(',');
const off=()=>false,paired=off,jobMode=off,studyMode=off,hasScreen=off;
const blank=()=>{},clearBindings=blank,guideVisible=blank,resetWidths=blank,resetFit=blank,
  chooseKind=blank,showPanel=blank,update=blank,announce=blank;
$('work').scrollIntoView=blank;
let didGroup=false,adopted=null;
const grouped=()=>didGroup,selectAxes=q=>{adopted=q};
assert.equal(showStructureCards(src,choices,{}),true);
assert.equal(buttons.length,2);
didGroup=true;buttons[0].onclick();assert.equal(adopted,null);
didGroup=false;buttons[0].onclick();assert.deepEqual(adopted,choices.structures[0].choice);
assert.equal($('connect').checked,false);
adopted=null;buttons[1].onclick();assert.equal(adopted,null);
"""
        subprocess.run(['node'],input=script.encode('utf8'),timeout=12,check=True)

    def test_finished_choices_are_conditional_and_only_one_can_be_confirmed(self):
        q=deepcopy(self.q)
        q['style_overrides']={'y4':{'symbol':'triangle','fill':'open'}}
        s=self.studio
        seed=prefill(s,q)
        a=self.choose("offer",q)
        self.assertEqual(a['plan_id'],seed['plan_id'])
        self.app.dispatch('cancel',{})
        known=[a['digests'][field] for field in ('data_analysis','chart_semantics')]
        ids=set()
        for name,style in catalog()['purposes'].items():
            v=dict(q,formats=style['formats'],preset=style['preset'])
            if style['page']!='origin_default':
                v.update(page=style['page'])
            o=self.choose('preview',v,known=known)
            self.assertTrue(o["reuse_rows"])
            self.assertEqual(o['style']['series'][3]['symbol'],'triangle')
            self.assertEqual(o['delivery']['formats'],style['formats'])
            self.assertNotIn('token',o)
            self.assertIsNone(s.current)
            if name=='talk':
                wide=v
                expected=o['plan_id']
            ids.add(o['plan_id'])
        self.assertEqual(len(ids),4)
        with self.assertRaises(ChoiceError):
            s.confirm(a['token'],a['plan_id'],'plan')
        b=self.choose("offer",wide)
        self.assertEqual(b['plan_id'],expected)
        self.assertEqual(a['rows'],b['rows'])
        self.assertEqual(a['traces'],b['traces'])
        f=s.confirm(b['token'],b['plan_id'],'plan')
        self.assertIn('双样品分阶段',caption(json.loads((f/'plan.json').read_text('utf8'))))
        self.assertFalse((f/'project.opju').exists())

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript checks need Node")
    def test_ledger_matches_original_columns_and_never_invents_connections(self):
        original=self.app.dispatch('source-page',dict(session=self.studio.session_id,page=1))
        result=self.choose('preview',self.q,known=[])
        text=(ROOT/'studio/finish.js').read_text('utf8')
        js=text[text.index('function traceLedger('):text.index('function paintLedger(')]
        js+=text[text.index('function proposalForPurpose('):text.index('function purposeFacts(')]
        js+="const data="+json.dumps(result,ensure_ascii=False)+";\n"
        js+="const source="+json.dumps(original["rows"],ensure_ascii=False)+";\n"
        js+=r"""
const assert=require('node:assert/strict');
const copyValue=o=>JSON.parse(JSON.stringify(o));
const ledger=traceLedger(data,source),rows=ledger.entries;
assert.equal(rows.length,16);
assert.deepEqual(rows.filter(v=>v.next===undefined).map(x=>x.n),[5,9,5,9]);
assert.equal(rows[0].raw[4],'0.00');
assert.equal(rows[8].raw[1],'0.12');
const wrong=copyValue(data);
wrong.traces[0].edges[2]=[5,6];
assert.throws(()=>traceLedger(wrong,source));
const moved=copyValue(source);moved[1][5]='0';
assert.throws(()=>traceLedger(data,moved));
const q={x:'X',y:['a','b'],page:'85mm',style_ref:{edition:1},formats:['pdf'],style_order:[2,1]};
const p=proposalForPurpose(q,{preset:'mono',page:'origin_default',formats:['pdf']});
assert.deepEqual(p,{x:'X',y:['a','b'],formats:['pdf'],style_order:[2,1],preset:'mono'});
assert.equal(q.page,'85mm');
"""
        subprocess.run(['node'],input=js.encode('utf8'),timeout=12,check=True)
