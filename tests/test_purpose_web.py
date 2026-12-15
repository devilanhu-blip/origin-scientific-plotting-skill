"""SIMULATED integration contracts for purpose presets and page previews."""
from copy import deepcopy
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import launch
from studio.choices import catalog
from studio.drafts import draft
from studio.review import prefill
from studio.selection import Studio, ChoiceError
from studio.web import App,GALLERY
from studio.workbook_demo import example_workbook

NODE=shutil.which("node")
Q=dict(data_kind="SIMULATED",x="时间 [s]",y=["电极甲 [mV]","电极乙 [mV]"],
       labels=["甲","乙"],y_quantity="电压")


class PurposeUI(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory(prefix="SIMULATED_purpose_")
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.csv=self.root/"SIMULATED_pair.csv"
        self.csv.write_text("记录号,时间 [s],电极乙 [mV],电极甲 [mV]\n"
                            "1,0,1.25,0.02\n2,2,0.28,0.11\n3,2,0.28,0.12\n4,5,0,0.35\n","utf8")
        self.st=Studio(self.csv,runs=self.root/"runs")
        self.web=App(self.st)

    def test_single_column_legend_has_space_without_shrinking_labels(self):
        from studio.page_layout import legend_band
        for height in [10,18,25]:
            band=legend_band(44,height,20)
            self.assertGreaterEqual(band["width"],62)
            self.assertGreaterEqual(band["height"],38)
            self.assertEqual(band["height"]+band["top"],78)
            self.assertGreater(band["top"],band["legend_y"]+height/2)
            self.assertGreater(band["legend_y"]-height/2,band["title_y"]+5)
        for w,h,x in [(0,15,20),(40,26,20),(95,20,20),(42,19,38),(40,-2,20)]:
            with self.assertRaises(ChoiceError):
                legend_band(w,h,x)

    def test_shared_catalog(self):
        html=self.web.page.decode("utf8")
        received=json.loads(html.split("const designCatalog=",1)[1].split(";\n",1)[0])
        self.assertEqual(received,catalog())
        self.assertEqual({e["source"] for e in received["gallery"].values()},set(GALLERY))
        self.assertTrue(all((ROOT/"docs"/"gallery"/v).is_file() for v in GALLERY.values()))
        self.assertNotIn("/*__COMPOSITION_",html)
        self.assertEqual(set(received["purposes"]),{"daily","talk","paper","print"})
        self.assertIn("只比点线",html)

    def test_purpose_without_executable_decision(self):
        cfg=self.root/"SIMULATED_goal.json"
        cfg.write_text('{"purpose":"paper"}',"utf8")
        with patch("studio.web.serve",return_value=0) as serve:
            self.assertEqual(launch.main(["--draft",str(cfg),str(self.csv),"--once","--no-browser"]),0)
            s=serve.call_args.args[0]
        self.assertIsNone(s.current)
        self.assertEqual(s.proposal[1]["missing"],["x","y"])
        self.assertEqual(s.proposal[1]["choice"]["page"],"85mm")
        with self.assertRaises(ChoiceError):
            prefill(s,dict(Q,purpose="paper"))

    def test_carry_workbook_purpose_and_explicit_page(self):
        book=self.root/"SIMULATED_book.xlsx"
        book.write_bytes(example_workbook()[0])
        for page in ["85mm","origin_default"]:
            studio=Studio(book,runs=self.root/"runs")
            draft(studio,dict(purpose="paper",page=page))
            s=App(studio).dispatch("range",dict(session=studio.session_id,sheet="传感器",cell_range="C4:G16"))
            self.assertEqual(s["proposal"]["delivery"],dict(page=page,formats=["pdf"]))
            self.assertEqual(s["proposal"]["purpose"],"paper")
            self.assertIsNone(studio.current)

    def test_keep_actual_sample_and_update_baseline_together(self):
        q=dict(Q,style_order=[2,1],style_overrides={"y1":dict(symbol_size=9)})
        def picture(purpose):
            c=draft(self.st,dict(q,purpose=purpose))["choice"]
            return self.web.dispatch("preview",dict(session=self.st.session_id,choice=c,known=[]))
        a,b=picture("paper"),picture("talk")
        for choice in (a,b):
            self.assertFalse(set(choice).intersection({"token","target","run"}))
            self.assertEqual(choice["style"]["series"][0]["symbol_size"],9)
            self.assertEqual(choice["style"]["series"][0]["symbol"],"square")
            self.assertEqual(choice["legend"][0]["column"],4)
            self.assertEqual(choice["rows"][0],[2,0,.02,1.25])
        self.assertEqual(a["style"]["series"][0]["color"],"#000000")
        self.assertEqual(b["style"]["series"][0]["color"],"#B54E12")
        self.assertEqual([x["delivery"]["page"] for x in (a,b)],["85mm","16:9"])
        self.assertEqual({k for k in a["digests"] if a["digests"][k]!=b["digests"][k]}, {"appearance","delivery"})
        self.assertIsNone(self.st.current)
        self.assertFalse(self.st.runs.exists())

    def test_finish_can_only_come_from_pinned_choice(self):
        offered=self.st.offer(self.st.session_id,dict(Q,preset="mono",page="85mm",formats=["pdf"]))
        q=dict(session=self.st.session_id,name="SIMULATED_组合",plan_id=offered["plan_id"])
        for changed in [dict(page="16:9"),dict(plan_id="stale"),dict(session="stale"),dict(formats=["png"])]:
            with self.assertRaises(ChoiceError):
                self.web.dispatch("save-finish",dict(q,**changed))
        first=self.web.dispatch("save-style",q)
        second=self.web.dispatch("save-finish",q)
        self.assertEqual(second["ref"]["version"],2)
        expected=dict(formats=["pdf"],page="85mm")
        self.assertEqual(second["finish"],expected)
        self.assertNotIn("finish",self.web.dispatch("read-style",dict(ref=first["ref"])))
        other=Studio(self.csv,runs=self.st.runs)
        saved=App(other).dispatch("read-style",dict(ref=second["ref"]))
        self.assertEqual(saved["finish"],expected)
        style_only=other.preview(other.session_id,dict(Q,style_ref=second["ref"]))
        both=other.preview(other.session_id,dict(Q,style_ref=second["ref"],**saved["finish"]))
        self.assertEqual(style_only["delivery"]["page"],"origin_default")
        self.assertEqual(both["delivery"]["page"],"85mm")
        self.assertEqual(both["style"],style_only["style"])
        self.assertEqual(both["digests"]["data_analysis"],style_only["digests"]["data_analysis"])
        file=next((other.runs/"preferences").glob("*.json"))
        data=json.loads(file.read_text("utf8"))
        self.assertEqual(set(data),{"schema","ref","formats","page","content_sha256"})
        self.assertEqual(data["ref"],second["ref"])
        self.assertNotIn(self.csv.name,file.read_text("utf8"))
        self.assertIsNone(other.current)

    def test_corrupt_or_misplaced_finish_isolated(self):
        self.st.offer(self.st.session_id,dict(Q,preset="talk",page="16:9",formats=["png"]))
        q=dict(session=self.st.session_id,name="SIMULATED_宽屏",plan_id=self.st.current["plan"]["plan_id"])
        a,b=[self.web.dispatch("save-finish",q) for _ in range(2)]
        target=lambda s:self.st.runs/"preferences"/(s["ref"]["sha256"]+".json")
        for raw in [b"{",target(b).read_bytes(),b" "*4200,b"[]",b'{"page":"85mm","formats":["png"]}']:
            target(a).write_bytes(raw)
            record=self.web.dispatch("read-style",dict(ref=a["ref"]))
            self.assertNotIn("finish",record)
            self.assertIn("finish_issue",record)
            self.assertIn("slots",record)
            self.assertEqual(self.web.dispatch("read-style",dict(ref=b["ref"]))["finish"],b["finish"])
        self.assertEqual(len(self.st.list_styles()),2)

    def test_web_refresh_works_with_server_rows_and_final_full_check(self):
        raw=self.csv.read_text("utf8").splitlines()
        self.csv.write_text("\n".join(raw[:1]+raw[1:]*610)+"\n","utf8")
        self.st.load(self.csv)
        args=dict(session=self.st.session_id,choice=Q)
        a=self.web.dispatch("offer",args)
        known=[a["digests"][k] for k in ("data_analysis","chart_semantics")]
        self.web.dispatch("cancel",{})
        req=dict(args,known=known,choice=dict(Q,style_order=[2,1],page="16:9",formats=["png"],preset="talk"))
        with patch("studio.selection.compile_checked",side_effect=AssertionError("expected verified rows")):
            b=self.web.dispatch("preview",req)
            self.assertIsNone(self.st.current)
            self.assertNotIn("token",b)
            selected=self.web.dispatch("refresh-look",req)
        self.assertTrue(selected["reuse_rows"])
        self.assertNotIn("rows",selected)
        full=self.st.preview(self.st.session_id,req["choice"])
        for key in ("digests","plan_id","style","delivery"):
            self.assertEqual(b[key],full[key])
            self.assertEqual(selected[key],full[key])
        self.assertNotEqual(a["token"],selected["token"])
        folder=self.st.confirm(selected["token"],selected["plan_id"],"plan")
        self.assertEqual(len(json.loads((folder/"plan.json").read_text("utf8"))["data_analysis"]["rows"]),2440)
        self.assertEqual(len((folder/"rows.csv").read_text("utf-8-sig").splitlines()),2441)

    def test_guidance_uses_admitted_rows_on_complete_choices(self):
        src=self.root/"SIMULATED_levels.csv"
        src.write_text("角色,浓度 [mg/L],吸光度 [1]\n标准,0,0\n标准,2,0.2\n质控,2,0.2\n标准,3,0.3\n标准,4,0.4\n","utf8")
        s=self.st.load(src)
        choice=dict(data_kind="SIMULATED",x="浓度 [mg/L]",y="吸光度 [1]",role_column="角色",standard_value="标准",standards_only=True)
        view=self.web.dispatch("offer",dict(session=s["session"],choice=choice))
        guide=view["selection_guide"]
        self.assertEqual(guide["decisions"],[])
        self.assertFalse(any(i["kind"] in ("repeat","overlap") for i in guide["evidence"]))
        self.assertEqual([r[0] for r in view["rows"]],[2,3,5,6])
        self.assertTrue(any("排除" in line["reason"] and 4 in line["source_rows"] for line in guide["evidence"]))

    def test_same_source_rechecked_despite_cached_rows(self):
        a=self.st.preview(self.st.session_id,Q)
        known=[a["digests"][k] for k in ("data_analysis","chart_semantics")]
        self.csv.write_text(self.csv.read_text("utf8").replace("1.25","125"),"utf8")
        for key in ("refresh-look","preview"):
            with self.assertRaises(ChoiceError):
                self.web.dispatch(key,dict(session=self.st.session_id,choice=dict(Q,preset="talk"),known=known))
        self.assertIsNone(self.st.current)

    @unittest.skipUnless(NODE, "optional coordinate checks use Node.js")
    def test_overlap_index(self):
        code=(ROOT/"studio/composition.js").read_text("utf8")
        defs=code[code.index("function sameCoordinates("):code.index("function showOverlaps(")]
        sample=self.st.preview(self.st.session_id,dict(Q,preset="mono"))
        script="""const check=require('node:assert/strict');
const a=sameCoordinates(sample);
check.deepStrictEqual(a.map(t=>[t.label,t.row,t.y]),[['乙',3,.28],['乙',4,.28]]);
sample.rows=[[2,0,1,1],[3,1,.2,.20000000000000004]];
check.deepStrictEqual(sameCoordinates(sample).map(t=>t.label),['甲','乙']);
const split={...sample,ys:null,traces:[{first:1,last:1},{first:2,last:3}],
 rows:[[12,5,.2],[9,7,.7],[15,5,.2]]};
check.deepStrictEqual(sameCoordinates(split).map(t=>[t.label,t.row]),[['甲',12],['乙',15]]);
split.job={};split.corrected_rows=[[12,5,0],[9,7,0],[15,5,0]];
check.deepStrictEqual(sameCoordinates(split).map(t=>t.label),['A · 甲','A · 乙','ΔA · 甲','ΔA · 乙']);
const width={rows:[[2,0,.2,0,.2,.2],[3,0,.3,.1,.2,.4]],y:{quantity:'电压'},error:{}};
check.equal(sameCoordinates(width).length,0);
"""
        p=subprocess.run([NODE,"-"],input=defs+"const sample="+json.dumps(sample)+";"+script,
                         text=True,encoding="utf8",capture_output=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr[:700])

    @unittest.skipUnless(NODE, "optional geometry checks use Node.js")
    def test_frame_data_and_color(self):
        code=(ROOT/"studio/composition.js").read_text("utf8")
        start=code.index("function paperSpec(")
        defs=code[start:code.index("function frameNotes(",start)]
        ink=code[code.index("function customMono("):code.index("function setPurpose(")]
        sample=self.st.preview(self.st.session_id,dict(Q,preset="mono"))
        before=deepcopy(sample)
        test="""
const assert=require("node:assert/strict");
const state={};let anchor=true,comparisonView="page";
const svgNode={dataset:{},style:{setProperty(){},removeProperty(){}},setAttribute(){}};
const legend={};
function renderPlot(q,el,legend,geometry){state.frame=geometry;state.rows=q.rows;}
function one(page){
 physicalPlot(sample,svgNode,legend,{page,layout:page==="16:9"?"wide":"standard",ratio:1},false);
 assert.deepStrictEqual(state.rows,sample.rows);
 return state.frame;
}
const single=one("85mm");const wide=one("16:9");
assert.ok(Math.abs(single.width/single.height-2400/1701)<0.001);
assert.equal(wide.width/wide.height,16/9);assert.ok(legend.hidden);
assert.ok(single.single&&!wide.single);
const marks=[];
function svg(node,kind,props,text){if(kind==='text')marks.push([text,props.y]);return {}}
function chartHeading(){return "电压与时间"}
function marker(){}
function penEntries(){return ["入口监测探头输出电压","中段监测探头输出电压","出口监测探头输出电压"]
 .map(name=>({name,kind:"scatter",pen:{symbol_size:8}}))}
paperLegend(sample,svgNode,{...single,highKey:true},100,700,177,455);
assert.deepStrictEqual(marks.slice(1).map(k=>k[0]),penEntries().map(k=>k.name));
assert.ok(marks.every(k=>k[1]>0&&k[1]<177));
comparisonView="ink";assert.equal(one("16:9"),null);assert.ok(!legend.hidden);
assert.ok(!customMono(sample));sample.style.series[0].color="#6348B8";assert.ok(customMono(sample));
assert.ok(trimToUnits("样品 A 的超长名称",5).endsWith("…"));
"""
        p=subprocess.run([NODE,"-"],input=defs+ink+"const sample="+json.dumps(sample)+";"+test,
                         text=True,encoding="utf8",capture_output=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr[:700])
        self.assertEqual(sample,before)


if __name__=="__main__":
    unittest.main()
