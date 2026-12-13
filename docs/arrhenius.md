# Arrhenius · 一级反应的温度和速率常数

比较同一反应在指定温区下的一级速率常数。需要原始温度、速率常数、两列的单位和实验方法依据。只有测量时刻、浓度或吸光度时，应先按实验方法得到各温度下的速率常数。Studio 不代为拟合这一步，也不根据相关性猜反应级数。

![模拟速率常数换算后的六个点及 Origin FitLinear 拟合线](gallery/SIMULATED-arrhenius.png)

## 先做等价单位对照

解压后在含 `launch.py` 的目录运行。首页的 **Arrhenius** 和 **等价单位对照** 可分别打开两份模拟表。也可一次执行下面一条命令。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_arrhenius.csv --review examples/SIMULATED_arrhenius.json
python -I -B -X utf8 launch.py examples/SIMULATED_arrhenius_si.csv --review examples/SIMULATED_arrhenius_si.json
```

| 对照项 | [摄氏度与每分钟](../examples/SIMULATED_arrhenius.csv) | [开尔文与每秒](../examples/SIMULATED_arrhenius_si.csv) |
|---|---|---|
| 原行 2 | 25 °C，0.60 min⁻¹ | 298.15 K，0.010 s⁻¹ |
| 单位换算 | 加 273.15，速率除以 60 | 沿用原数值 |
| 拟合闭区间 | 298.15–338.15 K | 298.15–338.15 K |
| 纳入的物理行 | 2、3、5、6、7、9 | 2、3、5、6、7、9 |
| 排除的物理行 | 4、8 | 4、8 |

两表在该范围内约得 Eₐ = 42.6463 kJ/mol，A = 295750 s⁻¹。308.15 K 下的两次读数均保留。展开 **核对原始值、换算、纳入范围与残差**，对照全部八行。图件仅绘选定观测和以其倒数温度为界的拟合线。

## 使用自己的实验记录

1. 选取 UTF-8 CSV 或一个可见 [XLSX 矩形选区](workbooks.md)。采用单系列，X 选原温度，Y 选原速率常数。若数值已经过上游处理，应标为 PROCESSED 并记录处理依据。温度列可用 °C 或 K，速率列可用 min⁻¹ 或 s⁻¹。每一列只用一种单位。只有裸数时需从方法核实单位。
2. 在 **图型分析** 选择散点与 **Arrhenius · 一级反应**。核对同一反应、一级动力学和指定变换。按实验材料选择全表，或用 K 输入拟合温区的上下限。至少三条有效记录、两种温度。明确写明拟合依据。切换温区后需重新填写。
3. 程序先检查原表，包括区间外的行。非正绝对温度、非正速率、缺值、明显矛盾的单位和受识别的反应声明会中止分析。常量速率的 R² 未定义，仅供离线检查。自然语言和自定义表头的识别范围有限，操作者仍须核对真实方法、反应和单位。
4. 可并排比较外观，单独调整点和拟合线的颜色、大小或线宽。图页可选默认、[85 mm](pdf-width.md) 或 [16∶9](presentation.md)。仅保存计划不会启动 Origin。需要工程时在[受测环境](dependencies.md)启动 `launch.py --native`，复核最后的原列、温区和输出，再确认。

## 核算方法

依据 [IUPAC 对 Arrhenius 方程的定义](https://goldbook.iupac.org/terms/view/A00446)，本分析在所选温区内假定 Eₐ 和 A 不随温度改变。T 取绝对温度，k 统一为 s⁻¹。固定使用

```text
X = 1/T                           单位 K⁻¹
Y = ln[k/(1 s⁻¹)]                 无量纲
Y = a + b X                       无权直线，截距自由
Eₐ = −bR                          J/mol
A = exp(a) × 1 s⁻¹
```

斜率 b 的单位为 K。气体常数采用 R = 8.31446261815324 J mol⁻¹ K⁻¹，见 [NIST CODATA](https://physics.nist.gov/cgi-bin/cuu/Value?r=)。此处不接受常用对数、1000/T、按 R² 自动选区或合并重复温度。残差为观测 Y 减拟合 Y。R² 用于描述本组拟合，不能单独证实模型、级数或外推范围。负的表观活化能不会被强行取绝对值，需按实验背景核查。

## 工程中可以改什么

| XYData | 内容 | 如何核对 |
|---|---|---|
| C、D | 温度、速率常数的原始输入 | 只有纳入点，原表中未入模记录仍在计划中 |
| E、F | K、s⁻¹ | Origin 列公式按原单位换算 |
| A、B | 倒数、自然对数 | 由公式分别引用 E、F，是原生 FitLinear 输入 |
| G | 物理原行 | 与 `rows.csv`、原表及排除名单对照 |

改动 C 或 D 后，要重算列公式并在 Origin 中更新 FitLinear。不要假定所有修改都会即时刷新。Studio 在两份独立副本上交换两个温度、改变一个速率常数，重算并保存后再次打开，核对两次原生操作和恢复值。在另一个临时测试中检查截距设置可编辑。以上动作不改交付原件。

导出报告是当次结果。若要改变温区、单位、方法或纳入的行，请更正原表副本与请求并重新运行。工程里的手工更改不会回写原始文件、文本报告或已经导出的图片。

- `delivery/` 含工程和选定图件。任务根目录的 `arrhenius.txt` 是中文分析报告，包含输入单位、选定和实际温区、各行换算、排除及残差。
- `arrhenius.json` 保留公式、拟合操作、曲线坐标、独立复算和副本检查。`plan.json` 含全表原文。编辑探针数据仅用于验证，不作为结论。
- 用 [Agent 预填](agent.md) 时可参考 [原单位请求](../examples/SIMULATED_arrhenius.json) 或 [SI 请求](../examples/SIMULATED_arrhenius_si.json)。使用 `all_temperatures: true` 或 `temperature_range_k` 二选一。`same_reaction`、`reaction_order`、`transform` 和 `fit_reason` 都需要真实的方法依据。不要直接套用示例温区。

### English quick reference

Select one first-order reaction, one temperature column and one rate column. Inspect the rows and the accepted limits in kelvin. Origin stores the four linked formula columns in the editable worksheet. The saved fit, independent calculations, two copy edits and restored original are verified separately. Treat the text and JSON reports as snapshots of the exported state. Re-run Studio to change scope or regenerate reports.
