"""SIMULATED inverse calibration. No worker, host probes or other data."""
import csv
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio import selection
from studio.agent_entry import prepare,revise_plan
from studio.drafts import draft,suggestions
from studio.history import inspect_run,relink
from studio.review import prefill
from studio.selection import Studio,ChoiceError
from studio.versions import resume
from studio.workbook_demo import _workbook
from test_p8_versions import publish,read
from test_p9_dual import Offline
from test_p14_partition import write

P=ROOT/"examples/SIMULATED_inverse.csv"
Q=read(P.with_suffix(".json"))
BASE={k:v for k,v in Q.items() if k!="inverse"}
with P.open("r",encoding="utf-8-sig",newline="") as f:
    H,*TABLE=csv.reader(f)


def request(**edits):
    return dict(BASE,inverse={**Q["inverse"],**edits})


def negative():
    # y = 8 - 2x with residuals 0.1,-0.2,0.1. Equalities at both ends
    # and the nearest representable sample outside each requested limit.
    h=["角色","样号","浓度 [mg/L]","信号 [mV]"]
    rows=[["标准","S3","3","2.1"],["U","01","","7"],["标准","S0","0","8.1"],
          ["U","1","","3"],["标准","S1","1.5","4.8"],["U","3","","2.9999999999999996"],
          ["U","4","","7.000000000000001"]]
    spec=dict(id_column="样号",unknown_value="U",blank="already_corrected",dilution=2.5,
              min_abs_slope=2,independent=True,homoscedastic=True,x_range=[0.5,2.5],
              reason="独立同方差，已经在上游统一扣空白，不再扣空白。方法规定单次测量。")
    return h,rows,dict(BASE,y=h[-1],inverse=spec)


