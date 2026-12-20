# 连续变化法 · 配方与吸光度双表

这条工作流用于核对同一测量条件下两组 Fe³⁺–钛铁试剂模拟数据。它把原始吸光度 A 与选择性计算的 ΔA 分成两张图。程序只显示观测到的点。真实实验须先对照当次方法、仪器原始记录和配制记录。

如果读数尚为透光率，使用另一份[透光率双表示例](optical.md)，先算 A，再选择是否逐组校正。换算版工程的 U 列才是原始读数，B 列由公式生成。下文表格和试改步骤针对已取得 A 的示例。

| 原始 A | 以各组实测端点校正的 ΔA |
|---|---|
| ![两组模拟原始吸光度](gallery/SIMULATED-job-raw.png) | ![两组模拟端点校正](gallery/SIMULATED-job-corrected.png) |

## 在本机试一次

在含 `launch.py` 的完整解压目录运行 `python -I -B -X utf8 launch.py`，点 **连续变化法**。用 **并排看两图** 核对同一批样品，或点 **并排比较**，切换原始 A 或校正 ΔA 比较两种点形。采用一个风格后，两张图的同组样式保持一致。选 **图件格式** 决定 PNG、PDF 或两者。常规页、[85 mm 单栏](pdf-width.md)和 [16∶9 宽屏](presentation.md)可独立组合。保存计划不会启动 Origin。

首页提供 **下载连续变化法双表示例**。也可以用以下命令新建一份同内容的工作簿，并用[完整模拟请求](../examples/SIMULATED_job.json)进入页面。

```powershell
python -I -B -X utf8 tools/pair_tables.py SIMULATED_continuous.xlsx --example
python -I -B -X utf8 launch.py SIMULATED_continuous.xlsx --review examples/SIMULATED_job.json
```

要生成工程，在[受支持的 Windows 环境](dependencies.md)运行第二条命令时加上 `--native`。检查配对结果和端点，确认后再由 Origin 导出。脚本拒绝覆盖已有文件。

## 准备两张表

| 表 | 示例区域 | 核心内容 |
|---|---|---|
| [读数](../examples/SIMULATED_job_readings.csv) | 读数，C4:H26 | 组别、样号、吸光度 A [1]，做校正时还需波长 [nm]、参比，可带备注 |
| [配方](../examples/SIMULATED_job_recipes.csv) | 配方，C4:I26 | 组别、样号、金属和配体的加入体积 [mL]、两种储液的物质的量浓度、定容体积 [mL] |

两张表须位于本机同一个工作簿的不同可见工作表。使用[原始字面值区域](workbooks.md)。样号有前导零时应以文本保存。仅靠 Excel 显示格式补零的数值不等于文本 `01`。同组的 `01` 和 `1` 是两个不同键。不同组可以各有一个 `01`。遇到重复、空键或只在一侧出现的键，保留原表并依据原始记录核对，不按位置、排序或相邻行补配。

有两份分开的 UTF-8 CSV 时，先在本机执行一次转换。输出路径在前，读数、配方按这个顺序提供。

```powershell
python -I -B -X utf8 tools/pair_tables.py combined.xlsx --csv readings.csv recipes.csv
```

转换保留两表原始字符串，每张表末尾增加原 CSV 物理起始行号，区域上方记录该 CSV 的 SHA-256。命令返回建议区域。Studio 此后读取和锁定新工作簿。原 CSV 改动后应生成另一个工作簿，重新选入。请勿将导入副本、含真实数据的工作簿或任务目录加入公开提交。

## 核对方向与物质的量

1. 打开工作簿，勾选 **连续变化法**，先选择读数表和含表头的读取区域。已有主表时，可从 **原表结构** 进入。
2. 在“数据列”指定原始组别、样号、吸光度和适用的测量条件。再选配方区域，点击 **读取配方**。可用 **匹配同名列** 帮助填写，之后逐项核实。不要从列位置推断储液的身份。浓度可用 mol/L、mmol/L、mM。体积统一为 mL。
3. 在 **图型分析** 指定横坐标为配体或金属物质的量分数。图下表格可逐项追踪样号、两张表的物理行号、输入和计算。两组各自检查定容体积和总物质的量是否一致，组内允许的相对偏差为 10⁻⁹。两种加入体积之和不能超过定容体积。浓度及定容须正，加入体积允许为零。每组至少需要三种不同的组成。
4. 先检查原始图。要校正时明确选择 **原始 A 与校正 ΔA 两张图**。填入本次方法依据，再确认相同波长、参比与各组的端点适用性。条件缺失、有冲突或端点不唯一时不能进行校正。可以明确改选仅原始图，按警示核对其中仍可使用的观测。请勿把不同条件的原始读数直接作为同一实验的校正结果。

