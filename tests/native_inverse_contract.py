"""SIMULATED native handoff. Only arithmetic, file and worksheet contracts. No Origin import."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio import native, native_inverse as inv
from studio.selection import Studio, ChoiceError
from studio.artifacts import generated_names


class NativeInverse(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="SIMULATED_inverse_")
        self.addCleanup(tmp.cleanup)
        source=ROOT/"examples/SIMULATED_inverse.csv"
        q=json.loads(source.with_suffix(".json").read_text("utf8"))
        s=Studio(source,runs=Path(tmp.name)/"runs")
        a=s.offer(s.session_id,q)
        self.folder=s.confirm(a["token"],a["plan_id"],"plan")
        self.plan=json.loads((self.folder/"plan.json").read_text("utf8"))
        self.data=self.plan["data_analysis"]
        self.values=self.data["inverse"]

    def test_rebuild_and_confirmed_attachments(self):
        native.validate_xy(self.plan,self.folder)
        expected=json.loads((self.folder/"validation.json").read_text("utf8"))["inverse_recheck"]
        self.assertAlmostEqual(expected["intercept"],.015)
        self.assertAlmostEqual(expected["slope"],.1)
        self.assertEqual(expected["n"],5)
        self.assertAlmostEqual(expected["rss"],.000014)
        self.assertEqual(set(generated_names(self.plan)),{
            "project.opju","graph.pdf","graph.png","calibration.json","inverse.txt","inverse.json"})
        self.assertEqual(self.data["calibration"]["standard_rows"],[2,4,6,9,11])
        self.assertEqual(inv.evaluate(expected,self.values,.465,2),(1,None,None,None,None))
        self.assertEqual(inv.evaluate(expected,self.values,.01,1),(-1,None,None,None,None))
        _,xm,xo,u,uo=inv.evaluate(expected,self.values,.265,3)
        self.assertAlmostEqual(xm,2.5)
        self.assertAlmostEqual(xo,7.5)
        self.assertAlmostEqual(u,.023909551787239)
        self.assertAlmostEqual(uo,3*u)

    def test_independent_input_checks(self):
        paths=[("unknowns",0,"source_row",7),("unknowns",0,"dilution",3),("unknowns",0,"id","S0"),
               ("unknowns",0,"raw_y",.4),("unknowns",0,"u_original",.4),("unknowns",0,"x_original",2.4),
               ("unknowns",2,"status","in_range"),("unknowns",2,"x_measured",4.5),
               ("qc",0,"abs_error",0),("qc",0,"passed",False),("standards",0,"x",.01)]
        for group,index,key,value in paths:
            p=deepcopy(self.plan)
            p["data_analysis"]["inverse"][group][index][key]=value
            with self.subTest(group=group,key=key),self.assertRaises(ChoiceError):
                inv.validate(p,self.folder,self.data['headers'])
        for key,value in [("x_range",[0,5]),("qc_tolerance",.2),("x_unit","g/L"),("slope_floor",3),
                          ("sy",0),("n",6),("df",1),("blank_y",0),("blank_row",3),("blank","already_corrected")]:
            p=deepcopy(self.plan)
            p["data_analysis"]["inverse"][key]=value
            with self.subTest(key=key),self.assertRaises(ChoiceError):
                inv.validate(p,self.folder,self.data['headers'])
        self.assertFalse((self.folder/"validation.json").exists())

    def test_original_review_keeps_edge_direction(self):
        m=inv.rebuild([0,1,2,3,4],[.015,.115,.215,.315,.415],self.values)
        self.assertEqual(inv.evaluate(m,self.values,.015,1)[0],0)
        self.assertEqual(inv.evaluate(m,self.values,.015,1,-1),(-1,None,None,None,None))
        self.assertEqual(inv.evaluate(m,self.values,.415,1,1),(1,None,None,None,None))
        self.assertEqual(inv.evaluate(m,self.values,.165,1,-1)[0],0)
        self.assertIsNone(inv.evaluate(m,self.values,.165,1)[3])
        self.assertEqual(inv.evaluate(m,self.values,.165,.5)[0],2)
        self.assertEqual(inv.evaluate(dict(m,slope=0.),self.values,.165,1)[0],2)

    def test_negative_slope_measured_interval_first(self):
        v=dict(self.values,x_range=[1,3],x_min=1,x_max=3)
        m=inv.rebuild([0,1,2,3,4],[.92,.80,.68,.56,.44],v)
        self.assertEqual(inv.evaluate(m,v,.91,11)[0],-1)
        self.assertEqual(inv.evaluate(m,v,.45,1)[0],1)
        self.assertAlmostEqual(inv.evaluate(m,v,.68,5)[2],10.)

    def observed(self):
        # Independent expected worksheet derived from the fixture's decimal values.
        spec=self.values
        cols=inv.inputs(spec)
        rec=spec['unknowns']
        cols.update(E=[0,0,1,-1,0],F=[1.5,2.5,None,None,2.01],G=[1.5,7.5,None,None,None],
                    H=[r['u_measured'] for r in rec]+[None],I=[r['u_original'] for r in rec]+[None],
                    L=[None]*4+[.01],M=[1]*5,R=[.1]*5,S=[.015]*5,T=[2]*5,U=[10]*5,
                    V=[math.sqrt(.000014/3)]*5,Y=[0,0,1,-1,0])
        return dict(prediction=dict(sheet="Prediction",titles=inv.COLUMNS,units=inv.units(spec),
                    n=5,columns=cols,formulas=inv.formulas(),input_edit=None),
                    x=[0,1,2,3,4],plots=[dict(y=[.016,.113,.217,.313,.416])],
                    fit=dict(intercept=.015,slope=.1))

    def test_formula_readback_and_out_of_range_cells(self):
        obs=self.observed()
        self.assertTrue(inv.verify(obs,self.data)["quality_passed"])
        self.assertIn("FitLinearCurve1!col(B)[501]",inv.formulas()["R"])
        self.assertIn("FitLinearCurve1!D",inv.formulas()["V"])
        self.assertIn("min(col(M))",inv.formulas()["E"])
        self.assertEqual(len(set(inv.COLUMNS)),26)
        bad=deepcopy(obs)
        bad["prediction"]["formulas"]["G"]="col(F)"
        with self.assertRaises(ChoiceError):inv.verify(bad,self.data)
        for col,j,val in [("A",0,"01"),("D",0,2),("E",3,1),("F",2,4.5),("G",2,9),
                          ("H",2,0),("I",2,0),("S",2,.1),("M",4,0),("T",0,2.1),("V",3,0)]:
            altered=deepcopy(obs)
            altered["prediction"]["columns"][col][j]=val
            with self.subTest(column=col),self.assertRaises(ChoiceError):inv.verify(altered,self.data)

    def test_quality_gate_clears_every_concentration(self):
        obs=self.observed()
        p=obs["prediction"]
        edit=p["input_edit"]=dict(cell="C5",source_row=8,before=.216,after=.815,role="qc")
        cols=p["columns"]
        cols["C"][4]=.815
        cols["Y"][4]=1
        cols["M"][4]=0
        cols["L"][4]=None
        cols["E"]=[3]*5
        with self.assertRaises(ChoiceError):inv.verify(obs,self.data,reading_edit=edit)
        for letter in "FGHI":
            cols[letter]=[None]*5
        self.assertFalse(inv.verify(obs,self.data,reading_edit=edit)["quality_passed"])

    def test_report_carries_method_and_no_extrapolated_number(self):
        report=inv.report_text(self.data)
        for label in ("U01","原样浓度 = 7.5","测液低于下限","测液高于上限","范围与限制","快照"):
            self.assertIn(label,report)
        self.assertNotIn("原样浓度",report.split('"U03"')[1].split("范围与限制")[0])
        self.assertNotIn("测液 u =",report.split('"U03"')[1].split("范围与限制")[0])


if __name__=="__main__":
    unittest.main()
