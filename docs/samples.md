# 多样品选图 · Choosing the sample layout

先看原表中一条观测由哪些列确定。打开选图台，点击下列示例，或在“数据列 → 原表结构”选择对应模式。各列请保留原始单位。

| 表格长什么样 | 选择 | 首先核对 |
|---|---|---|
| 一行给出时间、甲和乙的响应、甲和乙各自的半宽 | [两组误差棒](../examples/SIMULATED_dual_width.csv) · 共用 X | 每个 Y 的来源、半宽列、单位和端点 |
| 一个样品列交错记录甲、乙，每行只有一对 X、Y | [交错采样](../examples/SIMULATED_interleaved.csv) · 按样品列分组 | 样品值的原文、每组点数及采集次序 |
| 每个样品都有自己的 X、Y，点数可以不同 | [独立 X / Y](../examples/SIMULATED_independent_grids.csv) | 每对坐标的列、来源行与整对空白 |

在含 `launch.py` 的目录运行。首页的三个按钮使用相同的公开模拟表与请求。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_dual_width.csv --review examples/SIMULATED_dual_width.json
python -I -B -X utf8 launch.py examples/SIMULATED_interleaved.csv --review examples/SIMULATED_interleaved.json
python -I -B -X utf8 launch.py examples/SIMULATED_independent_grids.csv --review examples/SIMULATED_independent_grids.json
```

每次运行一条。确认表格对应关系后，在主图下切换清晰、单色和汇报风格。并排比较时两个草图共用同一批观测和分析。采用一版再保存计划。在[受支持的本机环境](dependencies.md)加 `--native` 并经最终确认，生成可编辑的 Origin 工程以及所选图件。第三个例子使用[演示宽屏](presentation.md)，实绘前请核对版式依赖。离线保存不会启用 Origin。

## 每组自己的半宽

选择两系列，核实共同 Y 量名和单位。在“图型分析”勾选误差棒，逐组提供出处和定义。示例先选乙再选甲。原始第 2 行的乙为 −0.10 ± 0.25 mV，甲为 0.20 ± 0.05 mV。对应端点分别为 [−0.35, 0.15] 与 [0.15, 0.25] mV。展开“核对半宽来源和各行端点”可读取各原行。零宽保留读数。重合处以行表核实，程序不会移开点位。

![Origin 实绘的双样品模拟表](gallery/SIMULATED-dual-width.png)

两列必须是另外给出的、与各自 Y 同单位的对称绝对半宽。程序不据此估计统计量，不将半宽用作权重。主对象与误差对象的可见性按对控制。选错两列同单位的半宽可能仍然得到数学上有效的图，须对照样品记录核定归属。

## 一列样品标识

样品列必须包含 2–3 个明确的组值。选列后页面会列出原文和计数。按希望显示的顺序选择各组并填写图例，空格用 ␠ 标识。原始键按字面匹配，漏组和空组会暂停。示例中乙取原行 3、5、7，甲取 2、4、6。乙的时间按 0、2、1 秒保留。只有指定组内连线依据并确认后才可连接，两个三点系列共四条组内线段。

## 每条曲线有自己的横坐标

选 2–3 对列，逐一核对 X 和 Y 的共同量名与单位。示例中乙 4 点，甲 6 点。原行 6、7 只有乙的两列全空，甲仍有读数。展开“核对每个样品的列、原行与空白”可查看原表到工程的逐行对应。任一单边缺值都要先核实。某样品中间有成对空白时只能先看散点。禁止补点、重排和跨缺口连线。

## Agent and review contract

Pass the CSV or selected XLSX range separately from experiment choices. All three profiles use the same confirmation, fresh compilation and publication checks as [other Studio tasks](agent.md).

- [Dual request](../examples/SIMULATED_dual_width.json) uses exactly two `error_columns` entries in Y selection order. In `XYData` the columns are X, Y1, h1, Y2, h2 and the physical source row. The two parent/error plot pairs occupy slots 1/2 and 3/4. Check `reopen/width-only.json` against `reopen/readback.json` for an isolated edit to C1. The combined edit and restoration have separate records.
- [Grouped request](../examples/SIMULATED_interleaved.json) uses `group_by`, all `group_values` in the desired order and matching `labels`. Preserve acquisition order within each group. Reject unknown groups, missing values and duplicate labels.
- [Paired request](../examples/SIMULATED_independent_grids.json) uses equally long `x` and `y` arrays plus `x_quantity` and `y_quantity`. Check each series against its own coordinates, including zeros and repeated values. Axis names alone do not establish comparable units.

Grouped and paired samples occupy contiguous ranges in one native XY worksheet, with their original row numbers in the last column. The provenance sheet and `chart_semantics.traces` record the mapping. In `rows.csv` the pair (trace_id, source_row) identifies each observation. Never infer acquisition order from the concatenated table across traces. These layouts are separate from single-Y phases, manual splits, fits and error estimation. Only the shared-X two-response profile in this guide accepts supplied error bars.