class Inverse(Offline):
    def test_mixed_table_guidance_is_not_a_coordinate_or_method(self):
        path=self.folder/"SIMULATED_wavelength.csv"
        write(path,[*H,"测量波长 [nm]"],[[*r,520] for r in TABLE])
        for p in (P,path):
            app=Studio(p,runs=self.runs)
            initial=suggestions(app.source)
            self.assertEqual(initial["decisions"][0]["field"],"fit")
            self.assertEqual(initial["evidence"][0]["source_rows"],[2,3])
            self.assertEqual(initial["evidence"][0]["kind"],"calibration_scope")
            self.assertIn("反算未知样",initial["evidence"][0]["reason"])
            open_draft=draft(app,{})
            self.assertFalse(set(open_draft["choice"]) & {"x","y","fit","role_column","inverse","standards_only"})
            for consultation in (initial,open_draft["suggestions"]):
                self.assertFalse(any(consultation[k] for k in ("choice","x","y","groups")))
            for req in (Q,BASE,dict(data_kind="SIMULATED",standards_only=True,role_column="角色",
                                     standard_value="标准",x=Q["x"],y=Q["y"])):
                seed=draft(app,req)
                self.assertEqual(seed["choice"],req)
                self.assertFalse(seed["missing"])
                self.assertFalse(any(seed["suggestions"][k] for k in ("choice","x","y","groups","decisions")))
                self.assertIsNone(seed["plan_id"])
                self.assertNotIn("token",seed)
                self.assertIsNone(app.current)
        self.assertFalse(self.runs.exists())

    def test_spectrum_and_neutral_tables_retain_ordinary_suggestions(self):
        p=self.folder/"SIMULATED_ordinary.csv"
        h=["波长 [nm]","吸光度 [1]"]
        write(p,h,[[510,.21],[520,.28]])
        self.assertEqual(suggestions(Studio(p,runs=self.runs).source)["choice"],dict(x=h[0],y=h[1]))
        for names,rows in ((H[1:], [r[1:] for r in TABLE]),
                           (H,[r for r in TABLE if r[0]=="标准"]),
                           ([H[0],"记录号",*H[2:]],TABLE)):
            write(p,names,rows)
            self.assertNotIn("calibration_scope",[x["kind"] for x in suggestions(Studio(p,runs=self.runs).source)["evidence"]])

    def test_explicit_voltage_and_current_response_mixtures(self):
        p=self.folder/"SIMULATED_signal.xlsx"
        for role,identity,response,x,standard,unknown in (
                ("类别","试样编号","响应电压 [mV]","浓度 [mg/L]","标液","待测"),
                ("Sample role","Sample ID","Current response [mA]","Mass concentration [mg/L]",
                 "Standard solution","Unknown sample")):
            table=[[response,identity,x,role,"温度 [K]"],
                   ["0.8","Std0","0",standard,"298"],["0.5","01","",unknown,"298.0"],
                   ["0.2","Std1","1",standard,"298"]]
            blob,areas=_workbook([("降响应",table,{1,3},"SIMULATED")])
            p.write_bytes(blob)
            app=Studio(p,runs=self.runs)
            app.select_range(app.session_id,"降响应",areas["降响应"])
            s=suggestions(app.source)
            self.assertFalse(any(s[k] for k in ("x","y","groups","choice")))
            self.assertEqual(s["evidence"][0]["cell_refs"],["F5","F6"])
            self.assertEqual(s["decisions"][0]["field"],"fit")
            self.assertFalse(app.current)

    def test_variable_wavelength_ranking_requires_bounded_evidence(self):
        p=self.folder/"SIMULATED_fixed_concentration.csv"
        h=["角色","样号","吸光度 [1]","浓度 [mg/L]","波长 [nm]"]
        rows=[["试样","A",i/100,c,505+i*10] for i,c in enumerate(("1.25","1.250","1.25","1.25"))]
        write(p,h,rows)
        app=Studio(p,runs=self.runs)
        seed=draft(app,{})
        s=seed["suggestions"]
        self.assertEqual([col["header"] for col in s["x"]][:2],[h[4],h[3]])
        self.assertFalse(s["choice"])
        self.assertNotIn("x",seed["choice"])
        self.assertIsNone(app.current)
        q=dict(x=h[3],y=h[2],data_kind="SIMULATED")
        self.assertEqual(draft(app,q)["choice"],q)
        rows[-1][3]="1.26"
        write(p,h,rows)
        self.assertEqual(suggestions(Studio(p,runs=self.runs).source)["x"][0]["header"],h[3])
        rows[-1][3]="1.25"
        rows[1][-1]=rows[2][-1]=rows[0][-1]
        write(p,h,rows)
        self.assertEqual(suggestions(Studio(p,runs=self.runs).source)["x"][0]["header"],h[3])

    def test_mixed_sheet_hint_and_explicit_request_use_real_rows(self):
        book=self.folder/"SIMULATED_hint.xlsx"
        blob,areas=_workbook([("分析",[H,*TABLE],{0,1,5},"SIMULATED")])
        book.write_bytes(blob)
        app=Studio(book,runs=self.runs)
        app.select_range(app.session_id,"分析",areas["分析"])
        info=suggestions(app.source)
        self.assertEqual(info["evidence"][0]["cell_refs"],["C5","C6"])
        self.assertFalse(info["choice"])
        chosen=draft(app,Q)
        self.assertFalse(chosen["missing"])
        self.assertFalse(chosen["suggestions"]["x"])
        self.assertIsNone(app.current)

    def test_observations_and_independent_oracle(self):
        flags=["--data-kind","SIMULATED","--fit","calibration","--fit-reason",Q["fit_reason"],
               "--x",Q["x"],"--y",Q["y"],"--role-column","角色","--standard-value","标准",
               "--inverse",json.dumps(Q["inverse"])]
        plan=self.cli(P,Q,flags)["plan"]
        d=plan["data_analysis"]
        c=d["calibration"]
        v=d["inverse"]
        self.assertEqual((c["intercept"],c["slope"],c["n"]),(.015,.1,5))
        self.assertEqual([r["source_row"] for r in d["rows"]],[2,4,6,9,11])
        self.assertEqual([r["cells"] for r in d["source_rows"]],TABLE)
        self.assertTrue(all(r["exclusion_reason"] for r in d["source_rows"] if not r["included"]))
        self.assertEqual([r["y_text"] for r in d["rows"]],["0.016","0.113","0.217","0.313","0.416"])
        self.assertEqual((v["blank_row"],v["blank_y"],v["x_unit"],v["slope_unit"]),(5,.005,"mg/L","L/mg"))
        self.assertEqual((v["x_mean"],v["sxx"],v["df"],v["rss"]),(2,10,3,.000014))
        self.assertEqual((v["qc"][0]["x_measured"],v["qc"][0]["abs_error"]),(2.01,.01))
        u=v["unknowns"]
        self.assertEqual([r["status"] for r in u],["in_range","in_range","above_range","below_range"])
        for r,x,D in zip(u[:2],(1.5,2.5),(1,3),strict=True):
            self.assertEqual([r["x_measured"],r["x_original"]],[x,x*D])
            ux=math.sqrt((14e-6/3)/.01*(1.2+(x-2)**2/10))
            self.assertAlmostEqual(r["u_measured"],ux,14)
            self.assertAlmostEqual(r["u_original"],D*ux,14)
        for r in u[2:]:
            self.assertTrue(all(r[k] is None for k in ("x_measured","x_original","u_measured","u_original")))
        self.assertEqual(self.cli(P,BASE)["plan"]["data_analysis"]["calibration"],c)

    def test_negative_endpoints_and_workbook(self):
        h,rows,q=negative()
        source=self.folder/"SIMULATED_negative.csv"
        write(source,h,rows)
        book=self.folder/"SIMULATED_negative.xlsx"
        blob,areas=_workbook([("负斜率",[h,*rows],{0,1},"SIMULATED")])
        book.write_bytes(blob)
        for p,choice in ((source,q),(book,dict(q,sheet="负斜率",cell_range=areas["负斜率"]))):
            d=self.cli(p,choice)["plan"]["data_analysis"]
            self.assertEqual(d["calibration"]["slope"],-2)
            v=d["inverse"]
            self.assertEqual(v["y_range"],[3,7])
            self.assertEqual([r["id"] for r in v["unknowns"]],["01","1","3","4"])
            self.assertEqual([r["status"] for r in v["unknowns"]],
                             ["in_range","in_range","above_range","below_range"])
            self.assertEqual([r["x_original"] for r in v["unknowns"]],[1.25,6.25,None,None])
            if p==book:
                self.assertEqual(d["source_rows"][1]["cell_refs"],["C6","D6","E6","F6"])
                app=Studio(book,runs=self.runs)
                prefill(app,choice)
                folder=publish(app,q)
                self.assertEqual(resume(app,folder.name)["inverse"],v)
                self.assertEqual((folder/"input_snapshot.xlsx").read_bytes(),blob)

    def test_zero_or_unresolvable_precision_is_not_zero_uncertainty(self):
        path=self.folder/"SIMULATED_zero.csv"
        h,rows,q=negative()
        for middle in ("5","5.000000000000001"):
            for i,y in zip((0,2,4),("2","8",middle),strict=True):
                rows[i][3]=y
            q["inverse"]["min_abs_slope"]=0.1
            q["inverse"]["x_range"]=[0,3]
            write(path,h,rows)
            v=self.cli(path,q)["plan"]["data_analysis"]["inverse"]
            self.assertEqual(v["uncertainty_status"],"not_estimable")
            self.assertLessEqual(v["sy"],v["residual_floor"])
            self.assertTrue(all(r["u_measured"] is None and r["u_original"] is None for r in v["unknowns"]))

    def test_resolution_covers_full_standard_span_even_for_a_narrow_report(self):
        path=self.folder/"SIMULATED_scale.csv"
        h,rows,q=negative()
        for index,y in ((0,"1.9"),(2,"7.9"),(4,"5.2")):
            rows[index][3]=y
        write(path,h,rows)
        for interval in ([0,3],[.5,2.5],[1,1.5]):
            q["inverse"]["x_range"]=interval
            result=self.cli(path,q)["plan"]["data_analysis"]["inverse"]
            self.assertEqual(result["residual_floor"],8*64*sys.float_info.epsilon)

    def test_method_claims_and_incomplete_draft(self):
        app=Studio(P,runs=self.runs)
        for field in ("independent","homoscedastic","x_range","reason","id_column","blank",
                      "min_abs_slope","qc_tolerance","unknown_value"):
            q=request()
            del q["inverse"][field]
            self.assertIn("inverse."+field,draft(app,q)["missing"])
            self.denied(P,q)
        for note in ("已确认","方法要求加权回归","独立响应按固定截距拟合","未知样响应先取平均","独立响应需扣空白",
                     "反算允许外推，单次读数","测量有异方差","模拟方案未确认独立性","未知样独立测定，未稀释",
                     "模拟方案已统一扣空白","方法采用技术复测","样品响应不独立"):
            with self.subTest(note=note):
                self.denied(P,request(reason=note))
        for note in ("按单次独立同方差响应反算，不加权，不外推。","单次独立测量，不报告置信区间。"):
            self.assertEqual(self.cli(P,request(reason=note))["status"],"PLAN_READY")
        self.denied(P,dict(BASE,fit_reason="拟合标准并反算样品。"))
        self.assertEqual(self.cli(P,dict(Q,fit_reason="按模拟直线校准方法反算未知样。"))["status"],"PLAN_READY")

    def test_exclusive_roles_and_limits(self):
        for edit in (dict(dilution=1),dict(id_column=Q["x"]),dict(id_column="稀释倍数"),
                     dict(qc_tolerance=-1),dict(qc_tolerance=.009),dict(blank="subtract"),
                     dict(independent=1),dict(homoscedastic="true"),dict(weights=True),dict(x_range=[4,0]),
                     dict(x_range=[-1,3]),dict(x_range=[0,4.001]),dict(x_range=[False,4]),
                     dict(min_abs_slope=.101),dict(min_abs_slope=0),dict(unknown_value="标准"),
                     dict(blank_value="未知样",unknown_value="空白"),dict(qc_value="质控 ")):
            self.denied(P,request(**edit))
        for edit in (dict(fit="none"),dict(segments=[]),dict(error_column="样号"),dict(standards_only=True),
                     dict(all_standards=True),dict(inverse=True),dict(acknowledge_similar_roles=True),
                     dict(inverse_prediction=True),dict(data_kind="PROCESSED")):
            self.denied(P,dict(Q,**edit))

    def test_model_conflicts_and_scoped_exclusions(self):
        for note in ("删除离群标准点再拟合。单次独立测量。","重复测量，先将同一样品的两个读数平均再计算。",
                     "标准 X 有显著测量误差，采用正交回归。","不能确认同方差。未知样仅单次独立读取，方法无需扣空白。",
                     "独立同方差测量，按各样品倍数还原，先减去空白后再计算。",
                     "This method requires blank subtraction. Use independent responses with constant variance.",
                     "The blank has not been subtracted. Subtract it before calibration.",
                     "Treat the unknowns as extra calibration standards.","Use the QC samples to fit the calibration line."):
            with self.subTest(note=note):
                self.denied(P,request(reason=note))
        for note in ("单次独立观测且同方差，按各自稀释倍数还原，方法无需扣空白，禁止超范围外推。",
                     "单次独立、同方差，按原表所列倍数还原，无需扣空白。仅给条件标准不确定度，不给置信区间。",
                     "同批次单次独立响应且同方差，未加权，不固定截距，不删除标准点。",
                     "本模拟方法按单次独立响应、同方差处理。质控不参与拟合，超出范围不反算。"):
            with self.subTest(note=note):
                self.assertEqual(self.cli(P,request(reason=note))["status"],"PLAN_READY")

    def test_unselected_notes_and_secondary_batch(self):
        p=self.folder/"SIMULATED_notes.csv"
        for note in ("原始响应必须先统一扣空白","同一样品三次测定的平均响应，已预先合并",
                     "原响应尚未扣除空白，需先扣空白。","普通记录","不是技术复测"):
            rows=[r[:] for r in TABLE]
            rows[-1][-1]=note
            write(p,H,rows)
            if note in ("普通记录","不是技术复测"):
                self.assertEqual(self.cli(p,Q)["status"],"PLAN_READY")
            else:
                self.assertIn("row[12]",self.denied(p,Q)[0]["location"])
        write(p,[*H,"批次","分析批次"],[[*r,"A","B" if i==1 else "A"] for i,r in enumerate(TABLE)])
        self.assertEqual(self.denied(p,Q)[0]["code"],"INVERSE_CONDITION")

    def test_role_disagreement_record_numbers_and_neutral_names(self):
        p=self.folder/"SIMULATED_roles.csv"
        for word in ("质控","空白","标准","未知样","中性分类"):
            rows=[[*r,word if i==1 else r[0],str(i+30)] for i,r in enumerate(TABLE)]
            headers=[*H,"行类型","记录号"]
            write(p,headers,rows)
            if word in ("未知样","中性分类"):
                self.assertEqual(self.cli(p,Q)["status"],"PLAN_READY")
            else:
                self.assertEqual(self.denied(p,Q)[0]["code"],"INVERSE_ROLE")
            self.denied(p,request(id_column="记录号"))
        rows[1][1]=rows[5][1]
        write(p,headers,rows)
        self.denied(p,request(id_column="记录号"))
        renamed=H[:]
        renamed[1]="实验代号"
        write(p,renamed,TABLE)
        self.assertEqual(self.cli(p,request(id_column=renamed[1]))["status"],"PLAN_READY")

    def test_axes_and_unitless_factor_with_uniform_choice(self):
        p=self.folder/"SIMULATED_unit.csv"
        for idx,title in ((2,"时间 [s]"),(2,"温度 [K]"),(2,"浓度 [s]"),(3,"测量批次 [1]"),
                          (1,"分析批次"),(1,"分析批号"),(3,"稀释倍率 [1]")):
            headers=H[:]
            headers[idx]=title
            write(p,headers,TABLE)
            self.denied(p,dict(request(id_column=headers[1]),x=headers[2],y=headers[3]))
        for title in ("稀释倍数 [%]","稀释倍数 [mg/L]","稀释倍数 [1]"):
            headers=H[:]
            headers[4]=title
            write(p,headers,[[*r[:4],"1" if r[0]=="未知样" else "",r[5]] for r in TABLE])
            q=request(dilution=1,reason="模拟方案各响应独立同方差，所有未知样未稀释，无需扣空白。")
            del q["inverse"]["dilution_column"]
            if title.endswith("[1]"):
                self.assertEqual(self.cli(p,q)["status"],"PLAN_READY")
            else:
                self.assertEqual(self.denied(p,q)[0]["code"],"INVERSE_DILUTION")

    def test_concentration_scope_does_not_restrict_response_or_ordinary_fit(self):
        p=self.folder/"SIMULATED_axes.csv"
        for unit in ("mV","V","mA","MPa","°C","mm","μA","Hz"):
            title=f"浓度 [{unit}]"
            write(p,[*H[:2],title,*H[3:]],TABLE)
            self.denied(p,dict(Q,x=title))
            self.assertEqual(self.cli(p,dict(BASE,x=title))["status"],"PLAN_READY")
        for x in ("质量浓度 [mg/L]","浓度 [μmol/L]","浓度 [g/L]","浓度 [mol/L]","浓度 [mM]","质量分数 [1]"):
            for y in ("电压 [mV]","信号电流 [mA]"):
                write(p,[*H[:2],x,y,*H[4:]],TABLE)
                self.assertEqual(self.cli(p,dict(Q,x=x,y=y))["status"],"PLAN_READY")

    def test_evidence_required_for_concentration_and_physical_identity(self):
        p=self.folder/"SIMULATED_evidence.csv"
        for x in ("吸光度 [1]","体积 [mL]","波长 [nm]","电流 [mA]","X [1]","读数 [mg/L]",
                  "物质的量浓度 [g/L]","质量浓度 [mmol/L]","质量分数 [mg/L]"):
            write(p,[*H[:2],x,"信号 [mV]",*H[4:]],TABLE)
            self.denied(p,dict(Q,x=x,y="信号 [mV]"))
            ordinary=self.cli(p,dict(BASE,x=x,y="信号 [mV]"))
            if x=="波长 [nm]":
                self.assertEqual(ordinary["diagnostics"][0]["code"],"CONDITION_MISMATCH")
            else:
                self.assertIsNotNone(ordinary["plan"])
        for x in ("C [mg/L]","标液 C [μmol/L]","C [µmol/L]","C [umol/L]","浓度 [mg·L⁻¹]",
                  "浓度 [mol/m³]","C [μM]","C [µM]","C [uM]","浓度 [mM]","质量分数 [%]"):
            write(p,[*H[:2],x,*H[3:]],TABLE)
            z=self.cli(p,dict(Q,x=x))
            self.assertEqual(z["status"],"PLAN_READY",str(z["diagnostics"]))
        rows=[r[:] for r in TABLE]
        rows[1][1]=rows[5][1]
        write(p,[*H,"读数 [1]"],[[*r,i] for i,r in enumerate(rows)])
        self.denied(p,request(id_column="读数 [1]"))
        self.denied(P,request(unknown_value="质控",qc_value="未知样"))
        self.denied(P,request(unknown_value="质控",qc_value="未知样",qc_tolerance=999))

    def test_dimensionless_unit_requires_a_compatible_quantity(self):
        p=self.folder/"SIMULATED_dimensionless.csv"
        for quantity in ("摩尔浓度","质量浓度","物质的量浓度","质量摩尔浓度","mass concentration","molar concentration"):
            x=quantity+" [1]"
            write(p,[*H[:2],x,*H[3:]],TABLE)
            self.assertEqual(self.denied(p,dict(Q,x=x))[0]["code"],"INVERSE_UNIT")
            self.assertIsNotNone(self.cli(p,dict(BASE,x=x))["plan"])
        for x in ("质量浓度 [mol/L]","摩尔浓度 [mg/L]","物质的量浓度 [mg/L]","molar concentration [mg/L]"):
            write(p,[*H[:2],x,*H[3:]],TABLE)
            self.assertEqual(self.denied(p,dict(Q,x=x))[0]["code"],"INVERSE_UNIT")
        for x in ("质量浓度 [%]","质量浓度 [ppm]","摩尔浓度 [%]"):
            unit=x.split("[")[1][:-1]
            write(p,[*H[:2],x,*H[3:]],TABLE)
            self.assertEqual(self.denied(p,dict(Q,x=x,x_unit=unit))[0]["code"],"INVERSE_UNIT_CLARIFY")
        for x in ("浓度 [1]","质量分数 [1]","体积分数 [1]","质量分数 [%]","质量浓度 [μg/mL]","摩尔浓度 [mM]"):
            write(p,[*H[:2],x,*H[3:]],TABLE)
            result=self.cli(p,dict(Q,x=x))
            self.assertEqual(result["status"],"PLAN_READY")
            self.assertEqual(result["plan"]["data_analysis"]["inverse"]["unknowns"][0]["x_measured"],1.5)

    def test_refuse_cell_conflicts(self):
        path=self.folder/"SIMULATED_conflict.csv"
        for row,col,word in ((1,1,""),(1,1,"U02"),(1,1,"u02 "),(1,0,"未知样 "),(1,2,"0"),
                             (1,3,""),(1,4,""),(1,4,"0.9"),(1,4,"-1"),(1,4,"NaN"),(6,2,""),
                             (6,3,"0.6"),(3,2,"2"),(3,3,""),(0,0," 标准"),(2,0,"待定")):
            rows=[r[:] for r in TABLE]
            rows[row][col]=word
            write(path,H,rows)
            self.denied(path,Q)
        for name,value in (("批号","B2"),("条件","冷"),("波长 [nm]","620"),("温度 [K]","305"),("pH","5")):
            write(path,[*H,name],[[*r,value if i==1 else "300"] for i,r in enumerate(TABLE)])
            self.denied(path,Q)

    def test_distinct_standards_and_slope_guard(self):
        p=self.folder/"SIMULATED_rank.csv"
        h,rows,q=negative()
        q["inverse"].update(x_range=[0,3],min_abs_slope=1e-18)
        for xs,ys in (([0,3,3],[0,1,1]),([0,1,3],[1,1,1]),([0,1,3],[1,1.000000000000001,1.000000000000003]),
                      ([0,1,3],[1,20,2])):
            for i,x,y in zip([0,2,4],xs,ys,strict=True):
                rows[i][2:]=[x,y]
            write(p,h,rows)
            self.denied(p,q)

    def test_qc_failure_reports_deviation_only_for_in_range_pair(self):
        p=self.folder/"SIMULATED_qc.csv"
        for target,response,expected in (
                ("2","0.240","质控绝对偏差为 0.25 mg/L，允许上限为 0.05 mg/L。"),
                ("4.875","0.216","质控已知 X 高于上限"),
                ("2","0.5025","质控回算 X 高于上限"),
                ("2","-0.0725","质控回算 X 低于下限"),
                ("-0.875","0.5025","质控已知 X 低于下限，质控回算 X 高于上限")):
            rows=[r[:] for r in TABLE]
            rows[6][2:4]=[target,response]
            write(p,H,rows)
            issue=self.denied(p,Q)[0]
            self.assertEqual((issue["code"],issue["location"]),("INVERSE_QC","row[8].column[4]"))
            reason=issue["reason"]
            self.assertIn("停止全部反算。"+expected,reason)
            for secret in ("4.875","0.875","U01","U02","1.5","7.5","0.165","0.265"):
                self.assertNotIn(secret,reason)
            if response!="0.240":
                self.assertIn("[0, 4] mg/L",reason)
                self.assertNotIn("允许上限为",reason)
        rows[6][2:4]=["2","0.220"]
        write(p,H,rows)
        self.assertTrue(self.cli(p,Q)["plan"]["data_analysis"]["inverse"]["qc"][0]["passed"])

    def test_negative_slope_qc_direction_and_unit(self):
        p=self.folder/"SIMULATED_negative_qc.csv"
        h,rows,q=negative()
        q["inverse"].update(qc_value="质控",qc_tolerance=.125)
        for response,direction in (("7.75","低于下限"),("2.25","高于上限")):
            write(p,h,[*rows,["质控","Q","1",response]])
            reason=self.denied(p,q)[0]["reason"]
            self.assertIn("质控回算 X "+direction,reason)
            self.assertIn("[0.5, 2.5] mg/L",reason)
            self.assertNotIn("0.125",reason)
            self.assertNotIn("2.875",reason)

    def test_revision_revalidate_and_history(self):
        app=Studio(P,runs=self.runs,allow_native=True)
        self.assertFalse(draft(app,Q)["missing"])
        seed=prefill(app,Q)
        self.assertNotIn("token",seed)
        self.assertIsNone(app.current)
        plan=self.cli(P,Q)["plan"]
        v=plan["data_analysis"]["inverse"]
        self.assertEqual(seed["inverse"],v)
        rev=revise_plan(plan,dict(preset="talk",page="16:9"))["plan"]
        self.assertEqual(plan["data_analysis"],rev["data_analysis"])
        offer=app.offer(app.session_id,Q)
        self.assertEqual(len(offer["source_rows"]),len(TABLE))
        self.assertEqual([r[0] for r in offer["rows"]],[2,4,6,9,11])
        folder=publish(app,Q,native=True)  # isolated SIMULATED files only
        with patch.object(selection,"RUNS",self.runs):
            self.assertEqual(selection.revalidate(folder),plan)
        self.assertEqual(inspect_run(self.runs,folder.name)["method"],"inverse")
        self.assertEqual(resume(app,folder.name)["inverse"],v)
        source=self.folder/"SIMULATED_reselect.csv"
        source.write_bytes(P.read_bytes())
        other=Studio(source,runs=self.runs)
        self.assertEqual(relink(other,self.runs,folder.name)["inverse"],v)
        self.assertIsNone(other.current)
        pending=other.offer(other.session_id,Q)
        source.write_bytes(P.read_bytes().replace(b"0.165",b"0.175"))
        with self.assertRaises(ChoiceError):
            other.confirm(pending["token"],pending["plan_id"],"plan")
        with self.assertRaises(ChoiceError):
            relink(other,self.runs,folder.name)
        (folder/"inverse.txt").write_bytes(b"SIMULATED changed")
        with self.assertRaises(ChoiceError):
            resume(app,folder.name)


if __name__=="__main__":
    unittest.main()
