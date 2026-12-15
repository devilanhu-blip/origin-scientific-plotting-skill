# 实验室预设与局部修改 · Working with styles

[Studio guide](studio.md) · [Excel 选区](workbooks.md) · [PDF 单栏测试](pdf-width.md)

## 先改一条，再保存版本

1. 运行 `python -I -B -X utf8 launch.py`，选择 **三系列对比**。核对时间和电压。右侧选中卡展示当前实际笔型，其他卡展示内置基准。绘图记录不超过 1,000 行时，缩略图使用全部点。超过时卡片只展示点线图例，保留完整主预览和计划。窄峰和局部重叠请核对主图与原表。
2. 选择 **系列细调**，把目标改为样品乙。尝试紫色、实心方块和 9 pt。甲和丙应当保持原样。点 **还原本系列** 只取消这一条的局部修改。换内置基准会取消预设引用，保留兼容的局部改动。若要清除这些改动请点 **恢复基准**。也可以先做[并排比较](picker.md)，再决定采用哪一版。
3. 进入 **实验室预设**，取一个不含实验信息的显示名，点击 **保存新版**。同名再次保存会追加版本。选择一个版本，核对各系列外观后点 **应用版本**。当前选择会绑定编号与摘要，其他版本不会被覆盖。
4. 选 **图件格式** 决定交付 PNG、PDF 或两者。**保存计划** 只保存离线记录。若以 `--native` 启动，点击 **用 Origin 绘制** 后还需复核摘要。每次绘制都会从已核对的数据重建新项目，之前在另一份工程中的手工编辑不会自动合并。

有误差棒时，调整主系列颜色会同步改变该系列误差棒。完全相同、无法辨认的两组外观会被拒绝。单色图尤其需要核对各系列能否从点形或线型区分。图例和点形仍需在最终图件中查看。

可在保存时[另记图页与图件格式](composition.md)，应用时须自行勾选。仅回放预设不会更改当前交付。

## 改版的明确操作

只改已有方案的外观时，重新指定相同基准不会清空微调。改变数据列、系列标签、阶段或误差绑定时请重新检查每一条对应关系。同一原表换序可按原始身份[保持外观](scientific-checks.md)。目标不明时须核对映射或放弃旧微调。库中的损坏版本与依赖它的后续版本不可用，完整的其他系列仍然可以列出。

- `revise_plan(plan, {"preset": "talk"})` 切换内置基准，保留兼容的逐系列覆盖。
- `revise_plan(plan, {"reset_style": True})` 明确恢复当前内置基准。不要同时传微调或预设引用。
- `revise_plan(plan, {"page": "origin_default", "formats": ["png"]})` 明确撤销先前的单栏或宽屏。完整请求使用默认页时省略 `page`。

改版成功后逐项核对系列设置。相同的外观摘要不能替代对原表、样品和图义的核实。

## What the library stores

- Every edition is an append-only local JSON file under `runs/styles/`. A reference contains `id`, `version` and `sha256`. The actual style slots and compatibility fields are stored with the local display name. Do not publish this folder.
- The library does not save file paths, sample names, axis quantities, units, scientific methods, phase labels, raw values, model settings, measurement definitions, output formats or PDF width. Use a neutral display name.
- Apply a saved edition explicitly on a different input. It assigns styles in selection order. Plot kind, series count, presence of a fit and presence of error bars must match. Review the mapping again when you reorder columns or phases.
- Keep the edition files for replay. Use the same project folder or preserve the complete private style library separately when upgrading. The version number alone cannot identify a style if the file is missing or its digest changes.

## Agent API

Use `y1`, `y2`, `y3` for ordinary series and `s1`, `s2`, `s3` for phases. Scatter markers accept circle, square or triangle, solid or open fill, and integer sizes from 2 to 20 points. Lines support solid, dash and dot at widths from 0.5 to 5 points in half-point steps. An optional `fit_line` has color and width, with a solid stroke only. A hex color must include six RGB digits. Almost-white colors are restricted on the white background.

```python
from studio.agent_entry import prepare, revise_plan

src = "examples/SIMULATED_sensor_channels.csv"
base = prepare(src, {
    "data_kind": "SIMULATED", "x": "时间 [s]",
    "y": ["通道 A [mV]", "通道 B [mV]", "通道 C [mV]"],
    "y_quantity": "电压", "labels": ["甲", "乙", "丙"]
})["plan"]
revised = revise_plan(base, {
    "style_overrides": {"y2": {"color": "#7836AB", "symbol": "square",
                               "fill": "solid", "symbol_size": 9}}
})["plan"]
for key in ("data_analysis", "chart_semantics", "delivery"):
    assert revised["digests"][key] == base["digests"][key]
assert revised["appearance"]["series"][1]["color"] == "#7836AB"
```

For explicit library operations, use `Studio.save_style(session, plan_id, name)` on a current offer, then `list_styles()` and `read_style(ref)`. Pass a complete `style_ref` to the next offer. If both a preset and a saved reference are supplied, their baseline must agree. When the chosen format or data mapping changes, inspect the replacement offer before confirming it.
