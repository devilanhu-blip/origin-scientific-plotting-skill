# Two-series error-bar preview · 双系列误差棒预览

The original offline CLI remains available. It preserves acquisition order, repeated X values, sample and stage boundaries, absolute Y half-widths and versioned appearance. The Studio native path is separate. The two-series preview here produces a static PNG.

From the root of an extracted release, in Windows PowerShell with CPython 3.12 x64, run the following steps. Use a local environment with the pinned Pillow wheel and regular/bold CJK fonts. [Setup details](dependencies.md)

```powershell
python -m venv .venv
$py = (Resolve-Path '.venv/Scripts/python.exe').Path
& $py -I -m pip --isolated install --only-binary=:all: --require-hashes -r requirements.txt
if ($LASTEXITCODE) { throw 'Pillow installation failed' }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$skill = '.agents/skills/origin-alpha'
$entry = "$skill/scripts/origin_trial.py"
& $py -I -B -X utf8 $entry doctor
if ($LASTEXITCODE) { throw 'Check the doctor output' }
& $py -I -B -X utf8 $entry inspect "$skill/examples/SIMULATED_voltage.csv"
if ($LASTEXITCODE) { throw 'CSV inspection failed' }
$receipt = & $py -I -B -X utf8 tools/first_preview.py | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Preview failed' }
Invoke-Item -LiteralPath $receipt.previews[0]
```

Look for `OFFLINE_READY`, 8 simulated records and `OFFLINE_PREVIEW`. The static PNG displays heating and cooling together. `--visibility managed` records the pairing of a curve and its error bars in the plan. It does not add interactive toggles to the image. Verified replay requires the original input.

没有 Origin 也能使用这条命令行路径。样例中 320 K 的两次读数属于不同阶段。误差须为同一行、同单位、非负且有明确来源的对称 Y 绝对半宽。需要其他中文字体时，可复制[配置示例](../alpha-config.example.json)到 `alpha-config.local.json`，设置 `font_regular` 和 `font_bold`，在 CLI 子命令前或首图脚本路径后加 `--config alpha-config.local.json`。支持 `--state-dir` 选择独立的本机草稿目录。

[Customize and pin a style](styles.md) · [Check half-widths](case-studies/02-error.md) · [Order and stage boundaries](case-studies/01-order.md)
