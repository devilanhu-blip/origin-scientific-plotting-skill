# Origin 科研绘图 Skill

[English](README.md) · **v0.20.0-alpha.1** · [下载](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/releases/tag/v0.20.0-alpha.1) · [MIT 许可证](LICENSE) · [验收范围](docs/validation.md)

[从相似记录里找对工程和图件](docs/pickup.md)。在“最近工作”按本页目检登记筛选，核对实际生成的文件，一次下载同一版的 OPJU 和所选图件。论文版、组会版可按已核实的关系互查。补齐两组误差棒的来源和定义时，确认页会单列补充项。

选入 UTF-8 CSV 或 XLSX，核对坐标和单位，在浏览器比较三种风格。装有受支持版本 Origin 的 Windows 用户，可以让 Studio 创建原生工作簿和图页、导出图件，并在副本上验证保存后仍能编辑。所有公开样例均为模拟数据。

| 原始吸光度 | 同组端点校正后的吸光度 |
|---|---|
| ![两组原始吸光度与配体物质的量分数](docs/gallery/SIMULATED-job-raw.png) | ![两组校正值与配体物质的量分数](docs/gallery/SIMULATED-job-corrected.png) |

两图由同一个 Origin 工程导出。打开首页的 **连续变化法** 示例，查看两张原表如何匹配。乙组的两个最高校正读数并列，页面逐个列出样号和对应分数。原始图、校正图及三种内置风格均可在确认前比较。

| 想做什么 | 入口 | 成果 |
|---|---|---|
| 预览一列 X 和一至三列 Y | Studio 默认模式，Python 3.12 标准库 | 浏览器草图、数据行与计划 |
| [找回上次选择](docs/start.md) | 启动向导或最近工作 | 重新选择同内容的原件，保留原结果 |
| [按样品、条件和循环分轨迹](docs/cycles.md) | 两样品两圈，或原表结构 → 分轨迹 | 2–6 个原文组合、各组原行与连接清单 |
| [核对平行读数](docs/repeats.md) | 重复宽表或重复长表 | 原始点与计数，或均值和样本 SD、SEM 二选一 |
| [透光率换算与原值追溯](docs/optical.md) | 首页的透光率换算或透光率双表 | 核对百分数或比例、换算 A、反算或分组端点校正 |
| [配对读数表和配方表](docs/continuous.md) | 连续变化法，或选择 XLSX 的两个选区 | 一份工程、一或两张图、逐行计算与来源记录 |
| [分析一级反应的温度和速率](docs/arrhenius.md) | 图型分析 → Arrhenius | 逐行换算、活化能、残差与可编辑拟合 |
| [比较多个样品](docs/samples.md) | 原表结构 → 共用 X、按样品列分组或独立 X / Y | 每组原行、单独配对的误差棒或独立坐标 |
| [制作 16∶9 演示页](docs/presentation.md) | 可配任意内置风格 | 可编辑宽屏工程、2400 × 1350 PNG 或矢量 PDF |
| [分段绘图](docs/ordered.md)或[线性校准](docs/calibration.md) | Studio，可加 `--native` | 段内原序，或仅选定标准的拟合参数与残差 |
| [从标准曲线反算未知样](docs/inverse.md) | 首页“未知样反算”，或在“图型分析”选择 | 按原行核对质控、范围、倍数和标准不确定度 |
| [局部改色、版本回放](docs/appearance.md) | 系列细调、实验室预设 | 可复用的本机样式版本 |
| [制作 85 mm PDF](docs/pdf-width.md) | 原生模式加 [PDF 依赖](requirements-layout.txt) | 原始导出、缩放成品及尺寸记录 |
| 得到可编辑 Origin 工程 | Studio 加 `--native`，需要[受测本机环境](docs/dependencies.md) | OPJU，另选 PNG、PDF 或两者 |
| [单 Y 逐行绝对半宽](docs/half-width.md) | Studio，可加 `--native` | 上下端点、原生误差棒和分段图 |
| 使用旧版双系列预览 | [原离线 CLI](docs/offline.md)，需 Pillow | 静态 PNG，可保存和回放本机风格 |

## 双样品误差棒示例

![同一横轴下两组模拟数据各有自己的绝对半宽，来自 Origin 导出](docs/gallery/SIMULATED-dual-width.png)

