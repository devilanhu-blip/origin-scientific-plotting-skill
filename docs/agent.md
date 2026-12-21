# From a request to an editable graph · 对话式选图

[中文首页](../README.zh-CN.md) · [Skill](../.agents/skills/origin-alpha/SKILL.md) · [Studio](studio.md) · [Diagnostics](diagnostics.md)

A local agent with filesystem and process access can prepare the picker, wait for a choice and verify the files. Use the complete release directory. A copy of the Skill markdown by itself cannot control Origin or run the connector.

## 如何交回一份隔天能找到的计划

只有本机助手能读写用户指定的工作区。普通对话没有本机权限时，请给用户交接原表列号、未确认项和本机操作步骤，说明当前是否已有本地文件。资料不足时保留草稿，不能代填半宽的统计含义或实验依据。

1. **还要补资料时**，把已确认的选项另存为私有请求。用 `--draft` 在选图台打开，选择存草稿，记下工作区与草稿号。启动参数本身不会自动存稿。再次打开时使用同一原件、同一工作区和 `--resume-draft`。
2. **资料齐了，想只存计划时**，可从草稿继续，也可用 `--review` 预填已经核实的完整请求。需要用户在页面确认本次选择。下例使用随包模拟表，在完整解压目录运行，换表时请按实际列名与依据重写请求。

   ```powershell
   python -I -B -X utf8 launch.py examples/SIMULATED_dual_width.csv --review examples/SIMULATED_width_request.json --workspace "../SIMULATED_results" --plan-only --once
   ```

3. **以保存回执为准**。等待本次进程最后一行 JSON，核对 `status="done"`、`action="plan"`、`native_execution="NOT_EXECUTED"` 与确认的计划号。核对任务目录的 `published.json`、`result.html` 及回执中的文件摘要。再用 `python -I -B -X utf8 launch.py --plan-only --workspace "../SIMULATED_results"` 打开同一位置，在“最近工作”找到本次“仅计划”记录，核对图幅、原列及实际行表。离线计划没有 PDF 或 OPJU。
4. **不能打开确认页时**，停在请求或已保存的草稿，把启动命令和待核的内容交给能使用本机页面的人。`--no-browser` 仅取消自动打开浏览器，仍需在本机访问页面。不要把带会话标识的本机地址发到外部。

`Studio.confirm(...)` 是内部步骤。它返回目录时，应用可能还没写完发布记录和结果索引。不要照搬测试中的底层调用去代替选图台、直接调用后台线程或手写发布记录。缺回执、缺索引或显示隔离时，先保留目录，核查是否已有成功任务。未核清前不要自动重试。需要重新生成时另行确认。

## 让 Agent 帮你操作

先区分借样图外观、要求图中保留误差、仅做两份比较、实际交付两版。用[明确要求与待补示例](requirements.md)记录用户指定的条件。尚缺来源时保留两组已知原列，不能降为普通点。只比较不安排第二份交付。两版都要时使用连续会话，首版完成后再预览并单独确认另一版。

先确定[工作区、草稿和旧版的范围](continue.md)。用 `--workspace` 固定写入位置，有旧档案时额外提供 `--archive`。上次未完成可用同一原件和 `--resume-draft DRAFT_ID`。用户明确要归档时的读数，才按界面里的输入快照继续。新实验或内容变化的表应重新选列和确认科学条件，最多按当前表逐项核对后借用旧点线。

先读[本表选成品与仪器文本](this-table.md)。有两个 Y 列及阶段列时，不要合成两条从头连到尾的曲线。按共同原始阶段、样品列和图例顺序给出 `phases`。用户只给用途时用 `--draft`，在建议中保留不分组的原值作为备选。只试排，不代填连接依据。若有说明行或分隔符问题，先明示读取方案，确认后另存新值表。回报整理目录和“原记录行”对应方式，再以确认的值表为输入。

