# v0.7.0-alpha.1 · Agent review and local diagnostics

An agent can [prefill the picker](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/docs/agent.md) with the agreed axes, units, range, styles and formats. Review and adjust them before launching Origin. The [read-only diagnostic](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/docs/diagnostics.md) distinguishes offline use, the native environment and the optional 85 mm profile. One-shot results include local file paths and checksums.

Agent 可以把对话中已经核对的条件[预填到选图台](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/docs/agent.md)，用户仍可调整后确认。新增[只读诊断](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/docs/diagnostics.md)，分别检查离线、原生和 85 mm 版式。一次性结果返回实际文件路径和摘要。

The simulated end-to-end run used two phases from one workbook region with separate absolute half-widths, local edits to the second series and a measured 85 mm PDF. The picker reproduced the proposed plan, detected a format change and matched the restored selection. The worker reopened the project and tested a copy. Native PNG, original PDF and scaled PDF were inspected. Standard-library control cases refused native startup when the bindings were missing. Doctor checks metadata only. Separate native workstations, third-party end users and cross-session ChatGPT behavior remain unverified.

[User guide](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/README.md) · [中文说明](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/README.zh-CN.md) · [Changes](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/CHANGELOG.md) · [Test scope](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/blob/v0.7.0-alpha.1/docs/validation.md)

Windows native profile: Origin 2026b 10.3.5.243 with CPython 3.12 x64. Preview mode does not start Origin. The checksum covers the attached named ZIP only.