打开[模拟表](examples/SIMULATED_dual_width.csv)和[对应的选择](examples/SIMULATED_dual_width.json)。表中甲在前，图例按选择顺序先乙后甲。两组在 1 秒处各有两次记录，重合处可逐行查看端点。

## 先检查环境

把完整发行包解压到本机可写目录，用准备运行选图台的 Python 3.12 执行以下命令。检查全程不启动 Origin。请分别看离线、原生和版式结果。[诊断指南](docs/diagnostics.md)

```powershell
python -I -B -X utf8 launch.py --doctor
```

## 先试选图，不用安装 Origin

把发布 ZIP 解压到本机可写目录。在含 `launch.py` 的目录打开 PowerShell，用 Python 3.12 运行。

```powershell
python -I -B -X utf8 launch.py --demo
```

核对内置模拟表，切换清晰、单色和汇报风格，点击“保存计划”。去掉 `--demo` 可选自己的 CSV、XLSX 或内置示例。使用期间保留终端窗口。若没有自动打开浏览器，可打开终端显示的本机地址。刷新页面后，浏览器选入的表格 需要重新选择。

## 确认后调用 Origin

本版原生连接层限定 Windows x64、64 位 CPython 3.12、已安装激活的 Origin 2026b **10.3.5.243**，需要微软雅黑等本机中文显示条件。其他构建会在原生激活前阻断。[依赖说明](docs/dependencies.md) · [操作和验收](docs/studio.md)

```powershell
python -m venv .venv
$py = (Resolve-Path '.venv/Scripts/python.exe').Path
& $py -I -m pip install --only-binary=:all: -r requirements-native.txt
& $py -I -B -X utf8 launch.py --native examples/SIMULATED_independent_observations.csv
```

选择 `经过时间 [s]` 和 `相对压力 [kPa]`，核对表头、单位与图件格式，点“用 Origin 绘制”并确认。已有 Origin 会话时不会继续。结果保存在 `runs/<本次目录>/delivery/`。程序会重开副本、修改一个 Y 值和轴标题、另存重开后检查，再确认原工程未被改动。使用前还需实际查看 PNG 和 PDF。

![模拟压力表的 Origin 原生散点图](docs/gallery/SIMULATED-native-scatter.png)

图为 [12 行模拟 CSV](examples/SIMULATED_independent_observations.csv) 的 Origin 原生导出，3 秒处保留两个压力读数。无拟合、连线和误差棒。

需要单栏测试时，在同一环境另行安装 [PDF 依赖](requirements-layout.txt)。选“图件格式 → 图页规格 → 85 mm”。[查看测量方式和排版示例](docs/pdf-width.md)

## 在 Agent 对话中使用

将完整发行目录作为工作区打开。告诉 Agent 实验变量、已知方法和想要的图件即可，让它负责准备选项。以下命令可以直接打开一份预填好的模拟方案。

```powershell
python -I -B -X utf8 launch.py --once examples/SIMULATED_half_width.csv --review examples/SIMULATED_cycle_selection.json
```

默认仅预览和保存计划。需要原生工程时，在受支持的环境加入 `--native`，在页面核对后确认。一次性任务结束后，Agent 按最后一条 JSON 回执中的本机路径和摘要检查交付。[交接示例](docs/agent.md)

在支持项目 Skill 的工作区加载 [origin-alpha](.agents/skills/origin-alpha/SKILL.md)。下面是一条示例请求。

> 打开选图台，让我选时间和压力两列并比较三种风格。保留原始行序，不要拟合。确认后用本机 Origin 生成可编辑工程和 PNG，检查工程能否重开修改。

## 旧版双系列误差棒预览

以下三张图使用同一份模拟升降温数据，由独立的离线渲染器生成。该入口支持实验室风格历史与局部修改。[运行示例](docs/offline.md) · [风格复现](docs/styles.md)

| 清晰 | 单色 | 汇报 |
|---|---|---|
| ![蓝色](docs/gallery/SIMULATED-clean-offline-preview.png) | ![黑白](docs/gallery/SIMULATED-mono-offline-preview.png) | ![汇报](docs/gallery/SIMULATED-presentation-offline-preview.png) |

浏览器选入文件会在本机保存副本。`runs/`、`.origin-alpha/`、原表、机器日志和许可资料请留在本地。公开反馈请用模拟表复现。[能力范围](docs/capabilities.md) · [反馈](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/issues) · [测试与贡献](CONTRIBUTING.md) · [版本记录](CHANGELOG.md) · [安全](SECURITY.md)
