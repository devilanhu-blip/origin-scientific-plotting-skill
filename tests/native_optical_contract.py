"""SIMULATED worksheet contracts. No COM or application session."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import native,native_optical as light,native_job,native_inverse
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from test_p18_job import specimen,book


class OpticalContracts(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_checked_")
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)

    def confirmed(self,p,q):
        s=Studio(p,runs=self.tmp/"runs")
        prefill(s,q)
        v=s.offer(s.session_id,{k:x for k,x in q.items() if k not in ("sheet","cell_range")})
        path=s.confirm(v["token"],v["plan_id"],"plan")
        plan=json.loads((path/"plan.json").read_text("utf8"))
        native.validate_xy(plan,path)
        return path,plan

    def calibration(self):
        p=ROOT/"examples"/"SIMULATED_optical.csv"
        return self.confirmed(p,json.loads(p.with_suffix(".json").read_text("utf8")))

    def job(self,on,percent):
        q,r,c=specimen(percent,on)
        p=self.tmp/("SIMULATED_"+str(on)+str(percent)+".xlsx")
        p.write_bytes(book(r,c))
        return self.confirmed(p,q)

    def test_readings_at_edges_and_unsupported_values(self):
        for kind,full in (("percent",100),("fraction",1)):
            d={"optical":{"input":kind}}
            self.assertEqual(light.reading(d,full),0)
            self.assertEqual(light.reading(d,full/10),1)
            self.assertEqual(light.reading(d,full/100),2)
            for x in (0,-1,full*1.01,math.nan,math.inf,"0.1",True,None):
                with self.assertRaises(ChoiceError):
                    light.reading(d,x)

    def test_excluded_and_active_records_revalidated_before_execution(self):
        out,p=self.calibration()
        self.assertEqual(len(light.validate(p,out)),8)
        for i,k,x in ((0,"raw_text","100.0"),(1,"id","7"),(3,"cell","row[1].column[4]"),
                      (3,"fraction",0.99),(3,"included",True),(5,"raw_value",2),
                      (6,"source_row",77),(7,"absorbance",0.3)):
            with self.subTest(i=i,k=k):
                altered=deepcopy(p)
                altered["data_analysis"]["optical"]["records"][i][k]=x
                with self.assertRaises(ChoiceError):
                    light.validate(altered,out)
        d=p["data_analysis"]
        self.assertEqual([r["raw_cell"] for r in light._links(d)],
                         ["XYData!D1","Prediction!AA1","XYData!D2",None,"XYData!D3",
                          "Prediction!AA3","Prediction!AA2","XYData!D4"])
        self.assertIn("min(col(F))",light.formulas(d,"standards")["B"])
        self.assertIn("col(AC)",light.formulas(d,"prediction")["C"])
        self.assertIn("col(AC)",str(native_inverse.formulas(d)))

    def test_original_job_inputs_and_report_roundoff(self):
        for on in (True,False):
            for percent in (True,False):
                with self.subTest(on=on,percent=percent):
                    out,p=self.job(on,percent)
                    d=p["data_analysis"]
                    light.validate(p,out)
                    cols=native_job.columns(d)
                    self.assertEqual(len(cols),23)
                    self.assertEqual(cols[20],[r["raw_y"] for r in d["rows"]])
                    self.assertEqual(cols[22],[1]*22)
                    for raw,t,y in zip(cols[20],cols[21],cols[1],strict=True):
                        self.assertEqual(t,raw/(100 if percent else 1))
                        self.assertAlmostEqual(y,-math.log10(t),14)
                    cols[1][2]=math.nextafter(cols[1][2],math.inf)
                    if on:
                        cols[3][2]=math.nextafter(cols[3][2],math.inf)
                    report=native_job.report(p,dict(columns=cols,pages={},formulas=[]),{})
                    text=native_job.report_text(report)
                    item=report["observations"][2]
                    self.assertEqual(item["origin_readback"]["A"],cols[1][2])
                    self.assertEqual(item["A"],d["rows"][2]["y"])
                    self.assertEqual(item["delta_A"],d["rows"][2]["corrected"])
                    self.assertEqual(item["origin_readback"]["delta_A"],cols[3][2] if on else None)
                    self.assertNotIn("原始吸光度图",text)
                    self.assertNotIn("原始吸光度与端点",text)
                    self.assertIn("origin_readback",text)
                    self.assertEqual("ΔA 观测最高点" in text,on)
                    self.assertEqual(report["group_details"],d["job"]["group_details"])

    def test_change_only_one_raw_transmittance_and_its_linked_dependents(self):
        out,p=self.job(True,False)
        d=p["data_analysis"]
        original=native_job.columns(d)
        i=next(i for i,r in enumerate(d["rows"]) if 0<r["x"]<1)
        changed=native_job.columns(d,{(i,20):original[20][i]/2})
        self.assertEqual(original[0],changed[0])
        self.assertEqual(original[2],changed[2])
        for j in range(len(d["rows"])):
            if j==i:
                self.assertAlmostEqual(changed[1][i]-original[1][i],math.log10(2),14)
                self.assertAlmostEqual(changed[3][i]-original[3][i],math.log10(2),14)
            else:
                self.assertEqual([c[j] for c in original],[c[j] for c in changed])
        with self.assertRaises(ChoiceError):
            native_job.columns(d,{(i,20):0})


if __name__=="__main__":
    unittest.main()
