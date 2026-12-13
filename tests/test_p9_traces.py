"""SIMULATED sample identity and exact within-sample ordering."""
import csv
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.selection import Studio,ChoiceError
from studio.agent_entry import revise_plan
from studio.review import prefill
from studio.drafts import draft
from studio.versions import resume
from test_p9_dual import Offline,Q as WIDTH
from test_p8_versions import publish
from test_p6a_offline import workbook,parts,REGION,BASE,VALUES

TABLE=ROOT/"examples/SIMULATED_interleaved.csv"
Q=dict(data_kind="SIMULATED",x="时间 [s]",y="响应 [mV]",group_by="样品",
       group_values=["乙","甲"],labels=["乙样","甲样"])
LINE=dict(kind="linesymbol",connect=True,connect_reason="在每组内按原始采集顺序连接相邻观测")


class Grouped(Offline):
    def test_order_and_history(self):
        q={**Q,**LINE}
        flags=["--x",q["x"],"--y",q["y"],"--data-kind","SIMULATED","--group-by","样品",
               "--group-values","乙","甲","--labels","乙样","甲样","--kind","linesymbol",
               "--connect","--connect-reason",q["connect_reason"]]
        plan=self.cli(TABLE,q,flags)["plan"]
        chart,data=plan["chart_semantics"],plan["data_analysis"]
        traces=chart["traces"]
        self.assertEqual(chart["trace_mode"],"grouped")
        self.assertEqual(data["group_column"],1)
        self.assertEqual([r["source_row"] for r in data["source_rows"]],list(range(2,8)))
        self.assertEqual([r["source_row"] for r in data["rows"]],[3,5,7,2,4,6])
        self.assertEqual([r["x"] for r in data["rows"]],[0,2,1,0,1,1])
        self.assertEqual([r["cells"][0] for r in data["source_rows"]],list("甲乙"*3))
        self.assertEqual([(t["first"],t["last"]) for t in traces],[(1,3),(4,6)])
        pairs=[(a,b) for t in traces for a,b in zip(t["source_rows"],t["source_rows"][1:])]
        self.assertEqual(pairs,[(3,5),(5,7),(2,4),(4,6)])
        app=Studio(TABLE,runs=self.runs)
        self.assertFalse(draft(app,q)["missing"])
        self.assertEqual(prefill(app,q)["traces"],traces)
        self.assertEqual(app.preview(app.session_id,q)["traces"],traces)
        saved=publish(app,q)
        with (saved/"rows.csv").open(encoding="utf-8-sig") as stream:
            rows=list(csv.reader(stream))
        self.assertEqual(rows[0],["source_row","x","y","trace_id"])
        self.assertEqual(rows[1],["3","0","0.00","y1"])
        self.assertEqual(rows[-1],["6","1","1.30","y2"])
        self.assertEqual(resume(app,saved.name)["group_values"],q["group_values"])
        revised=revise_plan(plan,dict(style_overrides={"y2":{"fill":"open","symbol":"triangle"}}))["plan"]
        self.assertEqual(revised["chart_semantics"],chart)
        self.assertEqual(revised["data_analysis"],data)

    def test_raw_and_third_group(self):
        p=self.folder/"SIMULATED_third.csv"
        p.write_text('样品,时间 [s],响应 [mV],批注\n甲,0,0,"a\nb"\n乙 ,2,1,\n丙,2,3,\n'
                     '乙 ,2,4,\n甲,1,2,\n丙,3,6,\n',"utf8")
        q=dict(Q,group_values=["丙","乙 ","甲"],labels=["C","B","A"])
        self.denied(p,dict(q,group_values=["丙","乙","甲"]))
        chart=self.cli(p,q)["plan"]["chart_semantics"]
        self.assertEqual([t["source_rows"] for t in chart["traces"]],[[5,8],[4,6],[2,7]])
        self.assertEqual(chart["traces"][1]["group_value"],"乙 ")
        self.assertFalse(chart["connect"])
        self.denied(p,Q)

    def test_rejections(self):
        for edit in (dict(group_values=["甲","甲"]),dict(group_values=["甲","乙","丙"],labels=["A","B","C"]),
                     dict(group_values=["乙",""]),dict(group_values=["甲","未知"]),dict(group_by=Q["x"]),
                     dict(labels=["甲","甲"]),dict(labels=["","乙"]),dict(group_by="失效"),dict(kind="line"),
                     dict(segments=[]),dict(fit="calibration"),dict(error_columns=WIDTH["error_columns"]),
                     dict(error_column="样品"),dict(standards_only=True),dict(y=[Q["y"],Q["x"]])):
            with self.subTest(edit=edit):
                self.denied(TABLE,{**Q,**edit})
        for i,token in enumerate((",0,1","乙,,1","甲,0,","甲,0,待定","丙,0,1")):
            p=self.folder/f"SIMULATED_bad{i}.csv"
            p.write_text(TABLE.read_text("utf8").replace("甲,0,1.20",token),"utf8")
            self.assertIn("row[2]",self.denied(p,Q)[0]["location"])
        app=Studio(TABLE,runs=self.runs)
        self.assertEqual(draft(app,{k:v for k,v in Q.items() if k!="group_values"})["missing"],["group_values"])
        self.assertEqual(draft(app,{k:v for k,v in Q.items() if k!="labels"})["missing"],["labels"])

    def test_sheet_rows(self):
        p=self.folder/"SIMULATED_samples.xlsx"
        values=[[*row[:-1],sample] for row,sample in zip(VALUES,"甲乙丙甲乙丙",strict=True)]
        with patch("test_p6a_offline.VALUES",values):
            p.write_bytes(workbook(parts()))
        q=dict(BASE,group_by="角色",group_values=list("乙丙甲"),labels=list("BCA"))
        app=Studio(p,runs=self.runs,allow_native=True)
        app.select_range(app.session_id,**REGION)
        offer=app.offer(app.session_id,q)
        self.assertEqual([t["source_rows"] for t in offer["traces"]],[[6,9],[7,10],[5,8]])
        folder=app.confirm(offer["token"],offer["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            plan=selection.revalidate(folder)
        data=plan["data_analysis"]
        self.assertEqual(data["source_rows"][1]["cell_refs"][-1],"I6")
        self.assertEqual(data["rows"][0]["cell_refs"][0],"C6")
        self.assertEqual(data["group_column"],7)


if __name__=="__main__":
    unittest.main()
