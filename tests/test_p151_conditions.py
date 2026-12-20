"""SIMULATED cross-method checks on declared measurements."""
from pathlib import Path
from copy import deepcopy
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from test_p9_dual import Offline
from test_p11_offline import Q as JOB, tables
from test_p14_partition import write
from test_p14_replicates import W,L,LONG,table,raw,change
from test_p15_inverse import TABLE,H,Q
from studio.workbook_demo import _workbook


class Methods(Offline):
    def test_optical_input_is_not_automatically_transformed(self):
        path=self.folder/"SIMULATED_transform.csv"
        for header in ("T [%]","透射率 [%]","透光率 [1]","Transmittance [1]"):
            write(path,[*H[:3],header,*H[4:]],TABLE)
            q=dict(Q,y=header,fit_reason="模拟方法要求将透射率转换为吸光度，再按吸光度做线性拟合。")
            self.assertEqual(self.denied(path,q)[0]["code"],"OBSERVABLE_CONFLICT")
            q["inverse"]=dict(Q["inverse"],reason="每样一次独立响应，方法不需要扣空白且满足同方差。")
            self.assertEqual(self.denied(path,dict(q,fit_reason="按原始吸光度为纵轴进行线性校准。"))[0]["code"],
                             "OBSERVABLE_CONFLICT")
            self.assertIsNotNone(self.cli(path,dict(q,fit_reason="直接以透射率线性拟合，不转成吸光度。"))["plan"])
            ordinary=dict(x=Q["x"],y=header,data_kind="SIMULATED",standards_only=True,role_column="角色",standard_value="标准")
            self.assertIsNotNone(self.cli(path,ordinary)["plan"])

    def test_reaction_condition_and_rate_role(self):
        p=self.folder/"SIMULATED_rate.csv"
        q=dict(data_kind="SIMULATED",fit="arrhenius",x="温度 [K]",y="速率常数 [s⁻¹]",reaction_order="first",
               transform="ln_k_over_1s_vs_1_over_T",same_reaction=True,temperature_range_k=[295,335],
               fit_reason="同一模拟反应一级速率常数，按原表温度拟合。")
        h=[q["x"],q["y"],"采样频率 [s⁻¹]","催化剂浓度 [mmol/L]"]
        rows=[[t,k,i+1,"1.0" if i%2 else "1"] for i,(t,k) in enumerate(((295,.03),(310,.04),(322,.06),(335,.08)))]
        write(p,h,rows)
        self.assertEqual(self.cli(p,q)["status"],"PLAN_READY")
        self.assertEqual(self.denied(p,dict(q,y=h[2]))[0]["alternatives"],[q["y"]])
        text="同一一级反应。按 300 至 325 K 区间作 Arrhenius 拟合，方法仅在该区间有效。"
        self.assertEqual(self.denied(p,dict(q,fit_reason=text))[0]["code"],"ARRHENIUS_INTERVAL")
        for text in ("在 300 至 325 K 内对原始速率做 Arrhenius 拟合，超出此区间模型无效。",
                     "同一一级反应，在 300 至 325 K 温区内拟合。","同一一级反应。该模型在 300–325 K 以外无效。",
                     "仅对 300 到 325 K 内的原始速率常数进行 Arrhenius 拟合。"):
            self.assertEqual(self.denied(p,dict(q,fit_reason=text))[0]["source_rows"],[2,5])
        ok="同一一级反应。采集记录中 300 至 325 K 为加密采样范围，拟合覆盖全部 295 至 335 K。"
        self.assertEqual(self.cli(p,dict(q,fit_reason=ok))["status"],"PLAN_READY")
        rows[-1][-1]="2"
        write(p,h,rows)
        self.assertEqual(self.denied(p,q)[0]["code"],"KINETIC_CONDITION")

    def test_independent_groups_and_exclusions(self):
        p=self.folder/"SIMULATED_reference.csv"
        h,*rows=table(LONG)
        reason="同一水平内各次独立制备，每份只测一次。"
        h.append("参比液")
        rows=[[*r,"纯水" if r[0]=="01" else "蒸馏水"] for r in rows]
        write(p,h,rows)
        for note in ("不给出 95% 置信区间","不提供置信区间","不计算置信区间","不将 SEM 当作置信区间"):
            d=self.cli(p,change(L,reason=reason+note))["plan"]["data_analysis"]
            self.assertEqual(d["error"]["kind"],"mean_sem")
        self.denied(p,change(L,reason=reason+"需报告 95% 置信区间。"))
        rows[3][-1]="乙醇"
        write(p,h,rows)
        self.assertEqual(self.denied(p,L)[0]["code"],"REPLICATE_MIXED")
        self.assertEqual(self.cli(p,raw(L))["status"],"PLAN_READY")
        axes=["吸光度 520 nm [1]","吸光度 620 nm [1]"]
        write(p,[W["x"],*axes],[[1,2,3],[2,3,5]])
        self.assertEqual(self.denied(p,dict(W,y=axes,y_quantity="吸光度"))[0]["code"],"REPLICATE_WAVELENGTH")

    def test_batch_pair_and_optical_roles(self):
        p=self.folder/"SIMULATED_jobs.xlsx"
        for header,change_batch,code in (("A [1]",False,None),("A [1]",True,"JOB_BATCH"),
                                        ("透光率 [1]",False,"OBSERVABLE_CONFLICT"),
                                        ("已校正 ΔA [1]",False,"OBSERVABLE_CONFLICT")):
            a,b=tables()
            a[0][a[0].index("A [1]")]=header
            for records in (a,b):
                records[0].append("配制批次")
                for r in records[1:]:r.append("H1")
            if change_batch:b[7][-1]="H2"
            blob,areas=_workbook([("读数",a,{0,1,4,5,6},"SIMULATED"),("配方",b,{0,1,7},"SIMULATED")])
            p.write_bytes(blob)
            q=deepcopy(JOB)
            q["cell_range"]=areas["读数"]
            q["job"]["recipe_range"]=areas["配方"]
            q["job"]["reading"]["absorbance"]=header
            q["job"]["reason"]="同批配制。"+q["job"]["reason"]
            z=self.cli(p,q)
            if code:self.assertEqual(z["diagnostics"][0]["code"],code)
            else:self.assertEqual(z["status"],"PLAN_READY",str(z["diagnostics"]))


if __name__=="__main__":
    unittest.main()
