"""SIMULATED exact partitions, trace bounds and connectivity."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.agent_entry import prepare,revise_plan
from studio.drafts import draft
from studio.history import inspect_run,relink
from studio.partitions import enumerate_groups
from studio.review import prefill
from studio.scientific_checks import check_selection
from studio.selection import Studio,ChoiceError
from studio.source import inspect_csv,SourceError
from studio.style_exchange import export_style,import_style
from studio.versions import resume
from studio.workbook_demo import _workbook
from studio.xlsx_loader import inspect_xlsx
from test_p8_versions import publish,read
from test_p9_dual import Offline

DEMO=ROOT/"examples/SIMULATED_partition.csv"
Q=read(DEMO.with_suffix(".json"))
XY={k:Q[k] for k in ("data_kind","x","y")}
PLAIN={**XY,"partition":Q["partition"]}


def write(p,headers,rows):
    with p.open("w",encoding="utf-8-sig",newline="") as stream:
        csv.writer(stream).writerows([headers,*rows])


class Partitions(Offline):
    def test_sample_and_edges(self):
        args=["--data-kind","SIMULATED","--kind","linesymbol","--connect","--connect-reason",Q["connect_reason"],
              "--x",Q["x"],"--y",Q["y"],"--partition",json.dumps(Q["partition"])]
        plan=self.cli(DEMO,Q,args)["plan"]
        data,chart=plan["data_analysis"],plan["chart_semantics"]
        self.assertEqual(data["partition"],Q["partition"])
        self.assertEqual(chart["trace_mode"],"partitioned")
        snap=inspect_csv(DEMO)
        self.assertFalse(check_selection(snap,Q))
        groups=enumerate_groups(snap,"样品",cycle_column="循环")
        self.assertEqual([g["source_rows"] for g in groups],[[2,4,6],[3,5,7],[8,10,12],[9,11]])
        self.assertEqual([(t["first"],t["last"]) for t in chart["traces"]],[(1,3),(4,6),(7,9),(10,11)])
        self.assertEqual([t["key"] for t in chart["traces"]],[g["key"] for g in groups])
        self.assertEqual([edge for t in chart["traces"] for edge in t["edges"]],
                         [[2,4],[4,6],[3,5],[5,7],[8,10],[10,12],[9,11]])
        self.assertEqual([r["x"] for r in data["rows"]],[0,1,1,0,2,1,0,2,3,0,2])
        self.assertEqual([r["source_row"] for r in data["source_rows"]],list(range(2,13)))
        self.assertEqual(data["rows"][0]["y_text"],"0.00")
        q=deepcopy(Q)
        q["partition"]["groups"].reverse()
        app=Studio(DEMO,runs=self.runs)
        self.assertFalse(draft(app,q)["missing"])
        seed=prefill(app,q)
        self.assertEqual(seed["partition"],q["partition"])
        view=app.preview(app.session_id,q)
        self.assertEqual(view["traces"][0]["source_rows"],[9,11])
        self.assertEqual(view["rows"][0],[9,0,1.15])
        self.assertIsNone(app.current)
        folder=publish(app,q)
        self.assertEqual(resume(app,folder.name)["partition"],q["partition"])
        self.assertEqual(relink(app,self.runs,folder.name)["plan_id"],view["plan_id"])
        self.assertEqual(inspect_run(self.runs,folder.name)["method"],"partitioned")
        self.assertEqual((folder/"rows.csv").read_text("utf-8-sig").splitlines()[:2],
                         ["source_row,x,y,trace_id","9,0,1.15,y1"])

    def test_four_intersample_edges_and_singletons(self):
        p=self.folder/"SIMULATED_pairs.csv"
        h=["样品","循环",XY["x"],XY["y"],"备注"]
        rows=[["甲","1",0,0,"两\n行"],["乙","1",0,0,""],["甲","1",1,1,""],["乙","1",2,4,""],
              ["乙","2",0,3,""],["甲","2",0,4,""],["甲","2",3,7,""],["乙","2",2,5,""]]
        write(p,h,rows)
        chart=self.cli(p,Q)["plan"]["chart_semantics"]
        self.assertEqual([e for t in chart["traces"] for e in t["edges"]],[[2,5],[4,6],[8,9],[7,10]])
        self.assertFalse(any(t["edges"] for t in self.cli(p,PLAIN)["plan"]["chart_semantics"]["traces"]))
        write(p,h,rows[:-1])
        single=self.cli(p,Q)["plan"]["chart_semantics"]["traces"][-1]
        self.assertEqual(single["first"],single["last"])
        self.assertEqual(single["edges"],[])
        self.denied(p,dict(Q,kind="line"))
        legacy={**{k:v for k,v in Q.items() if k!="partition"},"group_by":"样品",
                "group_values":["甲","乙"],"labels":["甲","乙"]}
        self.assertEqual(self.denied(p,legacy)[0]["code"],"CYCLE_BREAK")

    def test_exact_words_mix_and_unknown(self):
        p=self.folder/"SIMULATED_words.csv"
        h=["样品","条件","时间 [s]","电压 [mV]","批次"]
        rows=[["01","低",0,1,"a"],["1 ","高",0,2,"b"],["01","低",1,0,"a"],["1 ","高",1,1,"b"]]
        write(p,h,rows)
        spec=dict(sample_column="样品",condition_column="条件",
                  groups=[dict(sample="1 ",condition="高",label="高组"),dict(sample="01",condition="低",label="低组")])
        q=dict(XY,partition=spec,kind="line",connect=True,connect_reason="同一条件内按采集顺序相连")
        self.assertEqual(self.cli(p,q)["plan"]["chart_semantics"]["traces"][0]["key"]["sample"],"1 ")
        for i,value in ((0,"1"),(1,""),(1,"待确认"),(4,"changed"),(3,""),(2,"bad")):
            changed=deepcopy(rows)
            changed[-1][i]=value
            write(p,h,changed)
            self.denied(p,q)
        rows[-1][-1]="c"
        write(p,h,rows)
        with self.assertRaises(SourceError):
            enumerate_groups(inspect_csv(p),"样品","条件")
        self.assertEqual(self.denied(p,q)[0]["code"],"PARTITION_MIXED")

    def test_exhaustive_required_and_exclusive(self):
        spec=Q["partition"]
        for edit in (dict(groups=spec["groups"][:3]),dict(groups=spec["groups"]*2),
                     dict(groups=[spec["groups"][0]]*2),dict(sample_column="循环"),
                     dict(cycle_column="不存在"),dict(sample_column=Q["x"]),dict(conditions=[]),
                     dict(groups=[None,None])):
            with self.subTest(edit=edit):
                self.denied(DEMO,dict(Q,partition={**spec,**edit}))
        for label in ("乙一圈","甲二圈","乙 C1","","标签超出页面空间限制无法展示"):
            q=deepcopy(Q)
            q["partition"]["groups"][0]["label"]=label
            self.denied(DEMO,q)
        for edit in (dict(labels=["甲","乙"]),dict(segments=[]),dict(group_by="样品"),
                     dict(fit="calibration"),dict(error_column="样品"),dict(connect=False),
                     dict(kind="line"),dict(y=[Q["x"],Q["y"]]),dict(style_order=[1,1,2,3])):
            self.denied(DEMO,dict(Q,**edit))
        self.denied(DEMO,{k:v for k,v in Q.items() if k!="connect_reason"})
        self.assertEqual(draft(Studio(DEMO,runs=self.runs),dict(XY,partition={"sample_column":"样品","cycle_column":"循环"}))["missing"],["partition.groups"])

    def test_literal_numeric_identity_and_cycle_labels(self):
        p=self.folder/"SIMULATED_numeric.csv"
        write(p,["样品","循环",XY["x"],XY["y"]],[["1","2",0,1],["01","1",1,2],["1","2",1,3],["01","1",0,4]])
        for labels,expected in ((["样品1","样品01"],True),(["样品01","样品1"],False),
                                (["样品 01","样品 1"],False),(["样品编号01","样品编号1"],False),
                                (["01","1"],False),(["左侧","右侧"],True),(["甲样","乙样"],True),
                                (["第2圈","第1圈"],True),(["样品1·2圈","样品01·1圈"],True)):
            groups=[dict(sample="1",cycle="2",label=labels[0]),dict(sample="01",cycle="1",label=labels[1])]
            q=dict(XY,partition=dict(sample_column="样品",cycle_column="循环",groups=groups))
            if expected:
                self.assertEqual(self.cli(p,q)["status"],"PLAN_READY")
            else:
                self.assertEqual(self.denied(p,q)[0]["code"],"PARTITION_LABEL")

    def test_six_sheet_appearance_and_pins(self):
        p=self.folder/"SIMULATED_six.xlsx"
        headers=["样品","循环","条件","时间 [s]","电压 [mV]"]
        groups=[dict(sample=s,condition="室温",cycle=str(i),label=s+"第"+str(i)+"圈")
                for i in (1,2,3) for s in ("甲","乙")]
        rows=[[g["sample"],g["cycle"],g["condition"],str(t),str(t+1)] for t in (1,0) for g in groups]
        raw,areas=_workbook([("读数",[headers,*rows],{0,1,2},"SIMULATED")])
        p.write_bytes(raw)
        q=dict(Q,partition=dict(sample_column="样品",condition_column="条件",cycle_column="循环",groups=groups),
               preset="mono",style_order=[6,5,4,3,2,1])
        sheet=dict(sheet="读数",cell_range=areas["读数"])
        snapshot=inspect_xlsx(p,**sheet)
        self.assertEqual(len(enumerate_groups(snapshot,"样品","条件","循环")),6)
        plan=self.cli(p,dict(q,**sheet))["plan"]
        pens=plan["appearance"]["series"]
        self.assertEqual(len(set((v["symbol"],v["fill"]) for v in pens)),6)
        self.assertEqual(plan["data_analysis"]["rows"][6]["cell_refs"][2],"E8")
        app=Studio(p,runs=self.runs,allow_native=True)
        app.select_range(app.session_id,**sheet)
        original=app.offer(app.session_id,q)
        ref=app.save_style(app.session_id,original["plan_id"],"模拟六组")["ref"]
        self.assertEqual(export_style(self.runs,ref)["count"],6)
        rev=revise_plan(plan,dict(preset="talk",page="16:9",style_overrides={"y4":{"color":"#752345"}}))["plan"]
        self.assertEqual(rev["data_analysis"],plan["data_analysis"])
        self.assertEqual(rev["chart_semantics"],plan["chart_semantics"])
        f=app.confirm(original["token"],original["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(f),plan)
        history=publish(app,dict(q,style_ref=ref))
        self.assertEqual(len(inspect_run(self.runs,history.name)["pens"]),6)
        self.assertEqual(relink(app,self.runs,history.name)["partition"],q["partition"])

    def test_negative_scope_and_cross_cycle_prohibition(self):
        for note in ("禁止连接原始观测点","连接依据未确定","不得在组内连接",
                     "不允许连接各样品中的任何两点","Do not connect observations.","未经确认，不要连线",
                     "将不同循环首尾连起来，按样品归并。","允许跨样品跨圈连续连线。",
                     "跨越循环首尾连接","把所有样品首尾连接","不跨样品，不进行组内连线",
                     "Merge all cycles and connect across sample boundaries."):
            self.denied(DEMO,dict(Q,connect_reason=note))
        for note in ("只在同一样品同一循环内连接，严禁跨圈连接","不同圈禁止相连，每一圈内部按原序连线",
                     "组内原序连接，不允许跨样品或跨圈连线。","仪器读数按各样品实际采集次序相邻连接，不跨组。",
                     "每组单独按采集顺序连接，不允许将不同组首尾连接","所有样品均按各自圈内原序相连，不跨越循环。",
                     "Do not connect across samples. Connect each cycle in acquisition order."):
            self.assertEqual(self.cli(DEMO,dict(Q,connect_reason=note))["status"],"PLAN_READY")

    def test_known_keys_in_labels(self):
        p=self.folder/"SIMULATED_groups.csv"
        write(p,["样品","循环",XY["x"],XY["y"]],[["末样","1",0,1],["末样","01",1,2],["末样","1",1,3],["末样","01",0,4]])
        groups=[dict(sample="末样",cycle=c,label="末样·暗·"+c) for c in ("01","1")]
        q=dict(XY,partition=dict(sample_column="样品",cycle_column="循环",groups=groups))
        self.assertEqual(self.cli(p,q)["status"],"PLAN_READY")
        groups[0]["label"],groups[1]["label"]=groups[1]["label"],groups[0]["label"]
        self.assertEqual(self.denied(p,q)[0]["code"],"PARTITION_LABEL")

    def test_middle_condition_is_literal_and_group_number_is_not_cycle(self):
        p=self.folder/"SIMULATED_middle.csv"
        for pair in (("01","1"),("18","25")):
            groups=[dict(sample=s,condition=c,cycle="2") for s,c in (("甲",pair[0]),("甲",pair[1]),("乙",pair[1]))]
            write(p,["样品","条件编号","循环",XY["x"],XY["y"]],
                  [[g["sample"],g["condition"],g["cycle"],t,t+1] for t in (1,2) for g in groups])
            q=dict(XY,partition=dict(sample_column="样品",condition_column="条件编号",cycle_column="循环",groups=groups))
            for text in ("{sample}·{condition}·2","{sample}·条件编号{condition}·第2圈",
                         "{sample}-条件{condition}-循环2","{sample}·{condition}·第2圈"):
                for g in groups:
                    g["label"]=text.format(**g)
                self.assertEqual(self.cli(p,q)["status"],"PLAN_READY")
                groups[0]["label"],groups[1]["label"]=groups[1]["label"],groups[0]["label"]
                self.assertEqual(self.denied(p,q)[0]["code"],"PARTITION_LABEL")
            for i,g in enumerate(groups,1):
                g["label"]=g["sample"]+f"·第{i}组"
            self.assertEqual(self.cli(p,q)["status"],"PLAN_READY")


if __name__=="__main__":
    unittest.main()
