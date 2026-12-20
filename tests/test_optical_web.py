"""SIMULATED optical selection, appearance changes and portable review."""
from contextlib import redirect_stdout
from copy import deepcopy
from html import escape
from io import StringIO
import json
import shutil
import subprocess
from math import log10
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.drafts import draft,suggestions
from studio.history import inspect_run
from studio.result_index import optical_details
from studio.selection import Studio,ChoiceError
from studio.web import App
from test_p18_job import specimen,book
from studio.review import prefill

SAMPLE=ROOT/"examples"/"SIMULATED_optical.csv"


class OpticalWeb(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_optical_")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.runs=self.root/"runs"
        self.s=Studio(runs=self.runs)
        self.app=App(self.s)
        self.q=json.loads(SAMPLE.with_suffix(".json").read_text("utf8"))
        self.state=self.app.dispatch("optical",{})

    def request(self,choice,op="offer",**extra):
        return self.app.dispatch(op,dict(choice=choice,session=self.s.session_id,**extra))

    def publish(self,v):
        with redirect_stdout(StringIO()):
            self.app.dispatch("submit",dict(token=v["token"],plan_id=v["plan_id"],action="plan"))
            self.app.worker.join(timeout=12)
        self.assertFalse(self.app.worker.is_alive())
        result=self.app.job
        self.assertEqual((result["status"],result["action"],result["native_execution"]),("done","plan","NOT_EXECUTED"))
        path=Path(result["folder"])
        self.assertEqual({x["path"] for x in result["files"]},{"rows.csv","plan.json","evidence.json"})
        self.assertTrue(inspect_run(self.runs,path.name,details=True)["can_view"])
        self.assertFalse(any((path/f).exists() for f in ("optical.json","optical.txt","project.opju")))
        return (path/"result.html").read_text("utf8")

    def test_sample_and_free_import_have_separate_consent(self):
        self.assertTrue(self.state["source"]["simulated"])
        self.assertIsNone(self.s.current)
        self.assertEqual(suggestions(self.s.source)["choice"],{})
        v=self.request(self.q)
        self.assertEqual(v["plan_id"],self.state["proposal"]["plan_id"])
        self.assertEqual(v["optical"],self.state["proposal"]["optical"])
        self.assertEqual(v["y"]["unit"],"1")
        self.assertEqual(v["optical"]["source_axis"]["unit"],"%")
        rows=v["optical"]["records"]
        self.assertEqual([r["source_row"] for r in rows],list(range(2,10)))
        self.assertEqual([r[0] for r in v["rows"]],[2,4,6,9])
        for r in rows:
            self.assertAlmostEqual(r["absorbance"],-log10(float(r["raw_text"])/100),14)
        self.assertEqual([r["id"] for r in v["inverse"]["unknowns"]],["07","7"])
        self.assertAlmostEqual(v["inverse"]["unknowns"][0]["x_original"],1.9950885347769436)
        self.assertIsNone(v["inverse"]["unknowns"][1]["x_original"])
        self.assertEqual([r["raw_text"] for r in rows if r["role"]=="空白"],["99.9"])

    def test_ratio_book_distinguishes_measured_and_corrected_ties(self):
        from studio.workbook_demo import job_workbook
        st=self.app.dispatch("job-optical",{})
        seed=st["proposal"]
        self.assertIsNone(self.s.current)
        self.assertNotEqual(job_workbook()[0],job_workbook(optical=True)[0])
        self.assertEqual(self.s.path.read_bytes(),job_workbook(optical=True)[0])
        self.assertEqual(seed["optical"]["input"],"fraction")
        self.assertEqual(seed["optical"]["records"][10]["cell"],"E15")
        q=json.loads((ROOT/"examples/SIMULATED_job_fraction.json").read_text("utf8"))
        v=self.request({k:x for k,x in q.items() if k not in ("sheet","cell_range")})
        self.assertEqual(v["plan_id"],seed["plan_id"])
        g=v["job"]["group_details"][1]
        self.assertEqual(g["y_max_rows"],[16,18])
        self.assertEqual(g["corrected_max_rows"],[16])
        self.assertAlmostEqual(v["optical"]["records"][10]["absorbance"],log10(4))
        old=self.app.dispatch("job-demo",{})
        self.assertNotIn("optical",old["proposal"])
        self.assertEqual(self.s.path.read_bytes(),job_workbook()[0])
        self.assertIsNone(self.s.current)

    def test_saved_summary_uses_confirmed_samples_and_separate_recipe_rows(self):
        self.app.dispatch("job-optical",{})
        q=json.loads((ROOT/"examples/SIMULATED_job_fraction.json").read_text("utf8"))
        v=self.request({k:x for k,x in q.items() if k not in ("sheet","cell_range")})
        d=deepcopy(self.s.current["plan"]["data_analysis"])
        html=self.publish(v)
        summary=html.split('<section class="peaks"')[1].split('</section>')[0]
        self.assertEqual(summary.count("换算 A 最高（并列）"),1)
        self.assertEqual(summary.count("校正 ΔA 最高"),2)
        self.assertNotIn("校正 ΔA 最高（并列）",summary)
        self.assertEqual(summary.count("读数行 16 ↔ 配方行 5"),2)
        self.assertEqual(summary.count("读数行 18 ↔ 配方行 11"),1)
        self.assertEqual(summary.count("读数行 15 ↔ 配方行 13"),2)
        self.assertIn("样号 <bdi>07</bdi>",summary)
        self.assertIn("x 为配体物质的量分数",summary)
        poison='</bdi><script>SIMULATED</script>'
        next(r for r in d["rows"] if r["source_row"]==16)["sample"]=poison
        section=optical_details(d)
        self.assertEqual(section.count(escape(poison)),2)
        self.assertNotIn("<script",section)
        d["job"]["group_details"][1]["corrected_max_rows"]=[15]
        with self.assertRaises(ChoiceError):
            optical_details(d)

    def test_partial_optics_revoke_previous_review(self):
        for field in self.q["optical"]:
            with self.subTest(field=field):
                v=self.request(self.q)
                q=deepcopy(self.q)
                del q["optical"][field]
                pending=draft(self.s,q)
                self.assertIn("optical."+field,pending["missing"])
                self.assertFalse(pending["plan_id"])
                self.assertIsNone(self.s.current)
                with self.assertRaises(ChoiceError):
                    self.s.confirm(v["token"],v["plan_id"],"plan")

    def test_wrong_scale_reference_blank_and_consent_cancel(self):
        for change in (dict(input="fraction"),dict(reference="乙醇"),dict(blank="already_corrected"),
                       dict(confirmed=False),dict(reason="已转换成吸光度，不需再计算。")):
            with self.subTest(change=change):
                v=self.request(self.q)
                bad=deepcopy(self.q)
                bad["optical"].update(change)
                with self.assertRaises(ChoiceError):
                    self.request(bad)
                self.assertIsNone(self.s.current)
                with self.assertRaises(ChoiceError):
                    self.s.confirm(v["token"],v["plan_id"],"plan")
        self.assertFalse(self.runs.exists() and list(self.runs.iterdir()))

    def test_appearance_reuse_requires_unchanged_analysis(self):
        v=self.request(self.q)
        keys=[v["digests"][k] for k in ("data_analysis","chart_semantics")]
        for op in ("preview","refresh-look"):
            look=self.request(dict(self.q,page="85mm",preset="mono",formats=["pdf"]),op,known=keys)
            self.assertTrue(look["reuse_rows"])
            self.assertEqual("token" in look,op=="refresh-look")
            for k in ("optical","source_rows","rows","inverse"):
                self.assertNotIn(k,look)
        changed=deepcopy(self.q)
        changed["optical"]["reason"]+=" 模拟方法补记。"
        altered=self.request(changed,"preview",known=keys)
        self.assertNotEqual(altered["digests"]["data_analysis"],keys[0])
        self.assertEqual(altered["optical"]["records"],v["optical"]["records"])
        self.assertNotIn("token",altered)
        previous=self.app.dispatch("inverse",{})
        self.assertNotIn("optical",previous["proposal"])
        self.assertIsNone(self.s.current)

    def test_saved_index_retains_excluded_inputs_and_has_no_live_execution(self):
        html=self.publish(self.request(self.q))
        self.assertEqual(html.count("<tbody>"),3)
        self.assertEqual(html.count('data-title="原值 (%)"'),8)
        self.assertIn("原行 5 · 列 4",html)
        self.assertIn(">9.50<",html)
        self.assertIn(">99.9<",html)
        self.assertIn(">0.999<",html)
        self.assertNotIn("0.9990000000000001",html)
        self.assertEqual(html.count('data-title="吸光度 A"'),3)
        self.assertEqual(html.count(">不入模<"),4)
        self.assertIn("查看逐样结果与质控",html)
        self.assertIn("1.995088534",html)
        self.assertNotIn("<script",html)

    def test_pair_table_with_and_without_independent_endpoints(self):
        for on in (False,True):
            with self.subTest(on=on):
                q,a,b=specimen(percent=on,corrected=on)
                file=self.root/("SIMULATED_pair"+str(int(on))+".xlsx")
                file.write_bytes(book(a,b))
                self.s=Studio(file,runs=self.runs)
                seed=prefill(self.s,q)
                self.app=App(self.s)
                v=self.request({k:v for k,v in q.items() if k not in ("sheet","cell_range")})
                self.assertEqual(seed["plan_id"],v["plan_id"])
                self.assertEqual(len(v["optical"]["records"]),22)
                html=self.publish(v)
                self.assertEqual(html.count('data-title="配方行"'),22)
                self.assertEqual(html.count('data-title="校正 ΔA"'),22 if on else 0)
                self.assertIn("!E5",html)
                self.assertIn("!E26",html)
                self.assertEqual(html.count("换算 A 最高"),2)
                self.assertEqual(html.count("校正 ΔA 最高"),2 if on else 0)
                self.assertIn("每组自己的两个实测端点" if on else "不作端点校正",html)

    @unittest.skipUnless(shutil.which("node"),"optional JavaScript checks need Node")
    def test_conflicting_method_points_to_its_actual_control(self):
        source=(ROOT/"studio/optical.js").read_text("utf8")
        checks=(ROOT/"studio/checks.js").read_text("utf8")
        code=source[source.index("function opticalLocation"):source.index("function reviewOptical")]
        code+=checks[checks.index("function diagnosticTarget"):checks.index("function scientificIssues")]
        code+=r"""
const assert=require('node:assert/strict');
const inverseFields={reason:'inverseReason'},inverseMode=()=>true;
for(const [location,name,control] of [
 ['fit_reason','线性拟合依据','fitReason'],['optical.reason','透光率换算依据','lightReason'],
 ['inverse.reason','反算依据','inverseReason'],['job.reason','端点校正依据','jobReason'],
 ['optical.reference','实际参比','lightReference'],['optical.blank','空白处理','inverseBlank']
]){
 const d=opticalDiagnostic({location,code:'OPTICAL_METHOD'});
 assert.equal(d.location,name);
 assert.deepEqual(diagnosticTarget(d),['analysis',control])
}
const row=opticalDiagnostic({location:'观测!H11',code:'OPTICAL_DOMAIN'});
assert.deepEqual(row.source_rows,[11]);
assert.deepEqual(opticalDiagnostic({location:'row[32].column[7]'}).source_rows,[32]);
"""
        subprocess.run(["node","-"],input=code,text=True,encoding="utf8",timeout=30,check=True)

    def test_text_is_escaped_and_identifiers_remain_distinct(self):
        self.request(self.q)
        d=deepcopy(self.s.current["plan"]["data_analysis"])
        poison="</bdi><script>SIMULATED</script><bdi>&'"
        d["optical"]["reference"]=poison
        d["optical"]["reason"]=poison
        d["optical"]["records"][1]["id"]=poison
        html=optical_details(d)
        self.assertNotIn("<script",html)
        self.assertEqual(html.count(escape(poison)),3)
        self.assertIn(">7<",html)
        self.assertNotIn(">07<",html)

if __name__=="__main__":
    unittest.main()
