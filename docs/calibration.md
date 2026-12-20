# Linear standard curves · 线性标准曲线

[Studio](studio.md) · [模拟校准表](../examples/SIMULATED_calibration.csv) · [Requirements](dependencies.md)

## 先核对哪几行是标准

只画标准点、拟合标准曲线和[反算未知样](inverse.md)是三项独立选择。反算须逐项给出样号、空白处理、有效范围、倍数、质控条件和统计依据。只请求线性拟合时，不会计算未知样浓度。

**先看点。** 选择“仅看标准点”，给出角色列与原文。也可给 Agent 传 `standards_only: true`、`role_column` 和 `standard_value`，不要再传 `fit` 或拟合依据。先看[七个模拟标准点](../examples/SIMULATED_standards.json)的选择。标准数据表只包含纳入行，计划保留原始混表和排除理由。两条及以上有效标准可进入原生散点确认。单点仅作离线核对。随后若改为线性校准，再提供适用依据，重新检查名单并另行确认。

**相近角色要先核对。** 例如 `标准` 与带尾空格的 `标准␠`，或 `STD` 与 `std`。界面列出逐字纳入的行和可能误排的原文。请先核对原表。只有确认这些行应保持排除时才勾选。需要更正时重新选择规则或选入经核对的新副本。更换来源、选区、轴、角色值或拟合依据须重新核对。绝不按拟合优度自动增删点。

The planner reports `SIMILAR_ROLES` and withholds the plan when exact matching would exclude a near match. In the picker, `--review` can prefill the proposal but cannot pre-authorize this decision. For direct offline use only, inspect the listed rows, then pass `acknowledge_similar_roles=true` and the matching `similar_roles_sha256` from the diagnostic if the operator explicitly keeps those rows excluded. The equivalent CLI options are `--acknowledge-similar-roles` and `--similar-roles-sha256`. Do not include either field in a picker request. No values are silently rewritten.

已明确标准范围、响应变量、单位及线性依据时，用一个 X 和一个 Y。以浓度为 X、无量纲吸光度为 Y 的模拟表示范。实际实验必须自行确认方法适用范围。没有依据时，只画散点。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_calibration.csv
```

1. 模拟表已预选“线性标准曲线”。自己的表从“实验分析”选择。只有单系列、未分段散点可选。明确全表都是标准，或选“按角色列筛选标准”。混表必须指定角色列及原文，含空格、大小写，精确匹配。
2. 本例角色列为“角色”，纳入值为“标准”。应保留第 3、4、6、8、9、10、11 行。第 2 行空白、第 5 行质控、第 7 行未知样都保留在输入记录中，不画入校准图。未知样的 X 可以为空。
3. 展开“核对标准行、排除记录与残差”，每页可核对 40 条原始记录。标准浓度 0–6 mg/L，斜率约 0.08007143 L/mg，截距约 0.01178571，R² 约 0.99973349。此值仅用于核对程序。线性是否适合实验还需查方法、残差和实验条件。
4. 选择三种风格之一以及交付格式。保存计划不会启动 Origin。在[受测环境](dependencies.md)中，使用下方命令，在页面再次核对纳入规则、排除行和线性依据后确认实绘。

```powershell
python -I -B -X utf8 launch.py --native examples/SIMULATED_calibration.csv
```

![Seven simulated standards and a native free-intercept fit](gallery/SIMULATED-linear-standards.png)

## Model and limits

Studio minimizes the sum of squared vertical residuals over all declared standards. The intercept and slope are free. Residuals are observed Y minus fitted Y. Supply a traceable reason for choosing a line, such as a method section and the validated concentration interval. The program cannot infer experimental validity from the text.

- At least three observations and two distinct X values are required. Preserve replicates and original order. A missing standard value, a recognized unresolved role such as “待确认” or a conflicting unit stops the plan. Review other role labels and the method text manually. A constant response has undefined R² and is restricted to offline inspection.
- The role filter selects rows by exact text. Check every exclusion. This fit uses no blank subtraction, weighting, outlier removal, forced origin or extrapolation. [Bounded inverse calibration](inverse.md) requires a separate explicit request.
- The fitted line covers the minimum to maximum included X. A point at zero is retained. A blank only participates if the operator has explicitly classified it as a standard under the experimental method.

## Agent request

```python
from studio.agent_entry import prepare

result = prepare("examples/SIMULATED_calibration.csv", {
    "data_kind": "SIMULATED", "x": "浓度 [mg/L]", "y": "吸光度 [1]",
    "fit": "calibration", "role_column": "角色", "standard_value": "标准",
    "fit_reason": "模拟方法规定标准范围内吸光度与浓度呈线性",
    "preset": "clean", "formats": ["png", "pdf"]
})
assert result["status"] == "PLAN_READY"
print(result["plan"]["data_analysis"]["calibration"]["standard_rows"])
```

Replace both role fields with `"all_standards": True` only for an explicitly verified all-standard table. This API creates a plan. Use the local picker for native confirmation.

For unconverted [transmittance](optical.md), specify the input scale, reference, method evidence and blank treatment explicitly. In that mode XYData D is the editable input. Column B is the linked absorbance.

## What to inspect

`plan.json` contains all source cells and inclusion decisions in `data_analysis.source_rows`. The selected subset appears in `rows.csv` and in `XYData` with its original row numbers. Keep the complete run folder private. The exported files are in `delivery/`.

The native project contains a FitLinear report and a linked curve. `calibration.json` records the operation ID, source bindings, model settings, the 501-point line, parameter units, range, residuals and independent check. The worker verifies both parameters, every residual and the curve against centered sums. It checks the plotted points and the line's worksheet references after reopening a copy. A separate edited copy tests a changed response, explicit recalculation and a temporary intercept setting. The original is reopened from an untouched copy to verify restoration.

If you edit standards in Origin, explicitly recalculate the operation and inspect the legend, fit and axis limits again. A cell edit alone may leave cached results on screen. Origin can regenerate its legend on recalculation. The worker reapplies the selected appearance during its edit test. Exported files and the saved JSON describe the confirmed run only.
