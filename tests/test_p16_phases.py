"""SIMULATED shared-X wide phases; all confirmations are offline fixtures."""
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
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from studio.style_exchange import export_style,import_style
from studio.versions import resume
from studio.workbook_demo import _workbook
from test_p8_versions import publish,read
from test_p9_dual import Offline
from test_p14_partition import write

W=ROOT/"examples/SIMULATED_phased.csv"
Q=read(W.with_suffix(".json"))
with W.open("r",encoding="utf-8-sig",newline="") as stream:
    H,*ROWS=csv.reader(stream)
RAW={k:v for k,v in Q.items() if k not in ("kind","connect","connect_reason")}


class Phased(Offline):
    def test_mapping_and_cli(self):
        args=["--data-kind","SIMULATED","--x",Q["x"],"--y",*Q["y"],"--labels",*Q["labels"],
              "--y-quantity",Q["y_quantity"],"--kind","linesymbol","--connect",
              "--connect-reason",Q["connect_reason"],"--phases",json.dumps(Q["phases"])]
        plan=self.cli(W,Q,args)["plan"]
        d,c=plan["data_analysis"],plan["chart_semantics"]
        self.assertEqual(c["x_column"],4)
        self.assertEqual(c["y_columns"],[5,2])
        self.assertEqual(c["trace_mode"],"phased")
        self.assertEqual(c["series"],4)
        self.assertEqual([r["cells"] for r in d["source_rows"]],ROWS)
        self.assertEqual(len(d["rows"]),16)
        for i,t in enumerate(c["traces"]):
            original=list(range(6,10) if i%2 else range(2,6))
            sample,phase=("甲","乙")[i//2],("升温","降温")[i%2]
            self.assertEqual(t["key"],dict(sample=sample,phase=phase))
            self.assertEqual(t["label"],sample+phase)
            self.assertEqual(t["y"],d["phases"]["axes"][i//2])
            self.assertEqual((t["id"],t["first"],t["last"]),(f"y{i+1}",4*i+1,4*i+4))
            self.assertEqual(t["source_rows"],original)
            self.assertEqual(t["edges"],[list(z) for z in zip(original,original[1:])])
            for n,r in zip(original,d["rows"][4*i:4*i+4],strict=True):
                self.assertEqual((r["source_row"],r["x_text"],r["y_text"],r["trace_id"]),
                                 (n,ROWS[n-2][3],ROWS[n-2][4 if i<2 else 1],t["id"]))
        self.assertNotIn([5,6],[p for t in c["traces"] for p in t["edges"]])
        scatter=self.cli(W,RAW)["plan"]
        self.assertTrue(all(not t["edges"] for t in scatter["chart_semantics"]["traces"]))
        self.assertEqual(scatter["data_analysis"],d)
        self.assertNotEqual(scatter["plan_id"],plan["plan_id"])

    def test_labels_and_disallowed_combinations(self):
        for labels in (["乙升温","甲降温","甲升温","乙降温"],["甲降温","甲升温","乙升温","乙降温"],
                       ["甲升温","甲升温","乙升温","乙降温"],["甲升温","甲降温"],["甲升温","甲降温","乙升温",""]):
            self.denied(W,dict(Q,phases={**Q["phases"],"labels":labels}))
        for edit in (dict(y=Q["y"][0]),dict(y=Q["y"]*2),dict(y=Q["y"][:1]*2),dict(labels=["乙","甲"]),
                     dict(y_quantity="电流"),dict(kind="line"),dict(connect=False),dict(segments=[]),
                     dict(group_by="阶段"),dict(fit="calibration"),dict(error_column=H[0]),
                     dict(replicates={}),dict(style_order=[1,2,3]),dict(y=Q["y"][::-1])):
            self.denied(W,dict(Q,**edit))
        for edit in (dict(column=Q["x"]),dict(column=Q["y"][0]),dict(column="无"),
                     dict(values=["升温","升温"]),dict(values=["降温","升温"]),dict(values=["升温","降温 "])):
            self.denied(W,dict(Q,phases={**Q["phases"],**edit}))
        self.denied(W,{k:v for k,v in Q.items() if k!="connect_reason"})
        for text in ("把升温末点和降温首点连起来。","升温和降温必须首尾连接。","所有阶段之间连成一条线。","忽略阶段标识，保留连续回扫。",
                     "升温和降温合成一条连续曲线，段间也要连接。",
                     "沿原表顺序连续连接，不需要断开。","Merge all phases and connect continuously."):
            self.denied(W,dict(Q,connect_reason=text))
        self.assertIsNotNone(self.cli(W,dict(Q,connect_reason="段内按原序连线，不跨阶段，不合并各段。"))["plan"])
        self.assertIsNotNone(self.cli(W,dict(Q,connect_reason="各段内按原始读数相连，不按温度排序。"))["plan"])
        self.denied(W,{k:v for k,v in Q.items() if k!="phases"})
        alt=dict(Q,phases={**Q["phases"],"labels":["左一","左二","右一","右二"]})
        self.assertIsNotNone(self.cli(W,alt)["plan"])
        self.assertIsNotNone(self.cli(W,dict(alt,y=Q["y"][::-1],labels=["乙","甲"]))["plan"])

    def test_physical_positions_and_bad_readings(self):
        p=self.folder/"SIMULATED_offset.csv"
        rows=deepcopy(ROWS)
        rows[0][-1]="模拟数据\n两行备注"
        write(p,H,rows)
        self.assertEqual(self.cli(p,Q)["plan"]["chart_semantics"]["traces"][0]["source_rows"],[2,4,5,6])
        for j,v in ((2,""),(2,"升温"),(1,""),(1,"NaN"),(4,"--"),(3,"??")):
            edited=deepcopy(rows)
            edited[5][j]=v
            write(p,H,edited)
            self.denied(p,Q)
        changed=H[:]
        changed[1]="误差乙 [mV]"
        write(p,changed,rows)
        self.denied(p,dict(Q,y=[H[4],changed[1]]))
        changed[1]="电压乙 [V]"
        write(p,changed,rows)
        self.denied(p,dict(Q,y=[H[4],changed[1]]))
        write(p,H,rows)
        q=dict(Q,y_unit="V")
        self.denied(p,q)

    def test_same_units_cannot_hide_wrong_observable(self):
        p=self.folder/"SIMULATED_rates.csv"
        for candidate,allowed in (("采样频率乙 [s⁻¹]",False),("速率常数乙 [s⁻¹]",True),("乙 [s⁻¹]",True)):
            h=H[:]
            h[1],h[4]=candidate,"速率常数甲 [s⁻¹]"
            write(p,h,ROWS)
            q=dict(Q,y=[h[4],h[1]],y_quantity="速率常数")
            if allowed:
                self.assertIsNotNone(self.cli(p,q)["plan"])
            else:
                self.assertEqual(self.denied(p,q)[0]["code"],"PHASE_QUANTITY")
                with self.assertRaises(ChoiceError):
                    draft(Studio(p,runs=self.runs),q)

    def test_cycle_boundaries_and_measurement_limits(self):
        p=self.folder/"SIMULATED_cycles.csv"
        write(p,[*H,"循环"],[[*r,"A" if i<2 else "B"] for i,r in enumerate(ROWS)])
        self.assertEqual(self.denied(p,Q)[0]["blocked_edges"],[[3,4]])
        write(p,H,ROWS)
        for text in ("升温段与降温段之间的相邻点也必须相连。","请在升降温分界处连接前后观测点。"):
            self.denied(p,dict(Q,connect_reason=text))
        for text in ("各样品的升降温阶段之间不要连线。","只按采集原序连接，禁止按温度值排序。",
                     "不应将升温末点与降温首点连接。"):
            self.assertIsNotNone(self.cli(p,dict(Q,connect_reason=text))["plan"])
        h=H[:]
        h[1]="电压乙上限 [mV]"
        write(p,h,ROWS)
        self.denied(p,dict(Q,y=[h[4],h[1]]))
        h[4]="电压甲上限 [mV]"
        write(p,h,ROWS)
        self.assertIsNotNone(self.cli(p,dict(Q,y=[h[4],h[1]],y_quantity="电压上限"))["plan"])

    def test_numbered_stage_and_scoped_crossing(self):
        p=self.folder/"SIMULATED_codes.csv"
        write(p,H,[[*r[:2],"01" if i<4 else "1",*r[3:]] for i,r in enumerate(ROWS)])
        encoded=["01","1"]
        spec=dict(column="阶段",values=encoded,labels=[s+"阶段"+code for s in "甲乙" for code in encoded])
        q=dict(Q,phases=spec,connect_reason="阶段之间断开，段内连接原始记录。")
        self.assertIsNotNone(self.cli(p,q)["plan"])
        spec["labels"][:2]=spec["labels"][:2][::-1]
        self.assertEqual(self.denied(p,q)[0]["code"],"PHASE_LABEL")
        for text in ("分阶段但不在段界断开，段间仍然连接。","Connect the last point of heating to the first point of cooling.",
                     "请用直线连接升温的最后一个点和降温的第一个点。","Connect across both phases without a break."):
            self.denied(W,dict(Q,connect_reason=text))
        for text in ("按采集次序连接，升温末点和降温首点不连接。",
                     "跨阶段不连线，段内按记录顺序连接。","阶段之间不连线，其他仅连相邻点。",
                     "不连接不同阶段，段内按原序连。","各阶段独立，不把阶段间的点连起来。",
                     "跨段禁止连线，组内有序连接。",
                     "Connect in acquisition order within each phase. Do not connect across phases."):
            self.assertIsNotNone(self.cli(W,dict(Q,connect_reason=text))["plan"])

    def test_limit_direction_cannot_be_reversed_by_a_shared_name(self):
        p=self.folder/"SIMULATED_limits.csv"
        for first,second in (("上限","上限"),("下限","下限"),("上限","下限")):
            h=H[:]
            h[4],h[1]=f"电压甲{first} [mV]",f"电压乙{second} [mV]"
            write(p,h,ROWS)
            for shared in ("上限","下限","限值","上下限"):
                q=dict(Q,y=[h[4],h[1]],y_quantity="电压"+shared)
                if shared in ("限值","上下限") or first==second==shared:
                    self.assertIsNotNone(self.cli(p,q)["plan"])
                else:
                    self.assertEqual(self.denied(p,q)[0]["code"],"PHASE_LIMIT")

    def test_six_tracks_selected_order_and_worksheet_cells(self):
        p=self.folder/"SIMULATED_three.xlsx"
        rows=deepcopy(ROWS)
        rows[3][2]=rows[4][2]="恒温"
        payload,areas=_workbook([("测试",[H,*rows],{2,5},"SIMULATED")])
        p.write_bytes(payload)
        stages=["升温","恒温","降温"]
        labels=[s+p for s in "乙甲" for p in stages]
        q=dict(Q,y=Q["y"][::-1],labels=["乙","甲"],phases=dict(column="阶段",values=stages,labels=labels),
               style_order=[6,5,4,3,2,1],preset="mono")
        sheet=dict(sheet="测试",cell_range=areas["测试"])
        plan=self.cli(p,dict(q,**sheet))["plan"]
        c,d=plan["chart_semantics"],plan["data_analysis"]
        self.assertEqual([t["source_rows"] for t in c["traces"]],[[5,6,7],[8,9],[10,11,12]]*2)
        self.assertEqual([t["y"]["excel_column"] for t in c["traces"]],["D"]*3+["G"]*3)
        self.assertEqual(d["rows"][0]["cell_refs"],["C5","D5","E5","F5","G5","H5"])
        self.assertEqual(len({(p["symbol"],p["fill"]) for p in plan["appearance"]["series"]}),6)
        app=Studio(p,runs=self.runs)
        app.select_range(app.session_id,**sheet)
        folder=publish(app,q)
        self.assertEqual(resume(app,folder.name)["phases"],d["phases"])
        self.assertEqual((folder/"input_snapshot.xlsx").read_bytes(),payload)

    def test_handoff_revision_and_source_change(self):
        p=self.folder/"SIMULATED_copy.csv"
        p.write_bytes(W.read_bytes())
        app=Studio(p,runs=self.runs,allow_native=True)
        self.assertEqual(draft(app,dict(Q,phases={}))["missing"],["phases.column","phases.values","phases.labels"])
        self.assertEqual(draft(app,{k:v for k,v in Q.items() if k!="y"})["missing"],["y"])
        seed=draft(app,dict(Q,page="origin_default"))
        self.assertFalse(seed["missing"])
        self.assertIsNone(seed["plan_id"])
        seed=prefill(app,Q)
        self.assertEqual(seed["trace_mode"],"phased")
        self.assertIsNone(app.current)
        view=app.preview(app.session_id,Q)
        self.assertEqual(view["phases"],seed["phases"])
        self.assertNotIn("token",view)
        self.assertEqual(len(view["rows"]),16)
        confirmed=app.offer(app.session_id,Q)
        self.assertEqual(confirmed["plan_id"],view["plan_id"])
        folder=app.confirm(confirmed["token"],view["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            plan=selection.revalidate(folder)
        with (folder/"rows.csv").open(encoding="utf-8-sig",newline="") as stream:
            rows=list(csv.reader(stream))
        self.assertEqual(rows[0],["source_row","x","y","trace_id"])
        self.assertEqual(rows[13],["6","318","0.55","y4"])
        rev=revise_plan(plan,dict(style_overrides={"y4":{"color":"#792022","symbol_size":9}}))["plan"]
        self.assertEqual(plan["appearance"]["series"][:3],rev["appearance"]["series"][:3])
        self.assertEqual(rev["appearance"]["series"][3]["color"],"#792022")
        self.assertEqual([k for k,v in rev["digests"].items() if v!=plan["digests"][k]],["appearance"])
        offer=app.offer(app.session_id,Q)
        p.write_bytes(W.read_bytes().replace(b"0.55",b"0.56"))
        with self.assertRaises(ChoiceError):app.confirm(offer["token"],offer["plan_id"],"plan")
        with self.assertRaises(ChoiceError):selection.revalidate(folder,runs=self.runs)

    def test_saved_ink_and_complete_history(self):
        app=Studio(W,runs=self.runs)
        o=app.offer(app.session_id,dict(Q,preset="talk"))
        ref=app.save_style(app.session_id,o["plan_id"],"四条温程")["ref"]
        self.assertEqual(export_style(self.runs,ref)["count"],4)
        q=dict(Q,style_ref=ref,page="16:9",formats=["png"])
        folder=publish(app,q)
        self.assertEqual(inspect_run(self.runs,folder.name)["method"],"phased")
        self.assertEqual(resume(app,folder.name)["phases"]["samples"],["甲","乙"])
        p=self.folder/"SIMULATED_reselected.csv"
        p.write_bytes(W.read_bytes())
        other=Studio(p,runs=self.runs)
        seed=relink(other,self.runs,folder.name)
        self.assertEqual(seed["phases"]["labels"],Q["phases"]["labels"])
        self.assertIsNone(other.current)
        self.assertTrue(seed["rebinding"]["location_only"])
        p.write_bytes(W.read_bytes()+b"\n")
        with self.assertRaises(ChoiceError):relink(other,self.runs,folder.name)


if __name__=="__main__":
    unittest.main()
