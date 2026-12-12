# v0.4.0-alpha.1 · Linear calibration in Origin

Select all standards or identify them by an explicit role column. Review the retained rows, exclusions, coefficients and residuals before creating a linked, editable FitLinear report in Origin. [Calibration walkthrough](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/docs/calibration.md) · [Simulated input](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/examples/SIMULATED_calibration.csv).

可以按角色列筛选标准，或明确确认全表均为标准。绘图前核对参与行、排除记录、参数和逐点残差，确认后用 Origin 生成可编辑的 FitLinear 报告和曲线。[标准曲线示例](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/docs/calibration.md) · [模拟混表](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/examples/SIMULATED_calibration.csv)。

On one Windows host, three simulated datasets covered 7, 4 and 7 standards. Checks included unknowns with missing X, a QC observation with X, nonmonotonic and repeated standards, an explicit recalculation on a copy, an in-memory intercept change and restoration. The native operation ID, coefficients, residuals and 501 curve values were read back. A separate browser run selected PDF and retained PNG for review. All four PNGs and rendered PDF pages were inspected. This release supports unweighted, free-intercept fits within the observed standard range only.

[User guide](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/README.md) · [中文说明](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/README.zh-CN.md) · [Changes](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/CHANGELOG.md) · [Test scope](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.4.0-alpha.1/docs/validation.md)

Windows native profile: Origin 2026b 10.3.5.243 with CPython 3.12 x64. Preview mode does not start Origin. The checksum covers the attached named ZIP only.
