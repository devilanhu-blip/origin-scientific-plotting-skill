# 16∶9 演示图页 · Native widescreen

[操作说明](picker.md) · [本机条件](dependencies.md) · [85 mm 单栏](pdf-width.md)

**选择演示图页。** 在页面底部的“页面”菜单选“16∶9 宽屏”，也可在“图件格式”中调整。下面的指令打开模拟表和预填选项，不会自动启动 Origin。

```powershell
python -I -B -X utf8 launch.py examples/SIMULATED_sensor_channels.csv --review examples/SIMULATED_wide.json
```

“汇报”是点线风格。“16∶9”决定图页和图层尺寸，两者可独立选择。也可以从首页选择“16∶9 宽屏”样张，再将宽屏与汇报配色应用到自己的表。下图是一份另外的模拟三路表在受测环境中的 Origin 直接导出，横轴有重复观测。交付前仍须核实新表的实际排版。

![三路模拟电压的宽屏 Origin 原生图](gallery/SIMULATED-presentation-page.png)

**正式交付。** 确保受支持的 Windows、Origin 和 Python 依赖可用。宽屏模式还需要同一环境中的 [pypdf](../requirements-layout.txt) 做只读量测。`launch.py --doctor` 的 `layout_16_9` 只作预检。需要实际成果时给选图台加 `--native`，核对方案后在页面确认。支持 PNG、PDF 或两者，可编辑 OPJU 总会随原生交付保留。

### 核对哪些量

| 对象 | 本版检查 |
|---|---|
| OPJU | 在新建的 Origin 图页设置宽高，按实际水平和垂直分辨率换算比例，核对重开前后图层位置、画幅及文字设置，副本编辑后再核。工程页面宽高比相对偏差上限 0.1%。 |
| PNG | Origin 导出的像素尺寸须为 2400 × 1350。另在 1280 × 720 的投影尺寸查看文字、图例与数据。 |
| PDF | 单页、无旋转、可见页和介质框相符，保留矢量。宽高比相对偏差不超过 0.5%，实际绘制的非空文字最小字号至少 12 pt，字形边界与页边至少相隔 1 pt。 |
| 复用 | `layout.json` 记录原生页、图层、PNG 和 PDF 的量测与摘要。再次使用时核对原件、同一版图件和记录。更换页形或格式应生成新版本。 |

PNG 和 PDF 均由 Origin 导出和核验，即使只交付其中一个。宽屏没有缩放版 PDF，不使用图像拉伸。PDF 的点数可能为整数取整后的结果，例如在受测主机得到 961 × 540 pt。个别重复坐标会重合，须回到原行核对。实际字号或边距不达标时不发布该成果。自动检查不能判断所有碰撞和标注含义，仍需目检。

宽屏导出时程序为每个 PDF 单独指定 600 DPI，默认页与单栏原页按 300 DPI 导出。程序先在新目录核对本次文件，再量测版面。程序会把实际绘出的页框和图层四角同工程读回值逐一比较，容许整页取整与坐标量化合计最多 1.5 pt 的误差。实际缩小或外扩超出容差时停止交付。这项设置不改变 PNG 的交付尺寸。遇到越界、空文件或同名冲突会停止本次交付。请保留失败记录，在新的任务中重新确认，勿手工用同名旧件替换。首版仍可在[最近工作](pickup.md)里单独核对。

### Agent use

Use `page="16:9"` in a request or `--page 16:9` in the plan CLI. Keep the page choice separate from `preset`. This profile targets a physical aspect ratio, a 2400 × 1350 native PNG and the original vector PDF. It does not create a slide deck. Choosing a different layout leaves the selected observations, model, chart semantics and pen settings intact. It can change actual text sizes and plot geometry.

Within the newly created Origin page, Studio sets both dimensions with the aspect lock temporarily disabled. It then relocks them and measures the physical ratio using each axis's printer resolution. See the [Origin page object](https://docs.originlab.com/labtalk/ref/page-obj/) and [Origin graph size guide](https://docs.originlab.com/quick-help/specify-graph-size/). No printer defaults are modified.
