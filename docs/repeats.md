# 从原始观测到均值和误差棒

[本机启动](start.md) · [分圈与断点](cycles.md) · [逐点给定的绝对半宽](half-width.md) · [工作簿](workbooks.md)

## 选择哪条路径

同一张表里反复出现同一 X，可能是回程、不同实验水平或多次读数。先确认每一次测量代表哪个实验单元。

| 目标 | 需要明确的输入 | 可以得到什么 |
| --- | --- | --- |
| 保留原始值 | 水平的定义，以及读数列或单元编号 | 每条原始观测、来源与该水平的记录数 n |
| 描述独立观测的离散程度 | 按同一条件独立制备或分配的依据，每水平至少 2 个独立单元 | 算术均值与样本标准差 SD |
| 表示样本均值的标准误 | 独立性、同一测量条件和适用的抽样设计 | 算术均值与 SEM |
| 已有逐点绝对误差列 | 数值来源、同单位的 Y 半宽定义和对应父系列 | [按原值作 Y 误差棒](half-width.md) |

**同一支试管反复读三次，不能据此把独立样品数写成 3。** 不清楚实验设计时，保留原值与计数，补足方法信息后再汇总。不要把 SD 与 SEM 当成可以任意切换的装饰。对原始数据的声明检查只覆盖一部分常见表头和明确表述，独立性仍需实验人员判断。

## 示例一 · 每行一组平行观测

在首页选择“重复宽表”，或用下列命令打开[模拟表](../examples/SIMULATED_replicates_wide.csv)与[明确的选择](../examples/SIMULATED_replicates_wide.json)。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_replicates_wide.csv --review examples/SIMULATED_replicates_wide.json
```

原表结构选择“平行读数 · 每行多个 Y”。指定一个 X 和 2–3 个同物理量、同单位的读数列。每行是独立的一个水平，可用列名或显式指定的重复标识追溯观测。即使两行 X 相同，也不跨行合并。

这张表有 5 个水平、15 个读数。第 2 行为 1、2、3 mV，均值 2 mV，样本 SD 为 1 mV。第 3 行的 3 个读数相同，SD 为 0，保留点。第 4、5 行的 X 都是 2，仍分别得到均值 3.5 和 3.9 mV。

## 示例二 · 同一个水平分布在多行

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_replicates_long.csv --review examples/SIMULATED_replicates_long.json
```

[长表](../examples/SIMULATED_replicates_long.csv)使用水平列和独立编号列，按水平原文归组。`01` 和 `1` 是两个键。水平 `01` 的三次观测来自原行 2、5、9。`03` 与 `04` 浓度相同，不能因此合并。每个水平允许不同的 n。查看[长表选择](../examples/SIMULATED_replicates_long.json)或打开“图型分析”，选择“原始点与 n”核对记录，再按实验设计决定统计量。

选入 XLSX 时，请先选包含表头、原值和条件列的矩形值区。前导零编号应为文本，避免显示格式掩盖单元格实际值。点击统计卡片中的原始读数可核对来源。对同一水平的重复单元编号、混用不同的 X 或明确冲突的条件应当查明原因。缺失观测不能填成 0，也不能为凑齐 n 而复制读数。

**两个均值点靠得很近时**，在图下的“定位均值”按水平选一个点，再点“核对这个水平的原值”。页面会聚焦对应记录，逐条给出读数、原行或单元格。零宽误差仍会注明。橙色定位环只帮助核对，正式图的坐标和点形保持不变。

## 如何核算

对同一水平的 n 个独立观测 yᵢ，令平均值为 ȳ。

- 样本标准差为 `s = √[Σ(yᵢ − ȳ)² / (n − 1)]`，自由度为 n − 1。[NIST 对离散程度的定义](https://www.itl.nist.gov/div898/handbook/eda/section3/eda356.htm)
- 均值标准误为 `SEM = s / √n`。例如 1、2、3 mV 的 SEM 约为 0.5773503 mV。这个计算依赖同条件下的独立观测。[NIST 的 A 类标准不确定度说明](https://physics.nist.gov/cuu/Uncertainty/typea.html)
- 图中端点为 `ȳ ± s` 或 `ȳ ± SEM`，与 Y 使用同一单位。未包含仪器校准和系统误差，不能据此声称获得置信区间或总测量不确定度。n=1 时两者无法估计。

## 参数与交付

`replicates.layout` 取 `wide` 或 `long`。`mode` 取 `raw`、`mean_sd` 或 `mean_sem`。长表给出 `level_column` 和 `unit_column`。两种汇总模式须提供 `independent: true` 和明确的 `reason`，受测工作表按每水平 2–12 个观测设计。原始模式不接受代填的独立性声明。一个任务只画一套原始散点或一套汇总结果。不能同时叠加拟合、输入误差、连线或分轨迹请求。

离线模式保留计划和行表。原生模式使用可编辑工作簿。`MeasurementMap` 将原记录和单元编号对应到 `XYData` 的输入单元格。汇总时每行一组，G 列起为独立读数，B、C 分别为均值与所选误差，D、E 为 n 和自由度。用 [Origin 的按行统计公式](https://docs.originlab.com/labtalk/ref/sum-func/)计算。较短水平的尾部单元格保持空白，不补 0。`replicates.txt` 与 `replicates.json` 是生成当时的报告和明细，手工编辑不会自动改写外部文件。实验材料或设计有变化时，请重做分析和确认。
