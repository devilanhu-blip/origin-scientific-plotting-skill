"""SIMULATED measurements only. No native worker, no real data."""
import csv
from fractions import Fraction
import json
from math import isclose, sqrt
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.agent_entry import revise_plan
from studio.drafts import draft
from studio.history import inspect_run,relink
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from studio.versions import resume
from studio.workbook_demo import _workbook
from test_p8_versions import publish,read
from test_p9_dual import Offline
from test_p14_partition import write

WIDE=ROOT/"examples/SIMULATED_replicates_wide.csv"
LONG=ROOT/"examples/SIMULATED_replicates_long.csv"
W,L=(read(p.with_suffix(".json")) for p in (WIDE,LONG))


def change(q,**fields):
    return dict(q,replicates={**q["replicates"],**fields})


def raw(q):
    return dict(q,replicates={**{k:v for k,v in q["replicates"].items()
                                 if k not in ("reason","independent")},"mode":"raw"})


def table(path):
    with path.open("r",encoding="utf-8-sig",newline="") as stream:
        return list(csv.reader(stream))


class Replicates(Offline):
    def test_statistics_independent_pairwise_oracle(self):
        for path,q in ((WIDE,W),(LONG,L)):
            for mode in ("mean_sd","mean_sem"):
                request=change(q,mode=mode)
                flags=["--data-kind","SIMULATED","--x",q["x"],"--y"]
                flags+=([*q["y"],"--y-quantity",q["y_quantity"]] if q==W else [q["y"]])
                flags+=["--replicates",json.dumps(request["replicates"])]
                plan=self.cli(path,request,flags)["plan"]
                data=plan["data_analysis"]
                series=data["replicates"]
                self.assertEqual(series["max_n"],3)
                self.assertEqual(data["error"]["kind"],"sample_sd" if mode=="mean_sd" else "mean_sem")
                self.assertEqual([data["error_bindings"][0][k] for k in ("parent_plot","error_plot")],[1,2])
                self.assertEqual([data["y"]["unit"],data["error"]["unit"]],["mV"]*2)
                self.assertEqual(data["rows"][0]["y"],2)
                self.assertEqual(data["rows"][1]["h"],0)
                self.assertEqual([r["cells"] for r in data["source_rows"]],table(path)[1:])
                for row,g in zip(data["rows"],series["levels"],strict=True):
                    values=[Fraction(o["y_text"]) for o in g["observations"]]
                    n=len(values)
                    self.assertEqual((g["n"],g["df"],row["source_rows"]),(n,n-1,g["source_rows"]))
                    mean=float(sum(values)/n)
                    sd=sqrt(sum((a-b)**2 for i,a in enumerate(values) for b in values[:i])/(n*(n-1)))
                    sem=sd/sqrt(n)
                    width=sd if mode=="mean_sd" else sem
                    for actual,target in zip((g["mean"],g["sd"],g["sem"],row["y"],row["h"],row["lower"],row["upper"]),
                                             (mean,sd,sem,mean,width,mean-width,mean+width),strict=True):
                        self.assertTrue(isclose(actual,target,rel_tol=1e-10,abs_tol=1e-12))
                self.assertTrue({"replicates.json","replicates.txt"}<=set(plan["delivery"]["attachments"]))

    def test_explicit_level_identity_and_wide_order(self):
        q=dict(raw(W),y=W["y"][::-1],labels=["U3","U2","U1"])
        for p,r in ((WIDE,q),(LONG,raw(L))):
            plan=self.cli(p,r)["plan"]
            data=plan["data_analysis"]
            levels=data["replicates"]["levels"]
            self.assertTrue(all(g[f] is None for f in ("sd","mean","sem") for g in levels))
            self.assertNotIn("error",data)
            self.assertNotIn("error_color",plan["appearance"])
            self.assertEqual(data["error_bindings"],[])
            if p==WIDE:
                self.assertEqual([g["x"] for g in levels],[0,1,2,2,3])
                self.assertEqual([(v["unit_id"],v["column"],v["y_text"]) for v in data["rows"][:3]],
                                 [("U3",4,"3.00"),("U2",3,"2.00"),("U1",2,"1.00")])
            else:
                self.assertEqual([g["level"] for g in levels],["01","1","03","04"])
                self.assertEqual([g["n"] for g in levels],[3,2,3,2])
                self.assertEqual(levels[0]["source_rows"],[2,5,9])
                self.assertEqual([v["source_row"] for v in data["rows"]],list(range(2,12)))
            self.assertEqual(revise_plan(plan,{"preset":"mono"})["plan"]["data_analysis"],data)

    def test_technical_and_method_denials(self):
        for note in ("独立","同一份样品重复读数","非独立样品","独立样品技术复测","独立制备后按总体标准差",
                     "独立制备，使用加权均值","独立制备，以仪器半宽作为误差","独立制备，仅用 SEM",
                     "independent samples, technical replicates","not independent samples"):
            with self.subTest(note=note):
                self.denied(WIDE,change(W,reason=note))
        for note in ("独立制备的样品，不是技术重复","independent samples, not technical replicates"):
            self.assertEqual(self.cli(WIDE,change(W,reason=note))["status"],"PLAN_READY")
        for edit in (dict(independent=1),dict(independent=False),dict(reason=""),dict(mode="mean"),
                     dict(mode="raw"),dict(ddof=0),dict(level_column="备注")):
            self.denied(WIDE,change(W,**edit))
        for edit in (dict(aggregate=True),dict(fit="calibration"),dict(error_column="备注"),
                     dict(kind="linesymbol",connect=True,connect_reason="顺序采集"),dict(partition={}),
                     dict(labels=["a"]*3),dict(y=W["y"][:1]),dict(y=W["y"][:1]*2),dict(x=W["y"][0])):
            self.denied(WIDE,dict(W,**edit))
        self.denied(WIDE,{**{k:v for k,v in W.items() if k!="replicates"},"aggregate":"mean_sd"})

    def test_controls_and_independence_in_source(self):
        path=self.folder/"SIMULATED_controls.csv"
        h,*rows=table(LONG)
        for name in ("样品","条件","批次","循环","batch","cycle","重复类型"):
            cells=[[*r,"技术复测" if i==3 else "独立制备"] for i,r in enumerate(rows)]
            write(path,[*h[:4],name],[r[:4]+r[-1:] for r in cells])
            self.denied(path,L)
            self.assertEqual(self.cli(path,raw(L))["status"],"PLAN_READY")
        for index,value in ((0,""),(1,""),(1,"U01"),(2,"0.01"),(3,""),(3,"NaN")):
            changed=[r.copy() for r in rows]
            changed[3][index]=value
            write(path,h,changed)
            for q in (L,raw(L)):
                self.assertIn("5",str(self.denied(path,q)))
        for col in ("水平",L["x"],L["y"],"不存在"):
            self.denied(LONG,change(L,unit_column=col))

    def test_declared_estimand_and_denied_independence(self):
        for mode,note in (
            ("mean_sd","独立制备各份试样，均值 ± SEM。"),
            ("mean_sd","各份独立制备，取 SD/√n。"),
            ("mean_sd","每份试液独立配制，采用均值标准误（SEM）。"),
            ("mean_sem","各份独立制备，误差棒取样本标准差，不用标准误。"),
            ("mean_sem","每水平独立取样，误差按 SD 标示，禁止使用 SEM。"),
            ("mean_sd","同一瓶试液的三次读数，不能当作独立样品。"),
            ("mean_sem","同一试管连续测三次，不是相互独立的制备。"),
            ("mean_sd","重复是否独立尚未核实，当前只有样本读数。"),
            ("mean_sd","three independent readings from the same vial; no separate preparations."),
            ("mean_sd","Independent preparation has not been established."),
        ):
            with self.subTest(note=note):
                self.assertEqual(self.denied(WIDE,change(W,reason=note,mode=mode))[0]["code"],"REPLICATE_REASON")
        for mode,note in (
            ("mean_sd","每个样品各自独立制备，分别测量一次，没有进行技术复测。"),
            ("mean_sd","独立制备，未加权。误差条用 SD，不用 SEM。"),
            ("mean_sem","每水平独立制备，误差用 SD/√n 计算 SEM。"),
            ("mean_sem","独立试液按样本 SD 除以根号 n 计算 SEM。"),
            ("mean_sem","independently prepared samples, not repeated readings of the same sample"),
        ):
            with self.subTest(note=note):
                self.assertEqual(self.cli(LONG,change(L,mode=mode,reason=note))["status"],"PLAN_READY")

    def test_reversing_identifiers_cannot_reassign_observations(self):
        path=self.folder/"SIMULATED_units.csv"
        for level,unit in (("水平ID","重复单位ID"),("层号","试件号"),("level_id","replicate_id")):
            write(path,[level,unit,L["x"],L["y"],"重复类型"],
                  [[i,j,2,y,"每份独立制备，未进行技术复测"] for i,j,y in
                   [("01","a",1),("1","a",90),("01","b",3),("1","b",110)]])
            q=change(L,level_column=level,unit_column=unit)
            d=self.cli(path,q)["plan"]["data_analysis"]
            self.assertEqual([r["y"] for r in d["rows"]],[2,100])
            if level!="层号":
                for mode in (q,raw(q)):
                    self.assertEqual(self.denied(path,change(mode,level_column=unit,unit_column=level))[0]["code"],
                                     "REPLICATE_ROLE")

    def test_temperature_is_not_an_identifier_and_notes_cannot_declare_technical_repeats(self):
        path=self.folder/"SIMULATED_T.csv"
        h,*rows=table(LONG)
        rows=[[*r,"321" if r[0]=="01" else "323.5"] for r in rows]
        for note,temp,ok in (("普通备注","321.00",True),("并非技术复测","321",True),
                              ("来自同一测试件的技术复测","321",False),("普通记录","323",False)):
            rows[3][6:]=[note,temp]
            write(path,[*h,"温度 [K]"],rows)
            if ok:
                self.assertEqual(self.cli(path,L)["status"],"PLAN_READY")
            else:
                self.assertIn("row[5]",self.denied(path,L)[0]["location"])
            self.assertEqual(self.cli(path,raw(L))["status"],"PLAN_READY")

    def test_thermal_control_cannot_be_substituted_for_experimental_unit(self):
        path=self.folder/"SIMULATED_thermal.csv"
        thermal="温度 [K]"
        h=["水平","独立编号",thermal,L["x"],L["y"]]
        rows=[["05","U1",280,0,1],["06","U3",280,2,90],["05","U2",320,0,3],["06","U4",320,2,110]]
        write(path,h,rows)
        self.assertEqual(self.denied(path,L)[0]["code"],"REPLICATE_MIXED")
        for q in (L,raw(L)):
            self.assertEqual(self.denied(path,change(q,unit_column=thermal))[0]["code"],"REPLICATE_ROLE")
        as_y=self.cli(path,dict(L,y=thermal))["plan"]["data_analysis"]
        self.assertEqual([r["y"] for r in as_y["rows"]],[300,300])
        self.assertEqual((as_y["y"]["quantity"],as_y["y"]["quantity_source"],as_y["y"]["unit"]),
                         ("温度","header","K"))
        h[2]="重复代号"
        write(path,h,rows)
        levels=self.cli(path,change(L,unit_column=h[2]))["plan"]["data_analysis"]["replicates"]["levels"]
        self.assertEqual([o["unit_id"] for o in levels[0]["observations"]],["280","320"])

    def test_fixed_physical_conditions_are_neither_ids_nor_extra_replicates(self):
        path=self.folder/"SIMULATED_conditions.csv"
        for name,value,other,note in (("测量波长 [nm]","510","610","测量波长固定为 510 nm。"),
                                      ("pH","7","4","测量时恒定 pH=7。"),
                                      ("温度 [K]","298","318","测量温度固定 298 K。")):
            h=["水平","独立编号",L["x"],L["y"],name]
            q=change(L,reason=L["replicates"]["reason"]+note)
            for readings,allowed in (([value,value+".00"]*2,True),([value,other]*2,False),
                                     ([value,value,other,other],False)):
                write(path,h,[[str(i//2),str(i),i//2,i,t] for i,t in enumerate(readings)])
                if allowed:
                    self.assertEqual(self.cli(path,q)["status"],"PLAN_READY")
                else:
                    self.denied(path,q)
                self.denied(path,change(q,unit_column=name))
                self.assertEqual(self.cli(path,raw(q))["status"],"PLAN_READY")
                if readings[0]==readings[1]:
                    self.assertEqual(self.cli(path,L)["status"],"PLAN_READY")

    def test_n_and_minimum_levels(self):
        path=self.folder/"SIMULATED_n.csv"
        h,*rows=table(LONG)
        for n in (1,2,12,13):
            write(path,h,[[r[0],str(i),*r[2:]] for r in rows[:1] for i in range(n)])
            self.assertEqual(self.cli(path,raw(L))["plan"]["data_analysis"]["replicates"]["max_n"],n)
            if 2<=n<=12:
                receipt=self.cli(path,L)
                self.assertIsNotNone(receipt["plan"])
                self.assertIn("NATIVE_MIN_ROWS",[d["code"] for d in receipt["diagnostics"]])
            else:
                self.assertEqual(self.denied(path,L)[0]["code"],"REPLICATE_N")

    def test_units_inputs_and_precision(self):
        path=self.folder/"SIMULATED_width.csv"
        h,*rows=table(WIDE)
        for header in ("重复 1 [V]","均值 [mV]","样本标准差 [mV]","技术重复 [mV]"):
            y=[header,*W["y"][1:]]
            write(path,[h[0],*y,h[-1]],rows)
            self.denied(path,dict(W,y=y,y_unit="mV"))
        for values in (["1","","3"],["1.7e308","-1.7e308","1.7e308"],["1","1.000000000000001","1"]):
            write(path,h,[[0,*values,""],*rows[1:]])
            if values[0]=="1" and values[1]:
                self.assertIsNotNone(self.cli(path,W)["plan"])
            else:
                self.denied(path,W)

    def test_xlsx_physical_locations(self):
        p=self.folder/"SIMULATED_long.xlsx"
        data,areas=_workbook([("长表",table(LONG),{0,1,4,5,6},"SIMULATED")])
        p.write_bytes(data)
        q=dict(L,sheet="长表",cell_range=areas["长表"])
        plan=self.cli(p,q)["plan"]
        d=plan["data_analysis"]
        self.assertEqual(d["source_rows"][0]["cell_refs"][3],"F5")
        self.assertEqual([o["cell"] for o in d["replicates"]["levels"][0]["observations"]],["F5","F8","F12"])
        app=Studio(p,runs=self.runs)
        app.select_range(app.session_id,q["sheet"],q["cell_range"])
        folder=publish(app,L)
        self.assertEqual((folder/"input_snapshot.xlsx").read_bytes(),data)
        self.assertEqual(resume(app,folder.name)["plan_id"],plan["plan_id"])

    def test_review_history_receipts_and_styles(self):
        for p,base in ((WIDE,W),(LONG,L),(WIDE,raw(W)),(LONG,raw(L))):
            q=dict(base,style_overrides={"y1":{"color":"#135522"}})
            app=Studio(p,runs=self.runs,allow_native=True)
            self.assertFalse(draft(app,q)["missing"])
            seed=prefill(app,q)
            view=app.preview(app.session_id,q)
            self.assertEqual(view["replicates"],seed["replicates"])
            self.assertIsNone(app.current)
            self.assertNotIn("token",seed)
            if base["replicates"]["mode"]!="raw":
                self.assertEqual(view["style"]["error_color"],"#135522")
                self.assertEqual(len(view["rows"][0]),6)
                self.assertEqual(view["error"],seed["error"])
            folder=publish(app,q,native=True)  # SIMULATED files only
            with patch.object(selection,"RUNS",self.runs):
                self.assertEqual(selection.revalidate(folder)["plan_id"],seed["plan_id"])
            self.assertEqual(inspect_run(self.runs,folder.name)["method"],"replicates")
            self.assertEqual(resume(app,folder.name)["plan_id"],seed["plan_id"])
            self.assertEqual(relink(app,self.runs,folder.name)["plan_id"],seed["plan_id"])
            rows=table(folder/"rows.csv")
            self.assertEqual(rows[0][-6:],["level","n","df","unit_id","column","source_rows"])
            if p==LONG and base==L:
                self.assertEqual(rows[1][-1],"2 5 9")
            (folder/"replicates.txt").write_bytes(b"SIMULATED changed")
            with self.assertRaises(ChoiceError):
                resume(app,folder.name)

    def test_long_response_name_survives_id_validation_revisions_and_history(self):
        copy=self.folder/"SIMULATED_relinked.csv"
        copy.write_bytes(LONG.read_bytes())
        for base in (raw(L),change(L,mode="mean_sd"),L):
            for opts,quantity,source in (({},"电压","header"),({"y_quantity":"测试响应电压"},"测试响应电压","request")):
                q=dict(base,**opts)
                app=Studio(LONG,runs=self.runs)
                plan=self.cli(LONG,q)["plan"]
                axis=plan["data_analysis"]["y"]
                self.assertEqual((axis["quantity"],axis["quantity_source"],axis["unit"]),(quantity,source,"mV"))
                self.assertEqual(prefill(app,q)["y"],axis)
                self.assertEqual(app.preview(app.session_id,q)["y"],axis)
                rev=revise_plan(plan,{"preset":"talk"})["plan"]
                self.assertEqual(rev["data_analysis"],plan["data_analysis"])
                folder=publish(app,q)
                self.assertEqual(resume(app,folder.name)["y"],axis)
                other=Studio(copy,runs=self.runs)
                self.assertEqual(relink(other,self.runs,folder.name)["y"],axis)
                self.assertIsNone(other.current)

    def test_incomplete_draft_and_changed_source(self):
        q=change(L)
        del q["replicates"]["independent"],q["replicates"]["reason"]
        p=self.folder/"SIMULATED_copy.csv"
        p.write_bytes(LONG.read_bytes())
        app=Studio(p,runs=self.runs)
        self.assertEqual(set(draft(app,q)["missing"]),{"replicates.independent","replicates.reason"})
        self.denied(p,q)
        offer=app.offer(app.session_id,L)
        p.write_bytes(p.read_bytes().replace(b"1.00",b"1.01",1))
        with self.assertRaises(ChoiceError):
            app.confirm(offer["token"],offer["plan_id"],"plan")


if __name__=="__main__":
    unittest.main()
