# v0.18.1-alpha.1 · Check fitted optical limits, sample widths and cycle boundaries

[Review fitted optical limits and sample assignments](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.18.1-alpha.1/docs/scientific-checks.md). Studio checks raw transmittance against the fitted interval, identifies conflicting error-bar labels and blocks connections across recorded cycles. Earlier results that fail rechecking remain available for inspection.

[核对拟合端点、半宽归属与圈次](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.18.1-alpha.1/docs/scientific-checks.md)。用原始透光率判定反算范围，区分拟合端点与实测标准值。两组误差棒错配或连线跨圈时，页面指出涉及的列与原行。受影响的旧记录可查阅，重新作图须重新核对。

Simulated checks cover positive and negative optical slopes, nonzero residuals, exact and neighbouring limits, quality controls, cycle labels, paired widths, workbook offsets and earlier results. The native checks reopen each project, edit separate copies and restore the original. A changed optical input too close to a boundary for the live worksheet to resolve leaves estimates empty pending reimport. Label and method checks cover explicit conflicts only. This is a local Windows alpha with no claim of instrument or cross-machine validation.

[User guide](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.18.1-alpha.1/README.md) · [中文说明](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.18.1-alpha.1/README.zh-CN.md) · [Changes](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.18.1-alpha.1/CHANGELOG.md) · [Test scope](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.18.1-alpha.1/docs/validation.md)

Windows native profile requires Origin 2026b 10.3.5.243 and CPython 3.12 x64. Offline previews do not run Origin. The checksum is for the named release ZIP.
