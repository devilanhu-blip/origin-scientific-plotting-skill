# 从原表核对实验条件

[选图台](picker.md) · [系列外观](appearance.md) · [Agent protocol](agent.md) · [工作簿](workbooks.md)

选图台保留原始行和样品标识。可识别的实验证据与所选操作冲突时，先查看提示中的列、原行、实测值及所需条件。按提示回到数据列或分析设置，修改选择后重新检查。请勿为了得到一条曲线，直接删掉有冲突的记录或重命名不合适的列。

## 例一　哪些行是标准

用 `python -I -B -X utf8 launch.py` 打开首页，选择“标准曲线”。示例是模拟数据。先查看原表的角色列，再在“图型分析”核对纳入规则。

- 混合表按角色原文筛选。未知样和质控样即使填有浓度也不能据此当作标准。只有实际全为标准的表才选“我确认每行都是标准”。如果两个标签仅差空格，要核对名单，不能直接归并。
- 线性拟合必须有依据。确认波长、参比等测量条件适用。若收到冲突提示，先核对原始记录。只需查看已确认的标准点时可单独选择“仅看标准点”。
- 同一标签可能有不同实验含义。请核对物理量和原表列，不要只比较拟合系数。

## 例二　两组误差不能换位

在[两个样品各有半宽的示例](samples.md)里，乙样在图例第一位。重新排序时，数据、图例和半宽必须属于同一样品。首点应为 −0.10 ± 0.25 mV，应能核对到同一原行的响应与偏移量。第二个样品从 0.20 ± 0.05 mV 开始。

只接受给出的对称绝对 Y 偏移量。上端点、未换算的相对量、X 半宽和统计量名称不能直接充当 Y 偏移量。需要其它方向、估计方法或单位变换时，先核对实验方法并单独处理。相同单位不代表相同物理量。手工另选列后，重新确认样品与局部外观。

## 例三　量纲相同也可能算错

[Arrhenius](arrhenius.md) 的原始速率必须是同一反应的一级速率常数 k。若输入列保存的是 `1000k`，先核实倍率并给出有来源的原值列。常量倍率不会改变这类线性拟合的斜率，却会改变指前因子。请同时核对温区、原始值、换算列、活化能与指前因子。

[连续变化法](continuous.md)是有边界的 Fe³⁺–钛铁试剂任务。异体系不要沿用该专案。配方与读数按原文配对，参比不能取同值的批号来代替。校正要求实际端点和共同测量条件。若只做原始图，请单独明确选择并核对提示。

如果两种储液的列名仅为代号，在配方选区下方填入原始方法记录中的实际对应，例如 `P = Fe³⁺，Q = 钛铁试剂`。这个字段对应 `job.species_basis`，仅在材料确有该映射时使用。已选用另一金属或其他配体时，应更换任务，不能用一段声明覆盖明确冲突。原始图和校正图都要核对物种。

## 多段与重复

交错记录须明确按样品分组。不同循环之间需断开时，不能把整组连续相连。请保留真实采集顺序，核对每一段的边界。重复 X 可以是回程或重复读数，不自动删除、平均或推断为独立重复。

## 同一原表改顺序

先选择列和图例。使用“调换两个样品”或相邻换位按钮，核对图例、原数据列、半宽列和有效画笔。已确认的同一来源内，能匹配的样品会携带其当前图例和外观。[换位后](composition.md)，基准画笔按原列身份重排，手工微调独立保留。切换风格可更新未手调的颜色、形状或大小。按“恢复基准”才改用新顺序下的基准颜色。无法唯一对应的微调要先选定映射，或者明确放弃。变更图型或系列数还需重新检查适用性。跨表使用实验室样式依然需要指定目标，不能拿相似的列名证明不同文件是同一样品。

## Limits and recovery

Checks operate on explicitly supported fields, units, identifiers and statements. They cannot know that an arbitrary measurement is valid or interpret every language, abbreviation, synonym, method or instrument convention. Check the original rows and the operator's method before confirming. When filing a report, reproduce with synthetic data only.

A file hash confirms bytes. It cannot establish scientific intent. Input changes can invalidate the selected operation. After fixing a conflict, check which rows are included and what will change before a fresh confirmation. Old plans are rebuilt against current rules. A file or a previous confirmation cannot grant authority to start Origin.
