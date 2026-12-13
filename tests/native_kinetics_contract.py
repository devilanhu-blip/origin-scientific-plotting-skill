"""SIMULATED worker-side checks on isolated copies. No COM session."""
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from studio import native, native_kinetics as k, native_fit
from studio.selection import Studio, ChoiceError


class KineticContract(unittest.TestCase):
    def plan(self, suffix=""):
        t=tempfile.TemporaryDirectory(prefix="SIMULATED_kinetics_")
        self.addCleanup(t.cleanup)
        file=ROOT/"examples"/("SIMULATED_arrhenius"+suffix+".csv")
        s=Studio(file,runs=Path(t.name)/"runs")
        req=json.loads(file.with_suffix(".json").read_text("utf8"))
        preview=s.offer(s.session_id,req)
        plan=s.current["plan"]
        s.confirm(preview["token"],preview["plan_id"],"plan")
        return plan,Path(preview["target"])

    @staticmethod
    def sheet(data):
        cols=native.table_vectors(data)+[[r["source_row"] for r in data["rows"]]]
        sheet=MagicMock(cols=7,rows=len(data["rows"]))
        sheet.to_list.side_effect=lambda i:cols[i]
        formulas=k.transformations(data["arrhenius"])
        mock=[MagicMock() for _ in range(7)]
        for i,col in enumerate(mock):
            col.GetStrProp.return_value=formulas.get(i,"")
        sheet.obj.__getitem__.side_effect=lambda i:mock[i]
        return sheet,cols,mock

    def test_recompute_from_source_and_formulas(self):
        results=[]
        for suffix in ("","_si"):
            p,out=self.plan(suffix)
            d=p["data_analysis"]
            native.validate_xy(p,out)
            self.assertEqual(set(native.generated_names(p)),{
                "project.opju","graph.png","graph.pdf","arrhenius.json","arrhenius.txt"})
            sheet,_,_=self.sheet(d)
            actual=k.inspect_sheet(sheet,d)
            self.assertEqual(actual["formulas"][0:2],["1/col(E)","ln(col(F))"])
            self.assertEqual(actual["formulas"][4:6],["col(C)","col(D)"] if suffix else
                             ["col(C)+273.15","col(D)/60"])
            self.assertEqual(actual["source_row"],[2,3,5,6,7,9])
            self.assertEqual(actual["rate_s"][0],0.01)
            self.assertAlmostEqual(actual["y"][0],math.log(.01))
            self.assertAlmostEqual(actual["x"][0],1/298.15)
            record=json.loads((out/"validation.json").read_text("utf8"))
            results.append(record)
        self.assertAlmostEqual(results[0]["Ea"],42646.27564543209,places=6)
        self.assertAlmostEqual(results[0]["A"],results[1]["A"],delta=.0001)

    def test_refuse_changed_settings_data_and_physics(self):
        for path,value in [
            (("data_analysis","arrhenius","transform"),"1000/T"),
            (("data_analysis","arrhenius","weights"),"instrumental"),
            (("data_analysis","arrhenius","fixed_intercept"),True),
            (("data_analysis","arrhenius","R"),8.31),
            (("data_analysis","arrhenius","Ea"),-42.6),
            (("data_analysis","arrhenius","A"),-5),
            (("data_analysis","arrhenius","Ea_unit"),"kJ/mol"),
            (("data_analysis","arrhenius","residuals",0),1),
            (("data_analysis","source_rows",2,"included"),True),
            (("data_analysis","rows",0,"temperature_k"),25),
            (("data_analysis","rows",0,"rate_s"),.6),
            (("data_analysis","rows",0,"x_text"),"3.35"),
            (("data_analysis","rows",0,"y"),-2),
            (("chart_semantics","fit_rows",2),4)
        ]:
            with self.subTest(path=path):
                p,out=self.plan()
                node=p
                for key in path[:-1]:
                    node=node[key]
                node[path[-1]]=value
                with self.assertRaises(ChoiceError):
                    native.validate_xy(p,out)

    def test_original_tokens_and_row_membership(self):
        p,out=self.plan()
        table=out/"rows.csv"
        b=table.read_bytes()
        self.assertIn(b",0.60,",b)
        table.write_bytes(b.replace(b",0.60,",b",0.6,",1))
        with self.assertRaises(ChoiceError):
            native.validate_xy(p,out)

    def test_require_recalculation_after_raw_edit(self):
        d=self.plan()[0]["data_analysis"]
        w,cells,mock=self.sheet(d)
        edit={("rate",0):.75}
        cells[3][0]=.75
        with self.assertRaises(ChoiceError):
            k.inspect_sheet(w,d,edit)
        cells[5][0]=.0125
        cells[1][0]=math.log(.0125)
        result=k.inspect_sheet(w,d,edit)
        self.assertEqual(result["y"][0],math.log(.0125))
        mock[1].GetStrProp.return_value="log(col(F))"
        with self.assertRaises(ChoiceError):
            k.inspect_sheet(w,d,edit)

    def test_dense_tick_labels_are_spaced_in_native_units(self):
        for values in ([1/298.15,1/338.15],[1/288.15,1/318.15],[1/291.11,1/291.12]):
            for n in (3,5,6):
                scale=k.reciprocal_scale(values,n)
                k.verify_scale(scale,values,n)
                lo,hi,step=scale
                self.assertGreaterEqual((hi-lo)/step,1.9)
                self.assertLessEqual((hi-lo)/step,n+.001)
                with self.assertRaises(ChoiceError):
                    k.verify_scale((lo,hi,step/10),values,n)

    def test_text_report_and_observation_signs(self):
        data=self.plan()[0]["data_analysis"]
        sample=k.inspect_sheet(self.sheet(data)[0],data)
        fit=dict(uid=21,n=6,dof=4,**native_fit.recompute(sample["x"],sample["y"]))
        r=k.summary(data,{"fit":fit,"kinetics":sample},{},{})
        report=k.report_text(r)
        for text in ("SIMULATED","42.64627565 kJ/mol","298.15 – 338.15 K","2\t25\t0.60","第 4 行","第 8 行","FitLinear"):
            self.assertIn(text,report)
        for row in r["observations"]:
            self.assertAlmostEqual(row["y"]-row["fitted"],row["residual"])


if __name__=="__main__":
    unittest.main()