请先列出原列、已做的变换和实际要拟合的量。分段任务还要核对各段的首行、末行及断点两侧的原记录。对反算逐项比对测液区间、稀释来源和质控容差，不要用说明中的一个数覆盖另一个数。表单会保留原始方法文字及能准确往返的整值浮点表示。样号 `01` 与 `1` 仍逐字区分。若[原表与实际处理](scientific-checks.md)发生冲突，请说明受影响的行和计算，暂停这项操作，保留其他已经核实的选择。

把完整项目作为工作区打开。支持项目级 Skill 的客户端可以调用 `$origin-alpha`。如果没有自动识别，请让 Agent 阅读仓库内的 [SKILL.md](../.agents/skills/origin-alpha/SKILL.md)。

> 用项目里的选图台核对这份表。保留原顺序。先让我比较几种风格，确认后用本机 Origin 绘制。给我可编辑工程和 PDF，并检查工程是否能改数。没有明确的误差或模型依据就只画散点。

有明确观察顺序或实验方法时，可以一起说明。比如以下请求可用于模拟演示。

> 使用模拟升降温表。以温度为 X、电压为 Y，按采集顺序分别连线，不要跨段。误差列是逐行给定的电压对称绝对半宽。黑白打印，回程用空心三角和虚线。先给我看方案。

> 用[两样品两圈](cycles.md)的模拟表，按样品和循环拆成四条轨迹。每圈内按原行顺序连接。先核对七对相邻点，再比较黑白和汇报风格。

> 用[平行读数](repeats.md)的长表示例。先显示原始点和各水平 n。把 01、1 作为两个水平，核对每项的原行和独立编号。确认独立制备的依据后，画均值和样本标准差。

分圈用 `partition`，平行读数用 `replicates`。选择其中一条路径。导入表头、重复 X 或试验编号本身都不能证明观测彼此独立，缺少依据时保留原始值。

## Reusing work

