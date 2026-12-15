# Studio guide · 本机选图

[English overview](../README.md) · [简体中文首页](../README.zh-CN.md) · [Environment](dependencies.md)

## Start locally

Use the [launcher and recent work guide](start.md) to check the environment before opening a table, select a separate results folder, or inspect a copied archive.

For two worksheet regions, open [continuous variation](continuous.md). Select the readings first and the recipe second. The combined choice, calibration and Arrhenius are separate scientific workflows. Review the experiment before choosing a graph style.

With 64-bit Python 3.12, run from the repository root or a freshly extracted ZIP. The picker is in Chinese. Choose a writable folder under your control.

| Command | Behavior |
| --- | --- |
| `python -I -B -X utf8 launch.py --doctor` | [Report platform, dependencies and session status](diagnostics.md) without starting Origin. |
| `python -I -B -X utf8 launch.py --review REQUEST.json input.csv` | [Review the agent's proposal](agent.md). The input path is passed separately. |
| `python -I -B -X utf8 launch.py` | Choose a CSV or XLSX and save a plan. No Origin connection. |
| `python -I -B -X utf8 launch.py --demo` | Open the simulated sensor data in preview mode. |
| `python -I -B -X utf8 launch.py --native` | Allow native execution after confirmation, subject to the [version checks](dependencies.md). |
| `python -I -B -X utf8 launch.py --native --once "input.csv"` | Preselect a local input. After submission the agent can read the final JSON and return the files from its `folder` field. |

Append `--no-browser` if your agent can present the temporary local address. The session expires after about 30 minutes of inactivity. The confirmation expires after ten minutes. Never share the temporary URL.

## Select and review

1. Choose **选择 CSV 或 Excel** or a simulated example. For a [workbook](workbooks.md), select a visible sheet and one rectangular range including its header row. The browser sends the selected bytes to a local loopback server. A copy is kept in `runs/imports/` even if you cancel. Refreshing the page requires selecting the original again. A command-line file is read from the supplied path.
2. Select **核对原表** to page through the CSV records or the chosen worksheet area, 40 rows at a time. Physical row numbers are retained. Confirm **数据类别** (`MEASURED` for original readings, `PROCESSED` for existing columns derived from real experiments, `SIMULATED` for synthetic data), X and Y. A CSV must be comma-separated UTF-8 with a unique header row. An explicit simulation marker or recognized built-in sample prevents relabeling it as real data. This guard cannot authenticate arbitrary source files. Use explicit quantities such as `时间 [s]`. Unknown units need confirmation. A unit of `1` denotes a dimensionless quantity. Changing a unit label does not convert values.
3. Leave analysis off for ordinary plots. For [symmetric Y errors](half-width.md), choose one Y column and a different half-width column, provide its source and definition and inspect the endpoints. For [linear standards](calibration.md), select the role and review included rows and residuals. In **图型分析**, review any order and inclusion rules. Choose **清晰** (clean), **单色** (mono) or **汇报** (presentation) and the delivery format. To [adjust one series](appearance.md), open **系列细调**. Save editions in **实验室预设**. The **图件格式** panel offers PNG, PDF or both and an [optional 85 mm PDF](pdf-width.md). The preview uses your selected data. Screen dimensions and tick marks can differ from the native graph. Overlapping observations stay in source order.
4. **保存计划** saves an offline plan. To obtain an editable project, start with `--native`, click **用 Origin 绘制**, inspect the summary, and click **确认并开始绘制**. An existing Origin session blocks the job. No automatic attachment or forced exit. Leave the new instance alone until the job finishes.
5. Open **打开结果目录**. Check the actual PNG and PDF for units, legibility, overlaps, cropping and watermarks. To change the style, select another preset and submit again. This builds a fresh project and preserves previous output. Manual edits to a previous project do not propagate.

## Read the output

- `runs/<run>/delivery/` contains `project.opju` plus the selected PNG, PDF or both. Both files are exported for inspection, even when you select only one.
- `input_snapshot.csv` or `input_snapshot.xlsx`, `rows.csv` and `plan.json` preserve provenance, original tokens and the offline planning state. `confirmation.json` records the decision, `session.json` records the native session when started and `evidence.json` records the outcome.
- `NATIVE_VERIFIED_VISUAL_PENDING` means machine checks passed and a visual check is still needed. The `reopen/` directory contains verification copies, including a deliberately edited one. Do not use the edited verification file as a result.
- If startup or validation fails, inspect the error locally. Save your existing work before closing any user-owned windows. Do not force a process to close or redistribute local evidence.

## Scientific limits

Studio uses linear axes. [Connected plots and separate phases](ordered.md) require explicit order confirmation for lines. The shared-X profile accepts [one to three series](shared-x.md) with a shared X and common Y quantity and unit. It preserves zeros, duplicate X values and nonmonotonic observations. It rejects missing selected values and conflicting units. At least two valid observations are required for native plotting. A single row is for offline inspection. Parser limits are 16 MiB, 128 columns and 100,000 records. These limits do not guarantee native performance or publication-quality layout at those sizes.

The [legacy CLI](offline.md) remains available for the original two-series offline error-bar profile. Other models, error estimation and automatic journal-specific compliance remain outside this build.
