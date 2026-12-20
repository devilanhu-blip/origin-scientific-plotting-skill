"""SIMULATED measurements. Declarations cannot change actual observations."""
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from studio.drafts import draft
from studio.selection import Studio,ChoiceError
from test_p9_dual import Offline
from test_p14_partition import write
from test_p15_inverse import P,Q,H,TABLE,negative,request

WHY="模拟实验单次独立同方差读数，方法无需扣空白，按逐行倍数还原。"


class Declarations(Offline):
    def test_reporting_window_not_acquisition(self):
        for basis in ("测液有效报告范围仅为 1 至 3 mg/L。","允许报告区间 [1, 3] mg/L。",
                      "Reportable range: 1 to 3 mg/L.","仅在 1–3 mg/L 反算。"):
            q=request(reason=WHY+basis)
            d=self.denied(P,q)[0]
            self.assertEqual(d["code"],"INVERSE_REPORT_RANGE")
            self.assertEqual(d["sample_ids"],["U01","U02","U03","U04"])
            self.assertEqual(d["basis"],q["inverse"]["reason"])
            with self.assertRaises(ChoiceError):
                draft(Studio(P,runs=self.runs),q)
            q["inverse"]["x_range"]=[1,3]
            data=self.cli(P,q)["plan"]["data_analysis"]
            self.assertEqual(data["inverse"]["unknowns"][1]["x_original"],7.5)
            for row in data["inverse"]["unknowns"][2:]:
                self.assertTrue(all(row[k] is None for k in ("x_measured","x_original","u_measured","u_original")))
        q=request(reason=WHY+"采集范围为 1 至 3 mg/L，报告范围为 0 至 4 mg/L。")
        self.assertIsNotNone(self.cli(P,q)["plan"])
        self.denied(P,request(reason=WHY+"报告范围为 0 至 4 g/L。"))

    def test_control_limit_and_dilution(self):
        note=WHY+"质控绝对偏差上限为 0.005 mg/L。"
        d=self.denied(P,request(reason=note))[0]
        self.assertEqual(d["sample_ids"],["QC1"])
        self.assertEqual(d["cells"],["row[8].column[3]"])
        self.assertEqual(self.denied(P,request(reason=note,qc_tolerance=.005))[0]["code"],"INVERSE_QC")
        self.assertIsNotNone(self.cli(P,request(reason=WHY+"质控绝对偏差上限为 0.050 mg/L。"))["plan"])
        d=self.denied(P,request(reason=WHY+"统一取样 2.0 mL 定容至 6.0 mL，稀释倍数固定为 3。"))[0]
        self.assertEqual(d["code"],"INVERSE_DILUTION_METHOD")
        self.assertEqual(d["sample_ids"],["U01","U03","U04"])
        self.assertEqual(d["source_rows"],[3,10,12])

    def test_uncertainty_is_conditional_and_negative_slope_is_valid(self):
        for note in ("响应方差随浓度变化。","用 95% 扩展不确定度报告。","U 为扩展不确定度，覆盖因子 k=2。",
                     "Variance increases with response.", "Report expanded uncertainty."):
            self.denied(P,request(reason=WHY+note))
        for note in ("不报告扩展不确定度。","仅列标准不确定度，不提供扩展不确定度。","No expanded uncertainty.",
                     "仅报告一阶条件标准不确定度，不作为扩展不确定度，也不作 95% 置信区间。"):
            self.assertIsNotNone(self.cli(P,request(reason=WHY+note))["plan"])
        self.denied(P,request(reason=WHY+"不报告扩展不确定度，但需另给 95% 置信区间。"))
        p=self.folder/"SIMULATED_negative.csv"
        h,rows,q=negative()
        write(p,h,rows)
        q["inverse"]["reason"]+="测液报告范围为 0.5 至 2.5 mg/L。"
        v=self.cli(p,q)["plan"]["data_analysis"]["inverse"]
        self.assertEqual([r["status"] for r in v["unknowns"]],["in_range","in_range","above_range","below_range"])

    def test_pending_review_never_authorizes(self):
        q=request(reason=WHY+"报告范围尚未核实。")
        result=self.cli(P,q)
        self.assertEqual(result["status"],"NEEDS_CONFIRMATION")
        self.assertIsNone(result["plan"])
        app=Studio(P,runs=self.runs)
        seed=draft(app,q)
        self.assertIn("inverse.reason",seed["missing"])
        self.assertIsNone(app.current)
        self.denied(P,q)

    def test_open_and_closed_limits_are_not_interchangeable(self):
        for clause in ("质控绝对偏差 ≤ 0.010 mg/L。","质控绝对偏差不能超过 0.01 mg/L。",
                       "只报告标准不确定度，不估算 95% 置信区间。","不进行区间外推。",
                       "质控绝对偏差小于等于 0.01 mg/L。","测液报告闭区间为 [0,4] mg/L。",
                       "测液报告范围只允许 0 ≤ X ≤ 4 mg/L。","仅当 0 <= X <= 4 mg/L 时允许反算测液浓度。"):
            q=request(reason=WHY+clause,qc_tolerance=.01)
            z=self.cli(P,q)
            self.assertEqual(z["status"],"PLAN_READY",str(z["diagnostics"]))
            self.assertTrue(z["plan"]["data_analysis"]["inverse"]["qc"][0]["passed"])
        for clause in ("质控绝对偏差 < 0.01 mg/L。","质控绝对偏差必须小于 0.01 mg/L。",
                       "质控的绝对偏差应严格小于 0.010 mg/L。","质控绝对偏差不得等于或超过 0.010 mg/L。",
                       "测液报告区间为 (0,4] mg/L。","仅当 0 < X ≤ 4 mg/L 时允许反算。"):
            q=request(reason=WHY+clause,qc_tolerance=.01)
            result=self.cli(P,q)
            self.assertEqual(result["status"],"NEEDS_CONFIRMATION",clause)
            self.assertIsNone(result["plan"])
            self.assertEqual(self.denied(P,q)[0]["level"],"needs_review")
        for clause in ("质控绝对偏差不能超过 0.009 mg/L。","测液报告闭区间为 [0.01,4] mg/L。",
                       "未知样的测液浓度仅允许在 [1.25, 2.75] mg/L 内报告。","允许反算的测液浓度为 1.20 至 2.80 mg/L。",
                       "测液报告范围限 0.1 ≤ X ≤ 3.9 mg/L。","仅当 0.1 ≤ X ≤ 4 mg/L 时允许反算。"):
            q=request(reason=WHY+clause,qc_tolerance=.01)
            self.assertEqual(self.denied(P,q)[0]["level"],"conflict")

    def test_limits_apply_to_the_named_subject_in_the_declared_unit(self):
        for note in ("QC absolute deviation must be strictly less than 0.050 mg/L.",
                     "测液须在 1.25–2.75 mg/L 才允许报告。","质控绝对偏差 ≤ 0.05 Mg/L。",
                     "各未知样统一稀释十倍。","各未知样统一稀释五倍。","请将 u 乘 2 作为扩展结果。"):
            with self.subTest(note=note):
                self.denied(P,request(reason=WHY+note))
        for note in ("质控绝对偏差 ≤ 0.05 mg/l。","仅标准溶液用10倍稀释法制备。",
                     "只给一阶标准不确定度，不给出扩展不确定度或置信区间。","禁止将一阶 u 按 k=2 扩展。"):
            with self.subTest(note=note):
                self.assertIsNotNone(self.cli(P,request(reason=WHY+note))["plan"])

    def test_exclusion_is_limited_to_the_claim_it_modifies(self):
        for statement in ("不将标准不确定度当作置信区间，仅给出 u。","不得把一阶条件标准不确定度视为 95% 置信区间。",
                          "只给出标准不确定度，不将其视为置信区间。","该方法不要求报告 95% 置信区间。"):
            q=request(reason=WHY+statement)
            r=self.cli(P,q)
            self.assertEqual(r["status"],"PLAN_READY")
            self.assertEqual(r["plan"]["data_analysis"]["inverse"]["reason"],q["inverse"]["reason"])
        for statement in ("将标准不确定度当作置信区间，仅给出 u。","把一阶条件标准不确定度视为 95% 置信区间。",
                          "不将标准不确定度当作置信区间，但仍需另报 95% 置信区间。",
                          "不将标准不确定度当作置信区间，另需报告 95% 置信区间。"):
            self.assertEqual(self.denied(P,request(reason=WHY+statement))[0]["code"],"INVERSE_REASON")


if __name__=="__main__":
    unittest.main()
