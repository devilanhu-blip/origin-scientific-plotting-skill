"""SIMULATED, isolated, no Origin instance. Test the inputs to the native verifier."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio import native, native_limits as limits, native_inverse as inverse, native_optical as optical
from studio.selection import Studio, ChoiceError


class OpticalOriginContract(unittest.TestCase):
    def setUp(self):
        work=TemporaryDirectory(prefix="SIMULATED_edge_")
        self.addCleanup(work.cleanup)
        path=Path(work.name)/"SIMULATED_bound.csv"
        q=json.loads((ROOT/"examples/SIMULATED_optical.json").read_bytes())
        q["inverse"].update(x_range=[1,3],qc_tolerance=.01)
        with path.open("w",encoding="utf-8-sig",newline="") as stream:
            out=csv.writer(stream)
            out.writerow(["角色","样号","浓度 [mg/L]","透光率 [%]","稀释倍数","参比","说明"])
            for j,v in enumerate(["50.00","16.0","10.0","4","3.125"]):
                out.writerow(["标准","S"+str(j),j,v,"","纯水","SIMULATED"])
            for ident,raw in [("01","20"),("1","5"),("M","16.0"),("H","4")]:
                out.writerow(["未知样",ident,"",raw,2,"纯水","SIMULATED"])
            out.writerow(["空白","B","","99","","纯水","SIMULATED"])
            out.writerow(["质控","Q",2,10,"","纯水","SIMULATED"])
        s=Studio(path,runs=path.parent/"work")
        offer=s.offer(s.session_id,q)
        self.folder=s.confirm(offer["token"],offer["plan_id"],"plan")
        self.plan=json.loads((self.folder/"plan.json").read_bytes())
        self.data=self.plan["data_analysis"]

    def test_verified_endpoints_retain_source_values(self):
        native.validate_xy(self.plan,self.folder)
        d=self.data
        original=deepcopy(d)
        self.assertEqual(list(limits.decisions(d).values()),["lower","upper","in_range","above_range","in_range"])
        refs=limits.references(d)
        self.assertEqual(refs["AD"],[20,5,16,4,10])
        self.assertEqual(refs["AE"][:4],[-1,1,0,0])
        self.assertEqual(refs["AG"][:4],[0]*4)
        self.assertEqual(d,original)
        self.assertEqual(inverse.layout(d)[0][-8:],list(limits.KEYS))
        self.assertIn("min(XYData!I)",inverse.formulas(d)["AF"])
        self.assertIn("col(AG)/col(R)",inverse.formulas(d)["F"])
        self.assertIn("col(D)-col(G)",optical.formulas(d,"standards")["I"])

    def test_adjacent_decisions_cannot_be_relabelled(self):
        d=self.data
        for j in (0,1,3):
            fake=deepcopy(d)
            sample=fake["inverse"]["unknowns"][j]
            sample["status"]="in_range" if j==3 else "above_range"
            with self.assertRaises(ChoiceError):
                inverse.validate({"data_analysis":fake,"chart_semantics":self.plan["chart_semantics"]},
                                 self.folder,d["headers"])
        fake=deepcopy(d)
        fake["source_rows"][5]["cells"][3]="20.000000000000004"
        with self.assertRaises(ChoiceError):limits.references(fake)
        bad=deepcopy(d)
        bad["inverse"]["unknowns"][0]["x_original"]=1
        with self.assertRaises(ChoiceError):limits.references(bad)

    def test_edited_edge_is_not_a_new_verified_input(self):
        d=self.data
        inv=d["inverse"]
        model=inverse.rebuild([p["x"] for p in d["rows"]],[p["y"] for p in d["rows"]],inv)
        for row,side,x in zip(inv["unknowns"][:2],("lower","upper"),(1.,3.),strict=True):
            self.assertEqual(limits.measured(model,inv,row["y"],2,side,True)[:3],(0,x,2*x))
            self.assertEqual(limits.measured(model,inv,row["y"],2,side,False),(4,None,None,None,None))
        cols=dict(limits.references(d),J=[7,8,9,10,12],AF=[1,1,0,1,1])
        edit={"source_row":9,"raw_after":20}
        side,checked=limits.check_inputs(d,cols,None,edit)
        self.assertEqual((side[9],checked["unknowns"][2]["x_original"]),("lower",2))
        cols["AF"][2]=1
        with self.assertRaises(ChoiceError):limits.check_inputs(d,cols,None,edit)
        self.assertIsNone(limits.recheck(d,{12:"5"}))

    def test_fraction_readback_does_not_relax_raw_equality(self):
        d=self.data
        value=1.3593563908785256
        columns=[[value],[float(format(value/100,".15g"))],[1]]
        response=[optical.reading(d,value)]
        optical.validate_series(d,[9],columns,response,{9:value})
        with self.assertRaises(ChoiceError):
            optical.validate_series(d,[9],columns,response,{9:float(format(value,".15g"))})
        columns[1][0]+=.00001
        with self.assertRaises(ChoiceError):optical.validate_series(d,[9],columns,response,{9:value})


if __name__=="__main__":
    unittest.main()
