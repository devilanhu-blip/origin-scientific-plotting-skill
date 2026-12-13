"""SIMULATED first-order analysis. Standard library only, no execution backend."""
from contextlib import redirect_stdout
from copy import deepcopy
import csv
from decimal import Decimal as D, localcontext
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"tests")]
from studio import agent_entry,selection
from studio.agent_entry import prepare,revise_plan
from studio.drafts import draft
from studio.review import prefill
from studio.selection import ChoiceError,Studio
from studio.versions import resume,versions
from test_p6a_offline import REGION,VALUES,parts,workbook
from test_p8_versions import publish,read
from test_p8_standards import CSV,REQ

CEL = ROOT/"examples/SIMULATED_arrhenius.csv"
SI = ROOT/"examples/SIMULATED_arrhenius_si.csv"
WHY = "同一反应在该温区符合一级动力学和 Arrhenius 关系"
Q = dict(data_kind="SIMULATED",x="温度 [°C]",y="速率常数 [min⁻¹]",fit="arrhenius",
         fit_reason=WHY,same_reaction=True,reaction_order="first",transform="ln_k_over_1s_vs_1_over_T",
         temperature_range_k=[298.15,338.15])
SIQ = dict(Q,x="温度 [K]",y="速率常数 [s⁻¹]")
ALL = {**{k:v for k,v in Q.items() if k!="temperature_range_k"},"all_temperatures":True}


def independent(path,request):
    """High-precision pairwise differences, independent of planner normal equations."""
    with localcontext() as ctx, path.open(encoding="utf-8-sig",newline="") as f:
        ctx.prec=60
        records=list(csv.reader(f))
        series=[]
        for number,(tt,rt) in enumerate(records[1:],2):
            t=D(tt)+(D("273.15") if path==CEL else 0)
            k=D(rt)/(60 if path==CEL else 1)
            low,high=[D(str(v)) for v in request.get("temperature_range_k",[0,1000])]
            if low<=t<=high:
                series.append((number,tt,rt,t,k,1/t,k.ln()))
        n=len(series)
        xs=[r[-2] for r in series]
        ys=[r[-1] for r in series]
        diffs=[(xs[i]-xs[j],ys[i]-ys[j]) for i in range(n) for j in range(i)]
        slope=sum(x*y for x,y in diffs)/sum(x*x for x,y in diffs)
        intercept=sum(y-slope*x for x,y in zip(xs,ys))/n
        fitted=[intercept+slope*x for x in xs]
        residuals=[y-f for y,f in zip(ys,fitted)]
        score=1-sum(e*e for e in residuals)/sum((y-sum(ys)/n)**2 for y in ys)
        return dict(n=n,slope=float(slope),intercept=float(intercept),r_squared=float(score),
                    Ea=float(-slope*D("8.31446261815324")),A=float(intercept.exp()),
                    fitted=list(map(float,fitted)),residuals=list(map(float,residuals)),
                    series=[[line,tt,rt,*map(float,vs)] for line,tt,rt,*vs in series])


