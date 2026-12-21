# 透光率怎么换算，结果从哪里查

[回到选图台](start.md) · [标准曲线](calibration.md) · [反算未知样](inverse.md) · [双表连续变化法](continuous.md) · [核对条件](scientific-checks.md)

先看原表的表头、单位和仪器输出说明。**百分数、比例和吸光度是三种不同的输入。** 同样写着 0.5，读法不同，吸光度可以相差两个单位。

| 原始列示例 | 光学响应选择 | 计算用的 T | 吸光度 A |
| --- | --- | ---: | ---: |
| 透光率 [%]，读数 0.5 | 百分透光率 %T → 吸光度 A | 0.005 | 约 2.30103 |
| 透光率 [1]，读数 0.5 | 比例透光率 T → 吸光度 A | 0.5 | 约 0.30103 |
| 吸光度 [1]，读数 0.5 | 直接使用所选响应，不换算 | 无需计算 | 0.5 |

## 先用两份模拟实验试一遍

### 标准曲线和反算

首页点 **透光率换算**。打开图下方的逐行表，点任一原位置，可以查原表再返回。试用[百分数读数](../examples/SIMULATED_optical.csv)和[完整选择](../examples/SIMULATED_optical.json)时重点核对三件事。

1. 只有原行 2、4、6、9 的标准点进入直线拟合。原行 2 的 100% 对应 A = 0。原行 5 的空白保留，程序没有再次扣数。
2. 原行 3 的 `07` 与原行 8 的 `7` 各有自己的测量结果。`07` 的 10% 对应 A = 1，测液浓度约 0.9975443 mg/L，乘 2 还原为约 1.995089 mg/L。`7` 高于测液报告上限，四项估计留空。
3. 在 **核对换算设置** 中故意改成比例。此时不能保存。只有在核实原表确实按百分数记录后，才点 **改用百分透光率**，逐项重新确认。改变实际参比、处理方法或原列同样需要重核。

只需要标准曲线时，选单响应线性校准即可。选择反算还要单独核实标准范围、倍数、质控和方法，尤其是**换算后吸光度尺度**的独立性与同方差。透光率上的假设不能直接沿用。这里的 u 是规定模型下的一阶条件标准不确定度，只估计响应波动的贡献。完整解释见[反算边界](inverse.md)。

### 双表和端点校正

首页点 **透光率双表**，也可下载本机生成的模拟工作簿。读数区为 `读数!C4:H26`，配方区为 `配方!C4:I26`。两表的行序不同。用组别和样号原文配对，保留前导零。

- [读数表](../examples/SIMULATED_job_fraction.csv)的 E15 是甲组 `06`。原值 0.250 对应 A 约 0.60206。点图下的样号或完整配对表，核实[配方](../examples/SIMULATED_job_recipes.csv)和原格。
- 按[本例方法](../examples/SIMULATED_job_fraction.json)，先把每个 T 换算成 A，再对每组分别计算 A₀ = (1 − x)A(0) + xA(1)，最后求 ΔA = A − A₀。乙组 `06` 和 `07` 的读数都是 0.23，A 并列最高。因为两点的 x 不同、同组两端点的 A 不同，校正后只有 `06` 最高。
- 只看换算结果时，选择 **仅换算吸光度 A**。需要第二张图时，须核实同一波长、同一参比、每组各自的两个实测纯端点与线性基线依据。程序不在 T 上插值，不借用另一组端点。离散最高点不能单独确定配位比或稳定常数。

此入口沿用 [Fe³⁺–钛铁试剂专案](continuous.md) 的配制与单位限制。已有 A 的示例在首页 **连续变化法**。请按本次方法确认能否选用这一专案。

## 换成自己的表

1. 在本机选择 CSV 或 XLSX，核对数据类别、原行和工作表选区。双表使用同一 XLSX 的两个选区。不要把真实数据标成模拟数据。
2. 校准选择实验规定的浓度和原始透光率列。双表选择读数和配方列。表头要写明 T 的实际量纲。`[%]` 列用数值 25 表示 25%，`[1]` 列用 0.25 表示同一读数。请检查单元格实际存值，尤其是用了百分比显示格式的工作簿。不能根据数值大小猜百分数。
3. 打开 **图型分析**，选定方法和 **光学响应**，填实际参比、换算依据与空白处理。只支持方法无需另扣、或上游已按同一处理方法完成空白修正。本次不会自动扣空白。对照记录再确认。若输入已为吸光度，应使用原有 A 路径。
4. 检查每一行的来源、角色、T 和 A。超域、重复取对数、校正顺序相反等明确冲突会停止。错误提示可以带你回到相应输入框。尚未确定的条件可留在草稿中。文字检查有覆盖范围，仍需人工核对真实方法。
5. 比较版式并保存计划，或在有受支持 Origin 的本机另行确认原生绘制。可从 `result.html` 展开各行。保存双表任务后，还可在结束页和本机索引的换算明细中查看各组最高点、并列样号与读数行和配方行。离线计划没有原生工程。正式导出在 `delivery`，完整工作区可能含输入快照、样号和路径，请先检查分享范围。

