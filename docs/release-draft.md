# v0.7.1-alpha.1 · Verify concentration scales, flagged standards and dense previews

Check [column units](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/shared-x.md) before combining traces. The planner detects mismatches between mM and μM, and asks you to inspect [similar standard labels](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/calibration.md) before fitting. [Style cards](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/appearance.md) no longer subsample a trace by row number.

选图前逐列核对[单位量级](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/shared-x.md)。[标准曲线](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/calibration.md)遇到相近角色名时，先给出原行名单再确认。小表的[风格卡](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/appearance.md)保留全部绘图点，超过 1,000 行时明确改显示点线示意。

Simulated checks cover conflicting mM and μM headers, equivalent micro spellings, exact standard inclusion with a trailing space, and a one-point spike among 241 observations. The main preview retains every plotted row. The browser shows style keys for more than 1,000 plotted rows. Unit spellings are compared without converting numbers. Scientific suitability, other workstations and arbitrary notation require separate checks.

[User guide](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/README.md) · [中文说明](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/README.zh-CN.md) · [Changes](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/CHANGELOG.md) · [Test scope](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.1-alpha.1/docs/validation.md)

Windows native profile: Origin 2026b 10.3.5.243 with CPython 3.12 x64. Preview mode does not start Origin. The checksum covers the attached named ZIP only.