class Arrhenius(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix="SIMULATED_")
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.runs=self.folder/"runs"

    def cli(self,path,q,flags=None):
        api=prepare(path,q,runs=self.runs)
        with redirect_stdout(io.StringIO()) as stream:
            rc=agent_entry.main([str(path),*(flags or ["--request",json.dumps(q)])])
        self.assertEqual(api,json.loads(stream.getvalue()))
        self.assertEqual(rc,2 if api["status"]=="REJECTED" else 0)
        self.assertEqual(api["native_execution"],"NOT_EXECUTED")
        return api

    def blocked(self,path,q):
        result=self.cli(path,q)
        self.assertIsNone(result["plan"],str(q))
        app=Studio(path,runs=self.runs)
        with self.assertRaises(ChoiceError):
            prefill(app,q)
        with self.assertRaises(ChoiceError):
            app.offer(app.session_id,q)
        self.assertIsNone(app.current)
        return result["diagnostics"]

    def test_two_units_and_independent_math(self):
        for options in (Q,ALL):
            results=[]
            for path,request in ((CEL,options),(SI,dict(options,x=SIQ["x"],y=SIQ["y"]))):
                flags=["--x",request["x"],"--y",request["y"],"--data-kind","SIMULATED",
                       "--fit","arrhenius","--fit-reason",WHY,"--same-reaction","--reaction-order","first",
                       "--transform",request["transform"]]
                flags+=["--all-temperatures"] if options is ALL else ["--temperature-range-k","298.15","338.15"]
                plan=self.cli(path,request,flags)["plan"]
                truth=independent(path,request)
                data=plan["data_analysis"]
                fit=data["arrhenius"]
                self.assertEqual(data["model"],"linear")
                self.assertNotIn("calibration",data)
                self.assertIn("fit_line",plan["appearance"])
                self.assertEqual((fit["R"],fit["R_unit"],fit["Ea_unit"],fit["A_unit"]),
                                 (8.31446261815324,"J mol⁻¹ K⁻¹","J mol⁻¹","s⁻¹"))
                self.assertEqual((data["x"]["quantity"],data["x"]["unit"],data["y"]["quantity"],data["y"]["unit"]),
                                 ("1/T","K⁻¹","ln[k/(1 s⁻¹)]","1"))
                self.assertEqual(fit["n"],truth["n"])
                self.assertEqual(fit["included_rows"],[r[0] for r in truth["series"]])
                self.assertEqual(plan["chart_semantics"]["fit_rows"],fit["included_rows"])
                self.assertEqual([e["source_row"] for e in fit["excluded_rows"]],[] if options is ALL else [4,8])
                self.assertTrue(all(e["reason"] for e in fit["excluded_rows"]))
                self.assertEqual(len(data["source_rows"]),8)
                self.assertEqual((data["rows"][0]["temperature_k"],data["rows"][0]["rate_s"]),(298.15,.01))
                for row,expected in zip(data["rows"],truth["series"],strict=True):
                    self.assertEqual([row["source_row"],row["temperature_text"],row["rate_text"]],expected[:3])
                    for key,value in zip(("temperature_k","rate_s","x","y"),expected[3:],strict=True):
                        self.assertAlmostEqual(row[key],value,delta=max(1e-12,1e-12*abs(value)))
                for key in ("slope","intercept","r_squared","Ea","A","fitted","residuals"):
                    left,right=fit[key],truth[key]
                    for actual,expected in (zip(left,right,strict=True) if type(left) is list else [(left,right)]):
                        tol=max(1e-12,abs(expected)*1e-8) if key=="A" else max(1e-9,abs(expected)*1e-9)
                        self.assertAlmostEqual(actual,expected,delta=tol)
                results.append(fit)
            for key in ("slope","intercept","Ea","A","residuals","r_squared"):
                self.assertEqual(results[0][key],results[1][key])

    def test_scope_and_transform_guards(self):
        for key in ("same_reaction","reaction_order","transform","fit_reason","temperature_range_k"):
            q={k:v for k,v in Q.items() if k!=key}
            self.blocked(CEL,q)
            self.assertIn(key,draft(Studio(CEL,runs=self.runs),q)["missing"])
        for change in (dict(same_reaction=1),dict(same_reaction=False),dict(reaction_order="second"),
                       dict(transform="log10"),dict(transform="ln_k_vs_1000/T"),dict(kind="line"),
                       dict(segments=[]),dict(all_temperatures=True),dict(temperature_range_k=[300,300]),
                       dict(temperature_range_k=[310,290]),dict(temperature_range_k=[298.15,299.15]),
                       dict(temperature_range_k=[-2,300]),dict(temperature_range_k=["300",330]),
                       dict(temperature_range_k=[True,313]),dict(weight=True),dict(intercept=0),
                       dict(x_unit="K"),dict(y_unit="s⁻¹"),dict(error_column=Q["y"]),dict(standards_only=True),
                       dict(role_column="角色"),dict(acknowledge_similar_roles=True),dict(all_standards=True),
                       dict(group_by="反应"),dict(x=[Q["x"],Q["y"]]),dict(y=[Q["x"],Q["y"]])):
            with self.subTest(change=change):
                self.blocked(CEL,{**Q,**change})
        for reason in ("采用 1000/T","按 log10(k) 拟合","二级反应","不同反应混合","固定截距",
                       "仅画散点","以最高R²自动选温区","删除异常点","weighted fit","未提供依据"):
            self.blocked(CEL,dict(Q,fit_reason=reason))
        self.assertEqual(prepare(CEL,dict(Q,fit_reason=WHY+"，不用 log10，不加权。"))["status"],"PLAN_READY")

    def test_invalid_even_when_excluded(self):
        p=self.folder/"SIMULATED_invalid.csv"
        raw=CEL.read_text("utf8")
        for bad in ("15,0","15,-0.1","15,","15,nan","15,Infinity","15,0.30 s⁻¹","-273.15,0.30",
                    "-274,0.30","15 K,0.30",",0.30","15,5e-324"):
            p.write_text(raw.replace("15,0.30",bad),"utf8")
            self.blocked(p,Q)
        for header,good,bad in (("反应编号","A","B"),("温度单位","°C","K"),("速率常数单位","min^-1","s⁻¹")):
            lines=raw.splitlines()
            p.write_text("\n".join([lines[0]+","+header]+[v+","+(bad if i==2 else good)
                                                          for i,v in enumerate(lines[1:])]),"utf8")
            self.assertIn("row[4]",self.blocked(p,Q)[0]["location"])

    def test_explicit_contradictions_and_prohibitions(self):
        reject=("用 1000/(T/K) 作横轴","横轴为 10³/(T/K)","取以十为底的对数","以 10 为底",
                "一级反应采用log10(k)","Use base-10 logarithms.","merge repeated measurements",
                "合并相同温度的重复测量","将同温度的各点求平均后拟合","删除异常值","剔除离群值",
                "先合并重复点再拟合","保留 R² 最大的温区","按Ｒ２最高选择温区")
        for reason in reject:
            with self.subTest(reason=reason):
                q=dict(Q,fit_reason=reason)
                self.assertEqual(self.blocked(CEL,q)[0]["code"],"ARRHENIUS_REASON")
                with self.assertRaises(ChoiceError):
                    draft(Studio(CEL,runs=self.runs),q)
        for reason in ("同一反应拒绝加权，保持自由截距","采用 1/T，禁止 1000/(T/K) 与 log10(k)",
                       "不合并重复点，拒绝删除异常值","Do not use base-10 logarithms. Use natural log(k).",
                       "同一一级反应，不对相同温度各点取平均","不按 R² 最高选择温区"):
            with self.subTest(reason=reason):
                self.assertEqual(self.cli(CEL,dict(Q,fit_reason=reason))["status"],"PLAN_READY")

    def test_all_source_declarations(self):
        lines=SI.read_text("utf8").splitlines()
        p=self.folder/"SIMULATED_metadata.csv"
        for name,good,bad in (("反应标识","A","B"),("反应代码","A","B"),("reaction_id","x",""),
                              ("反应级数","一级","二级"),("reaction_order","first","second"),
                              ("动力学级数","1","0"),("kinetic order","first-order","-1"),
                              ("速率常数量纲","s⁻¹","min⁻¹"),("rate_constant_units","s^-1","min^-1"),
                              ("temperature_units","K","℃"),("k 单位","1/s","1/min")):
            with self.subTest(field=name):
                header=lines[0]+","+name
                control=[v+","+good for v in lines[1:]]
                p.write_text("\n".join([header,*control]),"utf8")
                self.assertEqual(self.cli(p,SIQ)["status"],"PLAN_READY")
                control[2]=lines[3]+","+bad
                p.write_text("\n".join([header,*control]),"utf8")
                diagnostic=self.blocked(p,SIQ)[0]
                self.assertEqual(diagnostic["code"],"INCONSISTENT_SOURCE")
                self.assertIn("row[4].column[3]",diagnostic["location"])
                with self.assertRaises(ChoiceError):
                    draft(Studio(p,runs=self.runs),SIQ)
        p.write_text("\n".join([lines[0]+",反应级数",*[v+",二级" for v in lines[1:]]]),"utf8")
        self.blocked(p,SIQ)

    def test_degenerate_and_extreme(self):
        p=self.folder/"SIMULATED_limit.csv"
        for rows in ("25,0.6\n25,0.7\n25,0.9\n","25,0.6\n25.1,1.2\n25.2,2.4\n",
                     "25,2.4\n25.1,1.2\n25.2,0.6\n"):
            p.write_text("温度 [°C],速率常数 [min⁻¹]\n"+rows,"utf8")
            self.blocked(p,ALL)
        p.write_text("温度 [°C],速率常数 [min⁻¹]\n25,0.6\n35,0.6\n45,0.6\n","utf8")
        result=self.cli(p,ALL)
        self.assertEqual(result["status"],"OFFLINE_ONLY")
        fit=result["plan"]["data_analysis"]["arrhenius"]
        self.assertIsNone(fit["r_squared"])
        self.assertTrue(fit["r_squared_reason"])
        app=Studio(p,runs=self.runs,allow_native=True)
        o=app.offer(app.session_id,ALL)
        with self.assertRaises(ChoiceError):
            app.confirm(o["token"],o["plan_id"],"native")

    def test_fit_range_not_acquisition_range(self):
        for text in ("模拟方案规定在 298.15 至 338.15 K 采用 Arrhenius 模型。",
                     "同一反应仅在298.15 K–338.15 K内符合一级动力学",
                     "拟合温区为 298.15—338.15 K","拟合范围：[298.15,338.15] K",
                     "The fitting range is 298.15 to 338.15 K."):
            with self.subTest(reason=text):
                for q in (ALL,dict(Q,temperature_range_k=[288.15,308.15]),
                          dict(Q,temperature_range_k=[308.15,348.15])):
                    bad=dict(q,fit_reason=text)
                    self.assertEqual(self.blocked(CEL,bad)[0]["code"],"ARRHENIUS_INTERVAL")
                    with self.assertRaises(ChoiceError):
                        draft(Studio(CEL,runs=self.runs),bad)
                for limits in ([298.15,338.15],[308.15,328.15]):
                    self.assertEqual(self.cli(CEL,dict(Q,fit_reason=text,temperature_range_k=limits))["status"],
                                     "PLAN_READY")
        for text in ("原表的采集温度范围为 298.15–338.15 K，按同反应一级模型分析",
                     "仪器仅在 298.15 至 338.15 K 记录温度，对所有有效数据分析",
                     "模拟规程规定在 298.15 至 338.15 K 采集第一批数据，全部数据按一级反应处理",
                     "拟合不限于 298.15 至 338.15 K，按实验方法使用全部温度"):
            self.assertEqual(self.cli(CEL,dict(ALL,fit_reason=text))["status"],"PLAN_READY")

    def test_delivery_and_revalidation(self):
        app=Studio(CEL,runs=self.runs,allow_native=True)
        q=dict(Q,preset="mono",page="16:9",formats=["pdf"])
        seed=prefill(app,q)
        preview=app.preview(app.session_id,q)
        self.assertEqual(seed["temperature"],preview["temperature"])
        self.assertEqual(seed["arrhenius"],preview["arrhenius"])
        self.assertEqual([r["source_row"] for r in preview["source_rows"] if not r["included"]],[4,8])
        folder=publish(app,q)
        plan=read(folder/"plan.json")
        with (folder/"rows.csv").open(encoding="utf-8-sig",newline="") as f:
            records=list(csv.reader(f))
        self.assertEqual(records[0],["source_row","x","y","temperature","rate","temperature_k","rate_s"])
        self.assertEqual(records[1][3:],["25","0.60","298.15","0.01"])
        self.assertEqual(resume(app,folder.name)["plan_id"],plan["plan_id"])
        self.assertEqual(versions(app)[0]["run_id"],folder.name)
        updated=revise_plan(plan,dict(style_overrides={"fit_line":{"color":"#AA2045"}}))["plan"]
        self.assertEqual(updated["data_analysis"],plan["data_analysis"])
        for option in (dict(transform="log10"),dict(temperature_range_k=[295,316])):
            self.assertEqual(revise_plan(plan,option)["status"],"REJECTED")
        offer=app.offer(app.session_id,Q)
        target=app.confirm(offer["token"],offer["plan_id"],"native")
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(target)["plan_id"],offer["plan_id"])
            (target/"rows.csv").write_text("SIMULATED tampering","utf8")
            with self.assertRaises(ChoiceError):
                selection.revalidate(target)

    def test_model_applicability(self):
        for note in ("同一反应的一级动力学模型仅适用于 298.15–338.15 K",
                     "Arrhenius 模型只适用 298.15 K 到 338.15 K",
                     "一级反应只适用于 [298.15,338.15] K",
                     "该模型适用温度范围为 298.15–338.15 K",
                     "方法限定 298.15–338.15 K","有效温区为 298.15–338.15 K",
                     "一级反应只允许在 298.15–338.15 K 拟合",
                     "拟合限制在 298.15–338.15 K",
                     "The model is only valid from 298.15 K to 338.15 K.",
                     "The model is only valid between 298.15 and 338.15 K.",
                     "一级动力学仅在 298.15–338.15 K 范围适用"):
            with self.subTest(reason=note):
                for q in (ALL,dict(Q,temperature_range_k=[298.15,348.15]),
                          dict(Q,temperature_range_k=[288.15,338.15])):
                    self.assertEqual(self.blocked(SI,dict(q,x=SIQ["x"],y=SIQ["y"],
                                                         fit_reason=note))[0]["code"],"ARRHENIUS_INTERVAL")
                for limits in ([298.15,338.15],[308.15,328.15]):
                    request=dict(SIQ,fit_reason=note,temperature_range_k=limits)
                    self.assertEqual(self.cli(SI,request)["status"],"PLAN_READY")
        for note in ("原采集仪器只适用于 298.15–338.15 K，本组按完整一级模型分析",
                     "该设备仅适用于 298.15–338.15 K，按模拟方法分析全表",
                     "仪器适用温度范围为 298.15–338.15 K，另以同一反应模型分析全部观测",
                     "记录说明，只允许在 298.15–338.15 K 采集对照，其余测量按一级反应核对",
                     "The model is not only valid between 298.15 and 338.15 K.",
                     "模型并非仅适用于 298.15–338.15 K，依据一级模型使用全表"):
            self.assertEqual(self.cli(CEL,dict(ALL,fit_reason=note))["status"],"PLAN_READY")

    def test_calibration_isolation_and_renamed_examples(self):
        for p,q in ((CEL,Q),(SI,SIQ)):
            copy=self.folder/"renamed.csv"
            copy.write_bytes(p.read_bytes())
            for kind in ("PROCESSED","MEASURED"):
                self.assertEqual(prepare(copy,dict(q,data_kind=kind))["status"],"REJECTED")
        cal={k:v for k,v in REQ.items() if k!="standards_only"}
        cal.update(fit="calibration",fit_reason="模拟测量以标准浓度校准")
        data=self.cli(CSV,cal)["plan"]["data_analysis"]
        self.assertIn("calibration",data)
        self.assertNotIn("arrhenius",data)
        for key in ("same_reaction","reaction_order","temperature_range_k","transform"):
            self.blocked(CSV,dict(cal,**{key:Q[key]}))

    def test_two_report_history_guards(self):
        # Synthetic files exercise publication integrity only. No renderer runs.
        app=Studio(CEL,runs=self.runs,allow_native=True)
        target=publish(app,Q,native=True)
        marker=read(target/"published.json")
        evidence=read(target/"evidence.json")
        self.assertEqual(resume(app,target.name)["plan_id"],marker["plan_id"])
        for name in ("arrhenius.json","arrhenius.txt","project.opju"):
            path=target/name
            key="delivery/project.opju" if name=="project.opju" else name
            self.assertEqual(marker["sha256"][key],evidence["generated_sha256"][name])
            raw=path.read_bytes()
            path.write_bytes(raw+"模拟更改".encode("utf8"))
            self.assertEqual(versions(app),[])
            with self.assertRaises(ChoiceError):
                resume(app,target.name)
            self.assertIsNone(app.proposal)
            self.assertIsNone(app.current)
            path.write_bytes(raw)
        self.assertEqual(resume(app,target.name)["plan_id"],marker["plan_id"])
        # Recreate an older, internally consistent JSON-only fixture separately.
        old=publish(app,Q,native=True)
        (old/"arrhenius.txt").rename(old/"SIMULATED_removed.txt")
        receipt=read(old/"evidence.json")
        for key in ("sha256","generated_sha256"):
            del receipt[key]["arrhenius.txt"]
        (old/"evidence.json").write_text(json.dumps(receipt),"utf8")
        earlier=read(old/"published.json")
        del earlier["sha256"]["arrhenius.txt"]
        earlier["sha256"]["evidence.json"]=selection.file_hash(old/"evidence.json")
        (old/"published.json").write_text(json.dumps(earlier),"utf8")
        with self.assertRaises(ChoiceError):
            resume(app,old.name)
        self.assertEqual([v["run_id"] for v in versions(app)],[target.name])

    def test_sheet_and_aliases(self):
        p=self.folder/"SIMULATED_kinetics.xlsx"
        rows=deepcopy(VALUES)
        for row,tt,rt in zip(rows,["25","45","15","35","55","35"],["0.60","1.74","0.30","1.02","2.94","1.08"]):
            row[1],row[3]=tt,rt
        with patch("test_p6a_offline.VALUES",rows):
            entries=parts()
        key="xl/sharedStrings.xml"
        entries[key]=entries[key].replace("位移 [mm]","温度 [℃]").replace("力</t></r><r><t> [N]","速率常数</t></r><r><t> [min^-1]")
        p.write_bytes(workbook(entries))
        q=dict(Q,x="温度 [℃]",y="速率常数 [min^-1]",x_unit="°C",y_unit="min⁻¹",**REGION)
        result=self.cli(p,q)
        self.assertEqual(result["status"],"PLAN_READY",result["diagnostics"])
        data=result["plan"]["data_analysis"]
        self.assertEqual(data["temperature"]["header_cell"],"D4")
        self.assertEqual(data["rate"]["header_cell"],"F4")
        self.assertEqual(data["source_rows"][2]["cell_refs"][1],"D7")
        self.assertEqual([r["source_row"] for r in data["rows"]],[5,6,8,9,10])
        self.assertEqual(revise_plan(result["plan"],dict(preset="talk"))["plan"]["data_analysis"],data)


if __name__=="__main__":
    unittest.main()
