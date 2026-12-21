# 从草稿到可重做的 Origin 图件

[简体中文](../README.zh-CN.md) · [English](../README.md) · [Agent](agent.md) · [模板与颜色](appearance.md)

先看[用途、成品比例与重合记录](composition.md)。若需要保留两组半宽，或要论文和组会各一版，可先[用一张表练习核对和取件](requirements.md)。

## 一张表，两份草图，一次确认

从本机 Python 3.12 打开选图台。输入材料与运行结果均保存在本机。需要可编辑原生工程时，先查[本机要求](dependencies.md)。

```powershell
python -I -B -X utf8 launch.py
```

- **有数据。** 从首页选择或拖入 UTF-8 CSV 或 XLSX。工作簿要选可见工作表及包含表头的矩形值区，本机会保留整本副本。确认已获准处理所选文件。
- **有喜欢的效果。** 切换首页的 Origin 历史样张，点“用我的表试这个外观”。只带入适用的内置基准和点线选择。新表的阶段、测量值、标准角色、连线依据和误差含义仍需自己核对。某些图型没有对应的点或线，页面会按当前图型提供选项。
- **有一部分明确选择。** 让 Agent 把已知内容带入草稿。可直接在本机试用下列示例。两条命令分别展示待选列和仅查看标准点。示例均使用模拟数据。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_sensor_channels.csv --draft examples/SIMULATED_print_draft.json
python -I -B -X utf8 launch.py examples/SIMULATED_calibration.csv --review examples/SIMULATED_standards.json
```

先核对建议卡的列名、单位及原始行。建议基于表头和列值类型，有可能遗漏或判断不准。多个系列共用坐标时，请确认物理量相同。阶段是连续行区间，样品交错需另行处理。连线要确认顺序和依据。选择“仅看标准点”时，名单之外的行保存在来源记录中，图与计算行表只含纳入点，未创建拟合。需要拟合时再选择“线性标准曲线”并提供依据。

## 比较时怎么操作

点“并排比较”，A 固定进入时的选择，B 是可调整的另一版。窄屏用“看 A 版”和“看 B 版”切换。数据、图形意义和坐标范围一致。试换黑白打印和汇报，或在 B 的“系列细调”只改一条线。可撤销、重做、恢复基准，也可把当前 B 固定为新参照。取消会返回初始选择。比较期间不启动 Origin，采用一版后将重新编译来源和选项。

| 黑白点线与给定误差 | 汇报点形示例 |
| --- | --- |
| ![Origin 单色分段模拟图](gallery/SIMULATED-mono-cycle.png) | ![Origin 三路模拟响应](gallery/SIMULATED-talk-channels.png) |

两幅为不同模拟表的实绘。汇报风格调节点和线，页面尺寸需单独选择。选中卡展示生效的点线，其他卡展示基准。可在“实验室预设”检查每个位置将分配给哪一列或哪一段，必要时手动调换目标，不能让两组占用同一目标。样品名和实验条件不写入风格库。

浏览器草图用于核对。密集记录在本机使用内存中的栅格绘图层，仍遍历全部观测。试换风格时先显示临时效果，校验完成后才允许保存。不要依据浏览器草图判断最终毫米数或字体大小。大表可在“本机绘图响应”查看最近切换的本地耗时，后台浏览器的帧调度可能明显慢于前台。

## 从上一版继续

如果只需取回成品，请先[按目检登记和实际格式找工程](pickup.md)，不用重做原图。

还可以在[最近工作](start.md)按图型、方法、样品和上次改动辨认记录，检查成品并关联相同内容的改名原件。

“保存计划”仅保存本地记录。用 `--native` 开启原生模式后，只有最终确认才启动本机 Origin。结果页显示的是本次 Origin 导出的 PNG，可能只是核验图。实际交付以 `delivery` 为准。仍须核对真实 PNG 和每页 PDF。

用同一个入口、同样的原件和选区，打开“本表历史版本”。也可以使用已完成任务的编号。下例中请替换尖括号内的整个占位值。首次用文件选择器选入的表，后续仍要用选择器重新选入原件。下例用于直接以文件路径打开的任务。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_sensor_channels.csv --resume "<本机任务编号>" --native
```

历史仅包含当前运行目录中已完成且附有 `published.json` 的任务。原件、选区、交付物、制图规则或预设与记录不符时不恢复。取回选择只提供新一轮草稿或预填，需要重新确认。原始项目和手工修改均不被新版本覆盖。第二版从原材料重建，不合并手工改图。保留整份私有目录，切勿将记录、路径、样品及实验资料发到公共问题区。

## Agent integration

`--draft` accepts incomplete scientific selections, `--review` takes a full request and `--resume` requires the ID of a verified run and the reselected source. Choose one route. Typed requests cannot provide paths, execution grants or a past near-role approval. Suggestions are proposals. Previewing a variant issues no submit token. Show the last adopted selection before native execution.

For a revision, the new private publication records the earlier ID, plan and publication checksums and which groups changed. A new receipt and the new directory are required for each revision. Existing files, an identical checksum of the plan or a cached preview alone do not establish native execution. See the [handoff protocol](agent.md).