## 读数落在报告边界时

先核**测液浓度**是否在有效闭区间，再按该份的倍数还原。系统用原始 T 及有效标准的整组拟合判断。正负斜率均按浓度方向报告。遇到难分的数值，按十进制输入计算对数及误差界，必要时再用有理权重比较原始透光率的乘积。若在计算限额内仍无法判定，暂停反算。

模拟例中，五个标准的 X 分别为 0、1、2、3、4，T 分别为 50%、16%、10%、4%、3.125%。若测液报告范围是 [1, 3]，拟合线在两端对应 20% 和 5%。未知样读数为 5% 时取上端 3，读数为 4% 时已超限。读数为 16% 时测液约为 1.32193。上述示例仅演示区间判定。

原表给出的精度很重要。两个读数在图上显示相同，也可能位于限值两侧。请先看逐样状态，再查原文与标准依据。保留单独的样号和原行。若报告为高于或低于限值，测液浓度、原样浓度和两个 u 均为空。

## 数据、公式和重算

采用 T = 透过光功率 / 入射光功率，A = −log₁₀(T)。百分透光率数值 p 先除以 100。这里处理的是已按实验方法取得的读数，参见 IUPAC 对[透光率](https://goldbook.iupac.org/terms/view/T06484)和[实验吸光度](https://goldbook.iupac.org/terms/view/08247)的定义。软件不估算反射、散射、杂散光或比色皿影响，不能据此认定已取得[内吸光度](https://goldbook.iupac.org/terms/view/08261)。

当前入口仅接受 0 < T ≤ 1 或 0 < p ≤ 100。零、缺值、超界和无法可靠表示的读数需回到原始记录查明原因，不会截断、补零或跳过。这个范围是此工作流的适用条件。原件和原值文字保留，计算结果与显示有效位分开核对。

只在工程副本中试改。Origin 工作表中的 [LabTalk log 函数](https://docs.originlab.com/labtalk/ref/log-func/)取十进制对数。不要覆盖公式列。

| 改哪一类读数 | 工程中的输入列 | 比例 T、有效标记 | 吸光度 | 接着核实 |
| --- | --- | --- | --- | --- |
| 标准 | XYData D | E、F | B | 显式重算 FitLinear，复核残差、图例和坐标范围 |
| 未知样或质控 | Prediction AA | AB、AC | C | 看 E 的状态及 F 至 I，质控失效时不采用任何未知估计 |
| 配方对应读数 | XYData U | V、W | B | 启用端点校正时，C 为 A₀，D 为 ΔA。改端点应影响同组基线 |

每次修改后先核实所有有效标记均为 1。改变参比、行序、样号、配方、模型、分组或工作区间要回到原表重新生成。不要从已修改工程中直接沿用旧报告。

原生任务另有 `optical.txt` 和 `optical.json`，按物理行列出输入文字、T、A 和工程中的对应位置。反算或双表另附相应报告。双表按原文高精度复算后输出的值判并列。在 `job.json` 的逐条记录中，`origin_readback` 单列工程实际读回值。末位舍入可能不同。**结果索引、图件和报告均为生成时快照。**

### 修改反算工程副本

- 标准透光率改在 `XYData!D`，改后重算 FitLinear。未知样与质控改在 `Prediction!AA`。请保留公式列与复核列，改变实验条件时从原表重新核对。
- 标准表 G 至 I 与预测表 AD 至 AK 记录原始输入、是否改变、边界与质控参照。AF 为 1 表示该行沿用已核对的输入，AG 以吸光度为单位保存临界读数与参照响应之差。F 仍是与拟合结果相连的公式。
- **E 为 4** 表示改动后的输入太接近边界，工作表暂不出数。用修改后的原表重新导入并复核。**E 为 3** 表示质控未通过或需要重新核实，未知样估计均撤下。报告和导出图件仍记录生成时的结果。

## For local agents

Run the local picker from the unzipped project root with Python 3.12.

```text
python -I -B -X utf8 launch.py --once --plan-only examples/SIMULATED_optical.csv --review examples/SIMULATED_optical.json
```

Use `studio.agent_entry.prepare(path, request)` for preflight. Keep the actual transmittance header in `y` or `job.reading.absorbance`. Supply the top-level `optical` object only after the measurement scale, reference, method and blank treatment have been established. The fields are `input` (`percent` or `fraction`), `reference`, `reason`, `blank` (`none` or `already_corrected`) and `confirmed`. With inverse prediction both blank settings must agree. For a partial selection use `--draft`. For the offline planner use either one complete `--request` object or `--optical` alongside individual method options. No saved request authorizes an execution.

Review `data_analysis.optical.records` in source order. `raw_text` and `raw_value` refer to the original transmittance. The fitted rows and the response fields within `inverse` use converted A. Keep the source snapshots, cell addresses and independent quality checks associated with the confirmed run.
