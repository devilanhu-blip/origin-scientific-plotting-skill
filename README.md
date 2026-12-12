# Origin scientific plotting skill

[简体中文](README.zh-CN.md) · **v0.7.0-alpha.1** · [Download](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/releases/tag/v0.7.0-alpha.1) · [MIT](LICENSE) · [Validation](docs/validation.md)

An agent can [prefill the picker](docs/agent.md) with the agreed axes, units, range, styles and formats. Review and adjust them before launching Origin. The [read-only diagnostic](docs/diagnostics.md) distinguishes offline use, the native environment and the optional 85 mm profile. One-shot results include local file paths and checksums.

Open a local CSV or select an XLSX area, check the axes and compare three styles in a browser. With the optional Windows connector, Studio creates an editable Origin project, exports PNG and PDF, then reopens a copy to test a cell edit and an axis-title edit. All examples are simulated.

| Goal | Entry point | Output |
| --- | --- | --- |
| Explore one X column and one to three Y columns | Studio, Python 3.12 standard library | Local preview, source rows and a saved plan |
| Compare [ordered phases](docs/ordered.md) or [fit a calibration](docs/calibration.md) | Studio, optionally with `--native` | Phase boundaries or retained standards and residuals |
| [Revise one series](docs/appearance.md) and reuse a version | Studio → 系列细调 / 实验室预设 | A local versioned appearance without research data |
| [Request an 85 mm PDF](docs/pdf-width.md) | Studio with `--native` and [pypdf](requirements-layout.txt) | Original vector page, scaled PDF and measured size |
| Edit a graph in Origin | Studio with `--native` on the [tested Windows build](docs/dependencies.md) | Editable OPJU and a choice of PNG, PDF or both |
| [Inspect a response with absolute Y half-widths](docs/half-width.md) | Studio, optionally with `--native` | Original-row endpoints and paired Y errors |
| Preview two ordered series with symmetric Y errors | [Original offline CLI](docs/offline.md) with Pillow | A static PNG, pointwise half-widths and reusable style revisions |

## First check

Use the full project folder with Python 3.12. [Read the diagnostic guide](docs/diagnostics.md) to interpret a blocked item. A successful process exit only means that the check finished.

```powershell
python -I -B -X utf8 launch.py --doctor
```

## Try the local picker

Extract the release ZIP to a writable folder. From the folder containing `launch.py`, run this with Python 3.12.

```powershell
python -I -B -X utf8 launch.py --demo
```

Use the Chinese-language picker to compare **清晰** (clean), **单色** (monochrome) and **汇报** (presentation). Select **保存计划** to save the plan without starting Origin. Run without `--demo` to choose a CSV or XLSX file or try the built-in workbook. Keep this window open while you work. If the browser does not open, visit the loopback URL printed in the terminal.

## Make a native figure

The first connector targets Windows x64, CPython 3.12 x64 and a licensed local Origin 2026b **10.3.5.243** installation with Chinese font support. Other builds are unverified and blocked before activation. [Setup and safety checks](docs/dependencies.md) · [How to inspect the result](docs/studio.md)

```powershell
python -m venv .venv
$py = (Resolve-Path '.venv/Scripts/python.exe').Path
& $py -I -m pip install --only-binary=:all: -r requirements-native.txt
& $py -I -B -X utf8 launch.py --native examples/SIMULATED_independent_observations.csv
```

Choose `经过时间 [s]` and `相对压力 [kPa]`, check the units, then select **用 Origin 绘制** and confirm. The connector refuses an existing Origin session. Open `runs/<run>/delivery/project.opju` to inspect the editable graph. Check both exports visually before use. Native results stay separate from browser previews.

![Origin export of the simulated pressure example, including two measurements at three seconds](docs/gallery/SIMULATED-native-scatter.png)

*Native Origin export from a 12-row [simulated pressure table](examples/SIMULATED_independent_observations.csv). The two readings at three seconds remain distinct. No fit, interpolation or error bars.*

For the optional single-column layout, also install the pinned dependency in [requirements-layout.txt](requirements-layout.txt) into the same environment. Select **图件格式 → PDF 页宽 → 85 mm**. [Measured example](docs/pdf-width.md)

## Use the project from an agent

Open the complete release directory as the workspace and use [origin-alpha](.agents/skills/origin-alpha/SKILL.md). Ask the agent to retain the acquisition order, show three styles and return an editable project after you confirm. The agent can prepare the options file for you. Try a built-in simulated proposal first.

```powershell
python -I -B -X utf8 launch.py --once examples/SIMULATED_half_width.csv --review examples/SIMULATED_cycle_selection.json
```

This example opens offline. Add `--native` if you want to authorize Origin rendering from the page on a supported workstation. After a one-shot submission, the terminal returns local file paths and SHA-256 digests. [How the handoff works](docs/agent.md) · [Studio guide](docs/studio.md) · [Capabilities](docs/capabilities.md)

## Two-series error-bar gallery

The three images below were generated by the separate **offline** renderer from one simulated heating and cooling cycle. These styles also support revision history in the original CLI. [Reproduce this example](docs/offline.md) · [Customize a style](docs/styles.md)

| Clean | Monochrome | Presentation |
| --- | --- | --- |
| ![Clean](docs/gallery/SIMULATED-clean-offline-preview.png) | ![Monochrome](docs/gallery/SIMULATED-mono-offline-preview.png) | ![Presentation](docs/gallery/SIMULATED-presentation-offline-preview.png) |

## Contributing

Browser imports create a local copy. Keep `runs/`, `.origin-alpha/`, raw data, licensed software and local paths private. Report a reproducible problem using a simulated table. [Issues](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/issues) · [Tests and packaging](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Security](SECURITY.md) · [Third parties](THIRD_PARTY_NOTICES.md)