Follow the [local workspace guide](start.md) and [edition pickup guide](pickup.md#local-pickup). For retrieval, inspect the current record and actual filenames before offering a link. A request for a second layout does not prove delivery. Check the relationship and the review of each edition in the selected workspace. Avoid combining files from look-alike jobs. Keep a private result directory separate from downloaded software. Give a local link to the result index and to each selected file after checking the terminal receipt. Never invoke the worker directly, reconstruct choices from unverified task paths or grant a new run from a saved confirmation.

## Purpose and selection

See [page comparisons](composition.md). For a known output medium with unresolved columns, pass e.g. `{"purpose":"paper"}` to a draft. Review the actual selected pens, page and files separately. Resolve scientific conflicts before confirmation.

## Two practical routes

See the [picker guide](picker.md) to open a partial request with `--draft`, compare A/B on a shared scale, or start from `--resume RUN_ID` and the original file. Give the exact agreed choices. Use `--review` for a complete strict prefill. A draft, a historical choice or an A/B preview cannot start Origin. On a successful run, keep `published.json` with the task directory. The status, source, plan, records, versioned styles and delivery files are verified on reuse.

**Let the operator select fields.** From the project root, run `python -I -B -X utf8 launch.py --once`. Add the quoted CSV or XLSX path if known. Use `--native` when a native result is requested and the [tested installation](dependencies.md) is available. For interactive multi-version work, omit `--once` and end the session from the page.

**Prefill previously agreed choices.** Keep paths separate from scientific controls. Pass a small UTF-8 JSON request and the input path. The caller prepares that file so the operator need not edit JSON. A built-in request can be tried immediately.

```powershell
python -I -B -X utf8 launch.py --once examples/SIMULATED_half_width.csv --review examples/SIMULATED_cycle_selection.json
```

The [sample request](../examples/SIMULATED_cycle_selection.json) is tied to the original [simulated table](../examples/SIMULATED_half_width.csv). The same command with `--native` enables the Origin confirmation dialog. Use `--no-browser` if the agent can present the local loopback address to the user. The temporary URL is private to the workstation.

### Agent implementation checklist

1. Ask the planner for the source summary using `prepare(path, {})` in `studio.agent_entry`. Check the data category, headers, units, physical lines and the method requested. For an XLSX file use one explicit [sheet and rectangle](workbooks.md). If the purpose is unclear, let the user select in the picker.
2. For a complete request call `prepare(path, request)`. Keep `expected_sha256` and, for a workbook, `expected_range_sha256` from the reviewed source. Missing or conflicting values should be resolved at the reported field. Use `SIMULATED` for synthetic data, `MEASURED` for actual readings and `PROCESSED` for already computed real experimental columns. Marking data processed does not validate or reproduce the upstream calculation.
3. Write **the request object** to a new private JSON file, at most 32 KiB. Do not put local paths, commands, worker options, authorization or a full serialized plan in it. The same fields are used by the API and `--review`. For a workbook supply the sheet and range in the JSON or on the command line, once. Use a fresh local file for a new decision.
4. Run the picker under the same interpreter. The initial preview must reproduce the proposed plan identity. The operator can change it. Only the last reviewed selection is effective. Wait for **确认并开始绘制** when native delivery is requested. Never call the internal worker directly.
5. Read the final JSON line. Verify `status`, `action`, `native_execution`, `plan_id`, `folder` and each file's relative `path` and `sha256`. Use the local file paths even after the browser session ends. Files under `delivery/` are selected outputs. Other files identify verification exports and records. A saved plan, cancelled session or failed run is not a native delivery.
6. For native jobs, require `action="native"`, `status="done"` and `native_execution="FINISHED"`. Reconcile `plan.json`, `confirmation.json`, `evidence.json` and `reopen/readback.json` with the source. Check that the original hash matches the delivered project and the copy edit was restored. Inspect the PNG and all PDF pages visually, including the native original for a sized PDF. Report what was checked, any ambiguity and links to the selected files. Keep private runs off public issue trackers.

## How to handle a blocked request

Check [scientific conditions](scientific-checks.md) before requesting execution. A rejected choice can include `diagnostics` with `code`, `location` and `reason`. If supplied, also show the original `field`, `observed` and `expected` values, `source_rows`, `cells` and `recovery`. Resolve the cause. Never infer a valid physical condition from a matching identifier, numerical range or unit alone.

With `--once`, an unavailable native environment or an invalid prefill can return `blocked` before the browser opens, with exit code 2. A malformed command line can still terminate in the argument parser. A closed or expired session returns no files. An accepted job can fail while verifying the confirmation, during native work or while publishing artifacts. Inspect `stage` and `native_execution`. If the native worker outcome is `UNKNOWN`, check the local task and active sessions before considering a retry. If a worker completed but publication failed, do not deliver any files. Always require the success fields together, then inspect the actual graph.

## Scope of the scientific choices

- [Shared X](shared-x.md) and [ordered phases](ordered.md) preserve selected order. A connecting line does not specify a fitted model.
- [Standard curves](calibration.md) require a model rationale and explicit standards. [Error bars](half-width.md) require a separately supplied same-unit absolute half-width with its source and meaning.
- For [transmittance](optical.md), retain the raw header and explicitly select percent or fraction, the reference, blank treatment and method evidence. Check the T-to-A records before accepting standard responses or separate group baselines.
- [Inverse calibration](inverse.md) requires method evidence, exact roles and IDs, a declared working interval and slope threshold, blank treatment, dilution and any applicable quality controls. A fit alone never opts in to inverse prediction. Check the measurement and its uncertainty before reporting an original-sample concentration.
- [Local styles](appearance.md) affect appearance. The optional [85 mm PDF](pdf-width.md) targets visible page width. Neither choice supplies experimental assumptions.

An agent without access to the local process, filesystem or the installed application can explain the workflow or prepare options. Native delivery requires a suitable local host and a completed run.
