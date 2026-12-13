"""SIMULATED workflow boundary tests. No live workbook, browser, or Origin is required."""
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"),str(ROOT/"tools")]
from studio import web, selection
from studio.agent_entry import prepare
from studio.selection import ChoiceError, Studio
from studio.versions import versions
from studio.workbook_demo import job_workbook
from studio.xlsx_loader import inspect_xlsx
from test_p11_history import publish_fixture
from test_p11_offline import Q,RAW,choice
from pair_tables import combine


class CompositionBoundary(unittest.TestCase):
    def setUp(self):
        self.dir=Path(self.enterContext(tempfile.TemporaryDirectory(prefix="SIMULATED_job_")))
        self.path=self.dir/"SIMULATED_problem.xlsx"
        self.path.write_bytes(job_workbook()[0])
        self.runs=self.dir/"runs"
        self.enterContext(patch.object(selection,"RUNS",self.runs))
        self.shell=self.enterContext(patch.object(web.subprocess,"run",return_value=SimpleNamespace(returncode=0)))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.reload()

    def reload(self):
        self.s=Studio(self.path,runs=self.runs,allow_native=True)
        self.s.select_range(self.s.session_id,"读数","C4:H26")
        self.app=web.App(self.s)

    def ask(self,key,**params):
        return self.app.dispatch(key,dict(session=self.s.session_id,**params))

    def test_bundled_demo_and_both_axes(self):
        response=self.app.dispatch("job-demo",{})
        self.assertTrue(response["source"]["simulated"])
        seed=response["proposal"]
        self.assertEqual(seed["trace_mode"],"job")
        self.assertEqual(seed["job"]["recipe_source"]["sheet"],"配方")
        self.assertIsNone(self.s.current)
        request=json.loads((ROOT/"examples/SIMULATED_job.json").read_text("utf8"))
        view=self.ask("preview",choice=choice(request),known=[])
        self.assertEqual(seed["plan_id"],view["plan_id"])
        self.assertEqual(view["job_rows"][0]["sample"],"01")
        self.assertEqual(view["job_rows"][16]["recipe_row"],5)
        self.assertEqual(view["corrected_rows"][16],[16,.5,.49])
        self.assertEqual(view["job"]["group_details"][1]["corrected_max_rows"],[16,18])
        known=[view["digests"][k] for k in ("data_analysis","chart_semantics")]
        compact=self.ask("preview",choice=dict(choice(request),preset="mono"),known=known)
        self.assertTrue(compact["reuse_rows"])
        self.assertFalse({"job","job_rows","rows","corrected_rows","token"}.intersection(compact))
        request["job"]["fraction"]="metal"
        flip=self.ask("preview",choice=choice(request),known=known)
        self.assertFalse(flip.get("reuse_rows"))
        for a,b in zip(view["corrected_rows"],flip["corrected_rows"],strict=True):
            self.assertEqual(a[0],b[0])
            self.assertAlmostEqual(a[1]+b[1],1)
            self.assertAlmostEqual(a[2],b[2])
        self.assertIsNone(self.s.current)
        self.shell.assert_not_called()

    def test_recipe_menu_rechecks_browser_and_workbook(self):
        self.s.load(self.path,browser_import=True)
        self.s.select_range(self.s.session_id,"读数","C4:H26")
        params=dict(sheet="配方",cell_range="C4:I26",browser_sha256=self.s.source["sha256"])
        info=self.ask("recipe-area",**params)
        self.assertEqual(info["column_letters"],list("CDEFGHI"))
        self.assertEqual((info["preview"][0][:2],info["preview_rows"][0]),(["乙","06"],5))
        self.assertNotIn("source_ref",info)
        for delta in [dict(browser_sha256=None),dict(sheet="读数"),dict(browser_sha256="a"*64)]:
            with self.assertRaises(ChoiceError):
                self.ask("recipe-area",**{**params,**delta})
        with self.assertRaises(ChoiceError):
            self.ask("recipe-area",sheet="配方",cell_range="C4:I26")
        # Even an out-of-range byte change must invalidate the locked workbook.
        self.path.write_bytes(self.path.read_bytes()+b"SIMULATED")
        with self.assertRaises(ValueError):
            self.ask("recipe-area",**params)

    def test_unmatched_record_cannot_be_published(self):
        request=deepcopy(Q)
        request["job"]["recipe_range"]="C4:I25"
        with self.assertRaises(ChoiceError) as err:
            self.ask("offer",choice=choice(request))
        self.assertIn("D13",str(err.exception))
        self.assertIsNone(self.s.current)
        self.shell.assert_not_called()

    def test_two_validated_images_and_history(self):
        # All graph and project bytes below are local inert fixtures.
        for options in (dict(Q,page="85mm",formats=["pdf"]),
                        dict(Q,page="16:9",formats=["png"]),RAW):
            with self.subTest(page=options.get("page")):
                self.reload()
                folder=publish_fixture(self.s,options)
                (folder/"published.json").rename(folder/"prior-fixture.json")
                self.app.work(folder,"native")
                result=self.app.job
                self.assertEqual(result["status"],"done",result.get("message"))
                self.assertEqual({f["path"] for f in result["files"] if f["purpose"]=="delivery"},
                                 {"delivery/"+n for n in json.loads((folder/"plan.json").read_text("utf8"))["delivery"]["files"]})
                self.assertIn(folder.name,[entry["run_id"] for entry in versions(self.s)])
                detail=json.loads((folder/"evidence.json").read_text("utf8"))
                verified=detail["generated_sha256"]
                self.assertEqual(self.app.preview_image(verified["graph.png"]),(folder/"graph.png").read_bytes())
                if options is RAW:
                    self.assertIsNone(self.app.corrected_image)
                    continue
                self.assertEqual(self.app.preview_image(verified["corrected.png"]),(folder/"corrected.png").read_bytes())
                (folder/"corrected.png").write_bytes(b"SIMULATED replaced")
                with self.assertRaises(ChoiceError):
                    self.app.preview_image(verified["corrected.png"])
                self.assertNotIn(folder.name,[entry["run_id"] for entry in versions(self.s)])

    def test_both_page_measurements_checked_before_publication(self):
        for layout in ("85mm","16:9"):
            for page in ("graph","corrected"):
                with self.subTest(layout=layout,page=page):
                    self.reload()
                    def corrupt(_folder,stem,info):
                        if stem==page:
                            info["final"]["min_font_pt"]=4
                    folder=publish_fixture(self.s,dict(Q,page=layout),corrupt)
                    (folder/"published.json").rename(folder/"prior-fixture.json")
                    self.app.work(folder,"native")
                    self.assertEqual(self.app.job["status"],"failed")
                    self.assertEqual(self.app.job["files"],[])
                    self.assertFalse((folder/"published.json").exists())

    def test_linked_csv_snapshot_preserves_literal_tokens(self):
        pair=[ROOT/"examples"/f"SIMULATED_job_{v}.csv" for v in ("readings","recipes")]
        data,areas=combine(*pair)
        file=self.dir/"literal.xlsx";file.write_bytes(data)
        self.assertEqual(areas,{"读数":"C4:I26","配方":"C4:J26"})
        src=inspect_xlsx(file,"读数",areas["读数"])
        self.assertEqual(src.records[0][1][1:3],["01","0.040"])
        self.assertEqual(src.records[0][1][-1],"2")
        self.assertTrue(src.source["simulated"])
        answer=prepare(file,Q)
        self.assertEqual(answer["status"],"PLAN_READY",answer["diagnostics"])
        self.assertEqual(len(answer["plan"]["data_analysis"]["rows"]),22)
        with self.assertRaises(ValueError):
            combine(pair[0],pair[0])

    def test_csv_conversion_preserves_line_numbers_and_never_executes_formulas(self):
        a=self.dir/"SIMULATED_strings.csv"
        a.write_text('编号,文字\n01,"甲\n乙"\n1,=2+3\n','utf8')
        b=self.dir/"SIMULATED_numbers.csv"
        b.write_text('编号,文字\n1, +0.20 \n01,-3\n','utf8')
        raw,ranges=combine(a,b)
        book=self.dir/"two.xlsx";book.write_bytes(raw)
        one=inspect_xlsx(book,"读数",ranges["读数"])
        self.assertEqual(one.records[1][1],["1","=2+3","4"])
        two=inspect_xlsx(book,"配方",ranges["配方"])
        self.assertEqual(two.records[0][1][1]," +0.20 ")


