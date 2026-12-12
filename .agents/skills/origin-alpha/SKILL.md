---
name: origin-alpha
description: 为 UTF-8 CSV 提供本机可视化选图。可用已验证构建的 Windows Origin 绘制共享 X 的 1–3 个散点、折线或点线系列（单 Y 可分段），按明确依据做线性标准曲线或单 Y 逐行对称绝对半宽误差棒，生成可编辑 OPJU 和 PNG/PDF。另有独立的双系列对称 Y 误差棒离线预览。
---

# Origin scientific plotting

Read [the project guide](../../../README.md) or [中文说明](../../../README.zh-CN.md) first. Run from the checkout root. Use the operator's chosen Python environment. Keep inputs local and keep the SIMULATED label on examples. Preserve row order and repeated observations. Never invent units, missing values, errors or a fit.

## Studio, one to three series

Keep scatter as the default. For connected data, confirm acquisition order and the scientific reason. Split a single Y into disjoint, consecutive phase ranges when requested. Check source rows, actual native range bounds and the visual breaks. [Ordered plots](../../../docs/ordered.md)

For two or three Y columns, confirm they represent the same quantity and unit. Confirm their individual labels and order. Never normalize or merge unresolved units. The selection order controls native plot and legend order. Check each plot's actual data references and ensure the copy-edit probe changes only the target series. [Shared-X guide](../../../docs/shared-x.md)

1. Identify the selected CSV and the experimental purpose. For a local picker without Origin, run `python -I -B -X utf8 launch.py --once` and optionally append the quoted CSV path. With no path, the operator can choose a local CSV. Add `--demo` only for the built-in simulation. Browser preview requires no third-party Python packages.
2. When the user wants an editable project, check the [optional environment](../../../docs/dependencies.md), then add `--native` at launch. The user confirms the axes, units, style and output files in the current page. Wait for the result. Protect any open Origin instance. Do not send internal worker commands or substitute a static draft for the requested project.
3. Read the final JSON and inspect only that run. Check the source, physical rows, OPJU readback, edited copy and cleanup. Open the PNG and render all PDF pages for actual visual review. Record cropping, overlaps, units and any watermark. Report what was checked and link the matching files in `delivery/`. A plan saved without native execution is a plan only. [Details](../../../docs/studio.md)

## Linear standard curves

Use the [calibration guide](../../../docs/calibration.md). Require one X and one Y, units, an explicit linear rationale and either an all-standard declaration or a role column with the exact standard value. Confirm each excluded row. Use unweighted least squares with a free intercept within the standard range. Inspect the saved FitLinear operation, coefficients, curve and residuals in `calibration.json`. Never infer unknown concentrations, weights or validity from R².

## Native Y errors for one response

Follow the [half-width guide](../../../docs/half-width.md). Verify one Y and an explicit, separate column for documented symmetric absolute half-widths. Check all original rows and units. Preserve zero widths and repeated X. In a segmented graph check that every pair uses the same bounds. Review both endpoints and overlaps in the exported files. The worker explicitly operates on both objects on a copy. Do not promise automatic visibility propagation on manual edits.

## Legacy two-series error bars, offline only

Use `scripts/origin_trial.py` under this Skill with `-I -B -X utf8`. Run `doctor` and `inspect` first. Bind the CSV SHA-256 to `draft`. Require two series or stages and documented, same-unit, nonnegative symmetric absolute Y half-widths on the corresponding rows. Do not infer SD, SEM, percentages or confidence bounds. Preserve phase boundaries and repeated X. Open the actual preview PNG and review the legend, units, source rows and error definition. Supported commands and style revision examples are in the [offline guide](../../../docs/offline.md) and [style walkthrough](../../../docs/styles.md).

For requests beyond these profiles, identify the unsupported step explicitly. Never silently downgrade a native task to a browser or Pillow preview.
