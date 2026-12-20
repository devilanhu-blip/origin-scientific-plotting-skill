"""SIMULATED P15.1 physical starts, boundaries and measurement identity."""
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.drafts import draft
from studio.selection import ChoiceError,Studio
from studio.workbook_demo import _workbook
from test_p9_dual import Offline
from test_p14_partition import write

AXES=dict(data_kind="SIMULATED",x="温度 [K]",y="电压 [mV]")
LINE=dict(AXES,kind="linesymbol",connect=True,connect_reason="各阶段按采集顺序相连，段间断开。")
H=["阶段",AXES["x"],AXES["y"],"备注"]
R=[["升温" if i<4 else "降温",str(x),str(i),"跨\n行" if i==0 else "模拟数据"]
   for i,x in enumerate((290,301,301,318,318,302,298,290))]


def parts(end=6,start=2,labels=("升温","降温"),last=10):
    return [dict(start=start,end=end,label=labels[0]),dict(start=end+1,end=last,label=labels[1])]


class Boundaries(Offline):
    def test_explicit_break_for_interleaved_samples(self):
        p=self.folder/"SIMULATED_stages.csv"
        h=["采集阶段","样品",AXES["x"],AXES["y"],"循环"]
        rows=[["升温" if i<2 else "降温",s,x,i,"1"] for i,x in enumerate((294,300,300,294)) for s in ("甲","乙")]
        groups=[dict(sample=s,cycle="1",label=s) for s in ("甲","乙")]
        for title in ("阶段","观测阶段","阶段名称","采集阶段"):
            write(p,[title,*h[1:]],rows)
            for form in (dict(group_by="样品",group_values=["乙","甲"],labels=["乙","甲"]),
                         dict(partition=dict(sample_column="样品",cycle_column="循环",groups=groups))):
                q=dict(LINE,**form)
                self.assertEqual(sorted(self.denied(p,q)[0]["blocked_edges"]),[[4,6],[5,7]])
                for reason in ("按原始记录顺序连接，回扫继续。","升温和降温之间不需要断开，按采集顺序连接。",
                               "阶段之间不要求断开，按连续过程连线。","Do not split between stages. Continuous measurement."):
                    self.assertEqual(self.cli(p,dict(q,connect_reason=reason))["status"],"PLAN_READY")
            q=dict(LINE,partition=dict(sample_column="样品",condition_column=title,
                   groups=[dict(sample=s,condition=a,label=s+a) for a in ("升温","降温") for s in ("甲","乙")]))
            self.assertEqual([v["source_rows"] for v in self.cli(p,q)["plan"]["chart_semantics"]["traces"]],
                             [[2,4],[3,5],[6,8],[7,9]])
    def test_physical_start_and_identity(self):
        p=self.folder/"SIMULATED_loop.csv"
        write(p,H,R)
        for labels in (("升温","降温"),("去程","回程"),("第一段","第二段")):
            q=dict(LINE,segments=parts(labels=labels))
            r=self.cli(p,q)["plan"]
            edges=[]
            for part in r["chart_semantics"]["segments"]:
                lines=[v["source_row"] for v in r["data_analysis"]["rows"][part["first"]-1:part["last"]]]
                edges.extend(zip(lines,lines[1:]))
            self.assertEqual(edges,[(2,4),(4,5),(5,6),(7,8),(8,9),(9,10)])
        self.assertIsNotNone(self.cli(p,AXES)["plan"])
        self.assertIsNotNone(self.cli(p,dict(LINE,connect_reason="连续原始记录，不排序。"))["plan"])
        self.assertIsNotNone(self.cli(p,dict(LINE,connect_reason="不按时间升序排序，依记录顺序连接。"))["plan"])
        self.assertIsNotNone(self.cli(p,dict(LINE,connect_reason="不按 X 排序，按连续测量点连接。"))["plan"])
        for q in (LINE,dict(LINE,segments=parts(5)),dict(LINE,segments=parts(7))):
            problem=self.denied(p,q)[0]
            self.assertEqual(problem["blocked_edges"],[[6,7]])
            self.assertEqual(problem["expected_segments"],parts())
            self.assertEqual(problem["source_rows"],[6,7])
            self.assertEqual(problem["level"],"conflict")
            with self.assertRaises(ChoiceError):
                draft(Studio(p,runs=self.runs),q)
        clash=self.denied(p,dict(LINE,segments=parts(labels=("降温","升温"))))[0]
        self.assertEqual(clash["code"],"SEGMENT_LABEL")

    def test_sheet_offset(self):
        p=self.folder/"SIMULATED_offset.xlsx"
        rows=[[*r[:3],"模拟数据"] for r in R]
        raw,areas=_workbook([("仪器记录",[H,*rows],{0,3},"SIMULATED")])
        p.write_bytes(raw)
        q=dict(LINE,sheet="仪器记录",cell_range=areas["仪器记录"])
        d=self.cli(p,dict(q,segments=parts(7,5,last=12)))["diagnostics"][0]
        self.assertEqual(d["cells"],["仪器记录!C8","仪器记录!C9"])
        self.assertIsNotNone(self.cli(p,dict(q,segments=parts(8,5,last=12)))["plan"])

    def test_grouped_edges_use_only_assigned_records(self):
        p=self.folder/"SIMULATED_tracks.csv"
        groups=[dict(sample=s,cycle="01",label=s) for s in ("甲","乙")]
        q=dict(LINE,partition=dict(sample_column="样品",cycle_column="循环",groups=groups),
               connect_reason="各组按采集原序连接，禁止跨圈合并。")
        rows=[[s,"01",i%2,i,"M","300.0"] for i in range(3) for s in ("甲","乙")]
        for name in ("批次","分析批次","analysis_batch"):
            h=["样品","循环",AXES["x"],AXES["y"],name,"设定温度 [K]"]
            rows[2][4]="N"
            write(p,h,rows)
            self.assertEqual(self.denied(p,q)[0]["blocked_edges"],[[2,4],[4,6]])
            rows[2][4]="M"
            write(p,h,rows)
            self.assertIsNotNone(self.cli(p,q)["plan"])
        for word in ("合并所有循环按顺序拼接","组内按时间升序排序后连线"):
            self.denied(p,dict(q,connect_reason=word))
        rows[2][5]="301"
        write(p,h,rows)
        self.assertEqual(self.denied(p,dict(q,connect_reason="同一设定温度内连线，温度变化断线。"))[0]["blocked_edges"],
                         [[2,4],[4,6]])
        self.assertIsNotNone(self.cli(p,dict(AXES,partition=q["partition"]))["plan"])


if __name__=="__main__":
    unittest.main()
