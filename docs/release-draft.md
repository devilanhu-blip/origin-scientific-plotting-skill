# v0.2.0-alpha.1 · Origin Studio

Select one X and one Y from a CSV, verify units, and compare clean, monochrome and presentation styles in a local browser. The default path requires only Python 3.12. The optional native worker creates editable OPJU projects and selected PNG/PDF exports. It checks the plotted rows, tests edits on a copy and verifies output hashes before delivery.

The Windows connector is intentionally limited to 64-bit CPython 3.12 and Origin 2026b build 10.3.5.243 with the specified bindings. Tested on a single workstation with simulated data. The original two-series error-bar workflow remains an offline CLI.

## 中文摘要

本机选图台支持单系列散点。选择数据列、单位、风格和格式，确认后调用受支持的本机 Origin，生成可编辑工程。保留原来的双系列误差棒离线入口。当前验证范围为一台 Windows 主机和模拟数据。

[Quick start](../README.md) · [中文说明](../README.zh-CN.md) · [Validation](validation.md) · [Dependencies](dependencies.md)

The attached named ZIP has a separate SHA-256 checksum. Extract it to a new local directory before use.
