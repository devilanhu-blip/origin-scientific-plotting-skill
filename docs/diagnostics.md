# 环境诊断 · Read-only preflight

[Quick start](../README.md) · [依赖](dependencies.md) · [Agent 交接](agent.md)

可先用[启动向导](start.md)选择工作区和运行模式。只做诊断时，在解压目录使用实际准备运行选图台的 Python。只加 `--doctor`。

```powershell
python -I -B -X utf8 launch.py --doctor
```

命令返回一个 JSON 对象。正常退出只表示诊断完成。请分别看下面的字段。

| 字段 | 正常情况 | 如果受阻 |
|---|---|---|
| `offline.status` | `AVAILABLE` | 核对 Python 版本、解压方式和发行文件完整性 |
| `native.status` | `PRECHECK_OK` | 根据 `blockers` 核对平台、原生依赖、注册程序和已有会话 |
| `origin.build_status` | `TESTED` | 只在已验证的 2026b 文件版本 10.3.5.243 上运行原生连接 |
| `origin.existing_session` | `false` | `true` 表示已有会话，须由使用者自行保存和关闭。未知状态也不能当作空闲 |
| `layout_85mm.status` | `PRECHECK_OK` | 若只缺 pypdf，默认版面仍可使用。需要单栏测试时再核对 [PDF 依赖](../requirements-layout.txt) |
| `layout_16_9.status` | `PRECHECK_OK` | 宽屏也需要量测原生 PDF，即使只选 PNG。实际尺寸、原生字体及可编辑性须在实绘后核对。 |

诊断只读解释器与包元数据、注册程序和会话状态。不打开或附着 Origin，不修改注册表、许可、安装或用户工程，不显示许可密钥、工作目录、主机名或进程号。`license_checked=false` 和 `native_execution="NOT_EXECUTED"` 是预期结果。预检通过后仍须完成页面确认、真实绘图、工程重开和视觉检查。

## A quick check on another machine

1. Download the named release ZIP and its `.sha256` attachment. Compare `Get-FileHash -Algorithm SHA256 -LiteralPath 'path-to-zip'` with the checksum. Extract the entire ZIP into a new writable directory. Use `python -I -B -X utf8 tools/verify_public.py --strict` before writing anything into it.
2. Run the diagnostic and check the individual statuses. Use the standard library to start `python -I -B -X utf8 launch.py --demo` if Origin is absent. Save a plan. Check that the run records show no native execution and there is no delivered project.
3. On a licensed matching host, install the optional dependencies in a separate project environment. Save and close current work yourself. Run `python -I -B -X utf8 launch.py --native examples/SIMULATED_half_width.csv` and verify the heat/cool example. Review the actual graph, both same-unit Y errors, phase boundaries, the saved project and the edit on a copy.
4. For reproducibility, record the release tag and checksum, tested interpreter and application versions, time to first successful figure, any clarification needed and whether a disposable copy reopened and remained editable. Use only a redacted synthetic reproduction for public feedback.

## Common situations

- **Missing or different package version.** Use the same interpreter for installation, diagnostics and launch. See [the tested versions](dependencies.md). The offline picker does not require Origin or a third-party Python package.
- **Workbook selection changed.** Reselect the original file, then the relevant sheet and range. A browser refresh cannot reread a file from a previous selection. A saved import is a local copy.
- **No result or a cancelled session.** Inspect the current run, if one exists. Do not pass off an earlier export as the result. Reopen the picker after resolving the issue.
- **The agent is running elsewhere.** A loopback address only works on the originating machine. Run the package and its agent on the workstation that has access to your data. No cloud transfer of experiments is required.
