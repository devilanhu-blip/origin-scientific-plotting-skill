# Origin scientific plotting skill

[简体中文](README.zh-CN.md) · **v0.19.0-alpha.1** · [Download](https://github.com/devilanhu-blip/origin-scientific-plotting-skill/releases/tag/v0.19.0-alpha.1) · [MIT](LICENSE) · [Validation](docs/validation.md)

[Review a pair of error bars and choose your deliverables](docs/requirements.md). Keep unfinished evidence in a draft, check actual colors and columns, and compare layouts before choosing one. When both a paper PDF and a presentation PNG are needed, confirm each independently. Local visual checks stay with the corresponding editable project.

Open a local CSV or select an XLSX area, check the axes and compare three styles in a browser. With the optional Windows connector, Studio creates an editable Origin project, exports PNG and PDF, then reopens a copy to test a cell edit and an axis-title edit. All examples are simulated.

| Raw absorbance | Corrected with each group's own endpoints |
|---|---|
| ![Two simulated groups plotted against ligand amount fraction](docs/gallery/SIMULATED-job-raw.png) | ![Two corrected series with a shared horizontal axis](docs/gallery/SIMULATED-job-corrected.png) |

These are native Origin exports from one project. Try **连续变化法** on the home screen. Inspect the 22 matched records and the two tied observations in the second group. Switch between figures or compare two styles before running Origin.

| Goal | Entry point | Output |
| --- | --- | --- |
| Explore one X column and one to three Y columns | Studio, Python 3.12 standard library | Local preview, source rows and a saved plan |
| [Continue a previous task](docs/start.md) | Windows starter or recent work | Recheck a source and save a new edition |
| [Separate conditions and cycles](docs/cycles.md) | Sample and condition or cycle keys | Two to six traces with independent row order |
| [Inspect replicate measurements](docs/repeats.md) | Wide or long table | Raw observations and counts, or means with sample SD or SEM |
| [Convert transmittance to absorbance](docs/optical.md) | Optical calibration or paired worksheets | Original readings, derived A and optional inverse results or endpoint correction |
| [Pair measurements and recipes](docs/continuous.md) | Two selected worksheets | Raw and optional corrected graphs, cell mapping and an endpoint report |
| [Fit first-order rate constants against temperature](docs/arrhenius.md) | Studio → 图型分析 → Arrhenius | Reviewed transformations, FitLinear, activation energy and an editable worksheet |
| [Compare samples](docs/samples.md) | Shared X with two error columns, a grouping column or separate X/Y pairs | Per-sample source rows, error bindings or independent grids |
| [Create a 16∶9 slide](docs/presentation.md) | Choose the page separately from the style | An editable widescreen graph, 2400 × 1350 PNG or vector PDF |
| Compare [ordered phases](docs/ordered.md) or [fit a calibration](docs/calibration.md) | Studio, optionally with `--native` | Phase boundaries or retained standards and residuals |
| [Estimate concentrations from a standard curve](docs/inverse.md) | Unknowns, controls and an explicit method | Reportable range, dilution, conditional standard uncertainty and editable calculations |
| [Revise one series](docs/appearance.md) and reuse a version | Studio → 系列细调 / 实验室预设 | A local versioned appearance without research data |
| [Request an 85 mm PDF](docs/pdf-width.md) | Studio with `--native` and [pypdf](requirements-layout.txt) | Original vector page, scaled PDF and measured size |
| Edit a graph in Origin | Studio with `--native` on the [tested Windows build](docs/dependencies.md) | Editable OPJU and a choice of PNG, PDF or both |
| [Inspect a response with absolute Y half-widths](docs/half-width.md) | Studio, optionally with `--native` | Original-row endpoints and paired Y errors |
| Use the legacy two-series preview | [Original offline CLI](docs/offline.md) with Pillow | A static PNG, pointwise half-widths and reusable style revisions |

![Two simulated samples with separate Y half-widths in a native Origin export](docs/gallery/SIMULATED-dual-width.png)

In the [example CSV](examples/SIMULATED_dual_width.csv) the first sample is 甲. The [request](examples/SIMULATED_dual_width.json) selects 乙 first. Each sample keeps its own half-widths and both observations at one second. Inspect the endpoints in the picker where bars overlap.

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

For the optional single-column layout, also install the pinned dependency in [requirements-layout.txt](requirements-layout.txt) into the same environment. Select **图件格式 → 图页规格 → 85 mm**. [Measured example](docs/pdf-width.md)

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
