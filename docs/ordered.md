# Ordered graphs and separate phases · 原序图与分段

Run `python -I -B -X utf8 launch.py examples/SIMULATED_cycle.csv` for the browser preview. Add `--native` for the [supported Windows installation](dependencies.md). Connect only if successive observations should be linked. Choosing a different graph type or changing the axes requires a new confirmation.

1. 在“图型与顺序”里明确选择散点、折线或点线。散点不会连线。选择折线或点线时要提供依据并确认原序连接，不会自动按 X 排序。
2. 单 Y 的“单列分段”提供按阶段列建议或手动分两段、三段。核对每段的原始记录起始行和末行以及图例。首尾均计入，段间不重叠、不遗漏。每段至少两条记录。含引号内换行的 CSV 以每条记录起始物理行号为准。
3. [模拟表](../examples/SIMULATED_cycle.csv)的 X 为温度，Y 为电压。升温用第 2–6 行，降温用第 7–11 行。320 K 的两个读数属于不同阶段。每段有 5 个点，折线或点线各有 4 条相邻连接，转折处没有第九条线。
4. 多 Y 同图时，图例对应不同 Y 列，每列按相同 X 和原序作图。多列与单列分段互斥。[多系列工作流](shared-x.md)。

The worker verifies each Plot's physical worksheet bounds, X and Y column references, type and styles after saving. It checks native connection and sorting settings for connected data. The visual check must also cover duplicate X, the separation of stages, legend order and clipping. A line is a visual guide only.
