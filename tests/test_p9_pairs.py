"""SIMULATED independent coordinate pairs with explicit blank-row handling."""
from pathlib import Path
from copy import deepcopy
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.selection import Studio,ChoiceError
from studio.agent_entry import revise_plan,prepare
from studio.review import prefill
from studio.drafts import draft
from studio.versions import resume
from test_p9_dual import Offline,Q as WIDTH
from test_p9_traces import LINE
from test_p8_versions import publish
from test_p6a_offline import workbook,parts,REGION,VALUES

PATH=ROOT/"examples/SIMULATED_independent_grids.csv"
Q=dict(data_kind="SIMULATED",x=["乙时间 [s]","甲时间 [s]"],y=["乙响应 [mV]","甲响应 [mV]"],
       x_quantity="时间",y_quantity="响应电压",labels=["乙样","甲样"])


class Pairs(Offline):
    def test_order_and_projection(self):
        flags=["--x",*Q["x"],"--y",*Q["y"],"--labels",*Q["labels"],"--x-quantity","时间",
               "--y-quantity","响应电压","--data-kind","SIMULATED"]
        plan=self.cli(PATH,Q,flags)["plan"]
        data,chart=plan["data_analysis"],plan["chart_semantics"]
        self.assertEqual(chart["trace_mode"],"paired")
        self.assertEqual(chart["x_columns"],[3,1])
        self.assertEqual(chart["y_columns"],[4,2])
        self.assertEqual([t["blank_rows"] for t in chart["traces"]],[[6,7],[]])
        self.assertEqual([(t["first"],t["last"]) for t in chart["traces"]],[(1,4),(5,10)])
        self.assertEqual(data["source_rows"][4]["cells"],["4","0.60","",""])
        self.assertEqual([r["source_row"] for r in data["rows"]],[2,3,4,5,2,3,4,5,6,7])
        self.assertEqual([r["x"] for r in data["rows"]],[0,.5,2,1.5,0,1,1,3,4,5])
        self.assertEqual([r["y_text"] for r in data["rows"]][:5],["0.40","0.30","0.00","-0.20","0.00"])
        app=Studio(PATH,runs=self.runs)
        self.assertEqual(draft(app,{k:v for k,v in Q.items() if k!="x_quantity"})["missing"],["x_quantity"])
        self.assertEqual(prefill(app,Q)["trace_mode"],"paired")
        a=app.preview(app.session_id,Q)
        self.assertEqual(a["traces"],chart["traces"])
        self.assertEqual(a["rows"][2],[4,2,0])
        saved=publish(app,Q)
        self.assertEqual(resume(app,saved.name)["traces"],chart["traces"])
        self.assertEqual((saved/"rows.csv").read_text("utf-8-sig").splitlines()[3],"4,2,0.00,y1")
        revised=revise_plan(plan,dict(page="16:9",preset="talk"))["plan"]
        self.assertEqual(revised["data_analysis"],data)
        self.assertEqual(revised["chart_semantics"],chart)

    def test_blank_pairs_and_gaps(self):
        self.assertEqual(self.cli(PATH,{**Q,**LINE})["status"],"PLAN_READY")
        p=self.folder/"SIMULATED_mixed.csv"
        raw=PATH.read_text("utf8")
        p.write_text(raw.replace("0.5,0.30",","),"utf8")
        plan=self.cli(p,Q)["plan"]
        self.assertEqual(plan["chart_semantics"]["traces"][0]["blank_rows"],[3,6,7])
        self.assertEqual(len(plan["data_analysis"]["rows"]),9)
        self.assertEqual(self.denied(p,{**Q,**LINE})[0]["code"],"PAIR_GAP")
        for replacement in (",0.30","0.5,"):
            p.write_text(raw.replace("0.5,0.30",replacement),"utf8")
            error=self.denied(p,Q)[0]
            self.assertEqual(error["code"],"PAIR_INCOMPLETE")
            self.assertIn("row[3]",error["location"])
        p.write_text(raw.replace("0,0.40",","),"utf8")
        first=self.cli(p,{**Q,**LINE})["plan"]["chart_semantics"]["traces"][0]
        self.assertEqual(first["source_rows"],[3,4,5])
        self.assertEqual(first["blank_rows"],[2,6,7])

    def test_revision_rejects_broken_mapping(self):
        plan=prepare(PATH,Q)["plan"]
        for field in ("chart_semantics","data_analysis"):
            altered=deepcopy(plan)
            altered[field]="changed"
            self.assertEqual(revise_plan(altered,{"preset":"mono"})["status"],"REJECTED")
        altered=deepcopy(plan)
        altered["chart_semantics"]["traces"][0]["source_rows"][0]=42
        self.assertEqual(revise_plan(altered,{"preset":"mono"})["status"],"REJECTED")

    def test_unit_scale_and_pair_validation(self):
        for role,old,new,unit in (("x","[s]","[ms]","s"),("y","[mV]","[μV]","mV")):
            p=self.folder/f"SIMULATED_{role}.csv"
            p.write_text(PATH.read_text("utf8").replace(old,new,1),"utf8")
            cols=[Q[role][0],Q[role][1].replace(old,new)]
            request=dict(Q,**{role:cols})
            self.assertEqual(self.denied(p,request)[0]["code"],"UNIT_MISMATCH")
            self.assertEqual(self.denied(p,dict(request,**{role+"_unit":unit}))[0]["code"],"UNIT_CONFLICT")
        for edit in (dict(x=[Q["x"][0]]),dict(x=Q["x"]+[Q["x"][0]]),dict(y=Q["x"]),
                     dict(group_by=Q["x"][0]),dict(error_columns=WIDTH["error_columns"]),
                     dict(segments=[]),dict(fit="calibration"),dict(labels=["a","a"]),
                     dict(x_quantity="时间 [s]"),dict(interpolation=True),dict(connect=True)):
            with self.subTest(edit=edit):
                self.denied(PATH,{**Q,**edit})

    def test_three_series_and_exact_rebuild(self):
        p=self.folder/"SIMULATED_three.csv"
        p.write_text("x1 [s],y1 [V],x2 [s],y2 [V],x3 [s],y3 [V]\n"
                     "0,0,1,2,3,4\n1,2,3,4,5,6\n,,0,1,,\n","utf8")
        q=dict(Q,x=["x3 [s]","x1 [s]","x2 [s]"],y=["y3 [V]","y1 [V]","y2 [V]"],
               x_unit="s",y_unit="V",labels=["三","一","二"],**LINE)
        app=Studio(p,runs=self.runs,allow_native=True)
        seed=prefill(app,q)
        self.assertEqual(seed["explicit_units"],dict(x_unit="s",y_unit="V"))
        self.assertEqual(seed["x"]["unit_source"],"request")
        offer=app.offer(app.session_id,q)
        folder=app.confirm(offer["token"],offer["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            original=selection.revalidate(folder)
            self.assertEqual(original["plan_id"],self.cli(p,q)["plan"]["plan_id"])
            self.assertEqual(revise_plan(original,{"preset":"mono"})["plan"]["data_analysis"],
                             original["data_analysis"])
            (folder/"rows.csv").write_bytes(b"SIMULATED altered")
            with self.assertRaises(ChoiceError):
                selection.revalidate(folder)

    def test_workbook(self):
        entries=parts()
        key="xl/sharedStrings.xml"
        entries[key]=entries[key].replace("半宽 [N]","位移乙 [mm]")
        p=self.folder/"SIMULATED_grid.xlsx"
        p.write_bytes(workbook(entries))
        q=dict(Q,x=["位移 [mm]","位移乙 [mm]"],y=["力 [N]","复测 [N]"],x_quantity="位移",
               y_quantity="力",**REGION)
        result=self.cli(p,q)["plan"]
        self.assertEqual(result["chart_semantics"]["traces"][1]["x"]["header_cell"],"H4")
        self.assertEqual(result["data_analysis"]["rows"][6]["cell_refs"][5],"H5")
        self.assertEqual(result["data_analysis"]["source_rows"][0]["cells"][5],"0")


if __name__=="__main__":
    unittest.main()
