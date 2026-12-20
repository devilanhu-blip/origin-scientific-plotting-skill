# 用自己的表选成品

[中文首页](../README.zh-CN.md) · [Agent 操作](agent.md) · [样品与循环](cycles.md) · [工作区](start.md)

## 两份样品各有升温和降温

[原始模拟宽表](../examples/SIMULATED_phased.csv)把乙放在第 2 列、甲放在第 5 列。第 4 列是温度，第 3 列标出阶段。若要从空表体验，打开首页后选择该文件。若想直接查看已确认条件的示例，选择“双列升降温”。下面两条命令也能分别进入建议和完整预填。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_phased.csv --plan-only
python -I -B -X utf8 launch.py examples/SIMULATED_phased.csv --review examples/SIMULATED_phased.json --plan-only
```

1. **先看本表的读法。** 选“采用坐标与分组”时，核对两个样品的原列、两个阶段和四个图例。也可以只看未拆阶段的原始点。建议取自有界的原行证据，单独采用建议不会加连线、拟合、误差或完成独立性声明。未找到可信组合时仍可手选。
2. **核对原表、重合与连线。** 对不超过 40 条原记录的完整短表，可以在同一个窗口看每个观测的原行、原始 X 和 Y、同位置记录与下一原行。该窗口还列出完整原表字段。较大表仍用分页核对。只有原始采集支持组内连接时才填写依据、勾选并采用点线。
3. **用本表选成品。** 保持同一分析，比较黑白打印、论文单栏和组会汇报。可再加入日常双格式。放大看图例和重复点，选择一版再次核对。修改或采用一种用途会按已登记的对应保留局部点线设置。若此前使用自定义颜色，黑白打印前需核实颜色。
4. **保存或绘制。** 只存计划时没有工程和正式图件。要实绘，请按[原生要求](dependencies.md)在受支持 Windows 上进入原生模式，使用同一工作区重选原件与记录，确认后才由 Origin 启动新任务。原生交付包含可编辑 OPJU 和所选图件。未选的核验图另列。

这份模拟表的 8 个原始行产生 16 个观测。选点线时，每个样品的升温连接 2→3→4→5，降温连接 6→7→8→9。两次 318 K 分属不同阶段。12 对允许的相邻点中没有 5→6。即使 X 相同，原值不会被平移或平均。

### 结构边界

- 仅一个共同 X、两个不同 Y、一个独立阶段列。测量量与单位必须相符，两个或三个原文阶段各出现一个连续区间。阶段回入、额外圈次、空缺和明确相反的图例都要核实。单点段只标点。纯折线、叠加误差或拟合不在本组合内。
- 选择 `phases` 时，`column` 为阶段表头，`values` 为原序的完整阶段原文。顶层 `labels` 给出两个样品名，`phases.labels` 按样品先后，各自在采集阶段的顺序给出 4 或 6 条图例。完整请求见[示例](../examples/SIMULATED_phased.json)。切换样品顺序时核对原列、阶段与点形。
- 每段一个独立 Plot。工程工作表重复使用相同原行号来保留两个样品，`rows.csv` 的 `trace_id` 配合计划里的原轴、原行、轨迹和相邻对可追溯到对应原列。Excel 的列号相对于选区，另有实际工作表列字母。本次重开编辑测试不修改输入原件。

## 仪器文件的列名不在第一行

点“整理仪器 CSV / TXT”。先看原文，按实际导出方式选择 UTF-8、GB18030 或带标记的 UTF-16，以及逗号、分号或制表符。点左侧行号定位列名。只有单位确实单列于下一行时才勾选单位行。预览核对前置说明、字段和数值，再创建副本。编码和分隔符的首选项仅供参考。

例如，一张模拟文本以分号分隔，第 5 行是列名，第 6 行是单位，原第 2、5 列用小数逗号。Agent 可以先只读预览，再用同一原件、同一组参数及本次预览的 `proof` 生成副本。

```powershell
python -I -B -X utf8 tools/prepare_table.py SIMULATED_meter.csv --separator semicolon --header 5 --units --decimal-columns 2 5
python -I -B -X utf8 tools/prepare_table.py SIMULATED_meter.csv --separator semicolon --header 5 --units --decimal-columns 2 5 --workspace "../my-work" --confirm "<proof from this preview>"
```

上例文件名代表本机仪器模拟原件，参数按实际文件替换。`--encoding` 可选 `utf8`、`gb18030`、`utf16`。`--separator` 可选 `comma`、`semicolon`、`tab`。无单独单位行时省略 `--units`。原本使用小数点时省略 `--decimal-columns`。仅在明确小数分隔意义时指定列号。不会自动清除千分位、执行单元格公式、把“未检出”或空白改成零。

- 读取首个 1–100 物理行内的表头，支持 2–127 个原列。保留全部数据行及原列顺序。前置说明保存在原件快照，带引号的跨行备注仍为一条记录。
- 确认后在工作区 `prepared` 下新建独立目录。`original.bin` 是原文件的字节副本，`source-map.json` 记录原件摘要、选项、表头及行号映射，`values_…csv` 是选图用的 UTF-8 值表。模拟件保留 SIMULATED 标记。文件名和读取规则含本机信息，分享前应核对披露范围。
- 图上的行号对应值表，查回仪器记录请看末列“原记录行”。例如整理前第 10 行的一条记录占两行，下一条仍指向仪器第 12 行。追溯列不应当作实验量。
- **值表是独立输入。** 受管目录内核对三件，任一件被改时请用原件重新整理。原仪器文件不会被覆盖，后续变化不会自动同步。下次取回请选相应值表。显式另选普通目录中的同文副本时，不能推定此前的原件或方法依旧相同。个人工作区应保留原三件。

## Output choices

For a validated structure, review the original axes, groups and neighboring rows. A suggestion starts with scatter points. A confirmed connection stays within one sample and one phase. Compare the same validated data at the default page size, [85 mm](pdf-width.md) and [16:9](presentation.md). The screen estimates label placement. Inspect overlapping points against the original values and check the exported files before use.
