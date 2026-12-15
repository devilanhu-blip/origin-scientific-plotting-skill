"""SIMULATED P12 selection facts and purposes. No browser, worker or device checks."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.agent_entry import prepare
from studio.choices import catalog,MAX_CELLS,MAX_ROWS,MAX_LINES
from studio.drafts import suggestions,draft
from studio.review import read_request,prefill
from studio.selection import Studio,ChoiceError
from test_p6a_offline import workbook,parts,REGION,BASE

X="累计记录时间 [s]"
YA="电极甲 [mV]"
YB="电极乙 [mV]"
HEADERS=["记录号",YB,X,YA,"批次"]
DATA=[[101,"-2",0,"1.00",19],[102,"0.9","2","0.10",19],[103,"0.9","2.00","0.11",19],[104,"1.1",3,"-0.22",19]]
COMPLETE=dict(x=X,y=[YA,YB],labels=["甲","乙"],y_quantity="电压")
DEFAULTS={"paper":("mono","85mm",["pdf"]),"talk":("talk","16:9",["png"]),
          "print":("mono","origin_default",["pdf"]),"daily":("clean","origin_default",["png","pdf"])}


class Purposes(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"SIMULATED_signals.csv"
        self.runs=self.root/"runs"
        self.write(HEADERS,DATA)
        self.app=Studio(self.path,runs=self.runs)

    def write(self,headers,data):
        with self.path.open("w",encoding="utf-8-sig",newline="") as f:
            csv.writer(f).writerows([headers,*data])

    def inspect(self,headers,data):
        self.write(headers,data)
        return suggestions(self.app.load(self.path)["source"])

    def test_catalog_detached(self):
        c=catalog()
        self.assertEqual(set(c["purposes"]),set(DEFAULTS))
        self.assertEqual(set(c["gallery"]),set("widths dual calibration energy jobraw jobdelta scatter mono talk slide".split()))
        for key,sample in c["gallery"].items():
            self.assertEqual(sample["source"],"gallery/"+key)
            self.assertTrue(all(sample[k] for k in ("title","borrow","requires","recheck","preset")))
            self.assertTrue(set(sample).isdisjoint({"x","y","fit","connect","job","data_kind","token","error_columns"}))
        self.assertEqual(c["gallery"]["mono"]["overrides"]["second"]["symbol"],"triangle")
        self.assertEqual(c["gallery"]["slide"]["page"],"16:9")
        c["gallery"]["mono"]["overrides"].clear()
        c["purposes"]["paper"]["formats"].append("png")
        self.assertTrue(catalog()["gallery"]["mono"]["overrides"])
        self.assertEqual(catalog()["purposes"]["paper"]["formats"],["pdf"])

    def test_defaults_and_manual_equivalence(self):
        app=self.app
        for purpose,(preset,page,formats) in DEFAULTS.items():
            options={"purpose":purpose}
            with patch.object(app,"offer",side_effect=AssertionError):
                seed=draft(app,options)
                self.assertEqual(options,{"purpose":purpose})
                self.assertEqual(seed["missing"],["x","y"])
                self.assertEqual(seed["purpose"],purpose)
                self.assertEqual(seed["delivery"],{"formats":formats,"page":page})
                self.assertEqual(seed["choice"]["preset"],preset)
                self.assertNotIn("purpose",seed["choice"])
                self.assertTrue(set(seed["choice"])<={"preset","page","formats","data_kind"})
                self.assertIsNone(seed["plan_id"])
                self.assertIsNone(app.current)
                self.assertNotIn("token",seed)
                manual=dict(COMPLETE,data_kind="SIMULATED",preset=preset,formats=formats)
                if page!="origin_default":
                    manual["page"]=page
                completed=draft(app,dict(COMPLETE,purpose=purpose))
                self.assertEqual(completed["choice"],manual)
                self.assertFalse(completed["missing"])
                self.assertFalse(completed["suggestions"]["decisions"])
                proposed=app.preview(app.session_id,completed["choice"])
                self.assertEqual(proposed["plan_id"],prefill(app,manual)["plan_id"])
                self.assertEqual(proposed["plan_id"],prepare(self.path,manual)["plan"]["plan_id"])
                self.assertIsNone(app.current)
        self.assertFalse(self.runs.exists())

    def test_read_and_reject(self):
        path=self.root/"SIMULATED_paper.json"
        path.write_text('{"purpose":"paper"}',"utf8")
        self.assertEqual(read_request(path,draft=True),{"purpose":"paper"})
        with self.assertRaises(ChoiceError):
            read_request(path)
        for text in ('{"purpose":"talk","purpose":"paper"}','{"purpose":"paper","native":true}',
                     '{"purpose":"daily","token":"abc"}','{"purpose":"daily","path":"x.csv"}'):
            path.write_text(text,"utf8")
            with self.assertRaises(ChoiceError):
                read_request(path,draft=True)
        ordinary=dict(COMPLETE,data_kind="SIMULATED")
        self.assertEqual(prepare(self.path,dict(ordinary,purpose="paper"))["status"],"REJECTED")
        with self.assertRaises(ChoiceError):
            prefill(self.app,dict(ordinary,purpose="paper"))
        old=self.app.offer(self.app.session_id,ordinary)
        for name in ("unsafe",1,True,None,[],{},'talk '):
            with self.assertRaises(ChoiceError):
                draft(self.app,dict(purpose=name))
        with self.assertRaises(ChoiceError):
            self.app.confirm(old["token"],old["plan_id"],"plan")

    def test_single_overrides_and_conflict(self):
        for changes,expected in ((dict(preset="mono"),("mono","16:9",["png"])),
                (dict(page="origin_default"),("talk","origin_default",["png"])),
                (dict(formats=["pdf"]),("talk","16:9",["pdf"]))):
            seed=draft(self.app,dict(purpose="talk",**changes))
            self.assertEqual((seed["choice"]["preset"],seed["delivery"]["page"],seed["choice"]["formats"]),expected)
        with self.assertRaises(ChoiceError) as error:
            draft(self.app,dict(purpose="paper",formats=["png"]))
        self.assertEqual(error.exception.diagnostics[0]["code"],"PAGE_REQUIRES_PDF")
        self.assertIsNone(self.app.current)
        self.assertIsNone(self.app.proposal)
        fixed=draft(self.app,dict(purpose="paper",formats=["png"],page="origin_default"))
        self.assertNotIn("page",fixed["choice"])
        for edit in (dict(formats=["svg"]),dict(page="A4"),dict(expected_sha256="0"*64),
                     dict(data_kind="MEASURED"),dict(y=[YB,YA],labels=["甲","乙"],x=X,y_quantity="电压"),
                     dict(x=X,x_unit="K"),dict(native_authorized=True)):
            with self.assertRaises(ChoiceError):
                draft(self.app,dict(purpose="print",**edit))
        self.assertFalse(self.runs.exists())

    def test_evidence_and_order(self):
        receipt=prepare(self.path,dict(COMPLETE,data_kind="SIMULATED"))
        self.assertEqual(json.loads(json.dumps(receipt,allow_nan=False)),receipt)
        seed=draft(self.app,dict(purpose="paper",x=X,y_quantity="原始输出"))
        self.assertEqual(seed["missing"],["y"])
        self.assertEqual([d["field"] for d in seed["suggestions"]["decisions"]],["y"])
        self.assertEqual(seed["suggestions"]["groups"][0]["choice"]["y_quantity"],"原始输出")
        result=draft(self.app,dict(COMPLETE,purpose="paper"))["suggestions"]
        self.assertEqual(result["groups"][0]["choice"],COMPLETE)
        self.assertEqual([x["column"] for x in result["excluded"]],[1,5])
        self.assertFalse(any(i["column"] in (1,5) for i in result["x"]+result["y"]))
        repeat=next(i for i in result["evidence"] if i["kind"]=="repeat")
        overlap=next(i for i in result["evidence"] if i["kind"]=="overlap")
        self.assertEqual(repeat["source_rows"],[3,4])
        self.assertEqual([p["column"] for p in overlap["points"]],[2,2])
        one=draft(self.app,dict(x=X,y=YA,purpose="daily"))
        self.assertNotIn("overlap",[item["kind"] for item in one["suggestions"]["evidence"]])

    def test_three_probes_and_neutral_quantities(self):
        heads=["采集记录号","出口探头 [mV]",X,"入口探头 [mV]","中段探头 [mV]","Batch ID"]
        s=self.inspect(heads,[[1,0,0,0,0,101],[2,1,1,2,3,102],[3,2,3,1,0,103]])
        self.assertEqual(s["choice"],{"x":X})
        self.assertEqual(s["groups"][0]["choice"]["y"],[heads[1],heads[3],heads[4]])
        self.assertEqual([p["column"] for p in next(e for e in s["evidence"] if e["kind"]=="overlap")["points"]],[2,4,5])
        neutral=self.inspect([X,"P [mV]","Q [mV]"],[[0,1,2],[3,4,5]])
        self.assertNotIn("y_quantity",neutral["groups"][0]["choice"])
        different=self.inspect([X,"质量分数 [%]","透射率 [%]"],[[0,1,2],[3,4,5]])
        self.assertFalse(different["groups"])

    def test_phase_cycles_and_standards(self):
        heads=["槽温 [K]","热电势 [mV]","阶段","记录号","备注"]
        rows=[[298,1,"上行",1,"跨\n行"],[303,2,"上行",2,""],[303,3,"返程",3,""],[300,4,"返程",4,""]]
        r=self.inspect(heads,rows)
        self.assertEqual(r["choice"],dict(x=heads[0],y=heads[1]))
        self.assertEqual(r["stages"][0]["segments"][1]["start"],5)
        self.assertEqual(next(e["source_rows"] for e in r["evidence"] if e["kind"]=="repeat"),[4,5])
        self.assertFalse(self.inspect(heads[:2],[r[:2] for r in rows])["stages"])
        s=self.inspect(["组别","圈号",X,"信号 [V]"],[["A",1,0,1],["B",1,0,2],["A",2,1,3],["B",2,1,4]])
        self.assertTrue({"interleaved","cycle"}<={e["kind"] for e in s["evidence"]})
        self.assertNotIn("group_by",s["choice"])
        self.assertNotIn("connect",s["choice"])
        self.inspect(["浓度 [mM]","吸光度 [1]","身份角色"],[[0,1,"标准"],[2,8,"未知样"],[3,3,"标准"],
                                                       [1,2,"标准"],[4,3,"质控"]])
        seed=draft(self.app,{"purpose":"talk"})
        evidence=seed["suggestions"]["evidence"]
        self.assertEqual(next(e["source_rows"] for e in evidence if e.get("value")=="质控"),[6])
        self.assertTrue(set(seed["choice"]).isdisjoint({"fit","standards_only","role_column","segments","error_column"}))

    def test_xlsx_and_unchanged_identity(self):
        path=self.root/"SIMULATED_book.xlsx"
        path.write_bytes(workbook(parts()))
        app=Studio(path,runs=self.runs)
        seed=draft(app,dict(purpose="talk",page="origin_default"))
        self.assertEqual(seed["missing"],["sheet","cell_range"])
        self.assertFalse(seed["suggestions"]["evidence"])
        app.select_range(app.session_id,**REGION)
        carried=draft(app,dict(seed["choice"],purpose=seed["purpose"],page=seed["delivery"]["page"]))
        self.assertNotIn("page",carried["choice"])
        stages=[e for e in carried["suggestions"]["evidence"] if e["kind"]=="stage"]
        self.assertEqual(stages[0]["cell_refs"],["C5","C7"])
        self.assertEqual(stages[1]["cell_refs"],["C8","C10"])
        before=prepare(path,dict(BASE,**REGION))["plan"]
        self.assertNotIn("selection_facts",json.dumps(before))
        self.assertEqual(before["plan_id"],app.preview(app.session_id,BASE)["plan_id"])
        path.write_bytes(workbook(parts())+b"SIMULATED change")
        with self.assertRaises(ChoiceError):
            draft(app,dict(purpose="print"))

    def test_bounded_summaries(self):
        self.inspect(["记录号",X,"探头A [mV]","探头B [mV]"],
                     [[i,i%7,1,1] for i in range(5001)])
        source=self.app.source
        facts=source["selection_facts"]
        self.assertTrue(facts)
        self.assertTrue(all(f["truncated"] and f["checked_rows"]<=min(MAX_ROWS,MAX_CELLS//4) for f in facts))
        for item in suggestions(source)["evidence"]:
            if item.get("truncated"):
                self.assertIn("仅所检样本",item["reason"])
                self.assertLessEqual(len(item["source_rows"]),MAX_LINES)
        self.assertFalse(self.runs.exists())

    def test_derived_axes_never_suggest_wavelength_for_job(self):
        from test_p11_offline import Q,RAW,job_workbook
        from test_p10_offline import CEL,Q as ENERGY
        path=self.root/"SIMULATED_jobs.xlsx"
        path.write_bytes(job_workbook()[0])
        for request in (Q,RAW):
            seed=draft(Studio(path,runs=self.runs),dict(request,purpose="daily"))
            self.assertFalse(seed["missing"])
            s=seed["suggestions"]
            self.assertFalse(any(s[k] for k in ("x","y","groups","choice","stages")))
            self.assertEqual({e["kind"] for e in s["evidence"]},{"derived","condition"})
            self.assertIn("配体物质的量分数"," ".join(e["reason"] for e in s["evidence"]))
        kinetic=draft(Studio(CEL,runs=self.runs),ENERGY)
        self.assertTrue(any("1/T" in e["reason"] for e in kinetic["suggestions"]["evidence"]))
        ordinary=self.inspect(["测量波长 [nm]","吸光度 [1]"],[[510,.3],[540,.4]])
        self.assertEqual(ordinary["choice"],{"x":"测量波长 [nm]","y":"吸光度 [1]"})

    def test_repeat_evidence_tracks_selected_rows(self):
        self.write(["角色","浓度 [mg/L]","吸光度 [1]"],
                   [["标准",0,.01],["质控",1,.15],["标准",1,.15],["未知样",2,.28],
                    ["标准",2,.31],["标准",3,.42],["标准",3,.42]])
        q=dict(x="浓度 [mg/L]",y="吸光度 [1]",role_column="角色",standard_value="标准")
        for extra in (dict(standards_only=True),dict(fit="calibration",fit_reason="按实验方法线性拟合全部标准")):
            app=Studio(self.path,runs=self.runs)
            seed=draft(app,dict(q,purpose="paper",**extra))
            data=seed["suggestions"]["evidence"]
            for kind in ("repeat","overlap"):
                self.assertEqual([e["source_rows"] for e in data if e["kind"]==kind],[[7,8]])
            self.assertEqual([v["source_rows"] for v in data if v["kind"]=="standards"
                              and "排除" in v["reason"]],[[3],[5]])
            self.assertIsNone(app.current)


if __name__=="__main__":
    unittest.main()
