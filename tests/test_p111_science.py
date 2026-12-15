"""SIMULATED-only interface and scientific guards. No rendering or environment probes."""
import csv
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT / "tests")]
from studio.agent_entry import prepare,revise_plan
from studio.drafts import draft
from studio.review import prefill
from studio.scientific_checks import check_selection
from studio.selection import Studio,ChoiceError
from studio.source import inspect_csv
from studio.xlsx_loader import inspect_xlsx
from test_p11_offline import Q as JOB,RAW,book,tables,choice

BASIC=dict(x="时间 [s]",y="响应 [mV]",data_kind="SIMULATED")
LINE=dict(kind="linesymbol",connect=True,connect_reason="按每组内的采集顺序逐点连接")


class Conditions(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"SIMULATED_case.csv"
        self.runs=self.root/"runs"

    def table(self,headers,rows):
        with self.path.open("w",encoding="utf8",newline="") as f:
            csv.writer(f).writerows([headers,*rows])

    def reject(self,q,code,path=None):
        path=path or self.path
        r=prepare(path,q,runs=self.runs)
        self.assertIsNone(r["plan"],str(q))
        self.assertIn(code,[d["code"] for d in r["diagnostics"]])
        app=Studio(path,runs=self.runs)
        with self.assertRaises(ChoiceError):
            prefill(app,q)
        for fn in (app.offer,app.preview):
            with self.assertRaises(ChoiceError):
                fn(app.session_id,choice(q))
            self.assertIsNone(app.current)
        with self.assertRaises(ChoiceError):
            draft(Studio(path,runs=self.runs),q)
        self.assertFalse(self.runs.exists())
        return next(d for d in r["diagnostics"] if d["code"]==code)

    def ready(self,q,path=None):
        r=prepare(path or self.path,q,runs=self.runs)
        self.assertEqual(r["status"],"PLAN_READY",r["diagnostics"])
        return r["plan"]

    def test_standard_roles_and_selected_rows(self):
        q=dict(BASIC,fit="calibration",fit_reason="同一批标准在 540 nm 下按响应直线回归",
               role_column="样品类型",standard_value="STD")
        headers=[q["x"],q["y"],"样品类型","检测波长 [nm]","备注"]
        rows=[[0,0,"STD",540,"多行\n原文"],[1,2,"QC",600,""],[2,5,"STD",540,""],
              [4,9,"STD",540,""],[3,8,"unknown",600,""]]
        self.table(headers,rows)
        self.assertEqual(self.ready(q)["data_analysis"]["calibration"]["standard_rows"],[2,5,6])
        self.reject(dict(q,standard_value="unknown"),"STANDARD_ROLE_CONFLICT")
        whole={k:v for k,v in q.items() if k not in ("role_column","standard_value")}
        conflict=self.reject(dict(whole,all_standards=True),"STANDARD_ROLE_CONFLICT")
        self.assertEqual(conflict["source_rows"],[4,7])
        rows[3][3]=610
        self.table(headers,rows)
        issue=self.reject(q,"CONDITION_MISMATCH")
        self.assertEqual(issue["source_rows"],[6])
        self.assertEqual(issue["cells"],["row[6].column[4]"])
        self.assertEqual(issue["observed"],"610")
        self.assertIn("540",issue["expected"])
        self.assertTrue(issue["recovery"])
        self.ready(BASIC)

    def test_temperature_conversion_scale_and_ph(self):
        q=dict(data_kind="SIMULATED",fit="arrhenius",x="温度 [K]",y="速率常数 [s⁻¹]",
               same_reaction=True,reaction_order="first",transform="ln_k_over_1s_vs_1_over_T",
               all_temperatures=True,fit_reason="同一一级反应，仅在 25–45 ℃ 有效，恒定 pH 7.0")
        h=[q["x"],q["y"],"反应体系","pH"]
        r=[[298.15,.1,"Q",7],[305,.2,"Q",7],[318.15,.3,"Q",7]]
        self.table(h,r)
        self.ready(q)
        r[-1][0]=318.16
        self.table(h,r)
        self.assertEqual(self.reject(q,"ARRHENIUS_INTERVAL")["source_rows"],[4])
        r[-1][0]=318.15
        r[-1][3]=6.5
        self.table(h,r)
        self.reject(q,"CONDITION_MISMATCH")
        r[-1][3]=7
        r[-1][2]="P"
        self.table(h,r)
        self.reject(q,"REACTION_CONFLICT")
        r[-1][2]="Q"
        for rate in ("1000k","10³ × k","k × 1000","k/1000","10^-3 k"):
            h[1]=rate+" [s⁻¹]"
            self.table(h,r)
            self.reject(dict(q,y=h[1]),"RATE_SCALE")

    def test_alternate_role_headers(self):
        whole=dict(BASIC,fit="calibration",fit_reason="同一组标样按实验方案线性拟合",all_standards=True)
        rows=[[0,1,"标准"],[1,3,"未知样"],[1,2,"标准"],[3,7,"质控"],[2,4,"标准"]]
        for title in ("类型","身份角色","标准/质控/未知","样品属性","标样类别","测定类别"):
            self.table([whole["x"],whole["y"],title],rows)
            issue=self.reject(whole,"STANDARD_ROLE_CONFLICT")
            self.assertEqual(issue["source_rows"],[3,5])
            partial={k:v for k,v in whole.items() if k!="all_standards"}
            self.ready(dict(partial,role_column=title,standard_value="标准"))
        for title in ("备注","样品编号","批号"):
            self.table([whole["x"],whole["y"],title],rows)
            self.ready(whole)

    def test_error_meaning_and_denials(self):
        q=dict(data_kind="SIMULATED",x="阻抗实部 [Ω]",y="负虚部 [Ω]",
               error_column="Y轴半宽 [Ω]",error_source="仪器单独报告的逐行误差",
               error_definition="逐行 Y 方向对称绝对半宽，不是满量程百分比，也不是上端点")
        self.table([q["x"],q["y"],q["error_column"]],[[8,2,.3],[7,3,0]])
        data=self.ready(q)["data_analysis"]
        self.assertEqual([data["rows"][0][k] for k in ("h","lower","upper")],[.3,1.7,2.3])
        self.ready(dict(q,error_definition="Y 对称绝对半宽，不是 X 方向误差或上端点"))
        self.ready(dict(q,error_definition="给定的 Y 对称绝对半宽，未使用上端点。"))
        for where in ("上端点","X 方向误差","百分之三","upper endpoint","horizontal uncertainty X axis"):
            self.reject(dict(q,error_source=where),"ERROR_INTERPRETATION")
        for col in ("X轴半宽 [Ω]","横向误差 [Ω]","电压上端点 [Ω]","下端点 [Ω]","上端坐标 [Ω]"):
            self.table([q["x"],q["y"],col],[[8,2,.3],[7,3,0]])
            self.reject(dict(q,error_column=col),"ERROR_INTERPRETATION")

    def test_identity_permutation_and_aliases(self):
        names=["电极 A 电压 [mV]","电极 B 电压 [mV]"]
        widths=[dict(header="电极 "+label+" 半宽 [mV]",definition="逐行对称绝对半宽",
                     source="来自对应仪器") for label in ("A","B")]
        q=dict(BASIC,y=names,labels=["A","B"],y_quantity="电压",error_columns=widths)
        self.table([q["x"],*names,*[w["header"] for w in widths]],[[0,1,4,.02,.4],[1,2,3,0,0]])
        self.assertEqual(self.ready(q)["data_analysis"]["rows"][0]["hs"],[.02,.4])
        self.ready(dict(q,labels=["活化前","活化后"]))
        for field in ("y","labels","error_columns"):
            incorrect=dict(q,**{field:q[field][::-1]})
            self.reject(incorrect,"SAMPLE_LABEL" if field=="labels" else "SAMPLE_WIDTH")
        rev={k:(v[::-1] if isinstance(v,list) else v) for k,v in q.items()}
        self.assertEqual(self.ready(rev)["data_analysis"]["rows"][0]["hs"],[.4,.02])
        self.table(["x1 [s]","x2 [s]","y1 [V]","y2 [V]"],[[0,4,5,6],[1,2,3,4]])
        self.ready(dict(BASIC,x=["x1 [s]","x2 [s]"],y=["y1 [V]","y2 [V]"],labels=["早","晚"],
                        x_quantity="时间",y_quantity="电压"))

    def test_identity_conditions_for_job(self):
        p=self.root/"SIMULATED_pair.xlsx"
        a,b=tables()
        p.write_bytes(book(a,b))
        q=deepcopy(JOB)
        q["job"]["reason"]="同一波长 510 nm、溶剂空白参比，各组用纯端点基线。"
        self.ready(q,p)
        q["job"]["reason"]="方法仅适用 630 nm、溶剂空白参比，各组用纯端点基线。"
        self.assertIn("读数!F5",self.reject(q,"CONDITION_MISMATCH",p)["cells"])
        q["job"]["reason"]="同一波长 510 nm、试剂空白参比，各组用纯端点基线。"
        self.reject(q,"CONDITION_MISMATCH",p)
        self.ready(RAW,p)
        for metal in ("Cu","Cu²⁺","铜离子","Fe(II)","Fe²⁺","Fe2+","亚铁","二价铁"):
            q=deepcopy(RAW)
            q["job"]["recipe"]["metal_volume"]=b[0][2]=metal+"体积 [mL]"
            p.write_bytes(book(a,b))
            e=self.reject(q,"JOB_SPECIES",p)
            self.assertEqual(e["location"],"配方!E4")

    def test_oxidation_state_and_formula(self):
        path=self.root/"SIMULATED_fe.xlsx"
        path.write_bytes(book(*tables()))
        for name in ("Fe(II)","Fe²⁺","Fe2+","Fe +2","亚铁","二价铁","铁(II)","ferrous iron"):
            q=deepcopy(JOB)
            q["job"]["reason"]=f"模拟方法采用 {name} 与钛铁试剂，两组采用纯端点线性校正。"
            self.reject(q,"JOB_SPECIES",path)
        for name in ("Fe(III)","Fe³⁺","Fe3+","Fe2(SO4)3","三价铁"):
            q=deepcopy(JOB)
            q["job"]["reason"]=f"模拟方法采用 {name} 与钛铁试剂，不采用 Fe²⁺，也不使用 EDTA。"
            self.ready(q,path)

    def test_interleaving_vs_stage_and_cycles(self):
        q=dict(BASIC,**LINE)
        grouped=dict(q,group_by="组",group_values=["B","A"],labels=["B","A"])
        h=[q["x"],q["y"],"组","圈号"]
        r=[[0,1,"A",1],[1,2,"B",1],[1,3,"A",1],[0,4,"B",1],[1,5,"A",1],[1,6,"B",1]]
        self.table(h,r)
        self.reject(q,"INTERLEAVED_SAMPLES")
        self.ready(grouped)
        self.ready(BASIC)
        self.table(h[:2]+["编号","圈号"],r)
        self.ready(q)
        r[-1][3]=2
        self.table(h,r)
        self.reject(grouped,"CYCLE_BREAK")
        self.ready(dict(BASIC,group_by="组",group_values=["B","A"],labels=["B","A"]))
        r=[[0,1,"上行",1],[1,2,"上行",1],[1,3,"下行",2],[0,4,"下行",2]]
        self.table(h[:2]+["阶段","圈号"],r)
        self.ready(dict(q,segments=[dict(label="上行",start=2,end=3),dict(label="下行",start=4,end=5)]))

    def test_neutral_stock_mapping_must_be_explicit(self):
        p=self.root/"SIMULATED_stock.xlsx"
        a,b=tables()
        fields=("metal_volume","ligand_volume","metal_concentration","ligand_concentration")
        headers=("储液P体积 [mL]","储液Q体积 [mL]","储液P浓度 [mM]","储液Q浓度 [mM]")
        b[0][2:6]=headers
        p.write_bytes(book(a,b))
        for mode in (JOB,RAW):
            for direction in ("ligand","metal"):
                q=deepcopy(mode)
                job=q["job"]
                job["fraction"]=direction
                job["recipe"].update(dict(zip(fields,headers)))
                pending=prepare(p,q)
                self.assertEqual(pending["status"],"NEEDS_CONFIRMATION")
                self.assertIn("job.species_basis",draft(Studio(p,runs=self.runs),q)["missing"])
                for bad in ("已确认","P 为钛铁试剂，Q 为 Fe³⁺","P=Cu²⁺，Q=EDTA"):
                    job["species_basis"]=bad
                    self.assertIsNone(prepare(p,q)["plan"])
                job["species_basis"]="P 为 Fe³⁺，Q 为钛铁试剂。不使用 Cu，也不使用 EDTA。"
                plan=self.ready(q,p)
                seed=prefill(Studio(p,runs=self.runs),q)
                self.assertEqual(seed["job"]["species_basis"],job["species_basis"])
                self.assertEqual(revise_plan(plan,dict(preset="mono"))["plan"]["data_analysis"],plan["data_analysis"])
        b[0][3]="配体 EDTA 体积 [mL]"
        q["job"]["recipe"]["ligand_volume"]=b[0][3]
        p.write_bytes(book(a,b))
        self.reject(q,"JOB_SPECIES",p)

    def test_named_reference_and_real_cell(self):
        a,b=tables()
        p=self.root/"SIMULATED_reference.xlsx"
        q=deepcopy(JOB)
        a[0][4:]=["参比液","批次号"]
        for r in a[1:]:
            r[4:]=["空白液Z","A56"]
        a[5][4]="纯水"
        q["job"]["reading"]["reference"]="批次号"
        q["job"]["reason"]="固定在 510 nm，以空白液Z 参比，不适用 640 nm，分别按纯端点校正。"
        p.write_bytes(book(a,b))
        d=self.reject(q,"CONDITION_MISMATCH",p)
        self.assertEqual(d["cells"],["读数!G9"])
        self.assertEqual(d["expected"],"空白液Z")
        self.assertEqual(d["observed"],"纯水")

    def test_same_unit_different_quantities(self):
        q=dict(BASIC,y=["甲质量分数 [%]","乙质量分数 [%]"],labels=["参照","调制"],y_quantity="质量分数")
        self.table([q["x"],*q["y"],"透射率 [%]"],[[0,.2,.3,40],[1,.4,.5,50]])
        self.ready(q)
        wrong=dict(q,y=[q["y"][0],"透射率 [%]"])
        self.assertEqual(check_selection(inspect_csv(self.path),wrong)[0]["code"],"QUANTITY_CONFLICT")
        self.reject(wrong,"QUANTITY_CONFLICT")


if __name__=="__main__":
    unittest.main()
