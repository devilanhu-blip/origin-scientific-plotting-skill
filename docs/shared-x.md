# Two or three series on one scatter graph · 多系列散点图

**Shared-X scatter profile.** Use one X column and two or three Y columns from the same UTF-8 CSV. A shared Y axis requires a common physical quantity and unit. Select a single series to use the original P1 workflow.

## 试用方法

先核对各列原始表头与量级。共同单位框只用于标注，不改变数字。`mM` 与 `mmol/L` 表示同一量级，`μM`、`µM`、`uM` 和 `μmol/L` 表示另一量级。不能把数值 1 mM 和 1000 μM 直接放在标为 mM 的同一轴上。有冲突时保留原表，按明确的换算规则准备一致的数值副本或分开绘制。无法识别的单位应查实验方法。

The picker checks the supplied unit against each recognized header, including any half-width column. It recognizes common full-width spellings and checks prefixed molar labels such as `nM` and `pM`. A shared label never converts the values. Confirm the quantity and the original scale, especially for notation outside this vocabulary.

完整保留原表头。全角括号和部分全角单位按等效写法比对，角色原文仍然逐字匹配。多个冲突单位、疑似单位或单独的 `M` 有歧义时，请从原始方法核实后准备带明确量名与单位的副本。此检查只覆盖受测写法。

在含 `launch.py` 的目录运行。默认仅用本机浏览器预览。也可从选图台首页选择“体验三系列”。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_sensor_channels.csv
```

需要本机 Origin 实绘时，在符合[原生环境要求](dependencies.md)的解释器中运行。

```powershell
python -I -B -X utf8 launch.py --native examples/SIMULATED_sensor_channels.csv
```

1. 用[模拟三通道表](../examples/SIMULATED_sensor_channels.csv)对照坐标。时间列是 X，三个通道的 Y 均表示电压，单位 mV。编号列不参与。
2. 选择“两系列”或“三系列”。按要显示的图例顺序逐条选 Y，确认共同 Y 量名和单位。图例应能对应实际样品或通道。图例最多 10 个全角或 20 个半角字符，不要填重复名称或 Origin 排版指令。
3. 比较清晰、单色和汇报。三系列依次使用实心圆、空心方块、实心三角，两个系列只用前两种。看清第一个图例对应的列，选列次序可以与原表不同。
4. “保存计划”只记录离线方案。原生模式下选“用 Origin 绘制”，核对系列总数、每个 Y 的原列号、标签和点形，确认后等待完成。交付的工程在 `runs/<run>/delivery/`，原生图例置于绘图区外。
5. 使用前打开 PNG 和 PDF 目检。在工程副本中核对各系列引用。只改风格时确保源表与图例映射未变，新结果应在另一个目录。

## Offline plan from a terminal

Use the source path first. Pass all selected headers after one `--y` and give the same number of labels. The example below intentionally plots C before A. It prints a plan without calling Origin.

```powershell
python -B -X utf8 -m studio.agent_entry examples/SIMULATED_sensor_channels.csv --data-kind SIMULATED --x "时间 [s]" --y "通道 C [mV]" "通道 A [mV]" --y-quantity 电压 --labels 样品丙 样品甲 --preset mono --formats png pdf
```

The source-row table contains `source_row,x,y1,y2` and, where applicable, `y3`. The native workbook binds each plot to the shared X and its chosen Y in that order. The machine test changes only the first Y value and the X title on a verification copy. It checks the saved edit, other series, original project, outputs and session cleanup.

## Scope

A missing value in any selected column blocks plotting. Duplicate axes, conflicting units, four series, ambiguous or duplicate legends and unsupported analysis settings cannot be silently accepted. This scatter example does not sort, connect, average or resample data. See [ordered graphs](ordered.md) for explicit connections. Check that the selected columns really describe the same quantity. Matching unit strings alone cannot establish this. Two points at exactly the same coordinates may visually coincide. For more than 200 rows, the complete bound columns are compared and direct plot-range reads are sampled at the first, middle and last rows.

[Main workflow](studio.md) · [Compatibility](capabilities.md) · [Validation](validation.md)
