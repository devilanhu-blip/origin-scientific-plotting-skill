"""SIMULATED transmission-to-absorbance tests. No rendering or worker access."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import csv
import json
import math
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
from studio.versions import resume
from studio.workbook_demo import _workbook
from test_p8_versions import publish,read
from test_p9_dual import Offline
from test_p14_partition import write

P=ROOT/"examples/SIMULATED_optical.csv"
Q=read(P.with_suffix(".json"))
with P.open("r",encoding="utf-8-sig",newline="") as f:
    H,*TABLE=csv.reader(f)
FIT={k:v for k,v in Q.items() if k!="inverse"}
PROPORTION="透射率 [1]"
RATIO_BASIS="光谱仪原始列为比例透射率，按同一纯水参比对 T 取以 10 为底的负对数得到吸光度 A。"


def alter(q,**edits):
    return dict(q,optical={**q["optical"],**edits})


def ratio_table():
    headers=H[:]
    headers[3]=PROPORTION
    rows=deepcopy(TABLE)
    for r in rows:
        r[3]=str(Decimal(r[3])/100)
    return headers,rows,dict(alter(Q,input="fraction",reason=RATIO_BASIS),y=PROPORTION)


class Optical(Offline):
    def test_original_and_derived_rows(self):
        args=["--data-kind","SIMULATED","--fit","calibration","--x",Q["x"],"--y",Q["y"],
              "--standard-value","标准","--role-column","角色","--fit-reason",Q["fit_reason"],
              "--inverse",json.dumps(Q["inverse"]),"--optical",json.dumps(Q["optical"])]
        plan=self.cli(P,Q,args)["plan"]
        d=plan["data_analysis"]
        o=d["optical"]
        self.assertEqual((o["source_axis"]["column"],o["source_axis"]["unit"]),(4,"%"))
        self.assertEqual((d["y"]["header"],d["y"]["quantity"],d["y"]["unit"]),(H[3],"吸光度","1"))
        self.assertEqual([r["cells"] for r in d["source_rows"]],TABLE)
        self.assertEqual([r["source_row"] for r in d["rows"]],[2,4,6,9])
        self.assertEqual([r["source_row"] for r in o["records"]],list(range(2,10)))
        for i,(rec,raw) in enumerate(zip(o["records"],TABLE,strict=True),2):
            self.assertEqual(rec["cell"],f"row[{i}].column[4]")
            self.assertEqual(rec["raw_text"],raw[3])
            self.assertEqual(rec["id"],raw[1])
            self.assertAlmostEqual(rec["fraction"],float(raw[3])/100,15)
            self.assertAlmostEqual(rec["absorbance"],-math.log10(rec["fraction"]),14)
            self.assertEqual(rec["included"],raw[0]=="标准")
        for r in d["rows"]:
            self.assertEqual(r["raw_y_text"],TABLE[r["source_row"]-2][3])
            self.assertEqual(r["y"],float(r["y_text"]))
        self.assertEqual([r["id"] for r in d["inverse"]["unknowns"]],["07","7"])
        self.assertEqual(d["inverse"]["unknowns"][0]["raw_y"],1.0)
        self.assertEqual(d["inverse"]["unknowns"][1]["status"],"above_range")
        self.assertIsNone(d["inverse"]["unknowns"][1]["x_measured"])
        self.assertEqual(d["inverse"]["y_unit"],"1")
        self.assertEqual(plan["chart_semantics"]["optical"],"percent")
        self.assertTrue({"optical.txt","optical.json"}<=set(plan["delivery"]["attachments"]))

    def test_percentage_fraction_and_direct_A_equivalence(self):
        p=self.folder/"SIMULATED_fraction.csv"
        h,rows,q=ratio_table()
        write(p,h,rows)
        d=self.cli(p,q)["plan"]["data_analysis"]
        pct=self.cli(P,Q)["plan"]["data_analysis"]
        self.assertEqual(d["inverse"],pct["inverse"])
        self.assertEqual(d["calibration"],pct["calibration"])
        h[3]="吸光度 [1]"
        for row in rows:
            row[3]=str(-math.log10(float(row[3])))
        write(p,h,rows)
        direct={**{k:v for k,v in Q.items() if k!="optical"},"y":h[3]}
        a=self.cli(p,direct)["plan"]["data_analysis"]
        self.assertNotIn("optical",a)
        self.assertAlmostEqual(a["calibration"]["slope"],d["calibration"]["slope"],14)
        self.denied(p,dict(q,y=h[3]))

    def test_boundary_round_trip_and_all_roles(self):
        p=self.folder/"SIMULATED_bounds.csv"
        for idx in (0,1,3,5,6):
            for raw in ("","0","-0.001","100.01","100.000000000000001","NaN","1e-400"):
                rows=deepcopy(TABLE)
                rows[idx][3]=raw
                write(p,H,rows)
                with self.subTest(row=idx,value=raw):
                    self.assertIn("row["+str(idx+2)+"]",self.denied(p,FIT)[0]["location"])
        h,rows,q=ratio_table()
        rows[0][3]="1.00000000000000001"
        write(p,h,rows)
        self.denied(p,q)
        rows[0][3]="1"
        write(p,h,rows)
        self.assertEqual(self.cli(p,q)["plan"]["data_analysis"]["rows"][0]["y"],0.0)

    def test_method_reference_and_scope(self):
        for edit in (dict(confirmed=1),dict(confirmed=False),dict(blank="subtract"),dict(input="fraction"),
                     dict(reference="无参比"),dict(reference="已确认"),dict(reference="乙醇"),
                     dict(reason="已确认"),dict(blank="already_corrected"),dict(log_base=10)):
            self.denied(P,alter(Q,**edit))
        for reason in ("本方法用自然对数 ln(T) 计算吸光度。","本方法取 A = log10(T)。",
                       "先扣空白再取负对数计算吸光度。","按吸光度测量，先拟合后换算。"):
            self.denied(P,alter(FIT,reason=reason))
        for edit in (dict(fit="none"),dict(kind="line"),dict(y=[H[2],H[3]]),dict(error_column=H[2]),
                     dict(standards_only=True),dict(y_unit="1"),dict(data_kind="PROCESSED")):
            self.denied(P,dict(Q,**edit))
        p=self.folder/"SIMULATED_condition.csv"
        for col,raw in ((5,"621"),(6,"溶剂空白"),(6,"待确认")):
            rows=deepcopy(TABLE)
            rows[-2][col]=raw
            write(p,H,rows)
            self.denied(p,FIT)
        for name in ("吸光度 [%]","已校正 ΔA [%]","温度 [%]","未知量 [%]","透光率 [1]","透光率"):
            h=H[:];h[3]=name
            write(p,h,TABLE)
            self.denied(p,dict(FIT,y=name,y_unit="%"))

    def test_actual_readings_and_statement_controls(self):
        p=self.folder/"SIMULATED_notes.csv"
        for suffix in ("上限","下限","半宽","标准差","误差","不确定度"):
            h=H[:]
            h[3]=f"透光率{suffix} [%]"
            write(p,h,TABLE)
            self.denied(p,dict(FIT,y=h[3]))
        for note in ("表内已换算为吸光度","已从透光率转换为吸光度","Already converted to absorbance.",
                     "此列是吸光度 A","参比未确认","本行参比为空气","需要再次扣减空白"):
            rows=deepcopy(TABLE)
            rows[1][-1]=note
            write(p,H,rows)
            issues=self.denied(p,FIT)
            self.assertIn([3],[i.get("source_rows") for i in issues])
        for note in ("未换算为吸光度","本列不是吸光度","无需扣空白","参比为纯水","普通备注"):
            rows=deepcopy(TABLE)
            rows[1][-1]=note
            write(p,H,rows)
            self.assertTrue(self.cli(p,Q)["plan"])
        for message in ("本表已经换算为吸光度。","采用 A=1-T。","不需要除以 100。","本批参比为乙醇。",
                        "标准已转为吸光度。","尚未确定参比。","需要再次扣减空白。"):
            self.denied(P,alter(Q,reason=Q["optical"]["reason"]+message))
        self.assertTrue(self.cli(P,alter(Q,reason=Q["optical"]["reason"]+"不采用 A=1-T，禁止再扣空白。"))["plan"])

    def test_diagnose_which_basis_contradicts_the_method(self):
        for field in ("fit_reason","inverse.reason","optical.reason"):
            for line,code in (("尚未确定参比。","OPTICAL_METHOD"),
                              ("已经换算好的吸光度再取负对数。","OPTICAL_METHOD"),
                              ("必须取自然对数。","OPTICAL_METHOD"),
                              ("换算后的吸光度不满足同方差。","OPTICAL_ASSUMPTIONS"),
                              ("以纯水为参比，尚未换算为吸光度。",None)):
                q=deepcopy(Q)
                if field=="fit_reason":
                    q[field]+=line
                else:
                    q[field.split(".")[0]]["reason"]+=line
                if code is None:
                    self.assertTrue(self.cli(P,q)["plan"])
                else:
                    self.assertEqual([e["location"] for e in self.denied(P,q) if e["code"]==code],[field])

    def test_statistical_basis_must_apply_to_A(self):
        q=deepcopy(Q)
        q["inverse"]["reason"]="每个未知样单独读数一次，按表中倍数还原。方法无需扣空白。"
        prefix="同波长和参比，百分透光率先除以100，再取十进制负对数。"
        for statement in ("仅透光率 T 满足独立同方差。","转换为吸光度后的方差未知。",
                          "转换后的吸光度不满足独立同方差。","不确认吸光度具有独立同方差。",
                          "转换后吸光度尺度的独立同方差尚未确认。","原始 T 独立同方差，吸光度误差随浓度变化。"):
            self.denied(P,alter(q,reason=prefix+statement))
        for statement in ("转换后吸光度独立同方差。","原始 T 非同方差，所得吸光度各响应独立且同方差。",
                          "在转换后的吸光度尺度，各单次响应独立同方差。"):
            self.assertTrue(self.cli(P,alter(q,reason=prefix+statement))["plan"])

    def test_missing_declarations_and_review_only(self):
        a=Studio(P,runs=self.runs)
        for k in Q["optical"]:
            q=deepcopy(Q)
            del q["optical"][k]
            self.assertIn("optical."+k,draft(a,q)["missing"])
            self.denied(P,q)
        q=deepcopy(Q)
        q["inverse"]["reason"]="独立同方差单次测量，方法无需扣空白。"
        q["optical"]["reason"]="百分透光率先除以100，换算为吸光度。"
        self.assertEqual(self.cli(P,q)["status"],"NEEDS_CONFIRMATION")
        self.denied(P,q)
        seed=prefill(a,Q)
        self.assertEqual(seed["optical"],a.preview(a.session_id,Q)["optical"])
        self.assertIsNone(a.current)
        self.assertNotIn("token",seed)
        self.assertFalse(self.runs.exists())

    def test_workbook_cells_and_cross_line_records(self):
        p=self.folder/"SIMULATED_spectrum.xlsx"
        h,rows,q=ratio_table()
        blob,areas=_workbook([("测光",[h,*rows],{0,1,6,7},"SIMULATED")])
        p.write_bytes(blob)
        plan=self.cli(p,dict(q,sheet="测光",cell_range=areas["测光"]))["plan"]
        data=plan["data_analysis"]
        self.assertEqual(data["optical"]["records"][1]["cell"],"F6")
        self.assertEqual(data["y"]["header_cell"],"F4")
        self.assertEqual(data["source_rows"][1]["cells"][3],rows[1][3])
        app=Studio(p,runs=self.runs)
        app.select_range(app.session_id,"测光",areas["测光"])
        folder=publish(app,q)
        self.assertEqual(resume(app,folder.name)["optical"],data["optical"])
        p=self.folder/"SIMULATED_notes.csv"
        rows[0][-1]="跨\n行"
        write(p,h,rows)
        records=self.cli(p,q)["plan"]["data_analysis"]["optical"]["records"]
        self.assertEqual(records[1]["cell"],"row[4].column[4]")

    def test_approval_rebuild_and_attachment_integrity(self):
        p=self.folder/"SIMULATED_selected.csv"
        p.write_bytes(P.read_bytes())
        app=Studio(p,runs=self.runs,allow_native=True)
        q=dict(Q,y_unit="%")
        plan=prepare(p,q)["plan"]
        self.assertEqual(revise_plan(plan,dict(preset="mono"))["plan"]["data_analysis"],plan["data_analysis"])
        target=self.folder/"SIMULATED_renamed.csv"
        target.write_bytes(p.read_bytes())
        for report in ("optical.json","optical.txt"):
            folder=publish(app,q,native=True)  # SIMULATED marker and files only
            self.assertEqual(selection.revalidate(folder,runs=self.runs),plan)
            self.assertEqual(resume(app,folder.name)["plan_id"],plan["plan_id"])
            other=Studio(target,runs=self.runs)
            self.assertEqual(relink(other,self.runs,folder.name)["optical"],plan["data_analysis"]["optical"])
            self.assertFalse(other.current)
            (folder/report).write_bytes(b"SIMULATED altered")
            self.assertFalse(inspect_run(self.runs,folder.name)["can_view"])
            with self.assertRaises(ChoiceError):
                resume(app,folder.name)
        previous=app.offer(app.session_id,q)
        p.write_bytes(P.read_bytes().replace(b"9.50",b"9.52"))
        with self.assertRaises(ChoiceError):
            app.confirm(previous["token"],previous["plan_id"],"plan")


if __name__=="__main__":
    unittest.main()
