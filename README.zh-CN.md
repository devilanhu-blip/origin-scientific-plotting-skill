# Origin 科研绘图 Skill

[English](README.md) · **v0.5.0-alpha.1** · [下载](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/releases/tag/v0.5.0-alpha.1) · [MIT 许可证](LICENSE) · [验收范围](docs/validation.md)

单个 Y 现在可按原行绘制对称绝对半宽，支持散点、折线、点线和两到三个阶段。核对每行端点后，生成可编辑的 Origin 工程和所选图件。[误差棒使用说明](docs/half-width.md) · [模拟升降温表](examples/SIMULATED_half_width.csv)。

选一份 UTF-8 CSV，核对坐标和单位，在浏览器比较三种风格。装有受支持版本 Origin 的 Windows 用户，还可以让 Studio 创建原生工作簿和图页，导出图件，并在副本上验证保存后仍能编辑。

| 想做什么 | 入口 | 成果 |
|---|---|---|
| 预览一列 X 和一至三列 Y | Studio 默认模式，Python 3.12 标准库 | 浏览器草图、数据行与计划 |
| [分段绘图](docs/ordered.md)或[线性校准](docs/calibration.md) | Studio，可加 `--native` | 段内原序，或仅选定标准的拟合参数与残差 |
| 得到可编辑 Origin 工程 | Studio 加 `--native`，需要[受测本机环境](docs/dependencies.md) | OPJU，另选 PNG、PDF 或两者 |
| [单 Y 逐行绝对半宽](docs/half-width.md) | Studio，可加 `--native` | 上下端点、原生误差棒和分段图 |
| 绘制两个带对称 Y 误差棒的系列 | [原离线 CLI](docs/offline.md)，需 Pillow | 静态 PNG，可保存和回放本机风格 |

## 先试选图，不用安装 Origin

把发布 ZIP 解压到本机可写目录。在含 `launch.py` 的目录打开 PowerShell，用 Python 3.12 运行。

```powershell
python -I -B -X utf8 launch.py --demo
```

核对内置模拟表，切换清晰、单色和汇报风格，点击“保存计划”。去掉 `--demo` 可换自己的 CSV。使用期间保留终端窗口。若没有自动打开浏览器，可打开终端显示的本机地址。刷新页面后，浏览器选入的 CSV 需要重新选择。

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

## 在 Agent 对话中使用

在支持项目 Skill 的工作区加载 [origin-alpha](.agents/skills/origin-alpha/SKILL.md)。下面是一条示例请求。

> 打开选图台，让我选时间和压力两列并比较三种风格。保留原始行序，不要拟合。确认后用本机 Origin 生成可编辑工程和 PNG，检查工程能否重开修改。

## 旧版双系列误差棒预览

以下三张图使用同一份模拟升降温数据，由独立的离线渲染器生成。该入口支持实验室风格历史与局部修改。[运行示例](docs/offline.md) · [风格复现](docs/styles.md)

| 清晰 | 单色 | 汇报 |
|---|---|---|
| ![蓝色](docs/gallery/SIMULATED-clean-offline-preview.png) | ![黑白](docs/gallery/SIMULATED-mono-offline-preview.png) | ![汇报](docs/gallery/SIMULATED-presentation-offline-preview.png) |

浏览器选入文件会在本机保存副本。`runs/`、`.origin-alpha/`、原表、机器日志和许可资料请留在本地。公开反馈请用模拟表复现。[能力范围](docs/capabilities.md) · [反馈](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/issues) · [测试与贡献](CONTRIBUTING.md) · [版本记录](CHANGELOG.md) · [安全](SECURITY.md)