@unittest.skipUnless(shutil.which("node"),"optional preview controls use Node")
class PeakLookup(unittest.TestCase):
    def test_peak_links_target_the_correct_group_and_source_row(self):
        with tempfile.TemporaryDirectory(prefix="SIMULATED_peak_") as temp:
            app=web.App(Studio(runs=Path(temp)/"runs"))
            state=app.dispatch("job-demo",{})
            view=app.dispatch("preview",dict(session=state["session"],choice=choice(Q),known=[]))
        code=(ROOT/"studio/continuous.js").read_text("utf8")
        begin=code.index("function peakValue(")
        end=code.index("function reviewJob(",begin)
        script=r"""
const assert=require("node:assert/strict");
const numberLabel=v=>String(v),groupText=v=>v,items={};
function element(tag,text){
 return {tag,text,children:[],style:{},classList:{add(k){this.mark=k}},
  setAttribute(k,v){this[k]=v},append(...nodes){this.children.push(...nodes)},
  replaceChildren(){this.children=[]},scrollIntoView(){},focus(){this.focused=true},
  parentElement:{},get rows(){return this.children}}
}
const $=id=>items[id]??=(element('div',''));
const set=(id,v)=>$(id).text=v;
const view="""+json.dumps(view,ensure_ascii=False)+";\n"+code[begin:end]+r"""
jobDisplay(view);
const card=$("groupSummary").children[1];
assert.equal(card.children[3].text,"ΔA 并列最高 = 0.490");
assert.equal(card.children[5].text,"A 观测最高 = 0.630");
assert.equal(card.children[6].children.length,1);
assert.equal(card.children[6].children[0]["aria-label"],"核对乙组原始样号 07");
const keys=card.children[4].children;
assert.equal(keys.length,2);
for(const [i,reading,recipe] of [[0,16,5],[1,18,11]]){
 keys[i].onclick();
 const row=$("jobJoined").rows.find(t=>t.focused);
 assert.deepEqual(row.children.slice(0,4).map(c=>c.text),["乙",i===0?"06":"07",reading,recipe]);
 assert.equal(row.classList.mark,"marked");
 assert.equal($("jobSpot").hidden,false);
 assert.equal($("jobDetails").open,true);
}
$("groupSummary").children[0].children[4].children[0].onclick();
assert.match($("jobSpot").text,/甲.*06.*读数行 15.*配方行 13/);
$("jobOpenAll").onclick();
assert.equal($("jobSheet").focused,true);
assert.equal($("jobSpot").hidden,true);
assert.equal($("jobJoined").rows.length,23);
"""
        subprocess.run([shutil.which("node"),"-"],input=script,encoding="utf8",check=True,timeout=20)


if __name__=="__main__":
    unittest.main()