连续变化法考察固定总浓度条件下响应与组成的关系，参阅 [Harvey 的分光光度分析说明](https://chem.libretexts.org/Courses/Northeastern_University/CHEM_1000%3A_General_Chemistry/10%3A_Spectroscopic_Methods/10.3%3A_UV_Vis_and_IR_Spectroscopy)。本例固定金属 M 和配体 L 的储液浓度，按每行配制体积单独求物质的量。计算前统一为 mol/L 和 L。

```text
n_M = c_M × V_M                 n_L = c_L × V_L
x_L = n_L / (n_M + n_L)        x_M = n_M / (n_M + n_L)
A₀(x) = (1 − x) A(0) + x A(1)
ΔA = A − A₀
```

A₀ 是本例指定的线性端点基线，只有实际方法支持时才采用。每组使用各自的实测 A(0)、A(1)。选金属分数时，两端的含义随横轴对调。每个样品的 A、A₀ 和 ΔA 应保持一致。只知道吸光度和样号时，不能反推出配制关系。

**随包核对题**　乙组 06 号在读数表第 16 行，配方表第 5 行。金属 4 mmol/L × 2.50 mL 和配体 2 mmol/L × 5 mL 各为 10 μmol。配体占合计加入体积的 2/3，物质的量分数为 0.5。本组两端为 0.080、0.180，故 A₀ = 0.130，ΔA = 0.620 − 0.130 = 0.490。07 号在 x_L = 0.6 处也为 0.490。换成金属分数后，06 与 07 的横坐标分别为 0.5 和 0.4。两组校正端点完全重合，内点也可能重合。核对表保留全部样品，未平移点位。

程序按实际观测列出最高点，标记并列与端点情况。有限间隔、平顶或多个并列读数不能支持唯一配位比结论。单波长组成图不提供光谱扫描信息。这里不做峰位插值、配位比推断或稳定常数计算。关于在其他体系中使用 Job 图推断化学计量的局限，可参阅 [Ulatowski 等的研究](https://pubs.acs.org/doi/10.1021/acs.joc.5b02909)。实际体系仍以本次实验方法为准。

## 工程、图件和报告

- `project.opju` 仅含一个本次任务工作簿。`StudioGraph` 为原图，明确选择端点校正时另有 `Corrected`。两个图页各含两组散点。原始读数的组内次序、重复值和零值保留。
- 导出文件为 `graph.png` 或 `graph.pdf`。选择校正时，另一图同格式命名为 `corrected.png` 或 `corrected.pdf`。`delivery` 只含工程与选择的图件。原生任务另保留 PNG、PDF 供核验。两页分别核对尺寸与文件摘要。
- `job.txt` 是人可读的记录。`job.json`、`plan.json`、`rows.csv` 和 `evidence.json` 用于核对样号、原始行、配料数值、单位、条件、算式、图形及编辑检查。报告是导出时的快照。

| XYData 工程列 | 内容 |
|---|---|
| A、B | 选定分数、原始吸光度 |
| C、D | 已校正时为本组 A₀ 和 ΔA，仅原图时为金属和配体分数 |
| E、F | 图例顺序编号、读数表行号 |
| G、H | 金属和配体的物质的量，μmol |
| I、J | 统一到 mmol/L 的两种储液浓度 |
| K、L、M | 两种加入体积、定容体积，mL |
| N、O、P | 配方行号、带引号的组别和样号原文 |
| Q、R | 波长和参比记录 |
| S、T | 总物质的量、定容后的总浓度 |

两页都绑定该工作表的 X，原始图读取 B，校正图读取 D。副本测试覆盖内部观测修改和原件恢复，校正任务另测端点传播。有两个不同内点时还互换两份体积输入，核查横轴和两图的联动。这些测试记录不参与结论。手工编辑后需重算工作表。改变样品归属、原始配方、方向、端点、测量条件或行集时，应重新核对并生成任务。不得把旧附件当作修改后导出的结果。

## Agent handoff

Use the [example request](../examples/SIMULATED_job.json) with the complete checkout. The primary `sheet` and `cell_range` select readings. In `job`, select the second sheet and range with `recipe_sheet` and `recipe_range`. Bind the original column headers under `reading` and `recipe`. Confirm the order of exactly two `groups` and supply matching top-level `labels`. Select `fraction` as `ligand` or `metal`. The raw request uses `baseline: "none"` and omits both `confirm_baseline` and `reason`. Correction uses `baseline: "endpoints"`, an explicit `confirm_baseline: true` and the operator's `reason`.

Verify the hash of the workbook and both area digests. Check each endpoint and an interior point in each group against the recipe, including units, group text, sample text and both original row numbers. Verify both plot bindings and both output images. Reopen the same workbook to revise the style in a fresh directory. Do not infer a fitted species ratio from a discrete maximum.
