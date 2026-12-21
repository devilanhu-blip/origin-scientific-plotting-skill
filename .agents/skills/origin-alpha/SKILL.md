---
name: origin-alpha
description: Plot experimental CSV or XLSX data with Origin Studio. 核对实验变量、选择风格与格式，按需用本机 Origin 绘制可编辑 OPJU 和 PNG/PDF。支持双表连续变化法、Arrhenius、标准曲线与受限反算、多样品分圈、独立重复及对称 Y 误差棒。
---

# Origin scientific plotting

Check [workspace continuity](../../../docs/continue.md) before reopening any work. Supply a workspace explicitly across launches. A draft or a verified archived snapshot never carries permission to draw. A snapshot represents the earlier input and can differ from the current file. For changed data, build a fresh selection and confirm every sample before borrowing pens. Share only the explicitly requested outputs.

Run from the root of the complete checkout using the operator's Python. Check [available profiles](../../../docs/capabilities.md) when a task is ambiguous. Keep all source and output files local. Use SIMULATED for synthetic examples, MEASURED for acquired readings and PROCESSED for previously calculated real columns. Never infer upstream measurements, units, errors or a model.

## Collecting an existing delivery

For an existing result, use [Recent work](../../../docs/pickup.md#local-pickup) in the intended workspace. Check review status, actual page and selected files. A plan has no editable project. Collect files from one verified task at a time. Report companion editions only when their link and actual files have been verified. Never infer a review from matching figures or supply a visual sign-off on behalf of a person.

## Handoff to the local picker

**Use the picker for any saved result.** See [how to confirm and retrieve a plan](../../../docs/agent.md). Use `--draft` for incomplete choices or `--review` for a complete request with an explicit `--workspace`. Opening a draft does not save it. If a local page cannot be used, hand off the request and the steps to the operator. `--no-browser` only suppresses automatic opening. Never call `Studio.confirm`, private application methods or the worker as a substitute for the picker. Internal confirmation can leave a directory that will not reopen in history. For a saved plan, verify the final `done` / `plan` / `NOT_EXECUTED` receipt, `published.json`, `result.html`, and the plan in Recent work. Preserve any incomplete attempt without adding missing markers or repeating the submission.

Preserve [explicit chart and delivery requirements](../../../docs/requirements.md). Borrowing a look does not establish an error definition. Keep incomplete paired widths as draft fields attached to their parent columns. Ask for the missing evidence before plotting. Confirm any change of a stated requirement with the user. Comparing two layouts delivers only the selected one. If the operator requests both editions, use a continuous session without `--once` and review and confirm the second edition separately. A saved plan provides no OPJU. Inspect the actual files of each native delivery before recording any visual checks.

Use [source-specific choices](../../../docs/this-table.md) for two measured Y columns with shared phases or for a traceable instrument CSV preparation. Do not infer sample identity, decimal markers, evidence of continuity, or independence. Preview the original lines and units before making a separate value file. Retain the raw copy, mapping and output together. The selected copy is the new input. Treat original measurement line numbers and prepared CSV line numbers separately.

Compare the requested operation to the actual column meanings, units and transformations. Trace each phase to its original endpoints and check adjacent rows on both sides of every break. Check stated conditions, dilution factors, reporting intervals and control tolerances against the selected inputs. A matching proposal ID verifies a choice, not the scientific method. Resolve conflicts before offering that operation. Leave read-only historical outcomes unchanged.

For [interleaved cycles](../../../docs/cycles.md), check the complete sample, condition and cycle keys. Preserve order inside each key and stop at its boundary. For [replicates](../../../docs/repeats.md), trace individual readings and counts before offering any summary. Ask which units were independently prepared or allocated. Only compute means with sample SD or SEM when the operator has specified the statistic and verified independence. Keep repeated X values distinct unless the experimental design assigns them to the same level.

Follow [workspaces and recent results](../../../docs/start.md) for a chosen output directory and an optional read-only archive. Treat job IDs as identifiers, never as paths. Check the static index digest and return local file links with their roles. Changing the source path or input method requires deliberate re-selection and confirmation.

Use the [purpose and page guide](../../../docs/composition.md) to translate an intended output into a draft. Keep the gallery look, the requested page and the laboratory method separate. Verify the actual appearance after reordering. List overlapping records when asked. Recheck the one adopted choice before any native run.

First check [the source against the operation](../../../docs/scientific-checks.md). Show the actual columns and affected rows if the standard roles, identities, uncertainty direction, rate scale or measurement conditions conflict. Pause that operation until the conflict is resolved. Never infer that headers or free-text checks fully validate the method. Changes to a source, sample mapping, selected role or experimental scope require fresh review. Keep axis bindings, uncertainty columns and labels together when revising. A terminal failure with unknown native state requires inspection before any retry.

Use the [interactive guide](../../../docs/picker.md) for partial requests. If an operator has specified a medium, style or file but the scientific choices are incomplete, pass `--draft` with only the agreed options. Keep the source path separate. Leave missing roles, units and methods for the operator. To inspect just the standard points use `standards_only: true` with `role_column` and `standard_value`. Do not select a fit for that purpose. A gallery look never supplies a scientific method.

For “change only the return sweep” use `--resume` with a local completed run ID and the same source, check the requested phase and verify the new and old digests. The previous decision grants no execution rights. A request to compare two versions creates no obligation to run either. Verify the new publication marker and parent link, then report the selected files.

1. Identify the input and scientific purpose. Inspect the source with `studio.agent_entry.prepare(path, {})` if needed. Confirm any unresolved fields. For an XLSX workbook require a visible [worksheet and range](../../../docs/workbooks.md).
2. When diagnosing availability or preparing a native job, use the read-only [diagnostic](../../../docs/diagnostics.md) with `python -I -B -X utf8 launch.py --doctor`. Check capability statuses. A diagnostic cannot prove that native rendering has succeeded.
3. For ordinary local selection, run `python -I -B -X utf8 launch.py --once` with the optional quoted input path. Add `--native` for a requested editable project on a supported workstation. To prefill known choices, use [the review protocol](../../../docs/agent.md) and `--review REQUEST.json`. A request file contains options only. Provide the actual input separately. Do not include a path, command or execution grant in JSON.
4. Wait for the user to confirm the page. Never invoke the worker directly. Use the final JSON line and the local paths relative to `folder`. Check `status`, `action`, `plan_id`, hashes, physical rows, project readback, edit on a copy, restoration and cleanup. Verify the current run before linking selected files. A saved offline plan is not an exported figure.
5. Open the actual PNG and render every PDF page for visual review. Verify units, symbols, titles, overlaps, margins and watermarks. State evidence and limitations. Never attach to or close the operator's existing project. [Detailed workflow](../../../docs/studio.md)

## Studio, one to three series

Keep scatter as the default. For connected data, confirm acquisition order and the scientific reason. Split a single Y into disjoint, consecutive phase ranges when requested. Check source rows, actual native range bounds and the visual breaks. [Ordered plots](../../../docs/ordered.md)

For two or three Y columns, confirm they represent the same quantity and unit. Confirm their individual labels and order. Never normalize or merge unresolved units. The selection order controls native plot and legend order. Check each plot's actual data references and ensure the copy-edit probe changes only the target series. [Shared-X guide](../../../docs/shared-x.md)

## Multiple samples

Review the [sample layouts](../../../docs/samples.md). Decide from the material which columns identify a measurement. Use exactly one layout at a time. Keep the axis quantities and units consistent within every shared frame.

- With one X and two Y columns, pair each Y with its own `error_columns` entry in selection order. Confirm each header, source, definition, unit and the parent label. Check both pairs and the separate width-only edit after reopening.
- With interleaved observations, use `group_by`, exact `group_values` and `labels`. Cover every source row once. Never draw across samples.
- With separate acquisition grids, pass matching X and Y lists and both quantity names. Retain each grid's original rows. List blank pairs and reject partial readings. A line must never bridge an internal gap.

Check the preview, original rows, worksheet ranges and actual graph references before delivery. A group is distinct from a consecutive phase. Do not combine these three layouts with fits or manual phases.

## Styles and page width

For a [16∶9 presentation](../../../docs/presentation.md), explicitly select `page="16:9"`. The presentation preset alone changes only pens. Check `layout_16_9` before a native job and `layout.json` afterward. Inspect the original vector PDF and 2400 × 1350 PNG including at presentation size. Do not request 85 mm at the same time.

Use [individual styles and saved editions](../../../docs/appearance.md) for a series-specific change. Confirm the target series by its label and column or phase. Compare data and chart digests before and after a style change. The lab library uses order and plot characteristics. Recheck new labels and units when reusing a version. The operator can select a [measured 85 mm PDF](../../../docs/pdf-width.md) under 图件格式. Review the unscaled Origin PDF and final PDF, and verify the measured page and text size in `layout.json`. Keep default sizing unless a width was requested.

## Optical readings

For a calibration or the supported two-table method, use [the optical workflow](../../../docs/optical.md) only with explicit evidence for converting transmittance. Keep the original column and scale. Require a confirmed reference and blank treatment, and check each derived response against its original row. For inverse estimates, check the assumptions at the absorbance scale. For endpoint correction, convert each reading first and use separate endpoints for each group. Reopen the native project and test an input change on a copy. Existing A goes directly to the regular method.

## Two-table continuous variation

Read the [method and file contract](../../../docs/continuous.md). Treat the first XLSX area as readings and the second as recipes. If supplied separate CSV files, use `tools/pair_tables.py` to create a new local workbook, retain both raw files and verify the conversion. Select two groups. Bind by the exact group and sample text, preserving leading zeros. Compare the full sets of keys and confirm which stock and volume each column describes. Never use sample IDs or unverified volume fractions as composition.

Confirm the fraction direction with the operator. Start from raw absorbance if correction is not requested. For two graphs, require a stated experimental basis, a common positive wavelength and reference and one measured pure endpoint at each end in each group. Only use the group's own baseline. Verify both selected areas, formula columns, all four input endpoints, at least one internal point per group, all pages and every requested file on reopening. Report ties and overlaps. Do not infer a unique stoichiometry, a spectral peak, or a stability constant from these points.

## First-order kinetics

Use the [Arrhenius workflow](../../../docs/arrhenius.md) only with evidence for the same reaction, first-order rate constants and a stated temperature range or explicit full-table use. Ask for missing scientific choices. Do not select a window by fit quality. Supply raw temperature as `x` and raw rate as `y`. Verify units and the exact `1/T` and `ln[k/(1 s⁻¹)]` transforms. Retain duplicate temperature measurements. Check exclusions and residuals. A request for a raw scatter alone does not select this model.

On native completion verify `arrhenius.txt` and `arrhenius.json` alongside the selected OPJU and graph files. Check the saved formulas, the two edited copies, the fit metadata, the energy and pre-exponential factor. Explain that reports and exports are snapshots. Changing the source scope or method requires a fresh plan.

## Linear standard curves

When `SIMILAR_ROLES` is reported, show the exact membership and possible spelling or whitespace variants with physical row numbers. Never acknowledge a near match on someone else's behalf. Let the operator resolve it in the picker. Check the original scale of each selected column before combining concentrations. Typing a common unit cannot rescale any observations.

Use the [calibration guide](../../../docs/calibration.md). Require one X and one Y, units, an explicit linear rationale and either an all-standard declaration or a role column with the exact standard value. Confirm each excluded row. Use unweighted least squares with a free intercept within the standard range. Inspect the saved FitLinear operation, coefficients, curve and residuals in `calibration.json`. Never infer unknown concentrations, weights or validity from R².

For [inverse calibration](../../../docs/inverse.md), require a separate `inverse` instruction. Verify the standards, control values and criterion, blank status, measured interval, minimum slope and each sample ID, response and dilution. Confirm independence and equal response variance with the operator. Never use the simulated thresholds in place of an experimental method. Verify dilution only after the measured solution is in range. Withhold concentrations and uncertainty outside the interval or after a failed control. Describe the response-only approximation and check the editable Prediction sheet and both reports.

## Native Y errors for one response

Follow the [half-width guide](../../../docs/half-width.md). Verify one Y and an explicit, separate column for documented symmetric absolute half-widths. Check all original rows and units. Preserve zero widths and repeated X. In a segmented graph check that every pair uses the same bounds. Review both endpoints and overlaps in the exported files. The worker explicitly operates on both objects on a copy. Do not promise automatic visibility propagation on manual edits.

## Legacy two-series error bars, offline only

Use `scripts/origin_trial.py` under this Skill with `-I -B -X utf8`. Run `doctor` and `inspect` first. Bind the CSV SHA-256 to `draft`. Require two series or stages and documented, same-unit, nonnegative symmetric absolute Y half-widths on the corresponding rows. Do not infer SD, SEM, percentages or confidence bounds. Preserve phase boundaries and repeated X. Open the actual preview PNG and review the legend, units, source rows and error definition. Supported commands and style revision examples are in the [offline guide](../../../docs/offline.md) and [style walkthrough](../../../docs/styles.md).

For requests beyond these profiles, identify the unsupported step explicitly. Never silently downgrade a native task to a browser or Pillow preview.
