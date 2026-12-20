# 先用本表比较成品，再确认一次

[中文首页](../README.zh-CN.md) · [Picker](picker.md) · [科学条件检查](scientific-checks.md) · [样式版本](appearance.md)

## 用三路模拟信号试一遍

在完整的解压目录中运行下列命令。它会打开[三通道表](../examples/SIMULATED_sensor_channels.csv)和只写明用途的[草稿](../examples/SIMULATED_paper_draft.json)。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_sensor_channels.csv --draft examples/SIMULATED_paper_draft.json
```

1. 看**依据与原行**。第一列是编号，第二列是时间。确认三路读数都是电压，单位都是 mV，然后采用三列的比较建议。原行、量名、图例顺序仍可核对。
2. 点**并排比较**。左侧 A 固定为论文单栏。把 B 的用途选为**组会汇报**，观察图页和点形变化。若只想比较页面，可先让两边用相同点线与文件，再单改 B 的页面。窄屏使用“看 A 版”和“看 B 版”。
3. 点**放大**核对长标题、图例和近邻观测。**只比点线**把两张图放在相同大小的绘图区。回到**成品比例**再看留白和图幅。取消比较会回到进入前的选择，即便中途固定过新的参照。
4. 采用一版，等本表复核完成。默认入口的**保存计划**只写本机选择记录。需要可编辑工程时先看[系统要求](dependencies.md)，用 `--native` 打开，核对交付和分析后再确认。每次只创建采用的版本。工程内可有两张图，例如同一张读数表的原始与校正结果。

| 用途 | `--draft` 的 `purpose` | 起始点线 | 页面 | 文件 |
| --- | --- | --- | --- | --- |
| 论文单栏 | `paper` | 单色 | 85 mm | PDF |
| 组会汇报 | `talk` | 汇报 | 16∶9 | PNG |
| 黑白打印 | `print` | 单色 | Origin 默认 | PDF |
| 日常查看 | `daily` | 清晰 | Origin 默认 | PNG 和 PDF |

每项都能单改。论文单栏需要 PDF，目标是 [PDF 整页宽度](pdf-width.md)，仍须自己核对期刊要求。选中“汇报”风格卡只改变点线，选中“组会汇报”用途同时设置[宽屏](presentation.md)和 PNG。自定义颜色会保留，切到单色基准时可选择只恢复黑色，或者明确恢复整套基准。屏幕上的草图用于核对布局和数据，不能用屏幕像素量出实际毫米数。正式字形、刻度、图例位置和边距请以导出文件为准。

单栏里较长的图例可能放在标题下方，独占一块区域。预览按文字长度估计，Origin 按实际字宽决定。若仍超出版面，缩短图例或换用宽屏后再确认。请核对单栏输出的实际字号、长轴题和密集点形。

## 三种复用方式

- 从首页十张 Origin 样图中选一种外观。先看“会沿用”“适用表”“另核对”。例如黑白往返图的第二支笔带空心三角，只有新表也选了可显示点的第二个系列或阶段时才生效。实验方法、波长、拟合、半宽与校正依据仍取自本次材料。
- 按实验目标选入另一张表，重新选列。常用点线可在**实验室预设**中另存新版。勾选“保存新版时另记图页与文件格式”会在本机 `runs/preferences` 留下与外观版号关联的单独记录。新表中选回该版本，核对每个系列，再决定是否同时采用图页和格式。默认应用只取点线。请用不含实验信息的预设名。
- 用**继续上次的工作**重开原表，核对选区，取回历史选择并另存。系统仍会核实来源。手改工程的内容不自动合并。

## 证据与限制

**查看重合记录**列出当前纳入点中横、纵数值都相同的观测。按图页区分 A 和 ΔA，原行可点回源表。点距很近、短半宽被点形挡住和文字相撞仍需放大核对。表格建议使用有限的原行线索，重复读数不自动平均，编号或批次不自动作轴。真正纳入哪些点由完整核验的选择、标准名单和温区决定。

超过 2,400 行的普通共用 X 的 CSV 散点或点线，在同一会话只改外观时，可复用经核对的数据和列映射。每次重读文件比对摘要。工作簿、误差棒、分组和拟合走完整核验。保存外观或提交时都要重编全表。浏览器选入的文件在提交前还要重读原件。大表的**本机绘图响应**分别显示首次就绪、两帧回调及核验耗时，后台标签或受限桌面会影响帧回调。交付耗时在结束页单列。使用方法和本地时序记录见[隔天续用](continue.md)。

## Agent reference

Use `studio.choices.catalog()` for the same four purposes and ten gallery entries as the page. A draft may contain just `{"purpose":"paper"}`. Explicit compatible fields take priority. For example, `{"purpose":"talk","formats":["pdf"]}` starts with a wide PDF. The draft can explicitly set `page` to `origin_default`. Pass only the resolved options to `--review`, omitting the default page and `purpose`.

`style_order` is a complete one-based permutation of the baseline or pinned style slots. For two series, `[2,1]` assigns the second pen to the first selected sample. A per-series override such as `{"y1":{"symbol_size":9}}` applies after that permutation. The sample identity, data order, legend and uncertainty bindings come from the selected columns. Recheck those bindings on every new table. Neither an example nor a saved preference grants execution permission.
