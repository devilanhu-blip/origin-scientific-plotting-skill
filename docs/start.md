# 首次打开与日后取件

想从模拟实验开始时，点 [透光率换算或透光率双表](optical.md)。前者可以逐个回查未知样和质控，后者可核对不同工作表的样号、配方和两组端点。

[中文首页](../README.zh-CN.md) · [English](../README.md) · [本机检查](diagnostics.md) · [图页选择](composition.md)

[保存未完成草稿、取回快照、按样品借点线和最小分享清单](continue.md)

## 第一次启动

1. 取完整发行 ZIP，核对校验文件，解压到独立目录。在 Windows 双击 [Start-Studio.cmd](../Start-Studio.cmd)。它寻找可用的 CPython 3.12，先尝试 `py -3.12`，再尝试 `python`。需要使用已有虚拟环境时，请在该环境中运行下面的命令。也可只为当前终端设置 `ORIGIN_STUDIO_PYTHON`，值为可信解释器的完整路径。
2. 向导列出本机预览、Origin 工程、单栏和宽屏的预检结果。按回车进入离线模式。输入 `2` 可启用原生确认。缺少原生条件时，保留已给的表和选项并先离线试用。输入 `3` 可改本次工作区，`4` 可指定一个只读旧目录，`Q` 退出。
3. 预检不检查许可，不安装包，不终止已有进程。保留终端窗口，浏览器里可点**环境与目录**查看本次使用的解释器、依赖、注册状态和本机结果位置。若首次只保存计划，下次在满足[原生要求](dependencies.md)的环境重新打开同一个工作区，取回本版后确认。

```powershell
python -I -B -X utf8 launch.py --start
```

若没有合适的 Python，先查看[受测条件](dependencies.md)。浏览器页面仅在本机回环地址工作。不要把会话链接发给别人。纯命令行的 `--native` 是明确要求原生环境的入口，缺少必要模块时会直接报告并停止。只想查看元数据可单独运行 `launch.py --doctor`。

## 选择一个可长期使用的目录

| 入口 | 工作区位置 |
| --- | --- |
| 启动向导 | 默认是解压文件夹旁的 `OriginStudio-workspace`。可在终端改选 |
| `launch.py` 直接启动 | 保留旧用法，默认是发行目录内的 `runs` |
| `--workspace "我的结果"` | 使用指定的本机目录。相对路径按启动命令所在目录解析 |
| `--archive "上一次的 runs"` | 同时接入一个只读旧目录，旧档案和写入位置要分开 |

这两个目录要选择**包含任务文件夹的上一级**，不要选单个任务、磁盘根、程序目录或指向其他位置的链接。选不具备写权限的目录时，向导会提示改选。运行前核对提示的实际路径。不会修改工作站配置或把旧档自动搬到新版本。下例使用同一套输出位置，不要求每次移动数据。

```powershell
python -I -B -X utf8 launch.py --workspace "../我的结果" --demo
python -I -B -X utf8 launch.py --workspace "../我的结果" --archive "../旧版/runs"
```

只在本人受控的本地目录使用。浏览器导入会留下一份 `imports` 副本。每个成功任务另存输入快照、确认、数据行表和计划。选择 XLSX 的局部值区也会保存整本工作簿。历史不自动清理。请为后续复核保留这些文件。若使用同步文件夹，外部同步取决于该工作站的配置。

## 查看、改版与重新关联

- **只看成果。** 从首页“继续上次的工作”或页首“最近工作”进入。按方法、图数、点线与相较上版的差异找记录。默认隐藏表名、样品和核验图。点开一条或勾选显示本页详情后才会展示。可以查看已核的本机文件，不自动打开旧记录里写的绝对原件路径。
- **只用当时的输入。** 点开已核记录，确认选用归档输入快照，另存新版本。这会沿用旧测量内容。若原件已经更新，请把新表作为独立输入。
- **同一原表继续。** 用之前的方式打开原表和选区，点“本表历史版本”选中旧版。原表及版本不匹配时不会直接重跑。已经打开正确原件时，也可在历史详情中选“用当前原表另存”。
- **改过文件名、移动目录或换过选入方式。** 先在“最近工作”选中旧记录，再点“另选文件重新关联”。请提供内容逐字节相同的文件。重核整个原件、原选区及配方选区。额外空格、不同换行、重新保存工作簿都可能改变字节。原表真的变了，应按新任务重新核对。
- **检查差异。** 更名、路径或方式变化会单列。即使所有数值相同，位置变更也可能改变数据摘要。无法找到固定样式时，可明确改用内置基准再核每支画笔。近似角色须重新确认。确认后另建目录并关联旧发布记录。不会从旧 OPJU 合并手工编辑。
- **无法核对时。** 文件缺失、摘要不符、目录异常或原计划与当前校验规则不兼容时，入口隔离对应任务。先保留原件，检查备份和对应版本。别通过更改摘要、改写清单或复制授权记录来强行恢复。

## 什么可以直接拿走

多版放在一起时，从 **最近工作** 按本页筛选，检查本工作区的目检登记。可[领取本版 OPJU 和所选图件](pickup.md)，并在详情里查看已核实的配套交付。

确认后看“本次交付”。常驻会话提供当前文件的本机链接。一次性会话结束后用“复制索引路径”，在资源管理器打开 **result.html**。它使用相对链接，保留整份任务目录即可随目录移动。索引是当时的静态记录，重新核验请用“最近工作”。只需分享成品时，另取 `delivery` 里的 OPJU 和所选格式，分析报告按需单取。核验页、整簿、隐私路径和工作记录请保留在本机。离线任务只有选择记录与索引。

## 只交换点线

打开**最近工作 → 预设交换**，可从当前或只读旧工作区选择版本。也可在选图时进入“实验室预设”。导出文件包含有效画笔、图型及系列数等兼容条件，另可勾选保存图页和图件格式。文件不含旧预设名、来源、样品名、工作簿、拟合依据、机器信息或执行许可。导入时核对内容，输入新的本机名称，选择是否带入图页偏好，追加为一个版本。在新表上仍需明确指定目标位置。匿名交换不会恢复原预设的唯一身份。

## Agent handoff

Supply a trusted workspace separately from any selection JSON. Use `--workspace PATH` for the writable results folder and `--archive PATH` for one optional read-only archive. To rebind after a move, specify the original content and `--relink RUN_ID`. With both roots provided the ID is looked up in the archive. `--resume` retains the stricter same-file behavior. Both require a fresh decision. The static `result.html` is local and portable with the complete job folder. The final receipt carries its relative name and SHA-256 in `index`. Check both against `published.json` and return links to the actual selected files. Use a link to a report or an extra inspection image only with its correct label.
