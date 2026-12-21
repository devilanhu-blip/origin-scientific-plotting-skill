# Capability matrix

| Capability | Studio browser | Optional native worker | Original CLI |
| --- | --- | --- | --- |
| [Find a reviewed edition and collect its files](pickup.md#local-pickup) | Filter this page, check paired runs and download the selected edition locally | Only a completed native project and its selected figures qualify for a delivery ZIP | — |
| [Keep paired error-bar drafts and check requested output](requirements.md) | Draft, preview or save a plan | Requires complete evidence and confirmation | No |
| [Deliver paper and presentation editions](requirements.md) | Separate previews and plans in a continuous session | Each requires independent confirmation and review | No |
| [Review a proposal](agent.md) or classify provided, processed values | Yes | Explicit operator decision | No |
| [Purpose, page comparison and coincident points](composition.md) | Four editable presets, side-by-side pages and original rows | Confirm adopted settings before rendering | No |
| [Source-specific layout choices](this-table.md) | Combined axis and grouping suggestions, separate raw points and page previews | Only a selected, rechecked plan may run | No |
| [Explicit instrument text preparation](this-table.md) | Preview text settings and original lines, then create a separate value copy | The value CSV is a new input. No in-place conversion | Separate preparation tool |
| [Two responses across shared phases](this-table.md) | Two Y columns, 2–3 named phases, 4–6 scatter or line-with-symbol traces | Distinct original columns, per-trace adjacent rows and separate native plots | No |
| [Workspace, history and static results](start.md) | Separate output root, read-only archive and re-selection | Fresh confirmation, independent project | No |
| [Partial drafts and comparison](picker.md) | Suggested axes and stages, two variants, undo and redo | One adopted choice after review | No |
| [Reuse a completed local choice](picker.md) | Verify the original and reselect | Fresh confirmation and project | No |
| Show only standards without fitting | Exact role, exclusions retained | Editable scatter, no fit operation | No |
| [Check the environment](diagnostics.md) | Run `launch.py --doctor` separately | No activation | Separate preview doctor |
| Single-series scatter without errors | Yes | Yes, on the tested host profile | No |
| Shared X, two or three Y columns with a common quantity and unit | Yes | Yes, with a native legend | No |
| Ordered lines, line with markers, single-Y phases | Yes | Yes | Independent preview profile |
| Source rows, order and repeated X | Yes | Yes | Yes |
| Clean, mono, presentation | Preview | Origin marker, line and error styles | Presets and local style history |
| Editable OPJU, save, reopen, test edit | No | Yes | No |
| Native PNG / PDF | No | Yes | No |
| [Single Y with absolute Y half-widths](half-width.md), one to three phases | Rows and endpoints | Separate native error objects | Separate workflow below |
| [Shared X with two Y columns and separate absolute half-widths](samples.md) | Both endpoint lists | Two data plots, two native error objects | Separate offline profile |
| [Interleaved rows for two or three samples](samples.md) | Exact group selection | A separate plot per group in acquisition order | No |
| [Sample with condition or cycle identifiers](cycles.md) | Two to six keys, within-key edges, singletons marked | One native plot per key, line-only up to three | No |
| [Wide or long replicate readings](repeats.md) | Raw counts or explicitly independent means with sample SD or SEM | Editable inputs, row formulas for summaries, error plots and snapshot reports | No |
| [Independent X/Y pairs](samples.md) | Two or three grids, explicit blank pairs | One shared frame, per-sample ranges | No |
| [Standard curve](calibration.md) with explicit inclusion | Linear plan and residuals | FitLinear report and linked line | No |
| [Explicit transmittance conversion](optical.md) | Input, source row, reference and derived A for calibration or continuous variation | Linked worksheet formulas, checked edits, input and output snapshots | No |
| [Single-response inverse calibration](inverse.md) | Standards, QC, measured interval, dilution and conditional uncertainty | FitLinear, editable Prediction sheet, TXT and JSON snapshots | No |
| [First-order Arrhenius](arrhenius.md), one reaction | Explicit scope, raw and converted values, residuals and physical parameters | Editable columns, FitLinear, TXT and JSON reports | No |
| [XLSX, one visible sheet and a literal rectangular range](workbooks.md) | Preview, header cells and source rows | Rechecks workbook bytes and selected cells | No |
| [Continuous variation, two visible worksheets](continuous.md) | Join exact group/sample keys, inspect amounts, raw and corrected values | One project, one or two native scatter pages and separate measurement checks | No |
| [Edit individual slots and save lab editions](appearance.md) | Yes | Reopened styles checked | Separate style system |
| [85 mm PDF page](pdf-width.md) | Plan only | Optional pinned pypdf and measured vector output | No |
| [16∶9 presentation page](presentation.md) | Preview and compare | Editable widescreen page, 2400 × 1350 PNG, native PDF and measurements | No |
| Other fits, general uncertainty propagation, 3D, multi-panel | No | No | No |

The first public native profile targets 64-bit Windows, CPython 3.12 and an installed Origin 2026b build 10.3.5.243. The pilot used simulated data on one host. Applicability to a new experiment, an untested version or other machines requires separate verification. [Studio](studio.md) · [Offline CLI](offline.md) · [Validation](validation.md)
